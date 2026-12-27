import json

import pytest

from typemini import history_store
from typemini import open_asr
from mini_ui_helpers import FakeProc, settings


def test_transcribe_open_success_and_llm(app_factory, monkeypatch, root_update):
    app, root, messages = app_factory(settings(asr_provider="open"))
    monkeypatch.setattr(open_asr, "is_downloaded", lambda directory: True)
    monkeypatch.setattr(open_asr, "transcribe_wav", lambda directory, path: "привет мир")
    app.transcribe("wav.wav", paste=False, source="wav", audio_path="", duration_sec=1.0)
    root_update(root, lambda: app.text.get("1.0", "end").strip() == "привет мир")
    assert app.status.cget("text") == "Готово (GigaAM-v4)"
    assert str(app.btn_unload.cget("state")) == "normal"
    assert app._open_unload_after_id is not None
    entries = history_store.load_history()
    assert entries[0]["text"] == "привет мир"
    assert entries[0]["source"] == "wav"

    app.llm_var.set(True)
    app.open_llm_model_var.set("test-model")
    monkeypatch.setattr(app, "_request_openai_improvement", lambda text, url, model, language: "улучшено: " + text)
    app.transcribe("wav.wav")
    root_update(root, lambda: app.text.get("1.0", "end").strip() == "улучшено: привет мир")


def test_transcribe_open_missing_model_and_autodownload(app_factory, monkeypatch, root_update):
    app, root, messages = app_factory(settings(asr_provider="open", auto_download_models=False))
    monkeypatch.setattr(open_asr, "is_downloaded", lambda directory: False)
    app.transcribe("wav.wav")
    root_update(root, lambda: any("Модель GigaAM-v4 не скачана" in message[2] for message in messages))
    assert app.status.cget("text") == "Ошибка распознавания"
    assert any("Модель GigaAM-v4 не скачана" in message[2] for message in messages)

    app.auto_download_var.set(True)
    downloaded = []

    def fake_download(dest, progress=None, cancel_event=None):
        downloaded.append(dest)
        if progress:
            progress(0, 100)
            progress(100, 100)

    monkeypatch.setattr(open_asr, "download_gigaam", fake_download)
    monkeypatch.setattr(open_asr, "transcribe_wav", lambda directory, path: "после загрузки")
    app.transcribe("wav.wav")
    root_update(root, lambda: app.text.get("1.0", "end").strip() == "после загрузки")
    assert downloaded == [app.open_model_dir]


def test_transcribe_cloud_success_and_errors(app_factory, make_http_server, tmp_path, monkeypatch, root_update):
    received = {}

    def handler(request):
        received["body"] = request["body"]
        return json.dumps({"text": "облачный текст"}, ensure_ascii=False).encode("utf-8"), "application/json", 200

    base_url, log = make_http_server({
        "/v1/audio/transcriptions": {"handler": handler},
        "/fail/audio/transcriptions": {"status": 404},
        "/bad/audio/transcriptions": {"data": b'{"no_text": 1}'},
    })
    sample = tmp_path / "sample.wav"
    sample.write_bytes(b"RIFFfake")
    app, root, messages = app_factory(settings(asr_provider="open"))
    app.cloud_var.set(True)
    app.cloud_url_var.set(base_url + "/v1")
    app.cloud_model_var.set("whisper-1")
    app.cloud_key_var.set("secret")
    app.language_var.set("ru")
    app.transcribe(str(sample), paste=False, source="wav")
    root_update(root, lambda: app.text.get("1.0", "end").strip() == "облачный текст")
    assert app.status.cget("text") == "Готово (облачный API)"
    body = received["body"]
    assert b'name="model"' in body and b"whisper-1" in body
    assert b'name="language"' in body and b"ru" in body
    assert b"sample.wav" in body
    assert log[0]["path"] == "/v1/audio/transcriptions"

    # язык auto — поле language не отправляется
    app.language_var.set("auto")
    app.transcribe_cloud(str(sample))
    assert b'name="language"' not in received["body"]

    app.cloud_url_var.set(base_url + "/fail")
    with pytest.raises(RuntimeError, match="HTTP 404"):
        app.transcribe_cloud(str(sample))
    app.cloud_url_var.set(base_url + "/bad")
    with pytest.raises(RuntimeError, match="нет поля text"):
        app.transcribe_cloud(str(sample))
    app.cloud_url_var.set("http://127.0.0.1:9/v1")
    with pytest.raises(RuntimeError, match="не удалось связаться с облачным API"):
        app.transcribe_cloud(str(sample))

    # ошибка облака через асинхронный путь
    app.transcribe(str(sample))
    root_update(root, lambda: any("не удалось связаться" in message[2] for message in messages))
    assert app.status.cget("text") == "Ошибка распознавания"


def test_transcribe_type_engine_success_and_errors(app_factory, monkeypatch, root_update):
    app, root, messages = app_factory(settings())
    app.proc = FakeProc(text="готово", asr="готово")
    app.llm_active = False
    app.llm_error = None
    app.transcribe("x.wav", paste=False, source="wav")
    root_update(root, lambda: app.text.get("1.0", "end").strip() == "готово")
    assert "Движок готов (PID 4242)" in app.status.cget("text")
    assert "LLM выкл" in app.status.cget("text")
    written = app.proc.stdin.getvalue()
    assert '"cmd": "transcribe"' in written

    app.proc = FakeProc(ok=False, error="boom")
    app.transcribe("x.wav", paste=False)
    root_update(root, lambda: any("boom" in message[2] for message in messages))
    assert app.status.cget("text") == "Ошибка распознавания"

    app.proc = None

    def broken_engine(config, progress=None):
        raise RuntimeError("движок не запустился")

    monkeypatch.setattr(app, "_engine_start_blocking", broken_engine)
    app.transcribe("x.wav")
    root_update(root, lambda: any("движок не запустился" in message[2] for message in messages))
    assert app.status.cget("text") == "Ошибка распознавания"


def test_improve_text_openai(app_factory, make_http_server):
    captured = {}

    def handler(request):
        captured["body"] = json.loads(request["body"].decode("utf-8"))
        return json.dumps({"choices": [{"message": {"content": " исправлено "}}]}).encode("utf-8"), "application/json", 200

    base_url, log = make_http_server({
        "/v1/chat/completions": {"handler": handler},
        "/bad/v1/chat/completions": {"data": json.dumps({"no": "choices"}).encode("utf-8")},
    })
    app, root, messages = app_factory(settings(asr_provider="open"))
    app.open_llm_url_var.set(base_url + "/v1")
    app.open_llm_model_var.set("gigachat3-lightning")
    assert app.improve_text_openai("исходный текст") == "исправлено"
    assert captured["body"]["model"] == "gigachat3-lightning"
    assert captured["body"]["messages"][1]["content"] == "исходный текст"
    assert "редактор" in captured["body"]["messages"][0]["content"]
    assert log[-1]["path"] == "/v1/chat/completions"

    app.ui_language = "en"
    app.improve_text_openai("text")
    assert "editor" in captured["body"]["messages"][0]["content"]
    app.ui_language = "ru"

    app.open_llm_model_var.set("")
    with pytest.raises(RuntimeError, match="не указана модель"):
        app.improve_text_openai("x")

    app.open_llm_model_var.set("m")
    app.open_llm_url_var.set(base_url + "/missing")
    with pytest.raises(RuntimeError, match="LLM-сервер вернул HTTP 404"):
        app.improve_text_openai("x")

    app.open_llm_url_var.set(base_url + "/bad/v1")
    with pytest.raises(RuntimeError, match="choices"):
        app.improve_text_openai("x")

    app.open_llm_url_var.set("http://127.0.0.1:9/v1")
    with pytest.raises(RuntimeError, match="не удалось связаться с LLM-сервером"):
        app.improve_text_openai("x")


def test_process_current_text_open_mode(app_factory, monkeypatch, root_update):
    app, root, messages = app_factory(settings(asr_provider="open"))
    app.text.delete("1.0", "end")
    app.process_current_text()
    assert any("Сначала распознайте" in message[2] for message in messages)

    app.text.insert("1.0", "исходный")
    app.llm_var.set(False)
    app.process_current_text()
    assert any("LLM-улучшение выключено" in message[2] for message in messages)
    app.llm_var.set(True)
    app.open_llm_model_var.set("")
    app.process_current_text()
    assert len([message for message in messages if "LLM-улучшение выключено" in message[2]]) == 2

    app.open_llm_model_var.set("test-model")
    monkeypatch.setattr(app, "_request_openai_improvement", lambda text, url, model, language: "улучшено")
    app.process_current_text()
    root_update(root, lambda: app.text.get("1.0", "end").strip() == "улучшено")
    assert app.status.cget("text") == "Готово (GigaAM-v4)"
    assert history_store.load_history()[0]["source"] == "llm"

    def broken(text, url, model, language):
        raise RuntimeError("llm down")

    monkeypatch.setattr(app, "_request_openai_improvement", broken)
    app.process_current_text()
    root_update(root, lambda: any("llm down" in message[2] for message in messages))
    assert app.status.cget("text") == "Ошибка LLM"


def test_process_current_text_type_mode(app_factory, monkeypatch, root_update):
    app, root, messages = app_factory(settings())
    app.text.delete("1.0", "end")
    app.process_current_text()
    assert any("Сначала распознайте" in message[2] for message in messages)

    app.text.insert("1.0", "исходный текст")
    app.llm_var.set(False)
    app.process_current_text()
    assert any("LLM-улучшение выключено" in message[2] for message in messages)

    app.llm_var.set(True)
    app.proc = FakeProc(text="ответ")
    app.llm_active = False
    app.llm_error = None
    app.process_current_text()
    root_update(root, lambda: len([m for m in messages if "LLM-улучшение выключено" in m[2]]) == 2)
    assert app.status.cget("text") == "Движок готов (PID 4242) · автовыгрузка через 120 с · LLM выкл"

    app.llm_active = True
    app.process_current_text()
    root_update(root, lambda: app.text.get("1.0", "end").strip() == "ответ")
    assert history_store.load_history()[0]["source"] == "llm"
    assert "LLM вкл (giga600m)" in app.status.cget("text")

    app.proc = FakeProc(ok=False, error="llm fail")
    app.process_current_text()
    root_update(root, lambda: any("llm fail" in message[2] for message in messages))
    assert app.status.cget("text") == "Ошибка LLM"

    def broken_engine(config, progress=None):
        raise RuntimeError("engine down")

    monkeypatch.setattr(app, "_engine_start_blocking", broken_engine)
    app.proc = None
    app.process_current_text()
    root_update(root, lambda: any("engine down" in message[2] for message in messages))
    assert app.status.cget("text") == "Ошибка LLM"

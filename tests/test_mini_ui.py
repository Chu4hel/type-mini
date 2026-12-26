import datetime as dt
import io
import json
import os
import subprocess
import threading
import time
import tkinter as tk
from types import SimpleNamespace

import pytest

from typemini import history_store
from typemini import i18n
from typemini import mini_ui
from typemini import open_asr
from typemini import updates
from typemini import vocab_store
from typemini import win_utils


BASE = {"asr_provider": "type", "auto_paste": False, "ui_language": "ru"}


def _settings(**overrides):
    data = dict(BASE)
    data.update(overrides)
    return data


def _mkdirs(path):
    os.makedirs(path, exist_ok=True)
    return str(path)


def _buttons(widget):
    result = {}
    for child in widget.winfo_children():
        try:
            if child.winfo_class() in ("Button", "TButton"):
                result[str(child.cget("text"))] = str(child.cget("state"))
        except Exception:
            pass
        result.update(_buttons(child))
    return result


def _tree_texts(widget):
    texts = []
    for child in widget.winfo_children():
        try:
            cls = child.winfo_class()
            if cls in ("Button", "TButton", "Checkbutton", "TCheckbutton", "Label", "TLabel", "Labelframe", "TLabelframe"):
                texts.append(str(child.cget("text")))
        except Exception:
            pass
        texts.extend(_tree_texts(child))
    return texts


class FakeProc:
    """Фейковый sidecar-процесс для тестов Type-режима."""

    def __init__(self, ok=True, text="ответ", asr="сырой", error="", pid=4242, stdout_lines=None):
        self.pid = pid
        self.returncode = None
        self.stdin = io.StringIO()
        self.stderr = None
        self._ok = ok
        self._text = text
        self._asr = asr
        self._error = error
        self._stdout_lines = list(stdout_lines or [])
        self.terminated = False
        self.waited = False
        self.stdout = self

    def poll(self):
        return None

    def wait(self, timeout=None):
        self.waited = True
        return 0

    def terminate(self):
        self.terminated = True

    def readline(self):
        if self._stdout_lines:
            return self._stdout_lines.pop(0)
        commands = [json.loads(line) for line in self.stdin.getvalue().splitlines() if line.strip()]
        command = commands[-1] if commands else {}
        return json.dumps({
            "type": "result", "id": command.get("id"), "ok": self._ok,
            "text": self._text, "asrText": self._asr, "error": self._error,
        }) + "\n"


# --- вспомогательные функции без Tk ---


def test_load_settings_and_save_file_errors():
    assert mini_ui.load_settings() == {}
    mini_ui.save_settings_file({"a": 1, "b": "текст"})
    assert mini_ui.load_settings() == {"a": 1, "b": "текст"}
    with open(mini_ui.SETTINGS_FILE, "w", encoding="utf-8") as file:
        file.write("[1, 2]")
    assert mini_ui.load_settings() == {}
    with open(mini_ui.SETTINGS_FILE, "w", encoding="utf-8") as file:
        file.write("not json")
    assert mini_ui.load_settings() == {}
    os.remove(mini_ui.SETTINGS_FILE)
    os.makedirs(mini_ui.SETTINGS_FILE)
    mini_ui.save_settings_file({"x": 1})
    assert mini_ui.load_settings() == {}


def test_parse_hotkey_variants():
    mods, vk = mini_ui.parse_hotkey("Ctrl+Alt+Space")
    assert mods == mini_ui.MOD_NOREPEAT | mini_ui.MOD_CONTROL | mini_ui.MOD_ALT
    assert vk == 0x20
    assert mini_ui.parse_hotkey("Ctrl+Shift+F9")[1] == 0x78
    assert mini_ui.parse_hotkey("Win+Enter")[0] & mini_ui.MOD_WIN
    assert mini_ui.parse_hotkey("Win+Enter")[1] == 0x0D
    assert mini_ui.parse_hotkey("Alt+A")[1] == ord("A")
    assert mini_ui.parse_hotkey("control+escape")[1] == 0x1B
    with pytest.raises(ValueError, match="неизвестная клавиша"):
        mini_ui.parse_hotkey("Ctrl+Abc")


def test_fetch_latest_update(make_http_server):
    payload = json.dumps({"tag_name": "v1.2.3", "html_url": "https://example.test/r"}).encode()
    base_url, log = make_http_server({"/latest": {"data": payload}})
    assert mini_ui.fetch_latest_update(base_url + "/latest") == {"version": "v1.2.3", "url": "https://example.test/r"}
    assert log[0]["path"] == "/latest"

    base2, _ = make_http_server({"/v": {"data": json.dumps({"version": "9.9", "url": "u"}).encode()}})
    assert mini_ui.fetch_latest_update(base2 + "/v")["version"] == "9.9"
    base3, _ = make_http_server({"/n": {"data": json.dumps({"name": "n"}).encode()}})
    assert mini_ui.fetch_latest_update(base3 + "/n")["version"] == "n"
    base4, _ = make_http_server({"/bad": {"data": json.dumps({"no": "tag"}).encode()}})
    with pytest.raises(ValueError, match="нет версии"):
        mini_ui.fetch_latest_update(base4 + "/bad")


def test_seen_version_roundtrip_and_errors():
    assert mini_ui.read_seen_version() == ""
    mini_ui.write_seen_version("1.0.0")
    assert mini_ui.read_seen_version() == "1.0.0"
    os.remove(mini_ui.SEEN_FILE)
    os.makedirs(mini_ui.SEEN_FILE)
    assert mini_ui.read_seen_version() == ""
    mini_ui.write_seen_version("2.0")
    os.rmdir(mini_ui.SEEN_FILE)


def test_private_mb():
    assert mini_ui.private_mb(0) == 0.0
    assert mini_ui.private_mb(os.getpid()) > 0.0
    assert mini_ui.private_mb(999999999) == 0.0


def test_dialog_translation_wrapper(monkeypatch):
    recorded = []
    monkeypatch.setattr(mini_ui.messagebox, "showerror", lambda title, message, **kw: recorded.append(("error", title, message)))
    monkeypatch.setattr(mini_ui.messagebox, "showinfo", lambda title, message, **kw: recorded.append(("info", title, message)))
    monkeypatch.setattr(mini_ui.messagebox, "showwarning", lambda title, message, **kw: recorded.append(("warning", title, message)))
    monkeypatch.setattr(mini_ui.messagebox, "askyesno", lambda title, message, **kw: recorded.append(("yesno", title, message)) or True)
    monkeypatch.setattr(mini_ui.filedialog, "askdirectory", lambda **kw: ("dir", kw.get("title")))
    monkeypatch.setattr(mini_ui.filedialog, "askopenfilename", lambda **kw: ("open", kw.get("title")))
    monkeypatch.setattr(mini_ui.filedialog, "asksaveasfilename", lambda **kw: ("save", kw.get("title")))
    mini_ui._install_dialog_translation()
    i18n.set_language("en")
    mini_ui.messagebox.showerror("Ошибка", "Текст")
    mini_ui.messagebox.showinfo("Ошибка", "Текст")
    mini_ui.messagebox.showwarning("Ошибка", "Текст")
    mini_ui.messagebox.askyesno("Ошибка", "Текст")
    assert recorded == [("error", "Error", "Текст"), ("info", "Error", "Текст"), ("warning", "Error", "Текст"), ("yesno", "Error", "Текст")]
    assert mini_ui.filedialog.askdirectory(title="Выберите папку с моделью") == ("dir", "Choose the model folder")
    assert mini_ui.filedialog.askopenfilename(title="Выберите WAV для распознавания")[1] == "Choose a WAV file to transcribe"
    assert mini_ui.filedialog.asksaveasfilename(title="Экспорт текста")[1] == "Export text"


# --- главное окно и настройки ---


def test_main_window_creation_and_defaults(app_factory):
    app, root, messages = app_factory(_settings())
    assert app.current_asr_provider() == "type"
    assert list(app.asr_provider_combo.cget("values")) == ["Установленный Type (GigaAM v4)", "Открытая GigaAM-v4 (MIT)"]
    assert app.asr_provider_var.get() == "Установленный Type (GigaAM v4)"
    assert app.tray is not None
    assert app.tooltips
    assert app.text.winfo_height() > 0
    assert app.root.title() == "Type mini — лёгкая оболочка"
    assert app.mem.cget("text").startswith("Оболочка: ")
    assert "старт/стоп записи с микрофона" in app.hint.cget("text")
    assert app.model_root == os.environ["GIGATYPE_MODEL_ROOT"]


def test_settings_are_saved_with_new_keys(app_factory):
    app, root, messages = app_factory(_settings())
    app.cloud_var.set(True)
    app.cloud_url_var.set("http://cloud")
    app.cloud_model_var.set("m")
    app.cloud_key_var.set("k")
    app.open_llm_url_var.set("http://llm")
    app.open_llm_model_var.set("gigachat3-lightning")
    app.language_var.set("en")
    app.save_settings()
    saved = json.load(open(mini_ui.SETTINGS_FILE, encoding="utf-8"))
    assert saved["asr_provider"] == "type"
    assert saved["cloud_enabled"] is True
    assert saved["cloud_base_url"] == "http://cloud"
    assert saved["cloud_model"] == "m"
    assert saved["cloud_api_key"] == "k"
    assert saved["open_llm_url"] == "http://llm"
    assert saved["open_llm_model"] == "gigachat3-lightning"
    assert saved["language"] == "en"
    app.cloud_url_var.set(" ")
    app.cloud_model_var.set(" ")
    app.open_llm_url_var.set("")
    app.save_settings()
    saved = json.load(open(mini_ui.SETTINGS_FILE, encoding="utf-8"))
    assert saved["cloud_base_url"] == "https://api.openai.com/v1"
    assert saved["cloud_model"] == "whisper-1"
    assert saved["open_llm_url"] == "http://127.0.0.1:11434/v1"


def test_settings_are_loaded_from_file(app_factory, tmp_path):
    app, root, messages = app_factory({
        "asr_provider": "open",
        "auto_paste": False,
        "ui_language": "en",
        "llm_model": "giga3b",
        "llm_enabled": True,
        "mic_device": 2,
        "audio_source": "system",
        "output_device_id": "dev-1",
        "activation_mode": "hold",
        "idle_unload_sec": 42,
        "open_llm_model": "test-llm",
        "open_llm_url": "http://127.0.0.1:1234/v1",
        "open_model_dir": str(tmp_path / "open-model"),
        "auto_download_models": False,
        "save_audio": False,
        "sound_cues": True,
        "note_files_enabled": True,
        "auto_paste": False,
    })
    assert app.current_asr_provider() == "open"
    assert app.llm_model == "giga3b"
    assert app.llm_var.get() is True
    assert app.mic_device == 2
    assert app.audio_source == "system"
    assert app.output_device_id == "dev-1"
    assert app.activation_mode == "hold"
    assert app.idle_unload_sec == 42
    assert app.open_llm_model == "test-llm"
    assert app.open_model_dir == str(tmp_path / "open-model")
    assert app.auto_download_var.get() is False
    assert app.save_audio_var.get() is False
    assert app.sound_var.get() is True
    assert app.note_files_var.get() is True
    assert app.ui_language == "en"
    assert app.asr_provider_var.get() == "Open GigaAM-v4 (MIT)"


def test_provider_switch_saves_settings_and_unloads(app_factory, monkeypatch):
    app, root, messages = app_factory(_settings())
    unloaded = []
    monkeypatch.setattr(open_asr, "unload", lambda: unloaded.append(1))
    app.asr_provider_var.set("Открытая GigaAM-v4 (MIT)")
    app.on_asr_provider_changed()
    assert app.asr_provider == "open"
    assert "открытая GigaAM-v4" in app.status.cget("text")
    assert json.load(open(mini_ui.SETTINGS_FILE, encoding="utf-8"))["asr_provider"] == "open"

    stopped = []
    app.proc = SimpleNamespace(poll=lambda: None, pid=1)
    monkeypatch.setattr(app, "stop_engine", lambda: stopped.append(1))
    app.on_asr_provider_changed()
    assert stopped == [1]

    app.asr_provider_var.set("Установленный Type (GigaAM v4)")
    app.on_asr_provider_changed()
    assert app.asr_provider == "type"
    assert unloaded == [1]
    assert "установленный Type" in app.status.cget("text")
    assert str(app.btn_unload.cget("state")) == "disabled"


def test_first_run_dialog_with_type_available(app_factory, monkeypatch):
    app, root, messages = app_factory(None)
    assert app.asr_provider == ""
    assert app.current_asr_provider() == "type"
    app.show_first_run_dialog()
    root.update()
    dialog = app.first_run_dialog
    assert dialog is not None and dialog.winfo_exists()
    assert dialog.title() == "Первый запуск — движок распознавания"
    buttons = _buttons(dialog)
    assert buttons == {"Открытая GigaAM-v4 (MIT)": "normal", "Установленный Type (GigaAM v4)": "normal"}
    downloads = []
    monkeypatch.setattr(app, "start_model_download", lambda model_id: downloads.append(model_id))
    app.finish_first_run("open", dialog)
    assert app.asr_provider == "open"
    assert app.first_run_dialog is None
    assert app.asr_provider_var.get() == "Открытая GigaAM-v4 (MIT)"
    assert json.load(open(mini_ui.SETTINGS_FILE, encoding="utf-8"))["asr_provider"] == "open"
    assert downloads == ["gigaam_v4"]


def test_first_run_dialog_without_type_engine(app_factory, monkeypatch, tmp_path):
    monkeypatch.setattr(mini_ui.model_manager, "default_addon_path", lambda: str(tmp_path / "missing.node"))
    app, root, messages = app_factory(None)
    assert app.current_asr_provider() == "open"
    monkeypatch.setattr(app, "start_model_download", lambda model_id: None)
    app.show_first_run_dialog()
    root.update()
    dialog = app.first_run_dialog
    buttons = _buttons(dialog)
    assert buttons["Установленный Type (GigaAM v4)"] == "disabled"
    assert buttons["Открытая GigaAM-v4 (MIT)"] == "normal"
    texts = _tree_texts(dialog)
    assert "Установленный Type не найден — доступна открытая модель." in texts
    app.finish_first_run(app.current_asr_provider(), dialog)
    assert app.asr_provider == "open"
    assert app.first_run_dialog is None


def test_first_run_dialog_no_autodownload(app_factory, monkeypatch):
    app, root, messages = app_factory(None)
    monkeypatch.setattr(app, "start_model_download", lambda model_id: (_ for _ in ()).throw(AssertionError("must not download")))
    app.show_first_run_dialog()
    root.update()
    app.auto_download_var.set(False)
    app.finish_first_run("open", app.first_run_dialog)
    assert app.asr_provider == "open"
    assert app.first_run_dialog is None


# --- диалог моделей ---


def test_models_dialog_statuses_and_refresh(app_factory, tmp_path, monkeypatch):
    model_dir = tmp_path / "models"
    app, root, messages = app_factory(_settings(asr_provider="open", open_model_dir=str(model_dir)))
    app.open_models_dialog()
    root.update()
    assert app.model_dialog.title() == "Модели GigaType и GigaAM"
    assert list(app.model_status_vars) == ["giga600m", "giga3b", "gigaam_v4"]
    assert app.model_status_vars["giga600m"].get() == "не скачана"
    assert app.model_status_vars["gigaam_v4"].get() == "не скачана"

    part = model_dir / "model" / "model.weights.part"
    part.parent.mkdir(parents=True, exist_ok=True)
    with open(part, "wb") as file:
        file.truncate(1048576)
    app.refresh_models_dialog()
    assert app.model_status_vars["gigaam_v4"].get().startswith("не скачана (1/237")

    for spec in open_asr.FILES:
        target = model_dir.joinpath(*spec["name"].split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "wb") as file:
            file.truncate(spec["bytes"])
    app.refresh_models_dialog()
    assert app.model_status_vars["gigaam_v4"].get() == "скачана · выбрана"
    assert str(app._model_buttons["gigaam_v4"].cget("state")) == "disabled"

    app._model_downloading.add("giga600m")
    app.refresh_models_dialog()
    assert app.model_status_vars["giga600m"].get() == "загрузка…"
    assert str(app._model_buttons["giga600m"].cget("state")) == "disabled"
    app._model_downloading.discard("giga600m")

    app._handle_model_event(("model_progress", "gigaam_v4", 50, 100))
    assert app.model_status_vars["gigaam_v4"].get().startswith("50% (")
    app._handle_model_event(("model_progress", "unknown", 50, 100))
    app._handle_model_event(("model_done", "gigaam_v4", True, ""))
    assert "скачана" in app.status.cget("text")
    app._model_downloading.add("gigaam_v4")
    app._handle_model_event(("model_done", "gigaam_v4", False, "boom"))
    assert "Ошибка загрузки модели" in app.status.cget("text")
    assert any("boom" in message[2] for message in messages)

    app.open_models_dialog()
    assert app.model_dialog is not None
    app.close_models_dialog()
    assert app.model_dialog is None
    app.refresh_models_dialog()
    app._handle_model_event(("model_progress", "gigaam_v4", 1, 2))


def test_model_spec_helpers(app_factory):
    app, root, messages = app_factory(_settings())
    assert app._model_spec("gigaam_v4") == open_asr.MODEL_SPEC
    assert app._model_spec("giga600m")["id"] == "giga600m"
    assert app._model_spec("unknown") is None
    assert app._all_model_ids() == ["giga600m", "giga3b", "gigaam_v4"]
    assert app._model_status("gigaam_v4")["id"] == "gigaam_v4"
    assert app._model_status("giga600m")["id"] == "giga600m"


def test_start_model_download_runs_thread(app_factory, root_update, monkeypatch):
    app, root, messages = app_factory(_settings())
    downloaded = []

    def fake_download(dest, progress=None, cancel_event=None):
        downloaded.append(dest)
        if progress:
            progress(50, 100)
            progress(100, 100)

    monkeypatch.setattr(open_asr, "download_gigaam", fake_download)
    app.start_model_download(open_asr.MODEL_ID)
    root_update(root, lambda: open_asr.MODEL_ID not in app._model_downloading)
    assert downloaded == [app.open_model_dir]
    assert open_asr.MODEL_ID not in app._model_downloading
    assert "скачана" in app.status.cget("text")
    app.start_model_download("unknown")
    app._model_downloading.add(open_asr.MODEL_ID)
    app.start_model_download(open_asr.MODEL_ID)
    app._model_downloading.discard(open_asr.MODEL_ID)


def test_start_model_download_error_event(app_factory, root_update, monkeypatch):
    app, root, messages = app_factory(_settings())
    app.open_models_dialog()
    root.update()

    def broken(dest, progress=None, cancel_event=None):
        if progress:
            progress(10, 100)
        raise RuntimeError("network down")

    monkeypatch.setattr(open_asr, "download_gigaam", broken)
    app.start_model_download(open_asr.MODEL_ID)
    root_update(root, lambda: open_asr.MODEL_ID not in app._model_downloading)
    assert "Ошибка загрузки модели" in app.status.cget("text")
    assert any("network down" in message[2] for message in messages)
    app.close_models_dialog()


def test_download_progress_handler(app_factory):
    app, root, messages = app_factory(_settings())
    app.open_models_dialog()
    root.update()
    app._handle_download_progress(("download_progress", "open", 50))
    assert "50%" in app.status.cget("text")
    app._handle_download_progress(("download_progress", "open", 100))
    assert "скачана" in app.status.cget("text")
    app._handle_download_progress(("download_progress", ("llm", "giga600m"), 25))
    assert "25%" in app.status.cget("text")
    app._handle_download_progress(("download_progress", ("llm", "giga600m"), 100))
    assert "скачана" in app.status.cget("text")
    app._handle_download_progress(("download_progress", "other", 10))
    assert "10%" in app.status.cget("text")
    app.close_models_dialog()


# --- транскрибация: открытый провайдер, облако, Type-движок ---


def test_transcribe_open_success_and_llm(app_factory, monkeypatch, root_update):
    app, root, messages = app_factory(_settings(asr_provider="open"))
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
    app, root, messages = app_factory(_settings(asr_provider="open", auto_download_models=False))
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
    app, root, messages = app_factory(_settings(asr_provider="open"))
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
    app, root, messages = app_factory(_settings())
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
    app, root, messages = app_factory(_settings(asr_provider="open"))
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
    app, root, messages = app_factory(_settings(asr_provider="open"))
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
    app, root, messages = app_factory(_settings())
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


# --- выгрузка по простою, запуск/остановка движка ---


def test_idle_unload_open_provider(app_factory, monkeypatch):
    app, root, messages = app_factory(_settings(asr_provider="open", idle_unload_sec=30))
    unloaded = []
    monkeypatch.setattr(open_asr, "unload", lambda: unloaded.append(1))
    app._schedule_open_unload()
    assert app._open_unload_after_id is not None
    app._idle_unload_open()
    assert unloaded == [1]
    assert str(app.btn_unload.cget("state")) == "disabled"
    assert app.status.cget("text") == "Движок выгружен автоматически (простой)"

    app.recording = True
    app._idle_unload_open()
    assert app._open_unload_after_id is not None
    app.recording = False
    app._cancel_open_unload()
    assert app._open_unload_after_id is None

    app.asr_provider = "type"
    unloaded.clear()
    app._idle_unload_open()
    assert unloaded == []


def test_stop_engine_without_and_with_fake_proc(app_factory, monkeypatch):
    app, root, messages = app_factory(_settings())
    unloaded = []
    monkeypatch.setattr(open_asr, "unload", lambda: unloaded.append(1))
    app.proc = None
    app.stop_engine()
    assert unloaded == [1]
    assert app.status.cget("text") == "Движок выгружен"
    assert str(app.btn_unload.cget("state")) == "disabled"

    proc = FakeProc()
    app.proc = proc
    app.llm_active = True
    app.stop_engine()
    assert app.proc is None and app.llm_active is False
    assert '"cmd": "close"' in proc.stdin.getvalue()
    assert proc.waited is True

    class SlowProc(FakeProc):
        def wait(self, timeout=None):
            raise subprocess.TimeoutExpired("node", timeout)

    slow = SlowProc()
    app.proc = slow
    app.stop_engine()
    assert slow.terminated is True

    class BrokenStdin:
        def write(self, text):
            raise OSError("broken")

        def flush(self):
            pass

    broken = FakeProc()
    broken.stdin = BrokenStdin()
    app.proc = broken
    app.stop_engine()
    assert broken.terminated is True


class EngineProc(FakeProc):
    def __init__(self, stdout_lines):
        super().__init__(stdout_lines=stdout_lines)
        self.stdout = self
        self.stderr = None

    def readline(self):
        return self._stdout_lines.pop(0) if self._stdout_lines else ""


def test_engine_start_blocking_success_and_errors(app_factory, monkeypatch):
    app, root, messages = app_factory(_settings())
    config = app._type_engine_config()
    ready_line = json.dumps({"type": "ready", "pid": 555, "llm": True, "llm_model": "giga600m", "llm_error": None}) + "\n"
    proc = EngineProc(["engine noise\n", ready_line])
    captured = {}

    def fake_popen(args, **kwargs):
        captured["env"] = kwargs.get("env", {})
        return proc

    monkeypatch.setattr(mini_ui.subprocess, "Popen", fake_popen)
    info = app._engine_start_blocking(config)
    assert app.proc is proc
    assert info["pid"] == proc.pid
    assert app.llm_active is True
    assert app.llm_active_model == "giga600m"
    assert captured["env"]["TYPE_LLM_ENABLED"] == "0"
    assert captured["env"]["TYPE_LLM_MODEL"] == "giga600m"
    # Повторный вызов при живом процессе не запускает новый.
    assert app._engine_start_blocking(config)["pid"] == proc.pid

    app.proc = None
    error_proc = EngineProc([json.dumps({"type": "error", "error": "bad"}) + "\n"])
    monkeypatch.setattr(mini_ui.subprocess, "Popen", lambda *args, **kwargs: error_proc)
    with pytest.raises(RuntimeError, match="движок ответил"):
        app._engine_start_blocking(config)
    assert app.proc is None

    empty_proc = EngineProc([])
    monkeypatch.setattr(mini_ui.subprocess, "Popen", lambda *args, **kwargs: empty_proc)
    with pytest.raises(RuntimeError, match="не запустился"):
        app._engine_start_blocking(config)
    assert app.proc is None


def test_engine_start_blocking_model_and_layout_errors(app_factory, monkeypatch, tmp_path):
    app, root, messages = app_factory(_settings(
        llm_enabled=True, auto_download_models=False, model_root=str(tmp_path / "mroot"),
    ))
    config = app._type_engine_config()
    monkeypatch.setattr(mini_ui.subprocess, "Popen", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("no spawn")))
    with pytest.raises(RuntimeError, match="не скачана"):
        app._engine_start_blocking(config)

    downloaded = []

    def fake_download(model_id, root_dir, progress=None):
        downloaded.append(model_id)
        raise RuntimeError("stop-after-download")

    config["auto_download"] = True
    monkeypatch.setattr(mini_ui.model_manager, "download_model", fake_download)
    with pytest.raises(RuntimeError, match="stop-after-download"):
        app._engine_start_blocking(config)
    assert downloaded == ["giga600m"]

    def broken_layout(root_dir):
        raise RuntimeError("layout fail")

    monkeypatch.setattr(mini_ui.model_manager, "ensure_layout", broken_layout)
    with pytest.raises(RuntimeError, match="папка моделей: layout fail"):
        app._engine_start_blocking(config)


def test_warmup_runs_in_worker_and_reports_ready(app_factory, monkeypatch, root_update):
    app, root, messages = app_factory(_settings())
    ready_line = json.dumps({"type": "ready", "pid": 777, "llm": False, "llm_model": None, "llm_error": None}) + "\n"
    proc = EngineProc([ready_line])
    proc.pid = 777
    monkeypatch.setattr(mini_ui.subprocess, "Popen", lambda *args, **kwargs: proc)
    app.start_audio_capture = lambda: None
    app.stop_audio_capture = lambda: b""
    app.toggle_recording()
    assert app.recording is True
    root_update(root, lambda: app.proc is proc)
    root_update(root, lambda: "движок готов (PID 777)" in app.status.cget("text"))
    assert str(app.btn_unload.cget("state")) == "normal"
    app.recording = False
    app.proc = None


def test_warmup_downloads_llm_model_with_progress(app_factory, monkeypatch, root_update, tmp_path):
    app, root, messages = app_factory(_settings(
        llm_enabled=True, auto_download_models=True, model_root=str(tmp_path / "mroot"),
    ))
    downloaded = []

    def fake_download(model_id, root_dir, progress=None):
        downloaded.append((model_id, root_dir))
        if progress:
            progress(0, 100)
            progress(50, 100)
            progress(100, 100)

    monkeypatch.setattr(mini_ui.model_manager, "download_model", fake_download)
    ready_line = json.dumps({"type": "ready", "pid": 888, "llm": True, "llm_model": "giga600m", "llm_error": None}) + "\n"
    proc = EngineProc([ready_line])
    proc.pid = 888
    monkeypatch.setattr(mini_ui.subprocess, "Popen", lambda *args, **kwargs: proc)
    app.start_audio_capture = lambda: None
    app.stop_audio_capture = lambda: b""
    app.toggle_recording()
    root_update(root, lambda: app.proc is proc)
    root_update(root, lambda: "движок готов (PID 888)" in app.status.cget("text"))
    assert downloaded == [("giga600m", str(tmp_path / "mroot"))]
    assert app.llm_active is True
    assert app.llm_active_model == "giga600m"
    app.recording = False
    app._handle_engine_ready()
    assert "LLM вкл (giga600m)" in app.status.cget("text")
    app.proc = None


def test_warmup_failure_stops_recording(app_factory, monkeypatch, root_update):
    app, root, messages = app_factory(_settings(asr_provider="type"))
    stopped = []
    app.start_audio_capture = lambda: None
    app.stop_audio_capture = lambda: stopped.append(1) or b""

    def broken(config, progress=None):
        raise RuntimeError("engine down")

    monkeypatch.setattr(app, "_engine_start_blocking", broken)
    app.toggle_recording()
    assert app.recording is True
    root_update(root, lambda: any("engine down" in message[2] for message in messages))
    assert app.recording is False
    assert stopped == [1]
    assert app.status.cget("text") == "Ошибка"


def test_set_ready_status_variants(app_factory):
    app, root, messages = app_factory(_settings())
    app.proc = SimpleNamespace(pid=321)
    app.llm_active = True
    app.llm_active_model = "giga600m"
    app.llm_error = None
    app.set_ready_status()
    text = app.status.cget("text")
    assert "Движок готов (PID 321)" in text
    assert "LLM вкл (giga600m)" in text
    assert "автовыгрузка через 120 с" in text
    app.llm_active = False
    app.llm_error = "boom"
    app.llm_var.set(True)
    app.set_ready_status()
    assert "LLM ошибка" in app.status.cget("text")
    app.llm_var.set(False)
    app.set_ready_status()
    assert "LLM выкл" in app.status.cget("text")


def test_llm_toggle_and_model_change(app_factory, monkeypatch):
    app, root, messages = app_factory(_settings())
    app.llm_var.set(True)
    app.on_llm_toggle()
    assert json.load(open(mini_ui.SETTINGS_FILE, encoding="utf-8"))["llm_enabled"] is True

    stopped = []
    monkeypatch.setattr(app, "stop_engine", lambda: stopped.append(1))
    app.proc = SimpleNamespace(poll=lambda: None, pid=1)
    app.llm_var.set(False)
    app.on_llm_toggle()
    assert stopped == [1]
    assert "настройки LLM применятся" in app.status.cget("text")

    app.llm_model_var.set("Точная — giga3b (точнее, дольше)")
    app.on_llm_model_changed()
    assert app.llm_model == "giga3b"
    assert json.load(open(mini_ui.SETTINGS_FILE, encoding="utf-8"))["llm_model"] == "giga3b"
    assert "Модель LLM изменена" in app.status.cget("text")


# --- папка моделей, папки аудио/заметок, автозапуск ---


def test_pick_model_folder(app_factory, monkeypatch, tmp_path):
    app, root, messages = app_factory(_settings())
    target = tmp_path / "models"
    monkeypatch.setattr(mini_ui.filedialog, "askdirectory", lambda **kwargs: str(target))
    app.pick_model_folder()
    assert app.model_root == str(target)
    assert app.model_var.get() == str(target)
    assert "Папка модели изменена" in app.status.cget("text")
    assert json.load(open(mini_ui.SETTINGS_FILE, encoding="utf-8"))["model_root"] == str(target)

    monkeypatch.setattr(mini_ui.filedialog, "askdirectory", lambda **kwargs: "")
    app.pick_model_folder()
    assert app.model_root == str(target)

    def broken_layout(root_dir):
        raise RuntimeError("layout fail")

    monkeypatch.setattr(mini_ui.model_manager, "ensure_layout", broken_layout)
    monkeypatch.setattr(mini_ui.filedialog, "askdirectory", lambda **kwargs: str(tmp_path / "bad"))
    app.pick_model_folder()
    assert any("layout fail" in message[2] for message in messages)


def test_move_models_to_new_folder(app_factory, root_update, monkeypatch, tmp_path):
    old_root = tmp_path / "old-models"
    old_model_dir = old_root / "giga600m_v1.020_qat"
    os.makedirs(old_model_dir)
    (old_model_dir / "model.tar").write_bytes(b"weights")
    open_dir = tmp_path / "open-gigaam"
    os.makedirs(open_dir / "model")
    (open_dir / "model" / "config.yaml").write_bytes(b"cfg")
    new_root = tmp_path / "new-models"
    app, root, messages = app_factory(_settings(model_root=str(old_root), open_model_dir=str(open_dir)))
    app.open_models_dialog()
    root.update()
    assert str(old_root) in app.model_folder_label.cget("text")
    monkeypatch.setattr(mini_ui.filedialog, "askdirectory", lambda **kwargs: str(new_root))
    app.move_models_to_new_folder()
    assert root_update(root, lambda: not app._moving_models and "Модели перенесены" in app.status.cget("text"))
    assert app.model_root == str(new_root)
    assert app.model_var.get() == str(new_root)
    assert app.open_model_dir == str(new_root / "gigaam-v4")
    saved = json.load(open(mini_ui.SETTINGS_FILE, encoding="utf-8"))
    assert saved["model_root"] == str(new_root)
    assert saved["open_model_dir"] == str(new_root / "gigaam-v4")
    assert (new_root / "giga600m_v1.020_qat" / "model.tar").read_bytes() == b"weights"
    assert (new_root / "gigaam-v4" / "model" / "config.yaml").read_bytes() == b"cfg"
    assert not old_model_dir.exists()
    assert not open_dir.exists()
    assert ("Модели перенесены в " + str(new_root)) in app.status.cget("text")
    assert str(new_root) in app.model_folder_label.cget("text")
    assert any(kind == "yesno" for kind, _title, _message in messages)
    app.close_models_dialog()
    assert app.model_folder_label is None


def test_move_models_to_new_folder_validation(app_factory, monkeypatch, tmp_path):
    old_root = tmp_path / "old-models"
    app, root, messages = app_factory(_settings(model_root=str(old_root)))
    asks = []
    monkeypatch.setattr(
        mini_ui.filedialog, "askdirectory", lambda **kwargs: asks.append(1) or str(tmp_path / "new-first")
    )
    app.move_models_to_new_folder()
    assert any("нет скачанных моделей" in message[2] for message in messages)
    assert asks == []

    os.makedirs(old_root / "giga600m_v1.020_qat")
    (old_root / "giga600m_v1.020_qat" / "model.tar").write_bytes(b"w")
    monkeypatch.setattr(mini_ui.filedialog, "askdirectory", lambda **kwargs: str(old_root))
    app.move_models_to_new_folder()
    assert any("та же папка" in message[2] for message in messages)

    monkeypatch.setattr(mini_ui.filedialog, "askdirectory", lambda **kwargs: str(old_root / "nested"))
    app.move_models_to_new_folder()
    assert any("внутри текущей" in message[2] for message in messages)

    new_root = tmp_path / "new"
    conflict_dir = new_root / "giga600m_v1.020_qat"
    os.makedirs(conflict_dir)
    (conflict_dir / "model.tar").write_bytes(b"other")
    monkeypatch.setattr(mini_ui.filedialog, "askdirectory", lambda **kwargs: str(new_root))
    app.move_models_to_new_folder()
    assert any("уже есть модели" in message[2] for message in messages)
    assert app.model_root == str(old_root)

    monkeypatch.setattr(mini_ui.messagebox, "askyesno", lambda title, message, **kw: False)
    new_root2 = tmp_path / "new2"
    monkeypatch.setattr(mini_ui.filedialog, "askdirectory", lambda **kwargs: str(new_root2))
    app.move_models_to_new_folder()
    assert app.model_root == str(old_root)
    assert not new_root2.exists()


def test_move_models_guards_and_error_event(app_factory, root_update, monkeypatch, tmp_path):
    old_root = tmp_path / "old-models"
    os.makedirs(old_root / "giga600m_v1.020_qat")
    (old_root / "giga600m_v1.020_qat" / "model.tar").write_bytes(b"w")
    new_root = tmp_path / "new"
    app, root, messages = app_factory(_settings(model_root=str(old_root)))
    monkeypatch.setattr(mini_ui.filedialog, "askdirectory", lambda **kwargs: str(new_root))

    app._model_downloading.add("giga600m")
    app.move_models_to_new_folder()
    assert any("Дождитесь окончания" in message[2] for message in messages)
    app._model_downloading.discard("giga600m")

    app.recording = True
    app.move_models_to_new_folder()
    assert any("Остановите запись" in message[2] for message in messages)
    app.recording = False

    def broken(*_args, **_kwargs):
        raise RuntimeError("disk full")

    monkeypatch.setattr(mini_ui.model_manager, "move_models", broken)
    app.move_models_to_new_folder()
    assert root_update(root, lambda: not app._moving_models and "Ошибка переноса" in app.status.cget("text"))
    assert any("disk full" in message[2] for message in messages)
    assert app.model_root == str(old_root)

    app._handle_move_event(("move_progress", 1, 4))
    assert "25%" in app.status.cget("text")
    app._handle_move_event(("move_progress", 1, 0))
    assert "100%" in app.status.cget("text")


def test_apply_idle_timeout(app_factory):
    app, root, messages = app_factory(_settings())
    app.idle_var.set("30")
    app.apply_idle_timeout()
    assert app.idle_unload_sec == 30
    assert json.load(open(mini_ui.SETTINGS_FILE, encoding="utf-8"))["idle_unload_sec"] == 30

    app.idle_var.set("abc")
    app.apply_idle_timeout()
    assert app.idle_var.get() == "30"

    app.idle_var.set("3")
    app.apply_idle_timeout()
    assert app.idle_unload_sec == 5

    proc = SimpleNamespace(poll=lambda: None, pid=9, stdin=SimpleNamespace(write=lambda s: proc.writes.append(s), flush=lambda: None), writes=[])
    app.proc = proc
    app.llm_active = False
    app.llm_error = None
    app.idle_var.set("45")
    app.apply_idle_timeout()
    assert app.idle_unload_sec == 45
    assert '"set_idle"' in proc.writes[0]
    assert "автовыгрузка через 45 с" in app.status.cget("text")


def test_pick_audio_and_notes_folders(app_factory, monkeypatch, tmp_path):
    app, root, messages = app_factory(_settings())
    monkeypatch.setattr(mini_ui.filedialog, "askdirectory", lambda **kwargs: str(tmp_path / "audio"))
    app.pick_audio_folder()
    assert app.audio_dir == str(tmp_path / "audio")
    assert app.audio_var.get() == str(tmp_path / "audio")
    monkeypatch.setattr(mini_ui.filedialog, "askdirectory", lambda **kwargs: "")
    app.pick_audio_folder()
    monkeypatch.setattr(mini_ui.filedialog, "askdirectory", lambda **kwargs: str(tmp_path / "notes"))
    app.pick_notes_folder()
    assert app.notes_dir == str(tmp_path / "notes")
    saved = json.load(open(mini_ui.SETTINGS_FILE, encoding="utf-8"))
    assert saved["audio_dir"].endswith("audio")
    assert saved["notes_dir"].endswith("notes")


def test_apply_autostart(app_factory, monkeypatch):
    app, root, messages = app_factory(_settings())
    recorded = []
    monkeypatch.setattr(win_utils, "set_autostart", lambda enabled, command, name: recorded.append((enabled, command, name)))
    monkeypatch.setattr(win_utils, "is_autostart_enabled", lambda name: False)
    app.autostart_var.set(True)
    app.apply_autostart()
    assert recorded and recorded[0][0] is True
    assert "mini_ui.py" in recorded[0][1]
    assert json.load(open(mini_ui.SETTINGS_FILE, encoding="utf-8"))["autostart"] is True

    def fail(enabled, command, name):
        raise OSError("registry denied")

    monkeypatch.setattr(win_utils, "set_autostart", fail)
    app.autostart_var.set(True)
    app.apply_autostart()
    assert app.autostart_var.get() is False
    assert any("registry denied" in message[2] for message in messages)


# --- горячая клавиша и режим активации ---


def test_hotkey_restart_and_apply(app_factory, monkeypatch):
    app, root, messages = app_factory(_settings())
    assert app.restart_hotkey("Ctrl+Shift+F9") is True
    assert app.hotkey_spec == "Ctrl+Shift+F9"
    assert "Ctrl+Shift+F9" in app.hint.cget("text")
    assert app.restart_hotkey("Ctrl+Abc") is False
    assert "некорректна" in app.hint.cget("text")

    app.hotkey_var.set("Alt+Q")
    app.apply_hotkey()
    assert app.hotkey_spec == "Alt+Q"
    assert json.load(open(mini_ui.SETTINGS_FILE, encoding="utf-8"))["hotkey"] == "Alt+Q"

    class FailingHotkey:
        def __init__(self, *args, **kwargs):
            self.ready = __import__("threading").Event()
            self.failed = __import__("threading").Event()

        def start(self):
            self.failed.set()
            self.ready.set()

        def stop(self):
            pass

    monkeypatch.setattr(win_utils, "GlobalHotkey", FailingHotkey)
    app.hotkey_var.set("Ctrl+Alt+Z")
    app.apply_hotkey()
    assert app.hotkey_spec == "Alt+Q"
    assert app.hotkey_var.get() == "Alt+Q"
    assert any("Не удалось занять" in message[2] for message in messages)


def test_activation_mode_toggle(app_factory, monkeypatch):
    app, root, messages = app_factory(_settings())
    app.activation_var.set("Удерживать")
    app.on_activation_mode_changed()
    assert app.activation_mode == "hold"
    assert "удерживайте для записи" in app.hint.cget("text")
    assert json.load(open(mini_ui.SETTINGS_FILE, encoding="utf-8"))["activation_mode"] == "hold"

    class FailingHook:
        def __init__(self, *args, **kwargs):
            self.ready = __import__("threading").Event()
            self.failed = __import__("threading").Event()

        def start(self):
            self.failed.set()
            self.ready.set()

        def stop(self):
            pass

    monkeypatch.setattr(win_utils, "GlobalHotkey", FailingHook)
    app.activation_var.set("Переключатель")
    app.on_activation_mode_changed()
    assert any("Не удалось включить выбранный режим" in message[2] for message in messages)


# --- устройства и источник звука ---


def test_devices_and_audio_source(app_factory, monkeypatch):
    app, root, messages = app_factory(_settings())
    monkeypatch.setattr(win_utils, "list_input_devices", lambda: [(0, "Mic A"), (1, "Mic B")])
    app.refresh_mics()
    assert list(app.mic_combo.cget("values")) == ["Система по умолчанию", "Mic A (#0)", "Mic B (#1)"]
    assert app.mic_var.get() == "Система по умолчанию"
    app.mic_var.set("Mic B (#1)")
    app.on_mic_selected()
    assert app.mic_device == 1
    assert json.load(open(mini_ui.SETTINGS_FILE, encoding="utf-8"))["mic_device"] == 1
    app.mic_var.set("Система по умолчанию")
    app.on_mic_selected()
    assert app.mic_device is None

    monkeypatch.setattr(mini_ui.wasapi_audio, "list_output_devices", lambda: [
        {"name": "Speakers", "id": "id1"},
        {"name": "Speakers", "id": "id2"},
        {"name": "", "id": "id3"},
        {"name": "Система по умолчанию", "id": "id4"},
    ])
    app.output_device_id = "id2"
    app.refresh_output_devices()
    values = list(app.output_combo.cget("values"))
    assert values == ["Система по умолчанию", "Speakers", "Speakers (#2)", "Аудиовыход 3", "Система по умолчанию (#4)"]
    assert app.output_var.get() == "Speakers (#2)"
    app.output_var.set("Аудиовыход 3")
    app.on_output_selected()
    assert app.output_device_id == "id3"
    assert json.load(open(mini_ui.SETTINGS_FILE, encoding="utf-8"))["output_device_id"] == "id3"

    app.source_var.set("Микрофон + системный звук (все звуки)")
    app.on_audio_source_changed()
    assert app.audio_source == "all"
    assert json.load(open(mini_ui.SETTINGS_FILE, encoding="utf-8"))["audio_source"] == "all"


# --- захват звука, запись, встреча ---


def test_audio_capture_paths(app_factory, monkeypatch):
    app, root, messages = app_factory(_settings())

    class FakeMic:
        def __init__(self, device_id=None):
            self.device_id = device_id
            self.started = False
            self.stopped = False

        def start(self):
            self.started = True

        def stop(self):
            self.stopped = True
            return b"\x01\x00" * 800

    class FakeSys:
        def __init__(self, device_id=None):
            self.device_id = device_id
            self.started = False

        def start(self):
            self.started = True

        def stop(self):
            return b"\x02\x00" * 800

    monkeypatch.setattr(win_utils, "MicRecorder", FakeMic)
    monkeypatch.setattr(mini_ui.wasapi_audio, "WasapiLoopbackRecorder", FakeSys)

    app.audio_source = "mic"
    app.start_audio_capture()
    assert app._mic_recorder.started and app._sys_recorder is None
    assert app.stop_audio_capture() == b"\x01\x00" * 800
    assert app._mic_recorder is None

    app.audio_source = "system"
    app.start_audio_capture()
    assert app._sys_recorder.started and app._mic_recorder is None
    assert app.stop_audio_capture() == b"\x02\x00" * 800

    app.audio_source = "all"
    app.start_audio_capture()
    assert app._mic_recorder is not None and app._sys_recorder is not None
    mixed = app.stop_audio_capture()
    assert len(mixed) == 1600

    class BrokenSys:
        def __init__(self, device_id=None):
            pass

        def start(self):
            raise OSError("no loopback")

    monkeypatch.setattr(mini_ui.wasapi_audio, "WasapiLoopbackRecorder", BrokenSys)
    app.audio_source = "all"
    with pytest.raises(OSError, match="no loopback"):
        app.start_audio_capture()
    assert app._mic_recorder is None

    class FailingRecorder:
        def stop(self):
            raise RuntimeError("stop failed")

    app.audio_source = "mic"
    app._mic_recorder = FailingRecorder()
    assert app.stop_audio_capture() == b""


def test_toggle_recording_flow(app_factory, monkeypatch, root_update):
    app, root, messages = app_factory(_settings(asr_provider="open", save_audio=False))
    app.start_audio_capture = lambda: None
    app.stop_audio_capture = lambda: b"\x01\x00" * 1600
    transcribed = []
    monkeypatch.setattr(app, "transcribe", lambda path, **kwargs: transcribed.append((path, kwargs)))
    app.toggle_recording()
    assert app.recording is True
    assert "Идёт запись" in app.status.cget("text")
    app.toggle_recording()
    assert app.recording is False
    assert transcribed and transcribed[0][1]["paste"] is True

    app.stop_audio_capture = lambda: b"\x00" * 100
    app.toggle_recording()
    app.toggle_recording()
    assert app.status.cget("text") == "Слишком короткая запись"

    def bad():
        raise OSError("mic busy")

    app.start_audio_capture = bad
    app.toggle_recording()
    assert app.recording is False
    assert any("mic busy" in message[2] for message in messages)

    app.asr_provider = "type"
    app.start_audio_capture = lambda: None
    app.stop_audio_capture = lambda: b""

    def broken_engine(config, progress=None):
        raise RuntimeError("engine down")

    monkeypatch.setattr(app, "_engine_start_blocking", broken_engine)
    app.toggle_recording()
    assert app.recording is True
    root_update(root, lambda: any("engine down" in message[2] for message in messages))
    assert app.recording is False


def test_toggle_meeting_flow(app_factory, monkeypatch, tmp_path, root_update):
    app, root, messages = app_factory(_settings(asr_provider="open", save_audio=True, audio_dir=str(tmp_path / "audio")))
    app.start_audio_capture = lambda: None
    app.stop_audio_capture = lambda: b"\x02\x00" * 1600
    transcribed = []
    monkeypatch.setattr(app, "transcribe", lambda path, **kwargs: transcribed.append((path, kwargs)))
    app.toggle_meeting()
    assert app.meeting_recording is True
    assert "Идёт запись встречи" in app.status.cget("text")
    app.toggle_meeting()
    assert app.meeting_recording is False
    assert transcribed and transcribed[-1][1]["paste"] is False
    assert transcribed[-1][1]["source"] == "meeting"
    assert transcribed[-1][1]["audio_path"].endswith(".wav")
    assert os.path.isfile(transcribed[-1][1]["audio_path"])

    app.stop_audio_capture = lambda: b""
    app.toggle_meeting()
    app.toggle_meeting()
    assert app.status.cget("text") == "Слишком короткая запись встречи"

    def bad():
        raise OSError("capture busy")

    app.start_audio_capture = bad
    app.toggle_meeting()
    assert app.meeting_recording is False
    assert any("capture busy" in message[2] for message in messages)

    app.asr_provider = "type"
    app.start_audio_capture = lambda: None
    app.stop_audio_capture = lambda: b""

    def broken_engine(config, progress=None):
        raise RuntimeError("engine down")

    monkeypatch.setattr(app, "_engine_start_blocking", broken_engine)
    app.toggle_meeting()
    assert app.meeting_recording is True
    root_update(root, lambda: any("engine down" in message[2] for message in messages))
    assert app.meeting_recording is False

    app.recording = True
    app.toggle_meeting()
    assert app.meeting_recording is False
    app.recording = False


# --- копирование, вставка, экспорт, очистка аудио ---


def test_tests_use_in_memory_clipboard(isolated_tk_clipboard, tk_session):
    widget = tk.Toplevel(tk_session)
    try:
        widget.withdraw()
        widget.clipboard_clear()
        widget.clipboard_append("тест")
        assert widget.clipboard_get() == "тест"
        assert isolated_tk_clipboard["text"] == "тест"
        widget.clipboard_clear()
        widget.clipboard_append("ещё")
        assert widget.clipboard_get() == "ещё"
    finally:
        widget.destroy()


def test_copy_paste_export_and_clear_audio(app_factory, monkeypatch, tmp_path):
    app, root, messages = app_factory(_settings())
    app.text.insert("1.0", "текст для копирования")
    app.copy_text()
    assert app.root.clipboard_get() == "текст для копирования"
    assert "скопирован" in app.status.cget("text")

    pasted = []
    monkeypatch.setattr(win_utils, "send_ctrl_v", lambda: pasted.append(1))
    app.paste_text("вставка")
    assert app.root.clipboard_get() == "вставка"
    assert pasted == []
    app.auto_paste_var.set(True)
    app.paste_text("вставка2")
    assert pasted == [1]

    out = tmp_path / "out.txt"
    monkeypatch.setattr(mini_ui.filedialog, "asksaveasfilename", lambda **kwargs: str(out))
    app.export_current_text()
    assert out.read_text(encoding="utf-8").strip() == "текст для копирования"
    assert "Текст экспортирован" in app.status.cget("text")
    monkeypatch.setattr(mini_ui.filedialog, "asksaveasfilename", lambda **kwargs: "")
    app.export_current_text()
    app.text.delete("1.0", "end")
    app.export_current_text()
    assert any("Текст пока пуст" in message[2] for message in messages)
    app.text.insert("1.0", "x")
    monkeypatch.setattr(mini_ui.filedialog, "asksaveasfilename", lambda **kwargs: str(tmp_path))
    app.export_current_text()
    assert any(message[0] == "error" for message in messages)

    audio_dir = tmp_path / "audio"
    audio_dir.mkdir()
    wav1 = audio_dir / "a.wav"
    wav1.write_bytes(b"x")
    wav2 = audio_dir / "b.WAV"
    wav2.write_bytes(b"x")
    audio_dir.joinpath("keep.txt").write_text("x")
    app.audio_var.set(str(audio_dir))
    ask = []

    def fake_ask(title, message, **kwargs):
        ask.append(message)
        return True

    monkeypatch.setattr(mini_ui.messagebox, "askyesno", fake_ask)
    app.clear_audio_files()
    assert not wav1.exists() and not wav2.exists()
    assert audio_dir.joinpath("keep.txt").exists()
    assert app.status.cget("text") == "Удалено аудиофайлов: 2"
    assert "2" in ask[0]

    app.clear_audio_files()
    assert any("нет WAV-файлов" in message[2] for message in messages)

    app.audio_var.set(str(tmp_path / "missing"))
    app.clear_audio_files()

    audio_dir.joinpath("c.wav").write_bytes(b"x")
    app.audio_var.set(str(audio_dir))
    monkeypatch.setattr(mini_ui.messagebox, "askyesno", lambda title, message, **kwargs: False)
    app.clear_audio_files()
    assert audio_dir.joinpath("c.wav").exists()


def test_apply_vocab_and_save_error(app_factory, monkeypatch):
    app, root, messages = app_factory(_settings())
    app.vocab = {
        "words": [],
        "replacements": [{"from": "гига", "to": "Giga"}],
        "use_replacements": True,
        "fuzzy_words": False,
    }
    assert app.apply_vocab("гига") == "Giga"

    def broken(data):
        raise OSError("disk full")

    monkeypatch.setattr(vocab_store, "save_vocab", broken)
    app.open_vocab_window()
    root.update()
    app.save_vocab_ui()
    assert any("disk full" in message[2] for message in messages)
    app.close_vocab_window()


# --- история ---


def test_history_window_flow(app_factory, monkeypatch, tmp_path):
    app, root, messages = app_factory(_settings())
    history_store.add_entry("Рецепт борща со свёклой", source="mic")
    history_store.add_entry("Проверка микрофона", source="mic")
    app.open_history()
    root.update()
    assert app.history_window.title() == "История диктовок"
    assert app.history_listbox.size() == 2
    app.open_history()
    assert app.history_window.winfo_exists()

    app.history_search_var.set("борщ")
    app.refresh_history()
    assert app.history_listbox.size() == 1
    app.history_listbox.selection_set(0)
    app.on_history_select()
    assert "Рецепт борща" in app.history_preview.get("1.0", "end")
    app.copy_history_selected()
    assert app.root.clipboard_get() == "Рецепт борща со свёклой"

    app.history_listbox.selection_clear(0, "end")
    assert app._selected_history_entry() is None
    app.on_history_select()
    app.copy_history_selected()
    app.delete_history_selected()

    out = tmp_path / "hist.txt"
    monkeypatch.setattr(mini_ui.filedialog, "asksaveasfilename", lambda **kwargs: str(out))
    app.history_listbox.selection_set(0)
    app.on_history_select()
    app.export_history()
    assert out.is_file() and "Рецепт" in out.read_text(encoding="utf-8")
    app.history_listbox.selection_clear(0, "end")
    app.export_history()
    monkeypatch.setattr(mini_ui.filedialog, "asksaveasfilename", lambda **kwargs: "")
    app.export_history()
    monkeypatch.setattr(mini_ui.filedialog, "asksaveasfilename", lambda **kwargs: str(tmp_path))
    app.export_history()
    assert any(message[0] == "error" for message in messages)

    app.history_search_var.set("")
    app.refresh_history()
    app.history_listbox.selection_set(0)
    app.on_history_select()
    monkeypatch.setattr(mini_ui.messagebox, "askyesno", lambda title, message, **kwargs: True)
    app.delete_history_selected()
    assert len(history_store.load_history()) == 1
    app.history_listbox.selection_clear(0, "end")
    app.delete_history_selected()

    app.history_search_var.set("")
    app.semantic_history_search()
    assert any("Введите запрос" in message[2] for message in messages)

    class FakeIndex:
        def search(self, query, entries, limit=30):
            return [(entries[0], 0.93)]

    app.semantic_index = FakeIndex()
    app.history_search_var.set("суп")
    app.semantic_history_search()
    assert app.history_listbox.size() == 1
    assert app.history_listbox.get(0).startswith("0.93")
    app.history_listbox.selection_set(0)
    app.on_history_select()
    assert "Совпадение по смыслу: 0.93" in app.history_preview.get("1.0", "end")

    class BadIndex:
        def search(self, *args, **kwargs):
            raise RuntimeError("no model")

    app.semantic_index = BadIndex()
    app.semantic_history_search()
    assert "Семантический поиск недоступен: no model" in app.history_preview.get("1.0", "end")

    class EmptyIndex:
        def search(self, *args, **kwargs):
            return []

    app.semantic_index = EmptyIndex()
    app.semantic_history_search()
    assert "Ничего не найдено по смыслу." in app.history_preview.get("1.0", "end")

    app.rebuild_note_files()
    assert any("Сохранено файлов заметок" in message[2] for message in messages)

    app.clear_history()
    assert history_store.load_history() == []

    app.close_history()
    assert app.history_window is None
    app.refresh_history()
    app.refresh_history_if_open()


# --- календарь ---


def test_calendar_window_flow(app_factory, monkeypatch, tmp_path):
    app, root, messages = app_factory(_settings())
    app.open_calendar_window()
    root.update()
    assert app.calendar_window.title() == "Календарь (.ics)"
    assert "Укажите путь к файлу .ics" in app.calendar_preview.get("1.0", "end")

    tomorrow = dt.datetime.now() + dt.timedelta(days=1)
    start = tomorrow.strftime("%Y%m%dT100000")
    end = tomorrow.strftime("%Y%m%dT110000")
    ics = tmp_path / "cal.ics"
    ics.write_text(
        "BEGIN:VEVENT\nUID:1\nSUMMARY:Тестовая встреча\n"
        f"DTSTART:{start}\nDTEND:{end}\nLOCATION:Переговорка\nDESCRIPTION:Обсудить проект\nEND:VEVENT\n",
        encoding="utf-8",
    )
    app.calendar_var.set(str(ics))
    app.refresh_calendar()
    assert app.calendar_listbox.size() == 1
    assert "Тестовая встреча" in app.calendar_listbox.get(0)
    app.calendar_listbox.selection_set(0)
    app.on_calendar_select()
    preview = app.calendar_preview.get("1.0", "end")
    assert "Тестовая встреча" in preview
    assert "Место: Переговорка" in preview
    assert "Обсудить проект" in preview

    app.calendar_var.set(str(tmp_path / "missing.ics"))
    app.refresh_calendar()
    assert "Не удалось загрузить календарь:" in app.calendar_preview.get("1.0", "end")

    past = (dt.datetime.now() - dt.timedelta(days=5)).strftime("%Y%m%dT100000")
    past_ics = tmp_path / "past.ics"
    past_ics.write_text(f"BEGIN:VEVENT\nSUMMARY:Прошло\nDTSTART:{past}\nEND:VEVENT\n", encoding="utf-8")
    app.calendar_var.set(str(past_ics))
    app.refresh_calendar()
    assert "Событий на ближайшие 30 дней нет." in app.calendar_preview.get("1.0", "end")

    app.calendar_listbox.selection_clear(0, "end")
    assert app._selected_calendar_entry() is None
    app.on_calendar_select()

    monkeypatch.setattr(mini_ui.filedialog, "askopenfilename", lambda **kwargs: str(ics))
    app.pick_calendar_ics()
    assert app.calendar_ics == str(ics)
    assert app.calendar_var.get() == str(ics)
    assert app.calendar_listbox.size() == 1

    app.recording = True
    app.start_meeting_from_calendar()
    assert any("Запись уже идёт" in message[2] for message in messages)
    app.recording = False

    app.open_calendar_window()
    root.update()
    assert app.calendar_window.title() == "Календарь (.ics)"
    called = []
    monkeypatch.setattr(app, "toggle_meeting", lambda: called.append(1))
    app.start_meeting_from_calendar()
    assert called == [1]
    assert app.calendar_window is None

    app.open_calendar_window()
    root.update()
    window = app.calendar_window
    app.open_calendar_window()
    assert app.calendar_window is window
    app.close_calendar_window()
    assert app.calendar_window is None
    app.refresh_calendar()


# --- словарь ---


def test_vocab_window_flow(app_factory):
    app, root, messages = app_factory(_settings())
    app.open_vocab_window()
    root.update()
    assert app.vocab_window.title() == "Словарь и автозамены"

    app.vocab_word_entry.insert(0, "GigaType")
    app.add_vocab_word()
    assert app.vocab["words"] == ["GigaType"]
    assert app.vocab_words_listbox.get(0) == "GigaType"
    app.vocab_word_entry.insert(0, "GigaType")
    app.add_vocab_word()
    app.vocab_word_entry.insert(0, "  ")
    app.add_vocab_word()
    assert app.vocab["words"] == ["GigaType"]

    app.vocab_words_listbox.selection_set(0)
    app.remove_vocab_word()
    assert app.vocab["words"] == []
    app.remove_vocab_word()

    app.vocab_from_entry.insert(0, "гига тайп")
    app.vocab_to_entry.insert(0, "GigaType")
    app.add_vocab_replacement()
    assert app.vocab["replacements"] == [{"from": "гига тайп", "to": "GigaType"}]
    assert app.vocab_repl_listbox.get(0) == "гига тайп → GigaType"
    app.vocab_from_entry.insert(0, " ")
    app.add_vocab_replacement()
    app.vocab_repl_listbox.selection_set(0)
    app.remove_vocab_replacement()
    assert app.vocab["replacements"] == []
    app.remove_vocab_replacement()

    app.vocab_use_var.set(False)
    app.vocab_fuzzy_var.set(True)
    app.save_vocab_ui()
    loaded = vocab_store.load_vocab()
    assert loaded["use_replacements"] is False
    assert loaded["fuzzy_words"] is True

    app.close_vocab_window()
    assert app.vocab_window is None
    app.open_vocab_window()
    root.update()
    assert app.vocab_fuzzy_var.get() is True
    app.open_vocab_window()
    assert app.vocab_window.winfo_exists()
    app.close_vocab_window()


# --- обновления, события, память, закрытие ---


def test_update_events_and_async_check(app_factory, root_update, monkeypatch):
    app, root, messages = app_factory(_settings())
    app.check_updates_async()
    root_update(root, lambda: not app.events.empty())
    root_update(root, lambda: "проверить не удалось" in app.update_label.cget("text"))
    assert app.update_label.cget("text") == "Обновления: проверить не удалось (сеть или URL)"

    monkeypatch.setattr(updates, "fetch_latest_update", lambda url: {"version": "9.9.9", "url": "https://example.test"})
    app.check_updates_async()
    root_update(root, lambda: mini_ui.read_seen_version() == "9.9.9")
    assert "доступна версия 9.9.9" in app.update_label.cget("text")
    assert any("Опубликована новая версия Type: 9.9.9" in message[2] for message in messages)

    count = len(messages)
    app._handle_update_event(("update", {"version": "9.9.9", "url": "u"}))
    assert len(messages) == count


def test_poll_events_handlers(app_factory, monkeypatch):
    app, root, messages = app_factory(_settings())
    calls = []

    def fake_toggle():
        calls.append("toggle")
        app.recording = not app.recording

    monkeypatch.setattr(app, "toggle_recording", fake_toggle)
    monkeypatch.setattr(app, "show_window", lambda: calls.append("show"))
    monkeypatch.setattr(app, "exit_app", lambda: calls.append("exit"))
    monkeypatch.setattr(app, "_handle_model_event", lambda event: calls.append(event))
    app.events.put("hotkey")
    app.events.put(("hold", "down"))
    app.events.put(("hold", "up"))
    app.events.put(("hold", "up"))
    app.events.put(("tray", "show"))
    app.events.put(("model_progress", "gigaam_v4", 1, 2))
    app.events.put(("tray", "exit"))
    app._poll_events()
    assert calls == ["toggle", "toggle", "show", ("model_progress", "gigaam_v4", 1, 2), "exit"]


def test_update_memory_and_window_lifecycle(app_factory, monkeypatch):
    app, root, messages = app_factory(_settings())

    class DeadProc:
        pid = 1

        def __init__(self):
            self.stdin = self.stdout = self.stderr = None

        def poll(self):
            return 1

    app.proc = DeadProc()
    app.llm_active = True
    app.update_memory()
    assert app.proc is None and app.llm_active is False
    assert app.status.cget("text") == "Движок выгружен автоматически (простой)"
    assert str(app.btn_unload.cget("state")) == "disabled"
    assert "Оболочка:" in app.mem.cget("text")

    app.proc = DeadProc()
    app.recording = True
    app.status.config(text="запись идёт")
    app.update_memory()
    assert app.proc is None
    assert app.status.cget("text") == "запись идёт"
    app.recording = False

    app.on_close()
    assert app.root.state() == "withdrawn"
    exits = []
    monkeypatch.setattr(app, "exit_app", lambda: exits.append(1))
    app.tray = None
    app.on_close()
    assert exits == [1]
    app.hide_to_tray()
    assert app.root.state() == "iconic"
    app.show_window()
    assert app.root.state() == "normal"


def test_exit_app_cleans_up(app_factory, monkeypatch):
    app, root, messages = app_factory(_settings())
    calls = []
    app.recording = True
    app.meeting_recording = True
    app.stop_audio_capture = lambda: calls.append("stop_audio")
    app.hotkey = SimpleNamespace(stop=lambda: calls.append("hotkey_stop"))
    app.tray = SimpleNamespace(stop=lambda: calls.append("tray_stop"))
    monkeypatch.setattr(app, "stop_engine", lambda: calls.append("stop_engine"))
    monkeypatch.setattr(open_asr, "unload", lambda: calls.append("unload"))
    destroyed = []
    monkeypatch.setattr(root, "destroy", lambda: destroyed.append(1))
    app.exit_app()
    assert app.recording is False and app.meeting_recording is False
    assert calls == ["stop_audio", "hotkey_stop", "tray_stop", "stop_engine", "unload"]
    assert destroyed == [1]

    app2, root2, _ = app_factory(_settings())
    app2.hotkey = None
    app2.tray = None
    monkeypatch.setattr(app2, "stop_engine", lambda: None)
    monkeypatch.setattr(root2, "destroy", lambda: destroyed.append(2))
    app2.exit_app()
    assert destroyed[-1] == 2


def test_language_switch_updates_widgets(app_factory):
    app, root, messages = app_factory(_settings(asr_provider="open", ui_language="ru"))
    app.ui_language_var.set("English")
    app.on_ui_language_changed()
    assert app.ui_language == "en"
    assert json.load(open(mini_ui.SETTINGS_FILE, encoding="utf-8"))["ui_language"] == "en"
    assert app.btn_wav.cget("text") == "Transcribe WAV…"
    assert list(app.asr_provider_combo.cget("values")) == ["Installed Type (GigaAM v4)", "Open GigaAM-v4 (MIT)"]
    assert app.asr_provider_var.get() == "Open GigaAM-v4 (MIT)"
    assert list(app.llm_model_combo.cget("values")) == ["Light — giga600m (faster)", "Accurate — giga3b (more accurate, slower)"]
    assert list(app.source_combo.cget("values")) == ["Microphone", "System audio (output)", "Microphone + system audio (all sounds)"]
    assert list(app.activation_combo.cget("values")) == ["Toggle", "Hold"]
    assert "LLM post-processing (OpenAI-compatible server)" in _tree_texts(app.root)

    app.ui_language_var.set("Русский")
    app.on_ui_language_changed()
    assert app.ui_language == "ru"
    assert app.btn_wav.cget("text") == "Распознать WAV…"
    assert app.asr_provider_var.get() == "Открытая GigaAM-v4 (MIT)"


def test_poll_events_worker_events(app_factory, monkeypatch):
    app, root, messages = app_factory(_settings())
    calls = []
    monkeypatch.setattr(app, "_handle_transcribe_done", lambda event: calls.append(("transcribe", event[2])))
    monkeypatch.setattr(app, "_handle_llm_done", lambda event: calls.append(("llm", event[2])))
    monkeypatch.setattr(app, "_handle_engine_ready", lambda: calls.append(("ready",)))
    monkeypatch.setattr(app, "_handle_engine_failed", lambda message: calls.append(("failed", message)))
    monkeypatch.setattr(app, "_handle_engine_stopped", lambda: calls.append(("stopped",)))
    monkeypatch.setattr(app, "_handle_download_progress", lambda event: calls.append(("progress", event[2])))
    app.events.put(("transcribe_done", {}, "t", "", None))
    app.events.put(("llm_done", {}, "l", None, None))
    app.events.put(("engine_ready",))
    app.events.put(("engine_failed", "boom"))
    app.events.put(("engine_stopped",))
    app.events.put(("download_progress", "open", 42))
    app.events.put(("worker_error", "oops"))
    app._poll_events()
    assert calls == [
        ("transcribe", "t"),
        ("llm", "l"),
        ("ready",),
        ("failed", "boom"),
        ("stopped",),
        ("progress", 42),
    ]
    assert any("oops" in message[2] for message in messages)
    assert app.status.cget("text") == "Ошибка"


def test_engine_ready_and_stopped_ui(app_factory):
    app, root, messages = app_factory(_settings())
    app.proc = SimpleNamespace(pid=42, poll=lambda: None)
    app.llm_active = False
    app.llm_error = None
    app.btn_unload.config(state="disabled")
    app.recording = True
    app._handle_engine_ready()
    assert str(app.btn_unload.cget("state")) == "normal"
    assert "● Запись… движок готов (PID 42)" in app.status.cget("text")
    app.recording = False
    app.meeting_recording = True
    app._handle_engine_ready()
    assert "● Запись встречи… движок готов (PID 42)" in app.status.cget("text")
    app.meeting_recording = False
    app._handle_engine_ready()
    assert "Движок готов (PID 42)" in app.status.cget("text")
    assert "LLM выкл" in app.status.cget("text")

    app._pending_transcripts = 1
    app.status.config(text="Распознаю…")
    app._handle_engine_ready()
    assert app.status.cget("text") == "Распознаю…"
    app._pending_transcripts = 0

    app._handle_engine_stopped()
    assert str(app.btn_unload.cget("state")) == "disabled"
    assert app.status.cget("text") == "Движок выгружен"
    app.status.config(text="запись идёт")
    app.recording = True
    app._handle_engine_stopped()
    assert app.status.cget("text") == "запись идёт"
    app.recording = False


def test_paste_waits_for_modifiers_release(app_factory, monkeypatch):
    app, root, messages = app_factory(_settings())
    state = {"down": True}
    monkeypatch.setattr(win_utils, "modifiers_currently_down", lambda: state["down"])
    sent = []
    monkeypatch.setattr(win_utils, "send_ctrl_v", lambda: sent.append(1))
    app.auto_paste_var.set(True)

    app.paste_text("A")
    app.paste_text("B")
    assert sent == []
    assert app._paste_retry_id is not None
    assert app._paste_pending == ["A", "B"]
    assert app.root.clipboard_get() == "B"

    state["down"] = False
    app._retry_paste_queue()
    assert sent == [1]
    assert app.root.clipboard_get() == "A"
    assert app._paste_pending == ["B"]
    assert app._paste_retry_id is not None

    app._retry_paste_queue()
    assert sent == [1, 1]
    assert app.root.clipboard_get() == "B"
    assert app._paste_pending == []
    assert app._paste_retry_id is None


def test_second_recording_starts_immediately_while_first_transcription_runs(app_factory, monkeypatch, root_update):
    app, root, messages = app_factory(_settings(asr_provider="type", save_audio=False))
    gate = threading.Event()
    engine_started = []

    class SlowProc(FakeProc):
        def __init__(self):
            super().__init__(pid=900)
            self.stdout = self
            self.stderr = None

        def readline(self):
            commands = [json.loads(line) for line in self.stdin.getvalue().splitlines() if line.strip()]
            command = commands[-1] if commands else {}
            return json.dumps({
                "type": "result", "id": command.get("id"), "ok": True,
                "text": "текст " + os.path.basename(str(command.get("wav", ""))), "asrText": "",
            }) + "\n"

    def slow_start(config, progress=None):
        engine_started.append(True)
        gate.wait(5)
        app.proc = SlowProc()
        app.llm_active = False
        app.llm_error = None
        return app._engine_info()

    monkeypatch.setattr(app, "_engine_start_blocking", slow_start)

    capture_events = []
    app.start_audio_capture = lambda: capture_events.append("start")
    app.stop_audio_capture = lambda: capture_events.append("stop") or (b"\x01\x00" * 1600)

    # Пользователь: старт записи 1 -> стоп до пробуждения модели -> сразу старт записи 2.
    app.events.put("hotkey")
    app.events.put("hotkey")
    app.events.put("hotkey")
    root_update(root, lambda: app.recording and capture_events == ["start", "stop", "start"])
    # Запись 2 уже реально идёт, хотя движок ещё не проснулся и первый текст ещё не готов.
    assert app.recording is True
    assert len(engine_started) == 1
    assert app.text.get("1.0", "end").strip() == ""

    gate.set()
    root_update(root, lambda: len(history_store.load_history()) == 1)
    # Первый текст применён и вставлен, пока запись 2 ещё продолжается.
    assert app.recording is True
    first_text = app.text.get("1.0", "end").strip()
    assert first_text.startswith("текст ")
    assert app._pending_transcripts == 0

    # Останавливаем запись 2 и получаем второй текст.
    app.events.put("hotkey")
    root_update(root, lambda: not app.recording)
    root_update(root, lambda: len(history_store.load_history()) == 2)
    entries = history_store.load_history()
    assert entries[1]["text"] == first_text
    assert entries[0]["text"].startswith("текст ")
    assert entries[0]["text"] != entries[1]["text"]
    root_update(root, lambda: "Движок готов (PID 900)" in app.status.cget("text"))
    app.proc = None

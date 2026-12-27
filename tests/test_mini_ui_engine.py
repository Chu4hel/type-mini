import json
import subprocess
from types import SimpleNamespace

import pytest

from typemini import mini_ui
from typemini import open_asr
from mini_ui_helpers import EngineProc, FakeProc, settings


def test_idle_unload_open_provider(app_factory, monkeypatch):
    app, root, messages = app_factory(settings(asr_provider="open", idle_unload_sec=30))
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
    app, root, messages = app_factory(settings())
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


def test_engine_start_blocking_success_and_errors(app_factory, monkeypatch):
    app, root, messages = app_factory(settings())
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
    app, root, messages = app_factory(settings(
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
    app, root, messages = app_factory(settings())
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
    app, root, messages = app_factory(settings(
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
    app, root, messages = app_factory(settings(asr_provider="type"))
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
    app, root, messages = app_factory(settings())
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
    app, root, messages = app_factory(settings())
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

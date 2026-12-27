import json
from types import SimpleNamespace

from typemini import mini_ui
from typemini import open_asr
from typemini import updates
from mini_ui_helpers import settings, tree_texts


def test_update_events_and_async_check(app_factory, root_update, monkeypatch):
    app, root, messages = app_factory(settings())
    app.check_updates_async()
    root_update(root, lambda: not app.events.empty())
    root_update(root, lambda: "проверить не удалось" in app.update_label.cget("text"))
    assert app.update_label.cget("text") == "Обновления: проверить не удалось (сеть или URL)"

    monkeypatch.setattr(updates, "fetch_latest_update", lambda url: {"version": "9.9.9", "url": "https://example.test"})
    app.check_updates_async()
    root_update(root, lambda: mini_ui.read_seen_version() == "9.9.9")
    assert "доступна версия 9.9.9" in app.update_label.cget("text")
    assert any("Опубликована новая версия TypeMini: 9.9.9" in message[2] for message in messages)

    count = len(messages)
    app._handle_update_event(("update", {"version": "9.9.9", "url": "u"}))
    assert len(messages) == count

    monkeypatch.setattr(updates, "fetch_latest_update", lambda url: {"version": "0.1.0", "url": ""})
    app.check_updates_async()
    root_update(root, lambda: "у вас последняя версия" in app.update_label.cget("text"))
    assert "(0.4.0)" in app.update_label.cget("text")
    assert len(messages) == count


def test_poll_events_handlers(app_factory, monkeypatch):
    app, root, messages = app_factory(settings())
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
    app, root, messages = app_factory(settings())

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
    app, root, messages = app_factory(settings())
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

    app2, root2, _ = app_factory(settings())
    app2.hotkey = None
    app2.tray = None
    monkeypatch.setattr(app2, "stop_engine", lambda: None)
    monkeypatch.setattr(root2, "destroy", lambda: destroyed.append(2))
    app2.exit_app()
    assert destroyed[-1] == 2


def test_language_switch_updates_widgets(app_factory):
    app, root, messages = app_factory(settings(asr_provider="open", ui_language="ru"))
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
    assert "LLM post-processing (OpenAI-compatible server)" in tree_texts(app.root)

    app.ui_language_var.set("Русский")
    app.on_ui_language_changed()
    assert app.ui_language == "ru"
    assert app.btn_wav.cget("text") == "Распознать WAV…"
    assert app.asr_provider_var.get() == "Открытая GigaAM-v4 (MIT)"


def test_poll_events_worker_events(app_factory, monkeypatch):
    app, root, messages = app_factory(settings())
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
    app, root, messages = app_factory(settings())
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

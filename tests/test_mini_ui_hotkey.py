import json

from typemini import mini_ui
from typemini import win_utils
from mini_ui_helpers import settings


def test_hotkey_restart_and_apply(app_factory, monkeypatch):
    app, root, messages = app_factory(settings())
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
    app, root, messages = app_factory(settings())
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

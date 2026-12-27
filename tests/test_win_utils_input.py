from typemini import win_utils
from win_utils_helpers import FakeWinreg


def test_autostart_registry_roundtrip(monkeypatch):
    fake = FakeWinreg()
    monkeypatch.setattr(win_utils, "winreg", fake)
    assert win_utils.is_autostart_enabled("TypeMini") is False
    win_utils.set_autostart(True, '"pythonw.exe" "mini_ui.py"', "TypeMini")
    assert fake.values["TypeMini"] == '"pythonw.exe" "mini_ui.py"'
    assert win_utils.is_autostart_enabled("TypeMini") is True
    win_utils.set_autostart(False, "x", "TypeMini")
    assert "TypeMini" not in fake.values
    win_utils.set_autostart(False, "x", "TypeMini")
    assert fake.deleted == 1
    assert win_utils.is_autostart_enabled("TypeMini") is False


def test_send_ctrl_v_sequence(monkeypatch):
    calls = []

    class FakeUser32:
        def keybd_event(self, vk, scan, flags, extra):
            calls.append((vk, flags))

    monkeypatch.setattr(win_utils, "user32", FakeUser32())
    win_utils.send_ctrl_v()
    assert calls == [(0x11, 0), (0x56, 0), (0x56, 2), (0x11, 2)]


def test_modifiers_currently_down(monkeypatch):
    class FakeUser32:
        def __init__(self, pressed):
            self.pressed = pressed

        def GetAsyncKeyState(self, vk):
            return 0x8000 if vk in self.pressed else 0

    monkeypatch.setattr(win_utils, "user32", FakeUser32(set()))
    assert win_utils.modifiers_currently_down() is False
    monkeypatch.setattr(win_utils, "user32", FakeUser32({0x11}))
    assert win_utils.modifiers_currently_down() is True
    monkeypatch.setattr(win_utils, "user32", FakeUser32({0x12}))
    assert win_utils.modifiers_currently_down() is True

    class BrokenUser32:
        def GetAsyncKeyState(self, vk):
            raise OSError("no access")

    monkeypatch.setattr(win_utils, "user32", BrokenUser32())
    assert win_utils.modifiers_currently_down() is False

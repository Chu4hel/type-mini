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


def test_clipboard_kind_variants(monkeypatch):
    class FakeUser32:
        def __init__(self, formats, opened=True):
            self.formats = list(formats)
            self.opened = opened
            self.closed = False

        def OpenClipboard(self, hwnd):
            return 1 if self.opened else 0

        def EnumClipboardFormats(self, fmt):
            if not self.formats:
                return 0
            if fmt == 0:
                return self.formats[0]
            try:
                index = self.formats.index(fmt) + 1
            except ValueError:
                return 0
            return self.formats[index] if index < len(self.formats) else 0

        def CloseClipboard(self):
            self.closed = True

    fake = FakeUser32([])
    monkeypatch.setattr(win_utils, "user32", fake)
    assert win_utils.clipboard_kind() == "empty"
    assert fake.closed is True

    monkeypatch.setattr(win_utils, "user32", FakeUser32([1, 7, 13, 16]))
    assert win_utils.clipboard_kind() == "text"

    monkeypatch.setattr(win_utils, "user32", FakeUser32([13, 15]))
    assert win_utils.clipboard_kind() == "other"

    monkeypatch.setattr(win_utils, "time", type("FakeTime", (), {"sleep": staticmethod(lambda _s: None)}))
    monkeypatch.setattr(win_utils, "user32", FakeUser32([13], opened=False))
    assert win_utils.clipboard_kind() == "other"


def test_send_unicode_text_success_and_failure(monkeypatch):
    calls = []

    class FakeUser32:
        def __init__(self, returned):
            self.returned = returned

        def SendInput(self, count, events, size):
            scans = [events[i].u.ki.wScan for i in range(count)]
            flags = [events[i].u.ki.dwFlags for i in range(count)]
            calls.append((count, scans, flags))
            return self.returned(count) if callable(self.returned) else self.returned

    monkeypatch.setattr(win_utils, "user32", FakeUser32(lambda count: count))
    assert win_utils.send_unicode_text("A\n😀") is True
    assert win_utils.send_unicode_text("") is True
    count, scans, flags = calls[0]
    assert count == 8
    assert scans[::2] == [0x41, 0x0D, 0xD83D, 0xDE00]
    assert scans[1::2] == [0x41, 0x0D, 0xD83D, 0xDE00]
    assert flags[0] == win_utils.KEYEVENTF_UNICODE
    assert flags[1] == win_utils.KEYEVENTF_UNICODE | win_utils.KEYEVENTF_KEYUP
    assert len(calls) == 1

    monkeypatch.setattr(win_utils, "user32", FakeUser32(lambda count: count - 1))
    assert win_utils.send_unicode_text("A") is False

    class BrokenUser32:
        def SendInput(self, count, events, size):
            raise OSError("blocked")

    monkeypatch.setattr(win_utils, "user32", BrokenUser32())
    assert win_utils.send_unicode_text("A") is False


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

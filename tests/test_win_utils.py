import ctypes
from types import SimpleNamespace

import pytest

from typemini import win_utils


class FakeWinmm:
    def __init__(self):
        self.calls = []
        self.open_result = 0
        self.prepare_result = 0
        self.add_result = 0
        self.start_result = 0

    def waveInOpen(self, handle_ptr, *args):
        self.calls.append("open")
        if self.open_result == 0:
            handle = ctypes.cast(handle_ptr, ctypes.POINTER(ctypes.c_void_p))
            handle[0] = ctypes.c_void_p(1234)
        return self.open_result

    def waveInPrepareHeader(self, *args):
        self.calls.append("prepare")
        return self.prepare_result

    def waveInAddBuffer(self, *args):
        self.calls.append("add")
        return self.add_result

    def waveInStart(self, *args):
        self.calls.append("start")
        return self.start_result

    def waveInStop(self, *args):
        self.calls.append("stop")
        return 0

    def waveInReset(self, *args):
        self.calls.append("reset")
        return 0

    def waveInUnprepareHeader(self, *args):
        self.calls.append("unprepare")
        return 0

    def waveInClose(self, *args):
        self.calls.append("close")
        return 0


class FakeKey:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class FakeWinreg:
    HKEY_CURRENT_USER = 0
    KEY_SET_VALUE = 1
    KEY_READ = 2
    REG_SZ = 1

    def __init__(self):
        self.values = {}
        self.deleted = 0

    def OpenKey(self, *args):
        return FakeKey()

    def SetValueEx(self, key, name, reserved, typ, value):
        self.values[name] = value

    def DeleteValue(self, key, name):
        if name not in self.values:
            raise FileNotFoundError(name)
        del self.values[name]
        self.deleted += 1

    def QueryValueEx(self, key, name):
        if name not in self.values:
            raise OSError("no value")
        return self.values[name], self.REG_SZ


def test_list_input_devices(monkeypatch):
    def get_num_devs():
        return 2

    def get_caps(index, caps_ptr, _size):
        caps = ctypes.cast(caps_ptr, ctypes.POINTER(win_utils.WAVEINCAPSW)).contents
        if index == 0:
            caps.szPname = "Mic A"
            return 0
        return 1

    monkeypatch.setattr(win_utils, "winmm", SimpleNamespace(waveInGetNumDevs=get_num_devs, waveInGetDevCapsW=get_caps))
    assert win_utils.list_input_devices() == [(0, "Mic A")]

    def broken():
        raise RuntimeError("boom")

    monkeypatch.setattr(win_utils, "winmm", SimpleNamespace(waveInGetNumDevs=broken, waveInGetDevCapsW=get_caps))
    assert win_utils.list_input_devices() == []


def test_monitor_work_areas_and_secondary(monkeypatch):
    monitors = [
        ((0, 0, 2560, 1392), 1),
        ((-2560, 0, 0, 1392), 0),
    ]

    class FakeUser32:
        def EnumDisplayMonitors(self, _hdc, _clip, proc, _lparam):
            for index, _monitor in enumerate(monitors):
                proc(ctypes.c_void_p(1000 + index), None, None, 0)
            return True

        def GetMonitorInfoW(self, hmonitor, info_ptr):
            info = ctypes.cast(info_ptr, ctypes.POINTER(win_utils.MONITORINFO)).contents
            index = int(hmonitor) - 1000
            (left, top, right, bottom), flags = monitors[index]
            info.rcWork.left = left
            info.rcWork.top = top
            info.rcWork.right = right
            info.rcWork.bottom = bottom
            info.dwFlags = flags
            return True

    monkeypatch.setattr(win_utils, "user32", FakeUser32())
    areas = win_utils.get_monitor_work_areas()
    assert areas == [(0, 0, 2560, 1392, True), (-2560, 0, 2560, 1392, False)]
    assert win_utils.get_secondary_work_area() == (-2560, 0, 2560, 1392)


def test_monitor_areas_without_secondary_and_on_error(monkeypatch):
    class FakeUser32:
        def EnumDisplayMonitors(self, _hdc, _clip, _proc, _lparam):
            return True

    monkeypatch.setattr(win_utils, "user32", FakeUser32())
    assert win_utils.get_monitor_work_areas() == []
    assert win_utils.get_secondary_work_area() is None

    class BrokenUser32:
        def EnumDisplayMonitors(self, *args):
            raise OSError("boom")

    monkeypatch.setattr(win_utils, "user32", BrokenUser32())
    assert win_utils.get_monitor_work_areas() == []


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


def test_global_hotkey_run_and_stop(monkeypatch):
    calls = []

    class FakeUser32:
        def CreateWindowExW(self, *args):
            calls.append("create")
            return 111

        def RegisterHotKey(self, *args):
            calls.append("register")
            return True

        def GetMessageW(self, msg_ptr, *args):
            return 0

        def UnregisterHotKey(self, *args):
            calls.append("unregister")
            return True

        def DestroyWindow(self, *args):
            calls.append("destroy")
            return True

        def PostMessageW(self, *args):
            calls.append("post")
            return True

    monkeypatch.setattr(win_utils, "user32", FakeUser32())
    hotkey = win_utils.GlobalHotkey(lambda: None, win_utils.MOD_CONTROL | win_utils.MOD_ALT, 0x20)
    hotkey.start()
    hotkey.join(timeout=5)
    assert hotkey.ready.is_set()
    assert not hotkey.failed.is_set()
    assert calls == ["create", "register", "unregister", "destroy"]
    assert hotkey.hwnd is None
    hotkey.simulate()
    hotkey.stop()
    hotkey.hwnd = 555
    hotkey.simulate()
    hotkey.stop()
    assert calls[-2:] == ["post", "post"]


def test_global_hotkey_failures(monkeypatch):
    class NoWindowUser32:
        def CreateWindowExW(self, *args):
            return 0

    monkeypatch.setattr(win_utils, "user32", NoWindowUser32())
    failed = win_utils.GlobalHotkey(lambda: None)
    failed.start()
    failed.join(timeout=5)
    assert failed.ready.is_set()
    assert failed.failed.is_set()

    destroyed = []

    class BusyUser32:
        def CreateWindowExW(self, *args):
            return 222

        def RegisterHotKey(self, *args):
            return False

        def DestroyWindow(self, *args):
            destroyed.append(True)
            return True

    monkeypatch.setattr(win_utils, "user32", BusyUser32())
    busy = win_utils.GlobalHotkey(lambda: None)
    busy.start()
    busy.join(timeout=5)
    assert busy.failed.is_set()
    assert destroyed == [True]
    assert busy.hwnd is None


def test_global_key_hook_modifiers_and_callback(monkeypatch):
    state = {"ctrl": 0x8000, "alt": 0x8000}

    class FakeUser32:
        def GetAsyncKeyState(self, vk):
            if vk == 0x11:
                return state["ctrl"]
            if vk == 0x12:
                return state["alt"]
            return 0

        def CallNextHookEx(self, *args):
            return 0

    monkeypatch.setattr(win_utils, "user32", FakeUser32())
    events = []
    hook = win_utils.GlobalKeyHook(lambda event: events.append(event), win_utils.MOD_CONTROL | win_utils.MOD_ALT, 0x20)
    assert hook._mods_match() is True
    state["alt"] = 0
    assert hook._mods_match() is False
    state["alt"] = 0x8000

    info = win_utils.KBDLLHOOKSTRUCT()
    info.vkCode = 0x20
    address = ctypes.addressof(info)
    assert hook._hook_cb(1, win_utils.WM_KEYDOWN, address) == 0
    assert events == []
    hook._hook_cb(0, win_utils.WM_KEYDOWN, address)
    hook._hook_cb(0, win_utils.WM_KEYDOWN, address)
    hook._hook_cb(0, win_utils.WM_KEYUP, address)
    hook._hook_cb(0, win_utils.WM_KEYUP, address)
    info.vkCode = 0x21
    hook._hook_cb(0, win_utils.WM_KEYDOWN, address)
    assert events == ["down", "up"]
    assert hook._hook_cb(0, win_utils.WM_KEYDOWN, 0) == 0

    calls = []

    class PostUser32:
        def PostThreadMessageW(self, *args):
            calls.append(args)
            return True

    monkeypatch.setattr(win_utils, "user32", PostUser32())
    hook.stop()
    assert calls == []
    hook._thread_id = 42
    hook.stop()
    assert len(calls) == 1


def test_global_key_hook_run_failure(monkeypatch):
    class FakeUser32:
        def SetWindowsHookExW(self, *args):
            return None

    monkeypatch.setattr(win_utils, "user32", FakeUser32())
    hook = win_utils.GlobalKeyHook(lambda event: None)
    hook.start()
    hook.join(timeout=5)
    assert hook.ready.is_set()
    assert hook.failed.is_set()


def test_mic_recorder_start_stop_and_data(monkeypatch):
    fake = FakeWinmm()
    monkeypatch.setattr(win_utils, "winmm", fake)
    recorder = win_utils.MicRecorder()
    recorder.start()
    assert fake.calls == ["open", "prepare", "add", "prepare", "add", "prepare", "add", "prepare", "add", "start"]
    with pytest.raises(RuntimeError, match="уже идёт"):
        recorder.start()

    buffer = ctypes.create_string_buffer(b"abcd", 4)
    header = win_utils.WAVEHDR()
    header.lpData = ctypes.cast(buffer, ctypes.c_void_p)
    header.dwBytesRecorded = 4
    header.dwFlags = win_utils.WHDR_DONE
    recorder._on_data(ctypes.c_void_p(1), win_utils.WIM_DATA, None, ctypes.addressof(header), 0)
    recorder._on_data(ctypes.c_void_p(1), 0, None, ctypes.addressof(header), 0)
    assert recorder._chunks == [b"abcd"]
    assert fake.calls[-1] == "add"

    data = recorder.stop()
    assert data == b"abcd"
    assert "stop" in fake.calls and "reset" in fake.calls and "close" in fake.calls
    assert recorder.stop() == b""


def test_mic_recorder_failures(monkeypatch):
    fake = FakeWinmm()
    fake.open_result = 1
    monkeypatch.setattr(win_utils, "winmm", fake)
    with pytest.raises(OSError, match="не удалось открыть микрофон"):
        win_utils.MicRecorder().start()

    fake = FakeWinmm()
    fake.prepare_result = 1
    monkeypatch.setattr(win_utils, "winmm", fake)
    with pytest.raises(OSError, match="waveInPrepareHeader failed"):
        win_utils.MicRecorder().start()
    assert "close" in fake.calls

    fake = FakeWinmm()
    fake.add_result = 1
    monkeypatch.setattr(win_utils, "winmm", fake)
    with pytest.raises(OSError, match="waveInAddBuffer failed"):
        win_utils.MicRecorder().start()

    fake = FakeWinmm()
    fake.start_result = 1
    monkeypatch.setattr(win_utils, "winmm", fake)
    with pytest.raises(OSError, match="waveInStart failed"):
        win_utils.MicRecorder().start()


def test_tray_icon_window_proc(monkeypatch):
    calls = []

    class FakeUser32:
        def CreatePopupMenu(self):
            calls.append("menu")
            return 1

        def AppendMenuW(self, *args):
            calls.append(("append", args[-1]))
            return True

        def GetCursorPos(self, point_ptr):
            return True

        def SetForegroundWindow(self, *args):
            return True

        def TrackPopupMenu(self, *args):
            return True

        def PostMessageW(self, *args):
            calls.append("post")
            return True

        def DestroyMenu(self, *args):
            calls.append("destroy-menu")
            return True

        def DefWindowProcW(self, *args):
            calls.append("defproc")
            return 0

    monkeypatch.setattr(win_utils, "user32", FakeUser32())
    events = []
    tray = win_utils.TrayIcon(lambda event: events.append(event))
    assert tray._wnd_proc(1, win_utils.WM_TRAY_CALLBACK, 0, win_utils.WM_LBUTTONUP) == 0
    assert tray._wnd_proc(1, win_utils.WM_TRAY_CALLBACK, 0, 0x0203) == 0
    assert tray._wnd_proc(1, win_utils.WM_TRAY_CALLBACK, 0, win_utils.WM_RBUTTONUP) == 0
    assert tray._wnd_proc(1, win_utils.WM_COMMAND, 1, 0) == 0
    assert tray._wnd_proc(1, win_utils.WM_COMMAND, 2, 0) == 0
    assert tray._wnd_proc(1, 0x0001, 0, 0) == 0
    assert events == ["show", "show", "show", "exit"]
    assert "menu" in calls and "defproc" in calls
    assert ("append", "Открыть") in calls and ("append", "Выход") in calls

    tray.stop()
    tray.hwnd = 99
    tray.stop()
    assert calls.count("post") >= 2

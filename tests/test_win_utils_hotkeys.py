import ctypes

from typemini import win_utils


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

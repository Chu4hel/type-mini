from typemini import win_utils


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

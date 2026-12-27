from types import SimpleNamespace
import ctypes

from typemini import win_utils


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

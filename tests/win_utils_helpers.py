# Хелперы тестов win_utils: фейковые winmm и winreg.

import ctypes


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

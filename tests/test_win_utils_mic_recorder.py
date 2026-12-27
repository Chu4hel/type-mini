import ctypes

import pytest

from typemini import win_utils
from win_utils_helpers import FakeWinmm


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

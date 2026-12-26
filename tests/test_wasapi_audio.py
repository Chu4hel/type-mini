import ctypes
from types import SimpleNamespace

import numpy as np
import pytest

from typemini import wasapi_audio


def test_guid_from_str_fields():
    guid = wasapi_audio.GUID.from_str("BCDE0395-E52F-467C-8E3D-C4579291692E")
    assert guid.Data1 == 0xBCDE0395
    assert guid.Data2 == 0xE52F
    assert guid.Data3 == 0x467C
    assert list(guid.Data4) == [0x8E, 0x3D, 0xC4, 0x57, 0x92, 0x91, 0x69, 0x2E]
    key = wasapi_audio.PROPERTYKEY(guid, 14)
    assert key.pid == 14


def test_release_handles_null_pointer():
    wasapi_audio._release(None)
    wasapi_audio._release(0)


def test_stream_resampler_passthrough_and_resampling():
    resampler = wasapi_audio._StreamResampler(16000)
    resampler.feed(np.empty(0, dtype=np.float32))
    assert resampler.result() == b""
    samples = (0.5 * np.sin(2 * np.pi * 440 * np.arange(1600) / 16000)).astype(np.float32)
    resampler.feed(samples[:800])
    resampler.feed(samples[800:])
    pcm = resampler.result()
    assert len(pcm) >= 1600 * 2 - 4
    values = np.frombuffer(pcm, dtype="<i2")
    assert np.abs(values).max() > 1000

    resampler48 = wasapi_audio._StreamResampler(48000)
    one_second = (0.5 * np.sin(2 * np.pi * 440 * np.arange(48000) / 48000)).astype(np.float32)
    for start in range(0, 48000, 4800):
        resampler48.feed(one_second[start:start + 4800])
    output = np.frombuffer(resampler48.result(), dtype="<i2")
    assert 15000 <= len(output) <= 17000


def test_mix_pcm16():
    assert wasapi_audio.mix_pcm16([]) == b""
    assert wasapi_audio.mix_pcm16([b""]) == b""
    single = np.array([100, -100], dtype="<i2").tobytes()
    assert wasapi_audio.mix_pcm16([single]) == single

    left = np.array([1000, 20000, -20000, 5], dtype="<i2").tobytes()
    right = np.array([2000, 20000, -20000], dtype="<i2").tobytes()
    mixed = np.frombuffer(wasapi_audio.mix_pcm16([left, right]), dtype="<i2")
    assert mixed.tolist() == [3000, 32767, -32768, 5]


def test_recorder_stop_without_start_returns_empty():
    recorder = wasapi_audio.WasapiLoopbackRecorder()
    assert recorder.stop() == b""


def test_recorder_start_twice_raises():
    recorder = wasapi_audio.WasapiLoopbackRecorder()
    recorder._thread = SimpleNamespace(is_alive=lambda: True)
    with pytest.raises(RuntimeError, match="уже идёт"):
        recorder.start()


def test_recorder_start_reports_thread_error(monkeypatch):
    recorder = wasapi_audio.WasapiLoopbackRecorder()

    def broken_enumerator():
        raise OSError("enumerator failed")

    monkeypatch.setattr(wasapi_audio, "_co_init", lambda: False)
    monkeypatch.setattr(wasapi_audio, "_enumerator", broken_enumerator)
    with pytest.raises(OSError, match="enumerator failed"):
        recorder.start()
    assert recorder._thread is not None
    assert not recorder._thread.is_alive()


def test_list_output_devices_handles_failures(monkeypatch):
    monkeypatch.setattr(wasapi_audio, "_co_init", lambda: False)

    def broken_enumerator():
        raise OSError("no com")

    monkeypatch.setattr(wasapi_audio, "_enumerator", broken_enumerator)
    assert wasapi_audio.list_output_devices() == []


def test_list_output_devices_empty_collection(monkeypatch):
    class FakeEnumerator:
        pass

    calls = []

    def fake_call(ptr, index, restype, argtypes, *args):
        calls.append(index)
        if index == 3 and len(calls) == 1:
            # SetActiveDevices: hr = E_FAIL -> empty list
            return -1
        return 0

    monkeypatch.setattr(wasapi_audio, "_co_init", lambda: False)
    monkeypatch.setattr(wasapi_audio, "_enumerator", lambda: FakeEnumerator())
    monkeypatch.setattr(wasapi_audio, "_call", fake_call)
    monkeypatch.setattr(wasapi_audio, "_release", lambda ptr: None)
    assert wasapi_audio.list_output_devices() == []

import numpy as np
import pytest

from typemini import open_asr
from open_asr_helpers import write_wav


def test_split_chunks_short_audio_single_chunk():
    audio = np.zeros(1000, dtype=np.float32)
    chunks = open_asr.split_chunks(audio)
    assert len(chunks) == 1
    assert chunks[0] is audio


def test_split_chunks_prefers_silence():
    tone = 0.3 * np.sin(2 * np.pi * 440 * np.arange(16000, dtype=np.float32) / 16000)
    audio = np.concatenate([np.tile(tone, 14), np.zeros(2 * 16000, dtype=np.float32), np.tile(tone, 14)])
    chunks = open_asr.split_chunks(audio)
    assert len(chunks) == 2
    assert sum(len(chunk) for chunk in chunks) == len(audio)
    assert max(len(chunk) for chunk in chunks) <= 20 * 16000
    assert 14 * 16000 <= len(chunks[0]) <= 16 * 16000


def test_split_chunks_hard_limit_without_pauses():
    tone = 0.3 * np.sin(2 * np.pi * 440 * np.arange(16000, dtype=np.float32) / 16000)
    audio = np.tile(tone, 45)
    chunks = open_asr.split_chunks(audio)
    assert [len(chunk) for chunk in chunks] == [20 * 16000, 20 * 16000, 5 * 16000]
    assert open_asr._find_silence_split(audio, 1000, 5000) is None


def test_read_wav_mono16k_formats(tmp_path):
    timeline = np.arange(1600, dtype=np.float32) / 16000
    tone = 0.5 * np.sin(2 * np.pi * 440 * timeline)
    path = write_wav(tmp_path / "a.wav", tone)
    samples = open_asr.read_wav_mono16k(path)
    assert samples.shape == (1600,)
    assert abs(float(samples[100]) - float(tone[100])) < 1e-3

    stereo = open_asr.read_wav_mono16k(write_wav(tmp_path / "st.wav", tone, channels=2))
    assert stereo.shape == (1600,)
    np.testing.assert_allclose(stereo, samples, atol=1e-3)

    eight = open_asr.read_wav_mono16k(write_wav(tmp_path / "8.wav", tone, width=1))
    assert eight.shape == (1600,)
    assert abs(float(eight[100]) - float(tone[100])) < 0.02

    deep = open_asr.read_wav_mono16k(write_wav(tmp_path / "24.wav", tone, width=3))
    np.testing.assert_allclose(deep, samples, atol=1e-4)

    wide = open_asr.read_wav_mono16k(write_wav(tmp_path / "32.wav", tone, width=4))
    np.testing.assert_allclose(wide, samples, atol=1e-4)

    timeline48 = np.arange(4800, dtype=np.float32) / 48000
    tone48 = 0.5 * np.sin(2 * np.pi * 440 * timeline48)
    resampled = open_asr.read_wav_mono16k(write_wav(tmp_path / "48.wav", tone48, rate=48000))
    assert resampled.shape == (1600,)
    assert float(np.abs(resampled).max()) > 0.3


def test_read_wav_mono16k_rejects_compressed_and_unknown_width(monkeypatch, tmp_path):
    class FakeWav:
        def __init__(self, comptype, width):
            self._comptype = comptype
            self._width = width

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def getnchannels(self):
            return 1

        def getsampwidth(self):
            return self._width

        def getframerate(self):
            return 16000

        def getnframes(self):
            return 0

        def getcomptype(self):
            return self._comptype

        def readframes(self, frames):
            return b""

    monkeypatch.setattr(open_asr.wave, "open", lambda path, mode: FakeWav("ULAW", 2))
    with pytest.raises(RuntimeError, match="несжатый PCM WAV"):
        open_asr.read_wav_mono16k("x.wav")
    monkeypatch.setattr(open_asr.wave, "open", lambda path, mode: FakeWav("NONE", 5))
    with pytest.raises(RuntimeError, match="разрядность"):
        open_asr.read_wav_mono16k("x.wav")

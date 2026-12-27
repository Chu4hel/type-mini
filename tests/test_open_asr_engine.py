import numpy as np
import pytest

from typemini import open_asr
from conftest import make_fake_onnxruntime
from open_asr_helpers import make_fake_model_dir, write_wav


def test_open_asr_engine_transcribe_with_fake_session(monkeypatch, tmp_path):
    vocab = ["<blk>", "прив", "ет"]
    model_dir = make_fake_model_dir(tmp_path, vocab)
    calls = []

    def provider(feeds):
        calls.append(feeds)
        logits = np.full((2, 1025), -5.0, dtype=np.float32)
        logits[0, 1] = 5.0
        logits[1, 2] = 5.0
        return [logits]

    fake = make_fake_onnxruntime(monkeypatch, provider)
    wav_path = write_wav(tmp_path / "speech.wav", np.zeros(1600, dtype=np.float32))
    engine = open_asr.OpenAsrEngine(str(model_dir))
    text = engine.transcribe(wav_path)
    assert text == "привет"
    assert len(fake.sessions) == 1
    feed = calls[0]
    assert feed["audio_signal"].shape == (1, 64, 9)
    assert int(feed["length"][0]) == 9
    engine.close()
    assert engine._session is None


def test_open_asr_engine_short_audio_returns_empty(monkeypatch, tmp_path):
    model_dir = make_fake_model_dir(tmp_path, ["a"])
    fake = make_fake_onnxruntime(monkeypatch, lambda feeds: [np.zeros((0, 3), dtype=np.float32)])
    wav_path = write_wav(tmp_path / "tiny.wav", np.ones(100, dtype=np.float32) * 0.1)
    engine = open_asr.OpenAsrEngine(str(model_dir))
    assert engine.transcribe(wav_path) == ""
    assert fake.sessions[0].feeds is None


def test_open_asr_engine_missing_model_raises(tmp_path):
    engine = open_asr.OpenAsrEngine(str(tmp_path / "empty"))
    wav_path = write_wav(tmp_path / "speech.wav", np.zeros(1600, dtype=np.float32))
    with pytest.raises(RuntimeError, match="не скачана"):
        engine.transcribe(wav_path)


def test_transcribe_wav_caches_engine_and_unload(monkeypatch, tmp_path):
    model_dir = make_fake_model_dir(tmp_path, ["<blk>", "ок"])
    calls = []

    def provider(feeds):
        calls.append(int(feeds["audio_signal"].shape[2]))
        logits = np.full((1, 1025), -5.0, dtype=np.float32)
        logits[0, 1] = 5.0
        return [logits]

    make_fake_onnxruntime(monkeypatch, provider)
    wav_path = write_wav(tmp_path / "speech.wav", np.zeros(1600, dtype=np.float32))
    assert open_asr.transcribe_wav(str(model_dir), wav_path) == "ок"
    assert open_asr.transcribe_wav(str(model_dir), wav_path) == "ок"
    assert len(open_asr._ENGINES) == 1
    assert len(calls) == 2
    open_asr.unload()
    assert open_asr._ENGINES == {}
    assert open_asr.transcribe_wav(str(model_dir), wav_path) == "ок"


def test_open_asr_engine_splits_long_audio(monkeypatch, tmp_path):
    model_dir = make_fake_model_dir(tmp_path, ["<blk>", "фраза"])
    calls = []

    def provider(feeds):
        calls.append(int(feeds["audio_signal"].shape[2]))
        logits = np.full((1, 1025), -5.0, dtype=np.float32)
        logits[0, 1] = 5.0
        return [logits]

    make_fake_onnxruntime(monkeypatch, provider)
    tone = np.ones(16000, dtype=np.float32) * 0.1
    long_audio = np.concatenate([np.tile(tone, 14), np.zeros(2 * 16000, dtype=np.float32), np.tile(tone, 14)])
    wav_path = write_wav(tmp_path / "long.wav", long_audio)
    engine = open_asr.OpenAsrEngine(str(model_dir))
    assert engine.transcribe(wav_path) == "фраза фраза"
    assert len(calls) == 2

import hashlib
import threading
import wave

import numpy as np
import pytest

from typemini import open_asr
from conftest import make_fake_onnxruntime


def _write_wav(path, samples, rate=16000, channels=1, width=2):
    samples = np.asarray(samples, dtype=np.float32)
    if channels > 1:
        samples = np.repeat(samples[:, None], channels, axis=1).reshape(-1)
    if width == 1:
        pcm = (np.clip(samples, -1, 1) * 127 + 128).astype(np.uint8).tobytes()
    elif width == 2:
        pcm = (np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes()
    elif width == 3:
        values = (np.clip(samples, -1, 1) * 8388607).astype("<i4").reshape(-1, 1).view(np.uint8).reshape(-1, 4)[:, :3]
        pcm = values.tobytes()
    elif width == 4:
        pcm = (np.clip(samples, -1, 1) * 2147483647).astype("<i4").tobytes()
    else:
        pcm = b"\x00" * (len(samples) * width)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(channels)
        wav.setsampwidth(width)
        wav.setframerate(rate)
        wav.writeframes(pcm)
    return str(path)


def _make_fake_model_dir(tmp_path, vocab_tokens):
    model_dir = tmp_path / "gigaam-v4"
    for spec in open_asr.FILES:
        target = model_dir.joinpath(*spec["name"].split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "wb") as file:
            file.truncate(spec["bytes"])
    vocab_path = model_dir / "model" / "vocab.txt"
    base = ("\n".join(vocab_tokens) + "\n").encode("utf-8")
    size = next(spec["bytes"] for spec in open_asr.FILES if spec["name"] == "model/vocab.txt")
    if len(base) < size:
        base += b"\n" * (size - len(base))
    vocab_path.write_bytes(base[:size])
    return model_dir


def _patch_small_files(monkeypatch, base_url, files, wrong_sha_for=None):
    specs = []
    for name, data in files.items():
        sha = hashlib.sha256(data).hexdigest()
        if name == wrong_sha_for:
            sha = "0" * 64
        specs.append({"name": name, "url": f"{base_url}/{name}", "bytes": len(data), "sha256": sha})
    monkeypatch.setattr(open_asr, "FILES", specs)
    monkeypatch.setattr(open_asr, "TOTAL_BYTES", sum(len(data) for data in files.values()))
    return specs


# --- пути и статус модели ---


def test_default_model_dir_under_appdata(monkeypatch, tmp_path):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert open_asr.default_model_dir() == str(tmp_path / "TypeMini" / "models" / "gigaam-v4")


def test_is_downloaded_existing_bytes_and_status(tmp_path):
    dest = tmp_path / "model"
    assert not open_asr.is_downloaded(str(dest))
    assert open_asr.existing_bytes(str(dest)) == 0
    status = open_asr.status(str(dest))
    assert status["id"] == "gigaam_v4"
    assert status["downloaded"] is False
    assert status["bytes"] == open_asr.TOTAL_BYTES

    for spec in open_asr.FILES:
        target = dest.joinpath(*spec["name"].split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "wb") as file:
            file.truncate(spec["bytes"])
    assert open_asr.is_downloaded(str(dest))
    assert open_asr.existing_bytes(str(dest)) == open_asr.TOTAL_BYTES
    assert open_asr.status(str(dest))["downloaded"] is True


def test_existing_bytes_counts_partial_files(tmp_path):
    dest = tmp_path / "model"
    first = open_asr.FILES[0]
    second = open_asr.FILES[1]
    target0 = dest.joinpath(*first["name"].split("/"))
    target0.parent.mkdir(parents=True, exist_ok=True)
    with open(target0, "wb") as file:
        file.truncate(first["bytes"])
    part1 = dest.joinpath(*second["name"].split("/"))
    part1.parent.mkdir(parents=True, exist_ok=True)
    with open(str(part1) + ".part", "wb") as file:
        file.truncate(1000)
    assert open_asr.existing_bytes(str(dest)) == first["bytes"] + 1000
    assert not open_asr.is_downloaded(str(dest))


def test_verify_checks_size_and_sha(tmp_path):
    path = tmp_path / "blob.bin"
    path.write_bytes(b"hello")
    sha = hashlib.sha256(b"hello").hexdigest()
    assert open_asr._verify(str(path), {"bytes": 5, "sha256": sha})
    assert open_asr._verify(str(path), {"bytes": 5, "sha256": None})
    assert not open_asr._verify(str(path), {"bytes": 5, "sha256": "0" * 64})
    assert not open_asr._verify(str(path), {"bytes": 6, "sha256": None})
    assert not open_asr._verify(str(tmp_path / "missing.bin"), {"bytes": 5, "sha256": None})


# --- загрузка с локального HTTP-сервера ---


def test_download_gigaam_success(monkeypatch, tmp_path, make_http_server):
    files = {"model/a.txt": b"alpha", "model/b.bin": b"beta-content"}
    base_url, log = make_http_server({"/model/a.txt": {"data": files["model/a.txt"]}, "/model/b.bin": {"data": files["model/b.bin"]}})
    _patch_small_files(monkeypatch, base_url, files)
    dest = tmp_path / "gigaam-v4"
    progress = []
    result = open_asr.download_gigaam(str(dest), lambda done, total: progress.append((done, total)))
    assert result == str(dest)
    assert dest.joinpath("model", "a.txt").read_bytes() == b"alpha"
    assert dest.joinpath("model", "b.bin").read_bytes() == b"beta-content"
    assert (dest / "stamp.json").is_file()
    assert open_asr.is_downloaded(str(dest))
    assert progress[-1] == (open_asr.TOTAL_BYTES, open_asr.TOTAL_BYTES)
    assert [entry["path"] for entry in log] == ["/model/a.txt", "/model/b.bin"]


def test_download_gigaam_resumes_partial_file(monkeypatch, tmp_path, make_http_server):
    files = {"model/a.txt": b"alpha", "model/b.bin": b"0123456789"}
    base_url, log = make_http_server({"/model/a.txt": {"data": files["model/a.txt"]}, "/model/b.bin": {"data": files["model/b.bin"]}})
    _patch_small_files(monkeypatch, base_url, files)
    dest = tmp_path / "gigaam-v4"
    part = dest / "model" / "b.bin.part"
    part.parent.mkdir(parents=True, exist_ok=True)
    part.write_bytes(b"01234")
    open_asr.download_gigaam(str(dest))
    assert dest.joinpath("model", "b.bin").read_bytes() == b"0123456789"
    assert not part.exists()
    assert log[-1]["range"] == "bytes=5-"


def test_download_gigaam_retries_after_416(monkeypatch, tmp_path, make_http_server):
    files = {"model/a.txt": b"alpha", "model/b.bin": b"0123456789"}
    base_url, log = make_http_server({
        "/model/a.txt": {"data": files["model/a.txt"]},
        "/model/b.bin": {"data": files["model/b.bin"], "reject_range": True},
    })
    _patch_small_files(monkeypatch, base_url, files)
    dest = tmp_path / "gigaam-v4"
    part = dest / "model" / "b.bin.part"
    part.parent.mkdir(parents=True, exist_ok=True)
    part.write_bytes(b"01234")
    open_asr.download_gigaam(str(dest))
    assert dest.joinpath("model", "b.bin").read_bytes() == b"0123456789"
    b_requests = [entry for entry in log if entry["path"] == "/model/b.bin"]
    assert len(b_requests) == 2
    assert b_requests[0]["range"] == "bytes=5-"
    assert b_requests[1]["range"] is None


def test_download_gigaam_overwrites_when_server_ignores_range(monkeypatch, tmp_path, make_http_server):
    files = {"model/a.txt": b"alpha", "model/b.bin": b"0123456789"}
    base_url, _log = make_http_server({
        "/model/a.txt": {"data": files["model/a.txt"]},
        "/model/b.bin": {"handler": lambda _req: (b"0123456789", "application/octet-stream", 200)},
    })
    _patch_small_files(monkeypatch, base_url, files)
    dest = tmp_path / "gigaam-v4"
    part = dest / "model" / "b.bin.part"
    part.parent.mkdir(parents=True, exist_ok=True)
    part.write_bytes(b"01234")
    open_asr.download_gigaam(str(dest))
    assert dest.joinpath("model", "b.bin").read_bytes() == b"0123456789"


def test_download_gigaam_incomplete_raises(monkeypatch, tmp_path, make_http_server):
    files = {"model/a.txt": b"0123456789"}
    base_url, _log = make_http_server({"/model/a.txt": {"data": files["model/a.txt"], "truncate": 3}})
    _patch_small_files(monkeypatch, base_url, files)
    with pytest.raises(RuntimeError, match="загрузка неполная"):
        open_asr.download_gigaam(str(tmp_path / "m"))


def test_download_gigaam_oversized_response_raises(monkeypatch, tmp_path, make_http_server):
    files = {"model/a.txt": b"0123456789"}
    base_url, _log = make_http_server({"/model/a.txt": {"data": files["model/a.txt"], "extra": 5}})
    _patch_small_files(monkeypatch, base_url, files)
    with pytest.raises(RuntimeError, match="больше ожидаемого"):
        open_asr.download_gigaam(str(tmp_path / "m"))


def test_download_gigaam_checksum_mismatch_raises(monkeypatch, tmp_path, make_http_server):
    files = {"model/a.txt": b"0123456789"}
    base_url, _log = make_http_server({"/model/a.txt": {"data": files["model/a.txt"]}})
    _patch_small_files(monkeypatch, base_url, files, wrong_sha_for="model/a.txt")
    dest = tmp_path / "m"
    with pytest.raises(RuntimeError, match="контрольная сумма"):
        open_asr.download_gigaam(str(dest))
    assert not (dest / "model" / "a.txt.part").exists()
    assert not (dest / "model" / "a.txt").exists()


def test_download_gigaam_http_error_raises(monkeypatch, tmp_path, make_http_server):
    files = {"model/missing.bin": b"data"}
    base_url, _log = make_http_server({})
    _patch_small_files(monkeypatch, base_url, files)
    with pytest.raises(RuntimeError, match="HTTP 404"):
        open_asr.download_gigaam(str(tmp_path / "m"))


def test_download_gigaam_cancel_event(monkeypatch, tmp_path, make_http_server):
    files = {"model/a.txt": b"0123456789"}
    base_url, _log = make_http_server({"/model/a.txt": {"data": files["model/a.txt"]}})
    _patch_small_files(monkeypatch, base_url, files)
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(RuntimeError, match="отменена"):
        open_asr.download_gigaam(str(tmp_path / "m"), cancel_event=cancel)


def test_download_gigaam_skips_verified_files(monkeypatch, tmp_path, make_http_server):
    files = {"model/a.txt": b"alpha"}
    base_url, log = make_http_server({"/model/a.txt": {"data": files["model/a.txt"]}})
    _patch_small_files(monkeypatch, base_url, files)
    dest = tmp_path / "m"
    (dest / "model").mkdir(parents=True)
    (dest / "model" / "a.txt").write_bytes(b"alpha")
    open_asr.download_gigaam(str(dest))
    assert log == []


# --- признаки и декодирование ---


def test_mel_filterbank_shape_and_non_negative():
    bank = open_asr.mel_filterbank()
    assert bank.shape == (161, 64)
    assert bank.dtype == np.float32
    assert float(bank.min()) >= 0.0
    assert (bank.sum(axis=1) > 0).sum() == 160


def test_extract_features_silence_and_short_audio():
    bank = open_asr.mel_filterbank()
    short = open_asr.extract_features(np.zeros(100, dtype=np.float32), bank)
    assert short.shape == (0, 64)
    silence = open_asr.extract_features(np.zeros(1600, dtype=np.float32), bank)
    assert silence.shape == (9, 64)
    np.testing.assert_allclose(silence, np.log(open_asr.LOG_FLOOR), rtol=0, atol=1e-4)


def test_extract_features_golden_snapshot():
    bank = open_asr.mel_filterbank()
    timeline = np.arange(8000, dtype=np.float32) / 16000
    audio = (0.3 * np.sin(2 * np.pi * 440 * timeline)).astype(np.float32)
    features = open_asr.extract_features(audio, bank)
    assert features.shape == (49, 64)
    assert features.dtype == np.float32
    np.testing.assert_allclose(
        features[0, :5], [-10.84546, -9.60159, -9.12885, -9.37211, -7.55077], rtol=0, atol=1e-4
    )
    np.testing.assert_allclose(
        features[0, 20:25], [-9.74418, -10.44615, -11.16767, -11.91386, -12.3449], rtol=0, atol=1e-4
    )
    np.testing.assert_allclose(features[-1, 30:33], [-15.38497, -15.61798, -15.9626], rtol=0, atol=1e-4)


def test_decode_logits_skips_blanks_and_control_tokens():
    vocab = ["<unk>", "пр", "ивет", "<blk>", " мир", "<s>"]
    logits = np.full((5, len(vocab)), -10.0, dtype=np.float32)
    for row, index in enumerate([1, 2, 3, 4, 0]):
        logits[row, index] = 10.0
    assert open_asr.decode_logits(logits, vocab) == "привет мир"
    assert open_asr.decode_logits(np.zeros((0, 3), dtype=np.float32), vocab) == ""
    assert open_asr.decode_logits(None, vocab) == ""


# --- нарезка аудио и чтение WAV ---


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
    path = _write_wav(tmp_path / "a.wav", tone)
    samples = open_asr.read_wav_mono16k(path)
    assert samples.shape == (1600,)
    assert abs(float(samples[100]) - float(tone[100])) < 1e-3

    stereo = open_asr.read_wav_mono16k(_write_wav(tmp_path / "st.wav", tone, channels=2))
    assert stereo.shape == (1600,)
    np.testing.assert_allclose(stereo, samples, atol=1e-3)

    eight = open_asr.read_wav_mono16k(_write_wav(tmp_path / "8.wav", tone, width=1))
    assert eight.shape == (1600,)
    assert abs(float(eight[100]) - float(tone[100])) < 0.02

    deep = open_asr.read_wav_mono16k(_write_wav(tmp_path / "24.wav", tone, width=3))
    np.testing.assert_allclose(deep, samples, atol=1e-4)

    wide = open_asr.read_wav_mono16k(_write_wav(tmp_path / "32.wav", tone, width=4))
    np.testing.assert_allclose(wide, samples, atol=1e-4)

    timeline48 = np.arange(4800, dtype=np.float32) / 48000
    tone48 = 0.5 * np.sin(2 * np.pi * 440 * timeline48)
    resampled = open_asr.read_wav_mono16k(_write_wav(tmp_path / "48.wav", tone48, rate=48000))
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


# --- ONNX-движок с подменённым onnxruntime ---


def test_open_asr_engine_transcribe_with_fake_session(monkeypatch, tmp_path):
    vocab = ["<blk>", "прив", "ет"]
    model_dir = _make_fake_model_dir(tmp_path, vocab)
    calls = []

    def provider(feeds):
        calls.append(feeds)
        logits = np.full((2, 1025), -5.0, dtype=np.float32)
        logits[0, 1] = 5.0
        logits[1, 2] = 5.0
        return [logits]

    fake = make_fake_onnxruntime(monkeypatch, provider)
    wav_path = _write_wav(tmp_path / "speech.wav", np.zeros(1600, dtype=np.float32))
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
    model_dir = _make_fake_model_dir(tmp_path, ["a"])
    fake = make_fake_onnxruntime(monkeypatch, lambda feeds: [np.zeros((0, 3), dtype=np.float32)])
    wav_path = _write_wav(tmp_path / "tiny.wav", np.ones(100, dtype=np.float32) * 0.1)
    engine = open_asr.OpenAsrEngine(str(model_dir))
    assert engine.transcribe(wav_path) == ""
    assert fake.sessions[0].feeds is None


def test_open_asr_engine_missing_model_raises(tmp_path):
    engine = open_asr.OpenAsrEngine(str(tmp_path / "empty"))
    wav_path = _write_wav(tmp_path / "speech.wav", np.zeros(1600, dtype=np.float32))
    with pytest.raises(RuntimeError, match="не скачана"):
        engine.transcribe(wav_path)


def test_transcribe_wav_caches_engine_and_unload(monkeypatch, tmp_path):
    model_dir = _make_fake_model_dir(tmp_path, ["<blk>", "ок"])
    calls = []

    def provider(feeds):
        calls.append(int(feeds["audio_signal"].shape[2]))
        logits = np.full((1, 1025), -5.0, dtype=np.float32)
        logits[0, 1] = 5.0
        return [logits]

    make_fake_onnxruntime(monkeypatch, provider)
    wav_path = _write_wav(tmp_path / "speech.wav", np.zeros(1600, dtype=np.float32))
    assert open_asr.transcribe_wav(str(model_dir), wav_path) == "ок"
    assert open_asr.transcribe_wav(str(model_dir), wav_path) == "ок"
    assert len(open_asr._ENGINES) == 1
    assert len(calls) == 2
    open_asr.unload()
    assert open_asr._ENGINES == {}
    assert open_asr.transcribe_wav(str(model_dir), wav_path) == "ок"


def test_open_asr_engine_splits_long_audio(monkeypatch, tmp_path):
    model_dir = _make_fake_model_dir(tmp_path, ["<blk>", "фраза"])
    calls = []

    def provider(feeds):
        calls.append(int(feeds["audio_signal"].shape[2]))
        logits = np.full((1, 1025), -5.0, dtype=np.float32)
        logits[0, 1] = 5.0
        return [logits]

    make_fake_onnxruntime(monkeypatch, provider)
    tone = np.ones(16000, dtype=np.float32) * 0.1
    long_audio = np.concatenate([np.tile(tone, 14), np.zeros(2 * 16000, dtype=np.float32), np.tile(tone, 14)])
    wav_path = _write_wav(tmp_path / "long.wav", long_audio)
    engine = open_asr.OpenAsrEngine(str(model_dir))
    assert engine.transcribe(wav_path) == "фраза фраза"
    assert len(calls) == 2

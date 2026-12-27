# Хелперы тестов открытого движка open_asr: запись WAV, фейковая модель и маленькие файлы.

import hashlib
import wave

import numpy as np

from typemini import open_asr


def write_wav(path, samples, rate=16000, channels=1, width=2):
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


def make_fake_model_dir(tmp_path, vocab_tokens):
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


def patch_small_files(monkeypatch, base_url, files, wrong_sha_for=None):
    specs = []
    for name, data in files.items():
        sha = hashlib.sha256(data).hexdigest()
        if name == wrong_sha_for:
            sha = "0" * 64
        specs.append({"name": name, "url": f"{base_url}/{name}", "bytes": len(data), "sha256": sha})
    monkeypatch.setattr(open_asr, "FILES", specs)
    monkeypatch.setattr(open_asr, "TOTAL_BYTES", sum(len(data) for data in files.values()))
    return specs

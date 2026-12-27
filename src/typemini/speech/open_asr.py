# Открытый ASR-провайдер: GigaAM v4 e2e RNN-T в формате ONNX (лицензия MIT).
# Граф и веса публикуются официально в https://huggingface.co/ai-sage/GigaEdge-Models
# (часть asr, base_model ai-sage/GigaAM-v4) и скачиваются отдельно в папку моделей.
"""Open ASR provider based on GigaAM v4 (ONNX, MIT license).

The official ONNX build of GigaAM v4 e2e RNN-T is published by the GigaAM
authors in the ``ai-sage/GigaEdge-Models`` repository on Hugging Face
(``asr/`` part). This module downloads those files into a local folder and
runs speech recognition with ``onnxruntime`` only — without the Type runtime
or any proprietary binaries.

Model parameters (log-mel filterbank, greedy RNN-T decoding) follow the
reference GigaEdge SDK implementation:
https://github.com/salute-developers/giga-edge-sdk
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import urllib.error
import urllib.request
import wave
from typing import Any, Callable

import numpy as np

HF_BASE = "https://huggingface.co/ai-sage/GigaEdge-Models/resolve/main/asr"
MODEL_ID = "gigaam_v4"
SAMPLE_RATE = 16000
FRAME_SIZE = 320
FRAME_STRIDE = 160
N_FFT = 320
N_MELS = 64
LOG_FLOOR = 1e-9
MAX_CHUNK_SEC = 20.0
MIN_CHUNK_SEC = 15.0
SILENCE_MS = 200
SILENCE_THRESHOLD_DB = -20.0
USER_AGENT = "TypeMini/0.4"

FILES = [
    {
        "name": "model/config.yaml",
        "url": f"{HF_BASE}/model/config.yaml",
        "bytes": 3192,
        "sha256": None,
    },
    {
        "name": "model/model.onnx",
        "url": f"{HF_BASE}/model/model.onnx",
        "bytes": 2629089,
        "sha256": "4050c48fdb3def51c1224c596d341e2ffe17f8272b5bfe95e02fcf5f2fe8b1f0",
    },
    {
        "name": "model/model.weights",
        "url": f"{HF_BASE}/model/model.weights",
        "bytes": 246003972,
        "sha256": "9d2865e83ed56462cfd5cfee75406bead4a613566ae65a1191d4fba26f17f221",
    },
    {
        "name": "model/vocab.txt",
        "url": f"{HF_BASE}/model/vocab.txt",
        "bytes": 5118,
        "sha256": None,
    },
]
TOTAL_BYTES = sum(spec["bytes"] for spec in FILES)

MODEL_SPEC = {
    "id": MODEL_ID,
    "label": "Открытая GigaAM-v4 (MIT)",
    "hint": "распознавание речи",
    "bytes": TOTAL_BYTES,
    "directory": "gigaam-v4",
}

_BLANK_TOKENS = {"<blk>", "<unk>", "<s>", "</s>", "<pad>"}


def default_model_dir() -> str:
    """Return the default folder for the open GigaAM v4 model.

    Returns:
        Path under ``%APPDATA%\\TypeMini\\models``.
    """
    return os.path.join(os.environ.get("APPDATA", ""), "TypeMini", "models", MODEL_SPEC["directory"])


def _file_path(dest_dir: str, spec: dict) -> str:
    return os.path.join(dest_dir, *spec["name"].split("/"))


def _sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        while True:
            chunk = file.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _verify(path: str, spec: dict) -> bool:
    try:
        if os.path.getsize(path) != spec["bytes"]:
            return False
    except OSError:
        return False
    expected = spec.get("sha256")
    if not expected:
        return True
    try:
        return _sha256_file(path) == expected
    except OSError:
        return False


def is_downloaded(dest_dir: str) -> bool:
    """Fast check that all model files exist with the expected sizes.

    Args:
        dest_dir: Model folder.

    Returns:
        True when every file is present and has the expected byte size.
    """
    for spec in FILES:
        try:
            if os.path.getsize(_file_path(dest_dir, spec)) != spec["bytes"]:
                return False
        except OSError:
            return False
    return True


def _safe_size(path: str) -> int:
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def existing_bytes(dest_dir: str) -> int:
    """Count bytes already present in the model folder (including partial files).

    Args:
        dest_dir: Model folder.

    Returns:
        Number of already downloaded bytes, capped by the total model size.
    """
    total = 0
    for spec in FILES:
        target = _file_path(dest_dir, spec)
        target_size = _safe_size(target)
        if target_size == spec["bytes"]:
            total += spec["bytes"]
            continue
        part_size = _safe_size(target + ".part")
        total += min(max(target_size, part_size), spec["bytes"])
    return min(total, TOTAL_BYTES)


def status(dest_dir: str) -> dict:
    """Describe the open model state for the models dialog.

    Args:
        dest_dir: Model folder.

    Returns:
        Status dictionary in the same shape as ``model_manager.model_status``.
    """
    return {
        "id": MODEL_ID,
        "label": MODEL_SPEC["label"],
        "hint": MODEL_SPEC["hint"],
        "bytes": TOTAL_BYTES,
        "downloaded": is_downloaded(dest_dir),
        "existing_bytes": existing_bytes(dest_dir),
        "path": _file_path(dest_dir, FILES[2]),
        "url": "https://huggingface.co/ai-sage/GigaEdge-Models",
    }


def _download_file(
    spec: dict,
    target: str,
    base_done: int,
    total: int,
    progress: Callable[[int, int], None] | None,
    cancel_event: Any,
) -> None:
    """Download one file with resume support and SHA-256 verification."""
    os.makedirs(os.path.dirname(target), exist_ok=True)
    part = target + ".part"
    size = spec["bytes"]
    existing = os.path.getsize(part) if os.path.exists(part) else 0
    if existing > size:
        try:
            os.remove(part)
        except OSError:
            pass
        existing = 0
    headers = {"User-Agent": USER_AGENT}
    if existing:
        headers["Range"] = f"bytes={existing}-"
    url = spec["url"]
    try:
        response = urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60)
    except urllib.error.HTTPError as error:
        code = error.code
        try:
            error.close()
        except Exception:
            pass
        if existing and code == 416:
            try:
                os.remove(part)
            except OSError:
                pass
            existing = 0
            try:
                response = urllib.request.urlopen(
                    urllib.request.Request(url, headers={"User-Agent": USER_AGENT}), timeout=60
                )
            except urllib.error.HTTPError as retry_error:
                retry_code = retry_error.code
                try:
                    retry_error.close()
                except Exception:
                    pass
                raise RuntimeError(f"сервер модели ответил HTTP {retry_code}") from retry_error
            except (urllib.error.URLError, OSError) as net_error:
                raise RuntimeError("не удалось скачать модель: " + str(net_error)) from net_error
        else:
            raise RuntimeError(f"сервер модели ответил HTTP {code}") from error
    except (urllib.error.URLError, OSError) as error:
        raise RuntimeError("не удалось скачать модель: " + str(error)) from error

    hasher = hashlib.sha256()
    try:
        if existing and getattr(response, "status", 0) == 206:
            with open(part, "rb") as old:
                while True:
                    chunk = old.read(1024 * 1024)
                    if not chunk:
                        break
                    hasher.update(chunk)
            downloaded = existing
            mode = "ab"
        else:
            downloaded = 0
            mode = "wb"
        if progress:
            progress(base_done + downloaded, total)
        with open(part, mode) as file:
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    raise RuntimeError("загрузка отменена")
                try:
                    chunk = response.read(1024 * 1024)
                except OSError as read_error:
                    raise RuntimeError("не удалось скачать модель: " + str(read_error)) from read_error
                if not chunk:
                    break
                file.write(chunk)
                hasher.update(chunk)
                downloaded += len(chunk)
                if downloaded > size:
                    raise RuntimeError("сервер прислал файл больше ожидаемого")
                if progress:
                    progress(base_done + downloaded, total)
    finally:
        try:
            response.close()
        except Exception:
            pass

    if downloaded != size:
        raise RuntimeError(f"загрузка неполная: {downloaded}/{size} байт")
    expected = spec.get("sha256")
    if expected and hasher.hexdigest() != expected:
        try:
            os.remove(part)
        except OSError:
            pass
        raise RuntimeError("контрольная сумма модели не совпала")
    os.replace(part, target)


def download_gigaam(
    dest_dir: str,
    progress: Callable[[int, int], None] | None = None,
    cancel_event: Any = None,
) -> str:
    """Download the open GigaAM v4 ONNX model from Hugging Face.

    Args:
        dest_dir: Target model folder.
        progress: Optional callback ``progress(done_bytes, total_bytes)``.
        cancel_event: Optional ``threading.Event`` to cancel the download.

    Returns:
        The model folder.

    Raises:
        RuntimeError: On HTTP errors, incomplete downloads, or checksum mismatch.
    """
    os.makedirs(dest_dir, exist_ok=True)
    done_base = 0
    for spec in FILES:
        target = _file_path(dest_dir, spec)
        if _verify(target, spec):
            done_base += spec["bytes"]
            if progress:
                progress(done_base, TOTAL_BYTES)
            continue
        _download_file(spec, target, done_base, TOTAL_BYTES, progress, cancel_event)
        done_base += spec["bytes"]
    stamp = {
        "model": MODEL_ID,
        "source": "https://huggingface.co/ai-sage/GigaEdge-Models",
    }
    try:
        with open(os.path.join(dest_dir, "stamp.json"), "w", encoding="utf-8") as file:
            json.dump(stamp, file, indent=2)
    except OSError:
        pass
    if progress:
        progress(TOTAL_BYTES, TOTAL_BYTES)
    return dest_dir


def _resample_linear(data: np.ndarray, rate: int) -> np.ndarray:
    """Resample mono audio to 16 kHz with linear interpolation."""
    if rate == SAMPLE_RATE or len(data) == 0:
        return data.astype(np.float32, copy=False)
    out_len = max(1, int(round(len(data) * SAMPLE_RATE / rate)))
    position = np.linspace(0.0, len(data) - 1, out_len, dtype=np.float64)
    index0 = np.floor(position).astype(np.int64)
    index1 = np.minimum(index0 + 1, len(data) - 1)
    fraction = (position - index0).astype(np.float32)
    return (data[index0] * (1.0 - fraction) + data[index1] * fraction).astype(np.float32)


def read_wav_mono16k(path: str) -> np.ndarray:
    """Read an uncompressed PCM WAV file as mono float32 audio at 16 kHz.

    Args:
        path: Path to the WAV file.

    Returns:
        Mono audio samples in the range [-1, 1].

    Raises:
        RuntimeError: If the WAV format is unsupported.
    """
    try:
        with wave.open(path, "rb") as wav:
            channels = wav.getnchannels()
            width = wav.getsampwidth()
            rate = wav.getframerate()
            frames = wav.getnframes()
            if wav.getcomptype() != "NONE":
                raise RuntimeError("нужен несжатый PCM WAV")
            raw = wav.readframes(frames)
    except RuntimeError:
        raise
    except (wave.Error, EOFError, OSError) as error:
        raise RuntimeError("не удалось прочитать WAV: " + str(error)) from error
    if width == 1:
        data = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    elif width == 2:
        data = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif width == 3:
        packed = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        values = packed[:, 0] | (packed[:, 1] << 8) | (packed[:, 2] << 16)
        values = np.where(values >= 0x800000, values - 0x1000000, values)
        data = values.astype(np.float32) / 8388608.0
    elif width == 4:
        data = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
    else:
        raise RuntimeError("неподдерживаемая разрядность WAV")
    if channels > 1:
        data = data.reshape(-1, channels).mean(axis=1)
    data = _resample_linear(data, rate)
    return np.ascontiguousarray(data, dtype=np.float32)


def _hz_to_htk_mel(freq: np.ndarray | float) -> np.ndarray | float:
    return 2595.0 * np.log10(1.0 + np.asarray(freq) / 700.0)


def _htk_mel_to_hz(mel: np.ndarray | float) -> np.ndarray | float:
    return 700.0 * (10.0 ** (np.asarray(mel) / 2595.0) - 1.0)


def mel_filterbank() -> np.ndarray:
    """Build the 64-channel HTK mel filterbank used by GigaAM v4.

    Returns:
        Array of shape ``(N_FFT // 2 + 1, N_MELS)``.
    """
    freqs = np.linspace(0.0, SAMPLE_RATE / 2.0, N_FFT // 2 + 1)
    mels = np.linspace(
        float(_hz_to_htk_mel(0.0)),
        float(_hz_to_htk_mel(SAMPLE_RATE / 2.0)),
        N_MELS + 2,
    )
    hz = _htk_mel_to_hz(mels)
    bank = np.zeros((N_FFT // 2 + 1, N_MELS), dtype=np.float32)
    for index in range(N_MELS):
        lower = (freqs - hz[index]) / (hz[index + 1] - hz[index])
        upper = (hz[index + 2] - freqs) / (hz[index + 2] - hz[index + 1])
        bank[:, index] = np.maximum(np.minimum(upper, lower), 0.0)
    return bank


def extract_features(audio: np.ndarray, bank: np.ndarray) -> np.ndarray:
    """Compute log-mel features for a 16 kHz mono chunk.

    Args:
        audio: Float32 mono samples at 16 kHz.
        bank: Mel filterbank from :func:`mel_filterbank`.

    Returns:
        Array of shape ``(frames, N_MELS)`` or ``(0, N_MELS)`` for short audio.
    """
    if len(audio) < FRAME_SIZE:
        return np.zeros((0, N_MELS), dtype=np.float32)
    frame_count = 1 + (len(audio) - FRAME_SIZE) // FRAME_STRIDE
    starts = FRAME_STRIDE * np.arange(frame_count)
    index = starts[:, None] + np.arange(FRAME_SIZE)[None, :]
    frames = audio[index].astype(np.float32)
    window = (0.5 * (1.0 - np.cos(2.0 * np.pi * np.arange(FRAME_SIZE) / FRAME_SIZE))).astype(np.float32)
    frames *= window[None, :]
    spectrum = np.abs(np.fft.rfft(frames, n=N_FFT, axis=1)).astype(np.float32)
    mel = (spectrum * spectrum) @ bank
    return np.log(np.maximum(mel, LOG_FLOOR)).astype(np.float32)


def _find_silence_split(audio: np.ndarray, lower: int, upper: int) -> int | None:
    """Find the middle of a >= 200 ms pause quieter than -20 dBFS in [lower, upper)."""
    hop = SAMPLE_RATE // 100
    run_needed = SILENCE_MS // 10
    position = lower
    run_start = None
    run = 0
    while position + hop <= upper:
        frame = audio[position : position + hop]
        rms = float(np.sqrt(np.mean(frame * frame))) if len(frame) else 0.0
        db = 20.0 * np.log10(rms) if rms > 0 else -120.0
        if db < SILENCE_THRESHOLD_DB:
            if run == 0:
                run_start = position
            run += 1
            if run >= run_needed:
                return run_start + (run * hop) // 2
        else:
            run = 0
            run_start = None
        position += hop
    return None


def split_chunks(audio: np.ndarray) -> list[np.ndarray]:
    """Split long audio into 15–20 s chunks, preferring pauses.

    Args:
        audio: Mono float32 samples at 16 kHz.

    Returns:
        List of audio chunks.
    """
    max_len = int(MAX_CHUNK_SEC * SAMPLE_RATE)
    if len(audio) <= max_len:
        return [audio]
    min_len = int(MIN_CHUNK_SEC * SAMPLE_RATE)
    chunks: list[np.ndarray] = []
    start = 0
    while len(audio) - start > max_len:
        lower = start + min_len
        upper = start + max_len
        split = _find_silence_split(audio, lower, upper)
        if split is None:
            split = upper
        split = max(start + 1, min(split, upper))
        chunks.append(audio[start:split])
        start = split
    chunks.append(audio[start:])
    return chunks


def decode_logits(logits: np.ndarray, vocab: list[str]) -> str:
    """Greedy-decode RNN-T logits into text.

    Args:
        logits: Array of shape ``(steps, vocab_size)``.
        vocab: Token dictionary with one token per line.

    Returns:
        Recognized text.
    """
    if logits is None or logits.size == 0:
        return ""
    ids = logits.argmax(axis=1)
    parts: list[str] = []
    for raw_id in ids:
        token_id = int(raw_id)
        if 0 <= token_id < len(vocab):
            token = vocab[token_id]
            if token not in _BLANK_TOKENS:
                parts.append(token)
    return "".join(parts).strip()


class OpenAsrEngine:
    """Lazy ONNX Runtime engine for the open GigaAM v4 model.

    Attributes:
        model_dir: Folder containing ``model/model.onnx``, ``model/model.weights``
            and ``model/vocab.txt``.
    """

    def __init__(self, model_dir: str) -> None:
        self.model_dir = model_dir
        self._session = None
        self._vocab: list[str] | None = None
        self._bank: np.ndarray | None = None
        self._lock = threading.Lock()

    def _load(self) -> None:
        if self._session is not None:
            return
        if not is_downloaded(self.model_dir):
            raise RuntimeError("модель GigaAM-v4 не скачана: " + self.model_dir)
        import onnxruntime as ort

        options = ort.SessionOptions()
        options.log_severity_level = 3
        session = ort.InferenceSession(
            _file_path(self.model_dir, FILES[1]),
            sess_options=options,
            providers=["CPUExecutionProvider"],
        )
        with open(_file_path(self.model_dir, FILES[3]), "r", encoding="utf-8") as file:
            vocab = file.read().splitlines()
        bank = mel_filterbank()
        # Поля становятся видимыми только после успешной загрузки всех частей модели.
        self._session = session
        self._vocab = vocab
        self._bank = bank

    def transcribe_chunk(self, audio: np.ndarray) -> str:
        """Transcribe one audio chunk (up to ~20 s).

        Args:
            audio: Mono 16 kHz float32 samples.

        Returns:
            Recognized text for the chunk.
        """
        with self._lock:
            self._load()
            features = extract_features(audio, self._bank)
            if features.shape[0] == 0:
                return ""
            signal = np.ascontiguousarray(features.T[None, :, :], dtype=np.float32)
            length = np.array([features.shape[0]], dtype=np.int64)
            logits = self._session.run(None, {"audio_signal": signal, "length": length})[0]
            return decode_logits(logits, self._vocab)

    def transcribe(self, wav_path: str) -> str:
        """Transcribe a WAV file, splitting long recordings at pauses.

        Args:
            wav_path: Path to a PCM WAV file.

        Returns:
            Recognized text.
        """
        audio = read_wav_mono16k(wav_path)
        parts: list[str] = []
        for chunk in split_chunks(audio):
            text = self.transcribe_chunk(chunk)
            if text:
                parts.append(text)
        return " ".join(parts)

    def close(self) -> None:
        """Release the ONNX session and cached arrays."""
        with self._lock:
            self._session = None
            self._vocab = None
            self._bank = None


_ENGINE_LOCK = threading.Lock()
_ENGINES: dict[str, OpenAsrEngine] = {}


def transcribe_wav(model_dir: str, wav_path: str) -> str:
    """Transcribe a WAV file using a cached engine for ``model_dir``.

    Args:
        model_dir: Folder with the downloaded GigaAM v4 files.
        wav_path: Path to the WAV file.

    Returns:
        Recognized text.
    """
    key = os.path.normcase(os.path.abspath(model_dir))
    with _ENGINE_LOCK:
        engine = _ENGINES.get(key)
        if engine is None:
            engine = OpenAsrEngine(model_dir)
            _ENGINES[key] = engine
    return engine.transcribe(wav_path)


def unload() -> None:
    """Release all cached ONNX sessions and free model memory."""
    with _ENGINE_LOCK:
        engines = list(_ENGINES.values())
        _ENGINES.clear()
    for engine in engines:
        engine.close()

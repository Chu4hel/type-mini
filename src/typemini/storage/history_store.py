# Локальная история диктовок, экспорт, заметки-файлы и сохранение аудио.
import json
import os
import time
import uuid
import wave
from typing import Any, Dict, List, Optional

APP_DIR = os.path.join(os.environ.get("APPDATA", ""), "TypeMini")
HISTORY_FILE = os.path.join(APP_DIR, "history.jsonl")
DEFAULT_AUDIO_DIR = os.path.join(APP_DIR, "audio")
DEFAULT_NOTES_DIR = os.path.join(APP_DIR, "notes")


def _ensure_dir(path: str) -> None:
    os.makedirs(path, exist_ok=True)


def _entry_timestamp(entry: Dict[str, Any]) -> float:
    """Возвращает timestamp записи как число; некорректное значение заменяется нулём."""
    value = entry.get("timestamp", 0)
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def add_entry(
    text: str,
    asr_text: str = "",
    source: str = "mic",
    audio_path: str = "",
    duration_sec: float = 0,
) -> Dict[str, Any]:
    """Добавляет новую запись в локальную историю диктовок.

    Args:
        text: Итоговый текст записи.
        asr_text: Исходный распознанный текст.
        source: Источник диктовки (например, «mic»).
        audio_path: Путь к сохранённому аудиофайлу.
        duration_sec: Длительность записи в секундах.

    Returns:
        Созданную запись в виде словаря.
    """
    entry = {
        "id": uuid.uuid4().hex,
        "timestamp": time.time(),
        "text": text,
        "asr_text": asr_text,
        "source": source,
        "audio_path": audio_path,
        "duration_sec": round(float(duration_sec), 2),
    }
    _ensure_dir(APP_DIR)
    prefix = ""
    try:
        if os.path.getsize(HISTORY_FILE) > 0:
            with open(HISTORY_FILE, "rb") as existing:
                existing.seek(-1, os.SEEK_END)
                if existing.read(1) != b"\n":
                    prefix = "\n"
    except OSError:
        prefix = ""
    with open(HISTORY_FILE, "a", encoding="utf-8") as file:
        file.write(prefix + json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def load_history(limit: Optional[int] = 1000) -> List[Dict[str, Any]]:
    """Загружает записи истории в порядке убывания времени.

    Args:
        limit: Максимальное количество возвращаемых записей (None — без ограничения).

    Returns:
        Список записей истории.
    """
    if not os.path.exists(HISTORY_FILE):
        return []
    entries = []
    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as file:
            for line in file:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                    if isinstance(entry, dict) and entry.get("text") is not None:
                        entries.append(entry)
                except ValueError:
                    continue
    except (OSError, UnicodeDecodeError):
        return []
    entries.sort(key=_entry_timestamp, reverse=True)
    return entries[:limit] if limit is not None else entries


def search_history(query: Optional[str], limit: int = 500) -> List[Dict[str, Any]]:
    """Ищет записи истории по тексту и распознанному тексту.

    Args:
        query: Поисковая строка.
        limit: Максимальное количество возвращаемых записей.

    Returns:
        Список найденных записей истории.
    """
    query = (query or "").strip().lower()
    entries = load_history(limit=None)
    if not query:
        return entries[:limit]
    return [
        entry for entry in entries
        if query in str(entry.get("text", "")).lower()
        or query in str(entry.get("asr_text", "")).lower()
    ][:limit]


def clear_history() -> None:
    """Удаляет файл истории диктовок, если он существует."""
    try:
        if os.path.exists(HISTORY_FILE):
            os.remove(HISTORY_FILE)
    except OSError:
        pass


def format_entry_time(entry: Dict[str, Any]) -> str:
    """Форматирует время записи в читаемую строку.

    Args:
        entry: Запись истории.

    Returns:
        Строка с датой и временем записи.
    """
    try:
        return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(_entry_timestamp(entry)))
    except (OSError, OverflowError, ValueError):
        return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(0))


def format_entry(entry: Dict[str, Any]) -> str:
    """Форматирует запись истории в текстовый вид.

    Args:
        entry: Запись истории.

    Returns:
        Отформатированный текст записи.
    """
    header = f"[{format_entry_time(entry)}] ({entry.get('source', 'mic')})"
    text = str(entry.get("text", ""))
    asr = str(entry.get("asr_text", ""))
    if asr and asr != text:
        return f"{header}\n{text}\n\nРаспознано: {asr}\n"
    return f"{header}\n{text}\n"


def export_entries(entries: List[Dict[str, Any]], path: str) -> None:
    """Экспортирует записи истории в текстовый файл.

    Args:
        entries: Список записей истории.
        path: Путь к файлу для экспорта.
    """
    with open(path, "w", encoding="utf-8") as file:
        for entry in entries:
            file.write(format_entry(entry) + "\n")


def save_audio_pcm(pcm: bytes, audio_dir: Optional[str] = None, prefix: str = "Type") -> str:
    """Сохраняет PCM-аудио в WAV-файл.

    Args:
        pcm: Сырые PCM-данные.
        audio_dir: Каталог для сохранения (по умолчанию стандартный).
        prefix: Префикс имени файла.

    Returns:
        Путь к сохранённому WAV-файлу.
    """
    directory = audio_dir or DEFAULT_AUDIO_DIR
    _ensure_dir(directory)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    path = os.path.join(directory, f"{prefix}-{stamp}.wav")
    suffix = 1
    while os.path.exists(path):
        suffix += 1
        path = os.path.join(directory, f"{prefix}-{stamp}-{suffix}.wav")
    with wave.open(path, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(pcm)
    return path


def note_file_path(entry: Dict[str, Any], notes_dir: Optional[str] = None) -> str:
    """Возвращает путь к файлу заметки для записи истории.

    Args:
        entry: Запись истории.
        notes_dir: Каталог для заметок (по умолчанию стандартный).

    Returns:
        Путь к файлу заметки.
    """
    directory = notes_dir or DEFAULT_NOTES_DIR
    timestamp = _entry_timestamp(entry) or time.time()
    day = time.strftime("%Y-%m-%d", time.localtime(timestamp))
    stamp = time.strftime("%H-%M-%S", time.localtime(timestamp))
    entry_id = "".join(ch for ch in str(entry.get("id") or "") if ch.isalnum())[:8]
    suffix = f"-{entry_id}" if entry_id else ""
    return os.path.join(directory, day, f"Type-{stamp}{suffix}.txt")


def save_note_file(entry: Dict[str, Any], notes_dir: Optional[str] = None) -> str:
    """Сохраняет запись истории в файл заметки.

    Args:
        entry: Запись истории.
        notes_dir: Каталог для заметок (по умолчанию стандартный).

    Returns:
        Путь к сохранённому файлу заметки.
    """
    path = note_file_path(entry, notes_dir)
    _ensure_dir(os.path.dirname(path))
    with open(path, "w", encoding="utf-8") as file:
        file.write(format_entry(entry))
    return path


def rebuild_note_files(entries: List[Dict[str, Any]], notes_dir: Optional[str] = None) -> List[str]:
    """Пересоздаёт файлы заметок для списка записей истории.

    Args:
        entries: Список записей истории.
        notes_dir: Каталог для заметок (по умолчанию стандартный).

    Returns:
        Список путей к успешно сохранённым файлам заметок.
    """
    saved = []
    for entry in entries:
        try:
            saved.append(save_note_file(entry, notes_dir))
        except OSError:
            continue
    return saved


def remove_entry(entry_id: str) -> None:
    """Удаляет запись из истории по её идентификатору.

    Args:
        entry_id: Идентификатор удаляемой записи.
    """
    entries = load_history(limit=None)
    kept = [entry for entry in entries if entry.get("id") != entry_id]
    _ensure_dir(APP_DIR)
    temp = HISTORY_FILE + ".tmp"
    try:
        with open(temp, "w", encoding="utf-8") as file:
            for entry in kept:
                file.write(json.dumps(entry, ensure_ascii=False) + "\n")
        os.replace(temp, HISTORY_FILE)
    except OSError:
        try:
            if os.path.exists(temp):
                os.remove(temp)
        except OSError:
            pass
        raise

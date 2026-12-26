# Локальная история диктовок, экспорт, заметки-файлы и сохранение аудио.
import json
import os
import time
import uuid
import wave

APP_DIR = os.path.join(os.environ.get("APPDATA", ""), "TypeMini")
HISTORY_FILE = os.path.join(APP_DIR, "history.jsonl")
DEFAULT_AUDIO_DIR = os.path.join(APP_DIR, "audio")
DEFAULT_NOTES_DIR = os.path.join(APP_DIR, "notes")


def _ensure_dir(path):
    os.makedirs(path, exist_ok=True)


def add_entry(text, asr_text="", source="mic", audio_path="", duration_sec=0):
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
    with open(HISTORY_FILE, "a", encoding="utf-8") as file:
        file.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def load_history(limit=1000):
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
    except OSError:
        return []
    entries.sort(key=lambda item: item.get("timestamp", 0), reverse=True)
    return entries[:limit]


def search_history(query, limit=500):
    query = (query or "").strip().lower()
    entries = load_history(limit=5000)
    if not query:
        return entries[:limit]
    return [
        entry for entry in entries
        if query in str(entry.get("text", "")).lower()
        or query in str(entry.get("asr_text", "")).lower()
    ][:limit]


def clear_history():
    try:
        if os.path.exists(HISTORY_FILE):
            os.remove(HISTORY_FILE)
    except OSError:
        pass


def format_entry_time(entry):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(entry.get("timestamp", 0)))


def format_entry(entry):
    header = f"[{format_entry_time(entry)}] ({entry.get('source', 'mic')})"
    text = str(entry.get("text", ""))
    asr = str(entry.get("asr_text", ""))
    if asr and asr != text:
        return f"{header}\n{text}\n\nРаспознано: {asr}\n"
    return f"{header}\n{text}\n"


def export_entries(entries, path):
    with open(path, "w", encoding="utf-8") as file:
        for entry in entries:
            file.write(format_entry(entry) + "\n")


def save_audio_pcm(pcm, audio_dir=None, prefix="Type"):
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


def note_file_path(entry, notes_dir=None):
    directory = notes_dir or DEFAULT_NOTES_DIR
    day = time.strftime("%Y-%m-%d", time.localtime(entry.get("timestamp", time.time())))
    stamp = time.strftime("%H-%M-%S", time.localtime(entry.get("timestamp", time.time())))
    return os.path.join(directory, day, f"Type-{stamp}.txt")


def save_note_file(entry, notes_dir=None):
    path = note_file_path(entry, notes_dir)
    _ensure_dir(os.path.dirname(path))
    with open(path, "w", encoding="utf-8") as file:
        file.write(format_entry(entry))
    return path


def rebuild_note_files(entries, notes_dir=None):
    saved = []
    for entry in entries:
        try:
            saved.append(save_note_file(entry, notes_dir))
        except OSError:
            continue
    return saved


def remove_entry(entry_id):
    entries = load_history(limit=100000)
    kept = [entry for entry in entries if entry.get("id") != entry_id]
    _ensure_dir(APP_DIR)
    with open(HISTORY_FILE, "w", encoding="utf-8") as file:
        for entry in kept:
            file.write(json.dumps(entry, ensure_ascii=False) + "\n")

import json
import os
import wave

from typemini import history_store


def test_add_and_load_history_sorted_and_limited():
    first = history_store.add_entry("первый", asr_text="первый", source="mic", duration_sec=1.234)
    second = history_store.add_entry("второй", source="meeting")
    third = history_store.add_entry("третий", source="wav")
    assert first["duration_sec"] == 1.23
    entries = history_store.load_history()
    assert [entry["id"] for entry in entries] == [third["id"], second["id"], first["id"]]
    assert len(history_store.load_history(limit=2)) == 2
    assert history_store.load_history(limit=0) == []


def test_load_history_tolerates_bad_lines_and_missing_file():
    assert history_store.load_history() == []
    os.makedirs(history_store.APP_DIR, exist_ok=True)
    with open(history_store.HISTORY_FILE, "w", encoding="utf-8") as file:
        file.write("not json\n")
        file.write("\n")
        file.write(json.dumps({"text": "ok", "timestamp": 1}) + "\n")
        file.write(json.dumps(["list"]) + "\n")
        file.write(json.dumps({"no_text": True}) + "\n")
    entries = history_store.load_history()
    assert [entry["text"] for entry in entries] == ["ok"]


def test_load_history_when_file_is_unreadable():
    os.makedirs(history_store.HISTORY_FILE, exist_ok=True)
    assert history_store.load_history() == []


def test_search_history():
    history_store.add_entry("Рецепт борща", asr_text="рецепт борща", source="mic")
    history_store.add_entry("Проверка микрофона", source="mic")
    assert len(history_store.search_history("")) == 2
    assert len(history_store.search_history(None)) == 2
    assert [entry["text"] for entry in history_store.search_history("БОРЩ")] == ["Рецепт борща"]
    assert [entry["text"] for entry in history_store.search_history("рецепт")] == ["Рецепт борща"]
    assert history_store.search_history("нет такого") == []


def test_clear_history():
    history_store.clear_history()
    history_store.add_entry("раз", source="mic")
    history_store.clear_history()
    assert history_store.load_history() == []


def test_format_entry_time_and_entry():
    entry = {"timestamp": 1700000000, "source": "mic", "text": "готовый текст", "asr_text": "сырой"}
    formatted = history_store.format_entry(entry)
    assert formatted.startswith("[")
    assert "(mic)" in formatted
    assert "готовый текст" in formatted
    assert "Распознано: сырой" in formatted
    same = dict(entry, asr_text="готовый текст")
    assert "Распознано:" not in history_store.format_entry(same)
    assert history_store.format_entry_time(entry) == history_store.format_entry_time(entry)


def test_export_entries(tmp_path):
    entries = [
        {"timestamp": 1700000000, "source": "mic", "text": "один"},
        {"timestamp": 1700000001, "source": "wav", "text": "два"},
    ]
    target = tmp_path / "export.txt"
    history_store.export_entries(entries, str(target))
    text = target.read_text(encoding="utf-8")
    assert "один" in text and "два" in text


def test_save_audio_pcm_creates_unique_wav(monkeypatch, tmp_path):
    monkeypatch.setattr(history_store.time, "strftime", lambda fmt, *a: "20260101-120000")
    pcm = b"\x00\x01" * 1600
    first = history_store.save_audio_pcm(pcm, str(tmp_path))
    second = history_store.save_audio_pcm(pcm, str(tmp_path))
    assert first != second
    assert first.endswith("Type-20260101-120000.wav")
    assert second.endswith("Type-20260101-120000-2.wav")
    with wave.open(first, "rb") as wav:
        assert wav.getnchannels() == 1
        assert wav.getsampwidth() == 2
        assert wav.getframerate() == 16000
        assert wav.getnframes() == 1600
        assert wav.readframes(1600) == pcm


def test_note_files(tmp_path):
    entry = {"id": "1", "timestamp": 1700000000, "source": "mic", "text": "заметка"}
    path = history_store.note_file_path(entry, str(tmp_path))
    assert path.startswith(str(tmp_path))
    assert path.endswith(".txt")
    saved = history_store.save_note_file(entry, str(tmp_path))
    assert os.path.isfile(saved)
    assert "заметка" in open(saved, encoding="utf-8").read()
    saved_many = history_store.rebuild_note_files([entry, {"id": "2", "timestamp": 1700000001, "text": "две"}], str(tmp_path))
    assert len(saved_many) == 2


def test_rebuild_note_files_skips_errors(tmp_path, monkeypatch):
    calls = {"count": 0}

    def fake_save(entry, notes_dir=None):
        calls["count"] += 1
        if calls["count"] == 1:
            raise OSError("boom")
        return "ok.txt"

    monkeypatch.setattr(history_store, "save_note_file", fake_save)
    assert history_store.rebuild_note_files([{"text": "a"}, {"text": "b"}], str(tmp_path)) == ["ok.txt"]


def test_remove_entry():
    first = history_store.add_entry("первый", source="mic")
    second = history_store.add_entry("второй", source="mic")
    history_store.remove_entry(first["id"])
    remaining = history_store.load_history()
    assert [entry["id"] for entry in remaining] == [second["id"]]
    history_store.remove_entry(second["id"])
    assert history_store.load_history() == []

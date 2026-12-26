import json
import os

from typemini import vocab_store


def test_load_vocab_defaults_and_roundtrip():
    data = vocab_store.load_vocab()
    assert data == {"words": [], "replacements": [], "use_replacements": True, "fuzzy_words": False}

    vocab_store.save_vocab({
        "words": ["  GigaType ", "", "  "],
        "replacements": [
            {"from": " гига тайп ", "to": " GigaType "},
            {"from": "   ", "to": "x"},
        ],
        "use_replacements": False,
        "fuzzy_words": True,
    })
    loaded = vocab_store.load_vocab()
    assert loaded["words"] == ["GigaType"]
    assert loaded["replacements"] == [{"from": "гига тайп", "to": "GigaType"}]
    assert loaded["use_replacements"] is False
    assert loaded["fuzzy_words"] is True


def test_load_vocab_ignores_corrupt_file():
    os.makedirs(vocab_store.APP_DIR, exist_ok=True)
    with open(vocab_store.VOCAB_FILE, "w", encoding="utf-8") as file:
        file.write("{not json")
    assert vocab_store.load_vocab()["words"] == []
    with open(vocab_store.VOCAB_FILE, "w", encoding="utf-8") as file:
        json.dump({"words": "nope", "replacements": "nope"}, file)
    loaded = vocab_store.load_vocab()
    assert loaded["words"] == []
    assert loaded["replacements"] == []
    assert loaded["use_replacements"] is True


def test_apply_corrections_replacement_and_case():
    data = {"replacements": [{"from": "гига тайп", "to": "GigaType"}], "use_replacements": True, "words": [], "fuzzy_words": False}
    assert vocab_store.apply_corrections("гига тайп — это приложение", data) == "GigaType — это приложение"
    assert vocab_store.apply_corrections("ГИГА ТАЙП работает", data) == "GIGATYPE работает"
    assert vocab_store.apply_corrections("Гига тайп работает", data) == "GigaType работает"
    assert vocab_store.apply_corrections("гига тайпчик", data) == "гига тайпчик"


def test_apply_corrections_respects_word_boundaries_and_switch():
    data = {"replacements": [{"from": "кот", "to": "код"}], "use_replacements": True, "words": [], "fuzzy_words": False}
    assert vocab_store.apply_corrections("кот и котик", data) == "код и котик"
    data["use_replacements"] = False
    assert vocab_store.apply_corrections("кот", data) == "кот"
    data["use_replacements"] = True
    data["replacements"] = [{"from": "", "to": "x"}, {"from": " ", "to": "y"}]
    assert vocab_store.apply_corrections("кот", data) == "кот"


def test_apply_corrections_non_alnum_source():
    data = {"replacements": [{"from": "т.д.", "to": "т. д."}], "use_replacements": True, "words": [], "fuzzy_words": False}
    assert vocab_store.apply_corrections("и т.д. далее", data) == "и т. д. далее"


def test_apply_corrections_fuzzy_words():
    data = {"words": ["нейросеть"], "replacements": [], "use_replacements": True, "fuzzy_words": True}
    assert vocab_store.apply_corrections("нейросети работают", data) == "нейросеть работают"
    assert vocab_store.apply_corrections("Нейросети работают", data) == "Нейросеть работают"
    assert vocab_store.apply_corrections("нейросеть работает", data) == "нейросеть работает"
    assert vocab_store.apply_corrections("совсем другое слово", data) == "совсем другое слово"
    data["fuzzy_words"] = False
    assert vocab_store.apply_corrections("нейросети", data) == "нейросети"


def test_apply_corrections_fuzzy_skips_short_and_distant_words():
    data = {"words": ["ааа", "нейросеть"], "replacements": [], "use_replacements": True, "fuzzy_words": True}
    assert vocab_store.apply_corrections("он и дом", data) == "он и дом"
    assert vocab_store.apply_corrections("абв", data) == "абв"


def test_apply_corrections_handles_empty_and_non_string():
    data = {"replacements": [{"from": "а", "to": "б"}], "use_replacements": True, "words": [], "fuzzy_words": False}
    assert vocab_store.apply_corrections("", data) == ""
    assert vocab_store.apply_corrections(None, data) is None
    assert vocab_store.apply_corrections(42, data) == 42

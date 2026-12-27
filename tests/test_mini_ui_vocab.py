from typemini import vocab_store
from mini_ui_helpers import settings


def test_apply_vocab_and_save_error(app_factory, monkeypatch):
    app, root, messages = app_factory(settings())
    app.vocab = {
        "words": [],
        "replacements": [{"from": "гига", "to": "Giga"}],
        "use_replacements": True,
        "fuzzy_words": False,
    }
    assert app.apply_vocab("гига") == "Giga"

    def broken(data):
        raise OSError("disk full")

    monkeypatch.setattr(vocab_store, "save_vocab", broken)
    app.open_vocab_window()
    root.update()
    app.save_vocab_ui()
    assert any("disk full" in message[2] for message in messages)
    app.close_vocab_window()


def test_vocab_window_flow(app_factory):
    app, root, messages = app_factory(settings())
    app.open_vocab_window()
    root.update()
    assert app.vocab_window.title() == "Словарь и автозамены"

    app.vocab_word_entry.insert(0, "GigaType")
    app.add_vocab_word()
    assert app.vocab["words"] == ["GigaType"]
    assert app.vocab_words_listbox.get(0) == "GigaType"
    app.vocab_word_entry.insert(0, "GigaType")
    app.add_vocab_word()
    app.vocab_word_entry.insert(0, "  ")
    app.add_vocab_word()
    assert app.vocab["words"] == ["GigaType"]

    app.vocab_words_listbox.selection_set(0)
    app.remove_vocab_word()
    assert app.vocab["words"] == []
    app.remove_vocab_word()

    app.vocab_from_entry.insert(0, "гига тайп")
    app.vocab_to_entry.insert(0, "GigaType")
    app.add_vocab_replacement()
    assert app.vocab["replacements"] == [{"from": "гига тайп", "to": "GigaType"}]
    assert app.vocab_repl_listbox.get(0) == "гига тайп → GigaType"
    app.vocab_from_entry.insert(0, " ")
    app.add_vocab_replacement()
    app.vocab_repl_listbox.selection_set(0)
    app.remove_vocab_replacement()
    assert app.vocab["replacements"] == []
    app.remove_vocab_replacement()

    app.vocab_use_var.set(False)
    app.vocab_fuzzy_var.set(True)
    app.save_vocab_ui()
    loaded = vocab_store.load_vocab()
    assert loaded["use_replacements"] is False
    assert loaded["fuzzy_words"] is True

    app.close_vocab_window()
    assert app.vocab_window is None
    app.open_vocab_window()
    root.update()
    assert app.vocab_fuzzy_var.get() is True
    app.open_vocab_window()
    assert app.vocab_window.winfo_exists()
    app.close_vocab_window()

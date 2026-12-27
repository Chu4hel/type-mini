from typemini import history_store
from typemini import mini_ui
from mini_ui_helpers import settings


def test_history_window_flow(app_factory, monkeypatch, tmp_path):
    app, root, messages = app_factory(settings())
    history_store.add_entry("Рецепт борща со свёклой", source="mic")
    history_store.add_entry("Проверка микрофона", source="mic")
    app.open_history()
    root.update()
    assert app.history_window.title() == "История диктовок"
    assert app.history_listbox.size() == 2
    app.open_history()
    assert app.history_window.winfo_exists()

    app.history_search_var.set("борщ")
    app.refresh_history()
    assert app.history_listbox.size() == 1
    app.history_listbox.selection_set(0)
    app.on_history_select()
    assert "Рецепт борща" in app.history_preview.get("1.0", "end")
    app.copy_history_selected()
    assert app.root.clipboard_get() == "Рецепт борща со свёклой"

    app.history_listbox.selection_clear(0, "end")
    assert app._selected_history_entry() is None
    app.on_history_select()
    app.copy_history_selected()
    app.delete_history_selected()

    out = tmp_path / "hist.txt"
    monkeypatch.setattr(mini_ui.filedialog, "asksaveasfilename", lambda **kwargs: str(out))
    app.history_listbox.selection_set(0)
    app.on_history_select()
    app.export_history()
    assert out.is_file() and "Рецепт" in out.read_text(encoding="utf-8")
    app.history_listbox.selection_clear(0, "end")
    app.export_history()
    monkeypatch.setattr(mini_ui.filedialog, "asksaveasfilename", lambda **kwargs: "")
    app.export_history()
    monkeypatch.setattr(mini_ui.filedialog, "asksaveasfilename", lambda **kwargs: str(tmp_path))
    app.export_history()
    assert any(message[0] == "error" for message in messages)

    app.history_search_var.set("")
    app.refresh_history()
    app.history_listbox.selection_set(0)
    app.on_history_select()
    monkeypatch.setattr(mini_ui.messagebox, "askyesno", lambda title, message, **kwargs: True)
    app.delete_history_selected()
    assert len(history_store.load_history()) == 1
    app.history_listbox.selection_clear(0, "end")
    app.delete_history_selected()

    app.history_search_var.set("")
    app.semantic_history_search()
    assert any("Введите запрос" in message[2] for message in messages)

    class FakeIndex:
        def search(self, query, entries, limit=30):
            return [(entries[0], 0.93)]

    app.semantic_index = FakeIndex()
    app.history_search_var.set("суп")
    app.semantic_history_search()
    assert app.history_listbox.size() == 1
    assert app.history_listbox.get(0).startswith("0.93")
    app.history_listbox.selection_set(0)
    app.on_history_select()
    assert "Совпадение по смыслу: 0.93" in app.history_preview.get("1.0", "end")

    class BadIndex:
        def search(self, *args, **kwargs):
            raise RuntimeError("no model")

    app.semantic_index = BadIndex()
    app.semantic_history_search()
    assert "Семантический поиск недоступен: no model" in app.history_preview.get("1.0", "end")

    class EmptyIndex:
        def search(self, *args, **kwargs):
            return []

    app.semantic_index = EmptyIndex()
    app.semantic_history_search()
    assert "Ничего не найдено по смыслу." in app.history_preview.get("1.0", "end")

    app.rebuild_note_files()
    assert any("Сохранено файлов заметок" in message[2] for message in messages)

    app.clear_history()
    assert history_store.load_history() == []

    app.close_history()
    assert app.history_window is None
    app.refresh_history()
    app.refresh_history_if_open()

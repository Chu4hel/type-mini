# Окно истории диктовок: поиск, семантический поиск, экспорт, удаление, заметки.
import tkinter as tk
from tkinter import filedialog, messagebox
from typing import Any

from ...platform_win import win_utils
from ...storage import history_store as history


class HistoryMixin:
    """Окно истории и операции с записями истории."""

    def open_history(self) -> None:
        """Открывает окно истории диктовок или поднимает уже открытое."""
        if self.history_window is not None and self.history_window.winfo_exists():
            self.history_window.lift()
            self.refresh_history_if_open()
            return
        window = tk.Toplevel(self.root)
        self.history_window = window
        window.title("История диктовок")
        area = win_utils.get_secondary_work_area()
        if area is None:
            area = (self.root.winfo_rootx(), self.root.winfo_rooty(), self.root.winfo_width(), self.root.winfo_height())
        ax, ay, aw, ah = area
        width, height = 760, 500
        window.geometry(f"{width}x{height}+{ax + max(0, (aw - width) // 2)}+{ay + max(0, (ah - height) // 2)}")
        window.protocol("WM_DELETE_WINDOW", self.close_history)

        top = tk.Frame(window)
        top.pack(fill="x", padx=8, pady=6)
        tk.Label(top, text="Поиск:").pack(side="left")
        self.history_search_var = tk.StringVar()
        search_entry = tk.Entry(top, textvariable=self.history_search_var)
        search_entry.pack(side="left", fill="x", expand=True, padx=4)
        search_entry.bind("<KeyRelease>", lambda _e: self.refresh_history())
        tk.Button(top, text="Найти по смыслу", command=self.semantic_history_search).pack(side="left", padx=4)
        tk.Button(top, text="Обновить", command=self.refresh_history).pack(side="left")

        body = tk.Frame(window)
        body.pack(fill="both", expand=True, padx=8)
        left = tk.Frame(body)
        left.pack(side="left", fill="both", expand=True)
        self.history_listbox = tk.Listbox(left, exportselection=False)
        self.history_listbox.pack(fill="both", expand=True)
        self.history_listbox.bind("<<ListboxSelect>>", self.on_history_select)
        scrollbar = tk.Scrollbar(left, command=self.history_listbox.yview)
        scrollbar.pack(side="right", fill="y")
        self.history_listbox.config(yscrollcommand=scrollbar.set)

        right = tk.Frame(body)
        right.pack(side="left", fill="both", expand=True, padx=(8, 0))
        self.history_preview = tk.Text(right, wrap="word", width=38, font=("Segoe UI", 10))
        self.history_preview.pack(fill="both", expand=True)

        bottom = tk.Frame(window)
        bottom.pack(fill="x", padx=8, pady=6)
        tk.Button(bottom, text="Копировать", command=self.copy_history_selected).pack(side="left")
        tk.Button(bottom, text="Экспорт…", command=self.export_history).pack(side="left", padx=6)
        tk.Button(bottom, text="Удалить выбранную", command=self.delete_history_selected).pack(side="left", padx=6)
        tk.Button(bottom, text="Очистить всё", command=self.clear_history).pack(side="left", padx=6)
        tk.Button(bottom, text="Пересоздать заметки", command=self.rebuild_note_files).pack(side="left", padx=6)
        tk.Button(bottom, text="Закрыть", command=self.close_history).pack(side="right")
        self.translate_widget_tree(window)
        self.apply_tooltips(window)
        self.refresh_history()

    def close_history(self) -> None:
        """Закрывает окно истории диктовок."""
        if self.history_window is not None:
            try:
                self.history_window.destroy()
            except Exception:
                pass
        self.history_window = None

    def refresh_history_if_open(self) -> None:
        """Обновляет список истории, если окно истории сейчас открыто."""
        if self.history_window is not None and self.history_window.winfo_exists():
            self.refresh_history()

    def refresh_history(self) -> None:
        """Перечитывает историю с учётом строки поиска и обновляет список."""
        if self.history_window is None or not self.history_window.winfo_exists():
            return
        self.history_scores = {}
        query = self.history_search_var.get() if hasattr(self, "history_search_var") else ""
        self.history_entries = history.search_history(query)
        self.history_listbox.delete(0, "end")
        for entry in self.history_entries:
            preview = str(entry.get("text", "")).replace("\n", " ")[:80]
            self.history_listbox.insert("end", f"{history.format_entry_time(entry)} · {entry.get('source', '')} · {preview}")
        self.history_preview.delete("1.0", "end")

    def semantic_history_search(self) -> None:
        """Ищет записи истории по смыслу с помощью локальной модели эмбеддингов."""
        if self.history_window is None or not self.history_window.winfo_exists():
            return
        query = self.history_search_var.get().strip()
        if not query:
            messagebox.showinfo("Семантический поиск", "Введите запрос для поиска по смыслу.")
            return
        self.history_preview.delete("1.0", "end")
        self.history_preview.insert("1.0", "Загружаю локальную модель эмбеддингов и ищу по смыслу…")
        try:
            self.history_window.update_idletasks()
        except Exception:
            pass
        try:
            entries = history.load_history(limit=2000)
            scored = self.semantic_index.search(query, entries, limit=30)
            self.history_scores = {entry.get("id"): score for entry, score in scored}
            self.history_entries = [entry for entry, _score in scored]
            self.history_listbox.delete(0, "end")
            for entry, score in scored:
                preview = str(entry.get("text", "")).replace("\n", " ")[:72]
                self.history_listbox.insert(
                    "end",
                    f"{score:.2f} · {history.format_entry_time(entry)} · {entry.get('source', '')} · {preview}",
                )
            self.history_preview.delete("1.0", "end")
            if not scored:
                self.history_preview.insert("1.0", "Ничего не найдено по смыслу.")
        except Exception as error:
            self.history_preview.delete("1.0", "end")
            self.history_preview.insert("1.0", "Семантический поиск недоступен: " + str(error))

    def _selected_history_entry(self) -> dict[str, Any] | None:
        selection = self.history_listbox.curselection() if hasattr(self, "history_listbox") else ()
        if not selection:
            return None
        index = selection[0]
        if 0 <= index < len(self.history_entries):
            return self.history_entries[index]
        return None

    def on_history_select(self, _event: Any = None) -> None:
        """Показывает подробности выбранной записи истории.

        Args:
            _event: Событие списка Tk (необязательно).
        """
        entry = self._selected_history_entry()
        if not entry:
            return
        self.history_preview.delete("1.0", "end")
        score = self.history_scores.get(entry.get("id"))
        prefix = f"Совпадение по смыслу: {score:.2f}\n\n" if score is not None else ""
        self.history_preview.insert("1.0", prefix + history.format_entry(entry))

    def copy_history_selected(self) -> None:
        """Копирует текст выбранной записи истории в буфер обмена."""
        entry = self._selected_history_entry()
        if not entry:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(str(entry.get("text", "")))
        self.root.update()

    def export_history(self) -> None:
        """Экспортирует выбранную или все записи истории в текстовый файл."""
        entry = self._selected_history_entry()
        path = filedialog.asksaveasfilename(
            title="Экспорт истории",
            defaultextension=".txt",
            filetypes=[("Текстовые файлы", "*.txt"), ("Все файлы", "*.*")],
        )
        if not path:
            return
        try:
            if entry:
                history.export_entries([entry], path)
            else:
                history.export_entries(self.history_entries, path)
        except OSError as error:
            messagebox.showerror("Экспорт", str(error))

    def delete_history_selected(self) -> None:
        """Удаляет выбранную запись истории после подтверждения."""
        entry = self._selected_history_entry()
        if not entry:
            return
        if not messagebox.askyesno("Удалить запись", "Удалить выбранную запись истории?"):
            return
        history.remove_entry(entry.get("id"))
        self.refresh_history()

    def clear_history(self) -> None:
        """Полностью очищает историю диктовок после подтверждения."""
        if not messagebox.askyesno("Очистить историю", "Удалить всю историю диктовок? Это действие нельзя отменить."):
            return
        history.clear_history()
        self.refresh_history()

    def rebuild_note_files(self) -> None:
        """Пересоздаёт файлы заметок по всем записям истории."""
        entries = history.load_history(limit=100000)
        saved = history.rebuild_note_files(entries, self.notes_dir)
        messagebox.showinfo("Заметки", f"Сохранено файлов заметок: {len(saved)}")

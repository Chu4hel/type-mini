# Окно словаря: свои слова/термины и автозамены.
import tkinter as tk
from tkinter import messagebox

from ...platform_win import win_utils
from ...storage import vocab_store


class VocabMixin:
    """Окно пользовательского словаря и автозамен."""

    def open_vocab_window(self) -> None:
        """Открывает окно словаря и автозамен или поднимает уже открытое."""
        if self.vocab_window is not None and self.vocab_window.winfo_exists():
            self.vocab_window.lift()
            self.refresh_vocab_lists()
            return
        window = tk.Toplevel(self.root)
        self.vocab_window = window
        window.title("Словарь и автозамены")
        area = win_utils.get_secondary_work_area()
        if area is None:
            area = (self.root.winfo_rootx(), self.root.winfo_rooty(), self.root.winfo_width(), self.root.winfo_height())
        ax, ay, aw, ah = area
        width, height = 720, 560
        window.geometry(f"{width}x{height}+{ax + max(0, (aw - width) // 2)}+{ay + max(0, (ah - height) // 2)}")
        window.protocol("WM_DELETE_WINDOW", self.close_vocab_window)

        tk.Label(
            window,
            text="Добавьте свои слова/термины и автозамены для слов, которые нейросеть слышит неправильно. Изменения применяются к распознанному тексту и после LLM.",
            anchor="w", justify="left", wraplength=680,
        ).pack(fill="x", padx=10, pady=(8, 6))

        words_frame = tk.LabelFrame(window, text="Свои слова / термины", padx=6, pady=4)
        words_frame.pack(fill="x", padx=10, pady=4)
        words_row = tk.Frame(words_frame)
        words_row.pack(fill="x")
        tk.Label(words_row, text="Слово или термин:").pack(side="left")
        self.vocab_word_entry = tk.Entry(words_row)
        self.vocab_word_entry.pack(side="left", fill="x", expand=True, padx=4)
        self.vocab_word_entry.bind("<Return>", lambda _e: self.add_vocab_word())
        tk.Button(words_row, text="Добавить слово", command=self.add_vocab_word).pack(side="left")
        self.vocab_words_listbox = tk.Listbox(words_frame, height=5, exportselection=False)
        self.vocab_words_listbox.pack(fill="x", pady=(4, 2))
        tk.Button(words_frame, text="Удалить выбранное", command=self.remove_vocab_word).pack(anchor="w")

        replacements_frame = tk.LabelFrame(window, text="Автозамены: что слышит → что писать", padx=6, pady=4)
        replacements_frame.pack(fill="x", padx=10, pady=4)
        replacement_row = tk.Frame(replacements_frame)
        replacement_row.pack(fill="x")
        tk.Label(replacement_row, text="Как слышит:").pack(side="left")
        self.vocab_from_entry = tk.Entry(replacement_row, width=20)
        self.vocab_from_entry.pack(side="left", padx=4)
        tk.Label(replacement_row, text="Как писать:").pack(side="left")
        self.vocab_to_entry = tk.Entry(replacement_row, width=20)
        self.vocab_to_entry.pack(side="left", padx=4)
        self.vocab_to_entry.bind("<Return>", lambda _e: self.add_vocab_replacement())
        tk.Button(replacement_row, text="Добавить замену", command=self.add_vocab_replacement).pack(side="left")
        self.vocab_repl_listbox = tk.Listbox(replacements_frame, height=6, exportselection=False)
        self.vocab_repl_listbox.pack(fill="x", pady=(4, 2))
        tk.Button(replacements_frame, text="Удалить выбранное", command=self.remove_vocab_replacement).pack(anchor="w")

        options_frame = tk.Frame(window)
        options_frame.pack(fill="x", padx=10, pady=4)
        self.vocab_use_var = tk.BooleanVar(value=bool(self.vocab.get("use_replacements", True)))
        tk.Checkbutton(options_frame, text="Применять автозамены", variable=self.vocab_use_var, command=self.save_vocab_ui).pack(side="left")
        self.vocab_fuzzy_var = tk.BooleanVar(value=bool(self.vocab.get("fuzzy_words", False)))
        tk.Checkbutton(options_frame, text="Исправлять похожие слова на свои (экспериментально)", variable=self.vocab_fuzzy_var, command=self.save_vocab_ui).pack(side="left", padx=12)

        bottom = tk.Frame(window)
        bottom.pack(fill="x", padx=10, pady=8)
        tk.Button(bottom, text="Закрыть", command=self.close_vocab_window).pack(side="right")
        self.translate_widget_tree(window)
        self.apply_tooltips(window)
        self.refresh_vocab_lists()

    def close_vocab_window(self) -> None:
        """Закрывает окно словаря и автозамен."""
        if self.vocab_window is not None:
            try:
                self.vocab_window.destroy()
            except Exception:
                pass
        self.vocab_window = None

    def refresh_vocab_lists(self) -> None:
        """Обновляет списки слов и автозамен в открытом окне словаря."""
        if self.vocab_window is None or not self.vocab_window.winfo_exists():
            return
        self.vocab_words_listbox.delete(0, "end")
        for word in self.vocab.get("words", []):
            self.vocab_words_listbox.insert("end", word)
        self.vocab_repl_listbox.delete(0, "end")
        for item in self.vocab.get("replacements", []):
            self.vocab_repl_listbox.insert("end", f"{item.get('from', '')} → {item.get('to', '')}")
        self.vocab_use_var.set(bool(self.vocab.get("use_replacements", True)))
        self.vocab_fuzzy_var.set(bool(self.vocab.get("fuzzy_words", False)))

    def save_vocab_ui(self) -> None:
        """Сохраняет настройки словаря и автозамен на диск."""
        if self.vocab_window is not None and self.vocab_window.winfo_exists():
            self.vocab["use_replacements"] = bool(self.vocab_use_var.get())
            self.vocab["fuzzy_words"] = bool(self.vocab_fuzzy_var.get())
        try:
            vocab_store.save_vocab(self.vocab)
        except OSError as error:
            messagebox.showerror("Словарь", str(error))

    def add_vocab_word(self) -> None:
        """Добавляет слово из поля ввода в пользовательский словарь."""
        word = self.vocab_word_entry.get().strip()
        if not word:
            return
        if word not in self.vocab.setdefault("words", []):
            self.vocab["words"].append(word)
            self.save_vocab_ui()
            self.refresh_vocab_lists()
        self.vocab_word_entry.delete(0, "end")

    def remove_vocab_word(self) -> None:
        """Удаляет выбранное слово из пользовательского словаря."""
        selection = self.vocab_words_listbox.curselection()
        if not selection:
            return
        index = selection[0]
        words = self.vocab.setdefault("words", [])
        if 0 <= index < len(words):
            words.pop(index)
            self.save_vocab_ui()
            self.refresh_vocab_lists()

    def add_vocab_replacement(self) -> None:
        """Добавляет автозамену из полей ввода в словарь."""
        source = self.vocab_from_entry.get().strip()
        target = self.vocab_to_entry.get().strip()
        if not source:
            return
        self.vocab.setdefault("replacements", []).append({"from": source, "to": target})
        self.save_vocab_ui()
        self.refresh_vocab_lists()
        self.vocab_from_entry.delete(0, "end")
        self.vocab_to_entry.delete(0, "end")

    def remove_vocab_replacement(self) -> None:
        """Удаляет выбранную автозамену из словаря."""
        selection = self.vocab_repl_listbox.curselection()
        if not selection:
            return
        index = selection[0]
        replacements = self.vocab.setdefault("replacements", [])
        if 0 <= index < len(replacements):
            replacements.pop(index)
            self.save_vocab_ui()
            self.refresh_vocab_lists()

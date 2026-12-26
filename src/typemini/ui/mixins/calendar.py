# Окно локального календаря .ics: события и запуск записи встречи.
import tkinter as tk
from tkinter import filedialog, messagebox
from typing import Any

from ...platform_win import win_utils
from ...storage import calendar_store


class CalendarMixin:
    """Окно календаря и запуск встречи из события."""

    def open_calendar_window(self) -> None:
        """Открывает окно календаря .ics или поднимает уже открытое."""
        if self.calendar_window is not None and self.calendar_window.winfo_exists():
            self.calendar_window.lift()
            self.refresh_calendar()
            return
        window = tk.Toplevel(self.root)
        self.calendar_window = window
        window.title("Календарь (.ics)")
        area = win_utils.get_secondary_work_area()
        if area is None:
            area = (self.root.winfo_rootx(), self.root.winfo_rooty(), self.root.winfo_width(), self.root.winfo_height())
        ax, ay, aw, ah = area
        width, height = 760, 480
        window.geometry(f"{width}x{height}+{ax + max(0, (aw - width) // 2)}+{ay + max(0, (ah - height) // 2)}")
        window.protocol("WM_DELETE_WINDOW", self.close_calendar_window)

        top = tk.Frame(window)
        top.pack(fill="x", padx=8, pady=6)
        tk.Label(top, text="Календарь (.ics):").pack(side="left")
        self.calendar_var = tk.StringVar(value=self.calendar_ics)
        calendar_entry = tk.Entry(top, textvariable=self.calendar_var)
        calendar_entry.pack(side="left", fill="x", expand=True, padx=4)
        calendar_entry.bind("<Return>", lambda _e: self.refresh_calendar())
        tk.Button(top, text="Выбрать .ics…", command=self.pick_calendar_ics).pack(side="left")
        tk.Button(top, text="Обновить", command=self.refresh_calendar).pack(side="left", padx=4)

        body = tk.Frame(window)
        body.pack(fill="both", expand=True, padx=8)
        left = tk.Frame(body)
        left.pack(side="left", fill="both", expand=True)
        self.calendar_listbox = tk.Listbox(left, exportselection=False)
        self.calendar_listbox.pack(fill="both", expand=True)
        self.calendar_listbox.bind("<<ListboxSelect>>", self.on_calendar_select)
        scrollbar = tk.Scrollbar(left, command=self.calendar_listbox.yview)
        scrollbar.pack(side="right", fill="y")
        self.calendar_listbox.config(yscrollcommand=scrollbar.set)
        right = tk.Frame(body)
        right.pack(side="left", fill="both", expand=True, padx=(8, 0))
        self.calendar_preview = tk.Text(right, wrap="word", width=38, font=("Segoe UI", 10))
        self.calendar_preview.pack(fill="both", expand=True)

        bottom = tk.Frame(window)
        bottom.pack(fill="x", padx=8, pady=6)
        tk.Button(bottom, text="Начать встречу", command=self.start_meeting_from_calendar).pack(side="left")
        tk.Button(bottom, text="Закрыть", command=self.close_calendar_window).pack(side="right")
        self.translate_widget_tree(window)
        self.apply_tooltips(window)
        self.refresh_calendar()

    def close_calendar_window(self) -> None:
        """Закрывает окно календаря."""
        if self.calendar_window is not None:
            try:
                self.calendar_window.destroy()
            except Exception:
                pass
        self.calendar_window = None

    def pick_calendar_ics(self) -> None:
        """Открывает диалог выбора файла .ics и загружает выбранный календарь."""
        path = filedialog.askopenfilename(
            title="Выберите файл календаря .ics",
            filetypes=[("Календарь iCal", "*.ics"), ("Все файлы", "*.*")],
        )
        if not path:
            return
        self.calendar_ics = path
        self.calendar_var.set(path)
        self.save_settings()
        self.refresh_calendar()

    def refresh_calendar(self) -> None:
        """Перечитывает файл календаря и обновляет список ближайших событий."""
        if self.calendar_window is None or not self.calendar_window.winfo_exists():
            return
        source = self.calendar_var.get().strip() if hasattr(self, "calendar_var") else ""
        self.calendar_ics = source
        self.save_settings()
        self.calendar_entries = []
        self.calendar_listbox.delete(0, "end")
        self.calendar_preview.delete("1.0", "end")
        if not source:
            self.calendar_preview.insert("1.0", "Укажите путь к файлу .ics или ссылку на .ics (например, приватную ссылку Google Календаря).")
            return
        try:
            events = calendar_store.upcoming_events(source, days=30)
        except Exception as error:
            self.calendar_preview.insert("1.0", "Не удалось загрузить календарь: " + str(error))
            return
        self.calendar_entries = events
        if not events:
            self.calendar_preview.insert("1.0", "Событий на ближайшие 30 дней нет.")
            return
        for event in events:
            start = event.get("start")
            summary = event.get("summary") or "(без названия)"
            self.calendar_listbox.insert("end", f"{start:%d.%m %H:%M} — {summary}")
        self.calendar_listbox.selection_set(0)
        self.on_calendar_select()

    def _selected_calendar_entry(self) -> dict[str, Any] | None:
        if not hasattr(self, "calendar_listbox"):
            return None
        selection = self.calendar_listbox.curselection()
        if not selection:
            return None
        index = selection[0]
        if 0 <= index < len(self.calendar_entries):
            return self.calendar_entries[index]
        return None

    def on_calendar_select(self, _event: Any = None) -> None:
        """Показывает подробности выбранного события календаря.

        Args:
            _event: Событие списка Tk (необязательно).
        """
        if not hasattr(self, "calendar_preview"):
            return
        event = self._selected_calendar_entry()
        self.calendar_preview.delete("1.0", "end")
        if not event:
            return
        start = event.get("start")
        end = event.get("end")
        lines = []
        if start:
            if end:
                lines.append(f"{start:%d.%m.%Y %H:%M} — {end:%H:%M}")
            else:
                lines.append(f"{start:%d.%m.%Y %H:%M}")
        lines.append(event.get("summary") or "(без названия)")
        if event.get("location"):
            lines.append("Место: " + event["location"])
        if event.get("description"):
            lines.append("")
            lines.append(event["description"])
        self.calendar_preview.insert("1.0", "\n".join(lines))

    def start_meeting_from_calendar(self) -> None:
        """Закрывает календарь и запускает запись встречи."""
        self.close_calendar_window()
        if self.recording or self.meeting_recording:
            messagebox.showinfo("Встреча", "Запись уже идёт.")
            return
        self.toggle_meeting()

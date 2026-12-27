# Диалог моделей GigaType/GigaEdit и GigaAM: скачивание, смена и перенос папки моделей.
import os
import threading
import tkinter as tk
from tkinter import filedialog, messagebox
from typing import Any

from ...core import i18n
from ...platform_win import win_utils
from ...speech import model_manager, open_asr


class ModelsMixin:
    """Управление моделями из интерфейса: диалог, загрузки, перенос папки."""

    def _model_spec(self, model_id: str) -> Any:
        if model_id == open_asr.MODEL_ID:
            return open_asr.MODEL_SPEC
        return model_manager.MODELS.get(model_id)

    def _all_model_ids(self) -> list[str]:
        return list(model_manager.MODELS.keys()) + [open_asr.MODEL_ID]

    def _model_status(self, model_id: str) -> Any:
        if model_id == open_asr.MODEL_ID:
            return open_asr.status(self.open_model_dir)
        return model_manager.model_status(self.model_root, model_id)

    def pick_model_folder(self) -> None:
        """Открывает диалог выбора папки моделей и применяет выбранный путь."""
        initial = self.model_root if os.path.isdir(self.model_root) else os.path.expanduser("~")
        path = filedialog.askdirectory(title="Выберите папку с моделью", initialdir=initial)
        if not path:
            return
        if self.proc:
            stopped = self.stop_engine()
            if stopped is False:
                messagebox.showwarning("Папка модели", "Дождитесь окончания текущего распознавания или загрузки модели.")
                return
        self.model_root = path
        self.model_var.set(path)
        self.save_settings()
        try:
            model_manager.ensure_layout(self.model_root)
        except Exception as error:
            if self.current_asr_provider() == "open" and "встроенный движок" in str(error):
                # В открытом режиме без установленного Type раскладка GigaType не нужна.
                pass
            else:
                messagebox.showerror("Папка модели", str(error))
                return
        if self.model_dialog is not None and self.model_dialog.winfo_exists():
            self.refresh_models_dialog()
        self.status.config(text="Папка модели изменена — движок загрузит её при следующем запуске")

    def _set_move_buttons_state(self, state: str) -> None:
        alive = []
        for button in self._move_buttons:
            try:
                if button.winfo_exists():
                    button.config(state=state)
                    alive.append(button)
            except Exception:
                pass
        self._move_buttons = alive

    def move_models_to_new_folder(self) -> None:
        """Переносит скачанные модели в новую папку и переключает на неё настройку."""
        if self._moving_models:
            return
        if self._model_downloading:
            messagebox.showwarning("Перенос моделей", "Дождитесь окончания загрузки моделей.")
            return
        if self.recording or self.meeting_recording:
            messagebox.showwarning("Перенос моделей", "Остановите запись перед переносом моделей.")
            return
        if self._worker_busy or self._pending_transcripts:
            messagebox.showwarning("Перенос моделей", "Дождитесь окончания распознавания перед переносом моделей.")
            return
        llm_ids = model_manager.available_model_ids(self.model_root)
        open_source = self.open_model_dir
        open_present = open_asr.existing_bytes(open_source) > 0
        if not llm_ids and not open_present:
            messagebox.showinfo(
                "Перенос моделей",
                "В текущей папке нет скачанных моделей — выберите другую папку кнопкой «Выбрать…».",
            )
            return
        old_root = os.path.abspath(self.model_root)
        parent = os.path.dirname(old_root)
        initial = parent if os.path.isdir(parent) else os.path.expanduser("~")
        path = filedialog.askdirectory(title="Выберите новую папку для моделей", initialdir=initial)
        if not path:
            return
        new_root = os.path.abspath(path)
        if os.path.normcase(new_root) == os.path.normcase(old_root):
            messagebox.showinfo("Перенос моделей", "Выбрана та же папка — модели остаются на месте.")
            return
        if model_manager.is_subpath(new_root, old_root):
            messagebox.showwarning("Перенос моделей", "Новую папку нельзя выбрать внутри текущей папки моделей.")
            return
        new_open_dir = os.path.join(new_root, open_asr.MODEL_SPEC["directory"])
        extra = []
        if open_present:
            extra.append({
                "id": open_asr.MODEL_ID,
                "label": open_asr.MODEL_SPEC["label"],
                "source": open_source,
                "dest": new_open_dir,
            })
        try:
            conflicts = model_manager.move_conflicts(self.model_root, new_root, extra)
        except ValueError as error:
            messagebox.showwarning("Перенос моделей", str(error))
            return
        if conflicts:
            messagebox.showwarning(
                "Перенос моделей",
                "В выбранной папке уже есть модели: " + ", ".join(conflicts) + ". Выберите другую папку.",
            )
            return
        names = [model_manager.MODELS[model_id]["label"] for model_id in llm_ids]
        if open_present:
            names.append(open_asr.MODEL_SPEC["label"])
        if not messagebox.askyesno(
            "Перенос моделей",
            f"Перенести модели ({', '.join(names)}) из\n{old_root}\nв\n{new_root}?\n\n"
            "Файлы будут скопированы, проверены и удалены из старой папки. Папка моделей изменится на новую.",
        ):
            return
        if self.proc:
            stopped = self.stop_engine()
            if stopped is False:
                messagebox.showwarning("Перенос моделей", "Дождитесь окончания текущих задач движка.")
                return
        self._moving_models = True
        self._set_move_buttons_state("disabled")
        self.status.config(text="Переношу модели… 0%")
        source_root = self.model_root

        def worker() -> None:
            try:
                def progress(done: int, total: int) -> None:
                    self.events.put(("move_progress", done, total))
                result = model_manager.move_models(source_root, new_root, extra=extra, progress=progress)
                self.events.put(("move_done", True, "", result))
            except Exception as error:
                self.events.put(("move_done", False, str(error), None))

        threading.Thread(target=worker, daemon=True).start()

    def _handle_move_event(self, event: Any) -> None:
        kind = event[0]
        if kind == "move_progress":
            _, done, total = event
            percent = int(done * 100 / total) if total else 100
            self.status.config(text=f"Переношу модели… {percent}%")
            return
        _, ok, error, result = event
        self._moving_models = False
        self._set_move_buttons_state("normal")
        if not ok:
            self.status.config(text=f"Ошибка переноса моделей: {error}")
            messagebox.showerror("Перенос моделей", str(error))
            return
        new_root = result["dest_root"]
        self.model_root = new_root
        self.model_var.set(new_root)
        for item in result.get("items", []):
            if item.get("id") == open_asr.MODEL_ID:
                self.open_model_dir = item["dest"]
        self.save_settings()
        has_type_models = any(item.get("id") in model_manager.MODELS for item in result.get("items", []))
        try:
            model_manager.ensure_layout(new_root)
        except Exception as layout_error:
            if has_type_models or "встроенный движок" not in str(layout_error):
                messagebox.showerror("Папка модели", str(layout_error))
        if self.model_dialog is not None and self.model_dialog.winfo_exists():
            self.refresh_models_dialog()
        self.status.config(text=f"Модели перенесены в {new_root} ({result.get('bytes', 0) // 1048576} МБ)")
        warnings = result.get("warnings") or []
        if warnings:
            messagebox.showwarning("Перенос моделей", "\n".join(warnings))

    def open_models_dialog(self) -> None:
        """Открывает диалог управления моделями или поднимает уже открытый."""
        if self.model_dialog is not None and self.model_dialog.winfo_exists():
            self.model_dialog.lift()
            self.refresh_models_dialog()
            return
        window = tk.Toplevel(self.root)
        self.model_dialog = window
        window.title("Модели GigaType и GigaAM")
        area = win_utils.get_secondary_work_area()
        if area is None:
            area = (self.root.winfo_rootx(), self.root.winfo_rooty(), self.root.winfo_width(), self.root.winfo_height())
        ax, ay, aw, ah = area
        width, height = 660, 370
        window.geometry(f"{width}x{height}+{ax + max(0, (aw - width) // 2)}+{ay + max(0, (ah - height) // 2)}")
        window.protocol("WM_DELETE_WINDOW", self.close_models_dialog)
        self.model_folder_label = tk.Label(window, text="Папка моделей: " + self.model_root, anchor="w")
        self.model_folder_label.pack(fill="x", padx=10, pady=(8, 4))
        tk.Label(
            window,
            text="ASR-модель GigaAM встроена в Type; для открытого режима GigaAM-v4 (MIT) скачивается с Hugging Face. LLM GigaEdit — в папку моделей.",
            anchor="w", justify="left", wraplength=620,
        ).pack(fill="x", padx=10, pady=(0, 8))
        self.model_status_vars = {}
        self._model_buttons = {}
        for model_id in self._all_model_ids():
            spec = self._model_spec(model_id)
            row = tk.Frame(window)
            row.pack(fill="x", padx=10, pady=4)
            size_mb = spec["bytes"] // (1024 * 1024)
            tk.Label(row, text=f"{spec['label']} ({spec['hint']}) — {model_id}, {size_mb} МБ", width=42, anchor="w").pack(side="left")
            status_var = tk.StringVar(value="")
            self.model_status_vars[model_id] = status_var
            tk.Label(row, textvariable=status_var, width=24, anchor="w").pack(side="left")
            button = tk.Button(row, text="Скачать", command=lambda mid=model_id: self.start_model_download(mid))
            button.pack(side="right")
            self._model_buttons[model_id] = button
        bottom = tk.Frame(window)
        bottom.pack(fill="x", padx=10, pady=8)
        tk.Button(bottom, text="Скачать giga600m (лёгкую)", command=lambda: self.start_model_download("giga600m")).pack(side="left")
        move_button = tk.Button(bottom, text="Перенести модели…", command=self.move_models_to_new_folder)
        move_button.pack(side="left", padx=6)
        self._move_buttons.append(move_button)
        tk.Button(bottom, text="Закрыть", command=self.close_models_dialog).pack(side="right")
        self.translate_widget_tree(window)
        self.apply_tooltips(window)
        self.refresh_models_dialog()

    def close_models_dialog(self) -> None:
        """Закрывает диалог управления моделями и сбрасывает ссылки на его виджеты."""
        if self.model_dialog is not None:
            try:
                self.model_dialog.destroy()
            except Exception:
                pass
        self.model_dialog = None
        self.model_folder_label = None

    def refresh_models_dialog(self) -> None:
        """Обновляет статусы моделей и состояние кнопок в диалоге управления моделями."""
        if self.model_dialog is None or not self.model_dialog.winfo_exists():
            return
        if self.model_folder_label is not None and self.model_folder_label.winfo_exists():
            self.model_folder_label.config(text=i18n.tr("Папка моделей: ") + self.model_root)
        for model_id in self._all_model_ids():
            var = self.model_status_vars.get(model_id)
            button = self._model_buttons.get(model_id)
            if var is None or button is None:
                continue
            if model_id in self._model_downloading:
                var.set(i18n.tr("загрузка…"))
                button.config(state="disabled")
                continue
            status = self._model_status(model_id)
            selected = model_id == self.llm_model or (
                model_id == open_asr.MODEL_ID and self.current_asr_provider() == "open"
            )
            if status and status.get("downloaded"):
                var.set(i18n.tr("скачана · выбрана") if selected else i18n.tr("скачана"))
                button.config(state="disabled")
            else:
                existing = status.get("existing_bytes", 0) if status else 0
                total = status.get("bytes", 0) if status else 0
                if existing:
                    var.set(i18n.tr("не скачана") + f" ({existing // 1048576}/{total // 1048576} " + i18n.tr("МБ") + ")")
                else:
                    var.set(i18n.tr("не скачана"))
                button.config(state="normal")

    def start_model_download(self, model_id: str) -> None:
        """Запускает скачивание модели в фоновом потоке.

        Args:
            model_id: Идентификатор модели для загрузки.
        """
        if self._moving_models:
            messagebox.showwarning("Загрузка модели", "Дождитесь окончания переноса моделей.")
            return
        if model_id in self._model_downloading:
            return
        if self._model_spec(model_id) is None:
            return
        self._model_downloading.add(model_id)
        self.refresh_models_dialog()
        model_root = self.model_root
        open_model_dir = self.open_model_dir

        def worker() -> None:
            try:
                def progress(done: int, total: int) -> None:
                    self.events.put(("model_progress", model_id, done, total))
                if model_id == open_asr.MODEL_ID:
                    open_asr.download_gigaam(open_model_dir, progress)
                else:
                    model_manager.download_model(model_id, model_root, progress)
                self.events.put(("model_done", model_id, True, ""))
            except Exception as error:
                self.events.put(("model_done", model_id, False, str(error)))

        threading.Thread(target=worker, daemon=True).start()

    def _handle_model_event(self, event: Any) -> None:
        kind = event[0]
        if kind == "model_progress":
            _, model_id, done, total = event
            var = self.model_status_vars.get(model_id)
            if var is not None and self.model_dialog is not None and self.model_dialog.winfo_exists():
                percent = int(done * 100 / total) if total else 100
                var.set(f"{percent}% ({done // 1048576}/{total // 1048576} МБ)")
            return
        if kind == "model_done":
            _, model_id, ok, error = event
            self._model_downloading.discard(model_id)
            if self.model_dialog is not None and self.model_dialog.winfo_exists():
                self.refresh_models_dialog()
            spec = self._model_spec(model_id) or {}
            name = spec.get("label", model_id)
            if ok:
                self.status.config(text=f"Модель {name} скачана")
            else:
                self.status.config(text=f"Ошибка загрузки модели {name}: {error}")
                if self.model_dialog is not None and self.model_dialog.winfo_exists():
                    messagebox.showerror("Загрузка модели", str(error))

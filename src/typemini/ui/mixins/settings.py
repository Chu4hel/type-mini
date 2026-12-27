# Настройки оболочки: сохранение, устройства ввода/вывода, горячая клавиша, автозапуск, выбор движка.
import json
import os
import sys
import tkinter as tk
from tkinter import filedialog, messagebox
from typing import Any

from ...app_config import AUTOSTART_NAME, BASE_DIR, IDLE_UNLOAD_SEC
from ...audio import wasapi_audio
from ...core import i18n
from ...core.settings_store import save_settings_file
from ...platform_win import win_utils
from ...platform_win.hotkeys import parse_hotkey
from ...speech import model_manager, open_asr


class SettingsMixin:
    """Действия пользователя в окне настроек и настройки оболочки."""

    def open_settings(self) -> None:
        """Показывает окно настроек, создавая его при необходимости."""
        window = getattr(self, "settings_window", None)
        if window is None or not window.winfo_exists():
            from ..settings_window import build_settings_window
            build_settings_window(self)
            window = self.settings_window
        window.deiconify()
        window.lift()
        window.focus_force()

    def close_settings(self) -> None:
        """Сохраняет введённые настройки и скрывает окно настроек."""
        try:
            self.save_settings()
        except Exception:
            pass
        window = getattr(self, "settings_window", None)
        if window is not None:
            try:
                window.withdraw()
            except Exception:
                pass

    def _int_setting(self, key: str, default: int, minimum: int = 0) -> int:
        try:
            return max(minimum, int(self.settings.get(key, default)))
        except (TypeError, ValueError):
            return default

    def _type_engine_available(self) -> bool:
        return os.path.exists(model_manager.default_addon_path())

    def current_asr_provider(self) -> str:
        """Возвращает код текущего провайдера распознавания речи.

        Returns:
            Код провайдера: «type» или «open».
        """
        if self.asr_provider in ("type", "open"):
            return self.asr_provider
        return "type" if self._type_engine_available() else "open"

    def on_asr_provider_changed(self, _event: Any = None) -> None:
        """Обрабатывает смену провайдера распознавания речи в настройках.

        Args:
            _event: Событие изменения значения (не используется).
        """
        self.asr_provider = self.asr_provider_label_to_code.get(self.asr_provider_var.get(), "type")
        if self.asr_provider == "open":
            if self.proc:
                self.stop_engine()
        else:
            self._cancel_open_unload()
            self._unload_open_safely()
            self.btn_unload.config(state="disabled")
        self.save_settings()
        if self.asr_provider == "open":
            self.status.config(text="Движок распознавания: открытая GigaAM-v4 (MIT)")
        else:
            self.status.config(text="Движок распознавания: установленный Type (GigaAM v4)")

    def show_first_run_dialog(self) -> None:
        """Показывает диалог выбора движка распознавания при первом запуске."""
        if self.asr_provider in ("type", "open"):
            return
        type_available = self._type_engine_available()
        window = tk.Toplevel(self.root)
        window.title("Первый запуск — движок распознавания")
        area = win_utils.get_secondary_work_area()
        if area is None:
            area = (self.root.winfo_rootx(), self.root.winfo_rooty(), self.root.winfo_width(), self.root.winfo_height())
        ax, ay, aw, ah = area
        width, height = 620, 280
        window.geometry(f"{width}x{height}+{ax + max(0, (aw - width) // 2)}+{ay + max(0, (ah - height) // 2)}")
        window.transient(self.root)
        tk.Label(
            window,
            text="Выберите движок распознавания речи. Это можно изменить позже в настройках.",
            anchor="w", justify="left", wraplength=580,
        ).pack(fill="x", padx=12, pady=(12, 6))
        tk.Label(
            window,
            text="«Установленный Type» использует движок и модель GigaAM v4 из приложения Type (если оно установлено). "
                 "«Открытая GigaAM-v4» — модель под лицензией MIT, скачивается с Hugging Face (~237 МБ) и работает без Type.",
            anchor="w", justify="left", wraplength=580, fg="#444",
        ).pack(fill="x", padx=12, pady=(0, 10))
        buttons = tk.Frame(window)
        buttons.pack(fill="x", padx=12, pady=(4, 12))
        open_button = tk.Button(
            buttons, text="Открытая GigaAM-v4 (MIT)", width=28,
            command=lambda: self.finish_first_run("open", window),
        )
        open_button.pack(side="left")
        type_button = tk.Button(
            buttons, text="Установленный Type (GigaAM v4)", width=30,
            command=lambda: self.finish_first_run("type", window),
            state="normal" if type_available else "disabled",
        )
        type_button.pack(side="left", padx=(8, 0))
        if not type_available:
            tk.Label(
                window, text="Установленный Type не найден — доступна открытая модель.",
                anchor="w", fg="#a33",
            ).pack(fill="x", padx=12, pady=(0, 12))
        window.protocol("WM_DELETE_WINDOW", lambda: self.finish_first_run(self.current_asr_provider(), window))
        self.translate_widget_tree(window)
        self.apply_tooltips(window)
        self.first_run_dialog = window

    def finish_first_run(self, provider: str, window: Any) -> None:
        """Завершает выбор движка в диалоге первого запуска.

        Args:
            provider: Выбранный код провайдера распознавания.
            window: Окно диалога, которое нужно закрыть.
        """
        self.asr_provider = provider if provider in ("type", "open") else self.current_asr_provider()
        self.asr_provider_var.set(i18n.tr(self.asr_provider_labels[self.asr_provider]))
        self.save_settings()
        try:
            window.destroy()
        except Exception:
            pass
        self.first_run_dialog = None
        if (
            self.asr_provider == "open"
            and not open_asr.is_downloaded(self.open_model_dir)
            and self.auto_download_var.get()
        ):
            self.status.config(text="Скачиваю модель " + open_asr.MODEL_SPEC["label"] + "…")
            self.start_model_download(open_asr.MODEL_ID)

    def save_settings(self) -> None:
        """Сохраняет текущие настройки интерфейса в файл настроек."""
        self.cloud_enabled = bool(self.cloud_var.get())
        self.cloud_base_url = self.cloud_url_var.get().strip() or "https://api.openai.com/v1"
        self.cloud_model = self.cloud_model_var.get().strip() or "whisper-1"
        self.cloud_api_key = self.cloud_key_var.get().strip()
        self.open_llm_url = self.open_llm_url_var.get().strip() or "http://127.0.0.1:11434/v1"
        self.open_llm_model = self.open_llm_model_var.get().strip()
        self.language = self.language_var.get().strip() or "ru"
        save_settings_file({
            "model_root": self.model_root,
            "idle_unload_sec": self.idle_unload_sec,
            "auto_paste": bool(self.auto_paste_var.get()),
            "llm_enabled": bool(self.llm_var.get()),
            "llm_model": self.llm_model,
            "mic_device": self.mic_device,
            "hotkey": self.hotkey_spec,
            "sound_cues": bool(self.sound_var.get()),
            "save_audio": bool(self.save_audio_var.get()),
            "audio_dir": self.audio_dir,
            "note_files_enabled": bool(self.note_files_var.get()),
            "notes_dir": self.notes_dir,
            "autostart": bool(self.autostart_var.get()),
            "cloud_enabled": self.cloud_enabled,
            "cloud_base_url": self.cloud_base_url,
            "cloud_model": self.cloud_model,
            "cloud_api_key": self.cloud_api_key,
            "language": self.language,
            "activation_mode": self.activation_mode,
            "audio_source": self.audio_source,
            "output_device_id": self.output_device_id,
            "auto_download_models": bool(self.auto_download_var.get()),
            "calendar_ics": self.calendar_ics,
            "ui_language": self.ui_language,
            "asr_provider": self.asr_provider or self.current_asr_provider(),
            "open_model_dir": self.open_model_dir,
            "open_llm_url": self.open_llm_url,
            "open_llm_model": self.open_llm_model,
        })

    def pick_audio_folder(self) -> None:
        """Открывает диалог выбора папки для аудиозаписей и сохраняет выбор."""
        path = filedialog.askdirectory(title="Папка для аудиозаписей", initialdir=self.audio_dir if os.path.isdir(self.audio_dir) else os.path.expanduser("~"))
        if path:
            self.audio_dir = path
            self.audio_var.set(path)
            self.save_settings()

    def pick_notes_folder(self) -> None:
        """Открывает диалог выбора папки для файлов заметок и сохраняет выбор."""
        path = filedialog.askdirectory(title="Папка для файлов заметок", initialdir=self.notes_dir if os.path.isdir(self.notes_dir) else os.path.expanduser("~"))
        if path:
            self.notes_dir = path
            self.notes_var.set(path)
            self.save_settings()

    def apply_idle_timeout(self) -> None:
        """Применяет таймаут автовыгрузки движка и передаёт его работающему движку."""
        try:
            seconds = max(5, int(self.idle_var.get()))
        except (TypeError, ValueError):
            self.idle_var.set(str(self.idle_unload_sec))
            return
        self.idle_unload_sec = seconds
        self.idle_var.set(str(seconds))
        self.save_settings()
        if self.proc and self.proc.poll() is None:
            self._send_set_idle(seconds)
            self.set_ready_status()

    def refresh_mics(self) -> None:
        """Обновляет список доступных устройств ввода в выпадающем списке."""
        devices = win_utils.list_input_devices()
        default_label = i18n.tr("Система по умолчанию")
        self.mic_map = {default_label: None}
        labels = [default_label]
        for index, name in devices:
            label = f"{name} (#{index})"
            labels.append(label)
            self.mic_map[label] = index
        self.mic_combo["values"] = labels
        selected = default_label
        for label, index in self.mic_map.items():
            if index == self.mic_device and index is not None:
                selected = label
                break
        self.mic_var.set(selected)

    def on_mic_selected(self, _event: Any = None) -> None:
        """Обрабатывает выбор микрофона в списке устройств.

        Args:
            _event: Событие изменения значения (не используется).
        """
        self.mic_device = self.mic_map.get(self.mic_var.get())
        self.save_settings()

    def refresh_output_devices(self) -> None:
        """Обновляет список доступных устройств вывода в выпадающем списке."""
        devices = wasapi_audio.list_output_devices()
        default_label = i18n.tr("Система по умолчанию")
        self.output_map = {default_label: ""}
        labels = [default_label]
        for index, device in enumerate(devices):
            label = device.get("name") or i18n.tr("Аудиовыход ") + str(index + 1)
            if label in self.output_map:
                label = f"{label} (#{index + 1})"
            labels.append(label)
            self.output_map[label] = device.get("id", "")
        self.output_combo["values"] = labels
        selected = default_label
        for label, device_id in self.output_map.items():
            if device_id and device_id == self.output_device_id:
                selected = label
                break
        self.output_var.set(selected)

    def on_output_selected(self, _event: Any = None) -> None:
        """Обрабатывает выбор устройства вывода звука.

        Args:
            _event: Событие изменения значения (не используется).
        """
        self.output_device_id = self.output_map.get(self.output_var.get(), "")
        self.save_settings()

    def on_audio_source_changed(self, _event: Any = None) -> None:
        """Обрабатывает смену источника записи звука.

        Args:
            _event: Событие изменения значения (не используется).
        """
        self.audio_source = self.source_label_to_code.get(self.source_var.get(), "mic")
        self.save_settings()

    def restart_hotkey(self, spec: str, initial: bool = False) -> bool:
        """Перезапускает регистрацию глобальной горячей клавиши.

        Args:
            spec: Строковое описание комбинации горячей клавиши.
            initial: Признак начальной регистрации без отката к прежней комбинации.

        Returns:
            True, если комбинация успешно зарегистрирована, иначе False.
        """
        try:
            mods, vk = parse_hotkey(spec)
        except Exception as error:
            self.hint.config(text="Горячая клавиша некорректна: " + str(error))
            return False
        if self.hotkey:
            self.hotkey.stop()
            self.hotkey = None
        if self.activation_mode == "hold":
            candidate = win_utils.GlobalKeyHook(lambda event: self.events.put(("hold", event)), mods, vk)
            mode_text = "удерживайте для записи"
        else:
            candidate = win_utils.GlobalHotkey(lambda: self.events.put("hotkey"), mods, vk)
            mode_text = "старт/стоп записи с микрофона"
        candidate.start()
        candidate.ready.wait(2)
        if candidate.failed.is_set():
            self.hint.config(text=f"Горячая клавиша {spec} занята другим приложением")
            if not initial:
                # возвращаем прежнюю комбинацию, если новую занять не удалось
                self.restart_hotkey(self.hotkey_spec, initial=True)
            return False
        self.hotkey = candidate
        self.hotkey_spec = spec
        self.hint.config(text=f"Горячая клавиша {spec}: {mode_text}")
        return True

    def on_activation_mode_changed(self, _event: Any = None) -> None:
        """Обрабатывает смену режима активации горячей клавиши.

        Args:
            _event: Событие изменения значения (не используется).
        """
        old_mode = self.activation_mode
        new_mode = "hold" if self.activation_var.get() == i18n.tr("Удерживать") else "toggle"
        self.activation_mode = new_mode
        self.save_settings()
        if not self.restart_hotkey(self.hotkey_spec, initial=True):
            self.activation_mode = old_mode
            self.activation_var.set(i18n.tr("Удерживать") if old_mode == "hold" else i18n.tr("Переключатель"))
            self.save_settings()
            messagebox.showwarning(
                "Режим активации",
                "Не удалось включить выбранный режим горячей клавиши; проверьте комбинацию.",
            )

    def apply_hotkey(self) -> None:
        """Применяет новую комбинацию горячей клавиши из поля ввода."""
        new_spec = self.hotkey_var.get().strip()
        try:
            parse_hotkey(new_spec)
        except Exception as error:
            messagebox.showerror("Горячая клавиша", str(error))
            return
        old_spec = self.hotkey_spec
        if self.restart_hotkey(new_spec):
            self.save_settings()
        else:
            # restart_hotkey уже попытался вернуть прежнюю комбинацию.
            self.hotkey_var.set(self.hotkey_spec or old_spec)
            messagebox.showerror("Горячая клавиша", f"Не удалось занять {new_spec}. Оставлена {old_spec}.")

    def apply_autostart(self) -> None:
        """Включает или выключает автозапуск приложения вместе с системой."""
        enabled = bool(self.autostart_var.get())
        pythonw = sys.executable
        candidate = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        if os.path.exists(candidate):
            pythonw = candidate
        script = os.path.join(BASE_DIR, "mini_ui.py")
        try:
            win_utils.set_autostart(enabled, f'"{pythonw}" "{script}"', AUTOSTART_NAME)
        except Exception as error:
            self.autostart_var.set(win_utils.is_autostart_enabled(AUTOSTART_NAME))
            messagebox.showerror("Автозапуск", str(error))
            return
        self.save_settings()

    def on_llm_toggle(self) -> None:
        """Обрабатывает включение или выключение локальной LLM."""
        self.save_settings()
        if self.proc:
            stopped = self.stop_engine()
            if stopped is not False:
                self.status.config(text="Движок выгружен — настройки LLM применятся при следующем запуске")

    def on_llm_model_changed(self, _event: Any = None) -> None:
        """Обрабатывает выбор модели локальной LLM.

        Args:
            _event: Событие изменения значения (не используется).
        """
        self.llm_model = self.llm_model_label_to_id.get(self.llm_model_var.get(), "giga600m")
        self.save_settings()
        if self.proc:
            stopped = self.stop_engine()
            if stopped is not False:
                self.status.config(text="Модель LLM изменена — применится при следующем запуске")

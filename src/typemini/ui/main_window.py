# Сборка главного окна TypeMini и запуск фоновых подсистем (трей, воркер, таймеры).
import threading
import tkinter as tk
from tkinter import ttk
from typing import Any

from ..app_config import AUTOSTART_NAME
from ..platform_win import win_utils
from .ui_tooltip import TOOLTIPS


def build_main_window(app: Any) -> None:
    """Создаёт виджеты главного окна и запускает фоновые подсистемы приложения.

    Args:
        app: Экземпляр MiniTypeUI, для которого строится окно.
    """
    root = app.root
    root.title("Type mini — лёгкая оболочка")
    root.minsize(680, 700)
    app.place_main_window(860, 900)

    app.status = tk.Label(root, text="Движок выгружен", anchor="w", font=("Segoe UI", 10, "bold"))
    app.status.pack(fill="x", padx=10, pady=(10, 4))
    app.mem = tk.Label(root, text="", anchor="w", fg="#555")
    app.mem.pack(fill="x", padx=10, pady=(0, 6))

    buttons1 = tk.Frame(root)
    buttons1.pack(fill="x", padx=10)
    app.btn_wav = tk.Button(buttons1, text="Распознать WAV…", command=app.pick_wav)
    app.btn_wav.pack(side="left")
    app.btn_unload = tk.Button(buttons1, text="Выгрузить движок", command=app.stop_engine, state="disabled")
    app.btn_unload.pack(side="left", padx=6)
    app.btn_improve = tk.Button(buttons1, text="Улучшить текст (LLM)", command=app.process_current_text)
    app.btn_improve.pack(side="left", padx=6)
    app.btn_copy = tk.Button(buttons1, text="Копировать", command=app.copy_text)
    app.btn_copy.pack(side="left")
    app.btn_export = tk.Button(buttons1, text="Экспорт текста…", command=app.export_current_text)
    app.btn_export.pack(side="left", padx=6)
    app.btn_meeting = tk.Button(buttons1, text="Встреча", command=app.toggle_meeting)
    app.btn_meeting.pack(side="left")
    app.btn_history = tk.Button(buttons1, text="История", command=app.open_history)
    app.btn_history.pack(side="left", padx=6)

    buttons2 = tk.Frame(root)
    buttons2.pack(fill="x", padx=10, pady=(4, 0))
    app.btn_update = tk.Button(buttons2, text="Проверить обновления", command=app.check_updates_async)
    app.btn_update.pack(side="left")
    app.btn_models = tk.Button(buttons2, text="Модели…", command=app.open_models_dialog)
    app.btn_models.pack(side="left", padx=6)
    app.btn_calendar = tk.Button(buttons2, text="Календарь…", command=app.open_calendar_window)
    app.btn_calendar.pack(side="left")
    app.btn_vocab = tk.Button(buttons2, text="Словарь…", command=app.open_vocab_window)
    app.btn_vocab.pack(side="left", padx=6)
    app.btn_tray = tk.Button(buttons2, text="Скрыть в трей", command=app.hide_to_tray)
    app.btn_tray.pack(side="left", padx=6)
    app.btn_exit = tk.Button(buttons2, text="Выход", command=app.exit_app)
    app.btn_exit.pack(side="left")

    settings_frame = tk.LabelFrame(root, text="Настройки", padx=6, pady=4)
    settings_frame.pack(fill="x", padx=10, pady=(8, 0))
    settings_frame.columnconfigure(1, weight=1)

    tk.Label(settings_frame, text="Папка модели:").grid(row=0, column=0, sticky="w")
    app.model_var = tk.StringVar(value=app.model_root)
    tk.Entry(settings_frame, textvariable=app.model_var).grid(row=0, column=1, sticky="ew", padx=4)
    tk.Button(settings_frame, text="Выбрать…", command=app.pick_model_folder).grid(row=0, column=2)
    app.btn_move_models = tk.Button(settings_frame, text="Перенести модели…", command=app.move_models_to_new_folder)
    app.btn_move_models.grid(row=0, column=3, padx=(4, 0))
    app._move_buttons.append(app.btn_move_models)

    tk.Label(settings_frame, text="Микрофон:").grid(row=1, column=0, sticky="w", pady=2)
    app.mic_var = tk.StringVar()
    app.mic_combo = ttk.Combobox(settings_frame, textvariable=app.mic_var, state="readonly")
    app.mic_combo.grid(row=1, column=1, sticky="ew", padx=4, pady=2)
    app.mic_combo.bind("<<ComboboxSelected>>", app.on_mic_selected)
    tk.Button(settings_frame, text="Обновить", command=app.refresh_mics).grid(row=1, column=2)
    app.mic_map = {}
    app.refresh_mics()

    tk.Label(settings_frame, text="Что слушать:").grid(row=6, column=0, sticky="w", pady=2)
    source_frame = tk.Frame(settings_frame)
    source_frame.grid(row=6, column=1, columnspan=2, sticky="ew", padx=4, pady=2)
    app.source_labels = {
        "mic": "Микрофон",
        "system": "Системный звук (аудиовыход)",
        "all": "Микрофон + системный звук (все звуки)",
    }
    app.source_label_to_code = {label: code for code, label in app.source_labels.items()}
    app.source_var = tk.StringVar(value=app.source_labels[app.audio_source])
    app.source_combo = ttk.Combobox(source_frame, textvariable=app.source_var, values=list(app.source_labels.values()), state="readonly", width=32)
    app.source_combo.pack(side="left")
    app.source_combo.bind("<<ComboboxSelected>>", app.on_audio_source_changed)
    tk.Label(source_frame, text="Выход:").pack(side="left", padx=(8, 2))
    app.output_var = tk.StringVar()
    app.output_combo = ttk.Combobox(source_frame, textvariable=app.output_var, state="readonly", width=32)
    app.output_combo.pack(side="left", fill="x", expand=True)
    app.output_combo.bind("<<ComboboxSelected>>", app.on_output_selected)
    tk.Button(source_frame, text="Обновить", command=app.refresh_output_devices).pack(side="left", padx=(4, 0))
    app.output_map = {}
    app.refresh_output_devices()

    tk.Label(settings_frame, text="Модель LLM:").grid(row=7, column=0, sticky="w", pady=2)
    llm_model_frame = tk.Frame(settings_frame)
    llm_model_frame.grid(row=7, column=1, columnspan=2, sticky="w", padx=4, pady=2)
    app.llm_model_labels = {
        "giga600m": "Лёгкая — giga600m (быстрее)",
        "giga3b": "Точная — giga3b (точнее, дольше)",
    }
    app.llm_model_label_to_id = {label: model_id for model_id, label in app.llm_model_labels.items()}
    app.llm_model_var = tk.StringVar(value=app.llm_model_labels[app.llm_model])
    app.llm_model_combo = ttk.Combobox(
        llm_model_frame, textvariable=app.llm_model_var,
        values=list(app.llm_model_labels.values()), state="readonly", width=34,
    )
    app.llm_model_combo.pack(side="left")
    app.llm_model_combo.bind("<<ComboboxSelected>>", app.on_llm_model_changed)

    tk.Label(settings_frame, text="Язык интерфейса:").grid(row=8, column=0, sticky="w", pady=2)
    language_ui_frame = tk.Frame(settings_frame)
    language_ui_frame.grid(row=8, column=1, columnspan=2, sticky="w", padx=4, pady=2)
    app.ui_language_var = tk.StringVar(value="English" if app.ui_language == "en" else "Русский")
    app.ui_language_combo = ttk.Combobox(
        language_ui_frame, textvariable=app.ui_language_var,
        values=["Русский", "English"], state="readonly", width=14,
    )
    app.ui_language_combo.pack(side="left")
    app.ui_language_combo.bind("<<ComboboxSelected>>", app.on_ui_language_changed)

    tk.Label(settings_frame, text="Движок распознавания:").grid(row=9, column=0, sticky="w", pady=2)
    asr_frame = tk.Frame(settings_frame)
    asr_frame.grid(row=9, column=1, columnspan=2, sticky="w", padx=4, pady=2)
    app.asr_provider_labels = {
        "type": "Установленный Type (GigaAM v4)",
        "open": "Открытая GigaAM-v4 (MIT)",
    }
    app.asr_provider_label_to_code = {label: code for code, label in app.asr_provider_labels.items()}
    app.asr_provider_var = tk.StringVar(value=app.asr_provider_labels[app.current_asr_provider()])
    app.asr_provider_combo = ttk.Combobox(
        asr_frame, textvariable=app.asr_provider_var,
        values=list(app.asr_provider_labels.values()), state="readonly", width=34,
    )
    app.asr_provider_combo.pack(side="left")
    app.asr_provider_combo.bind("<<ComboboxSelected>>", app.on_asr_provider_changed)

    tk.Label(settings_frame, text="Горячая клавиша:").grid(row=2, column=0, sticky="w", pady=2)
    app.hotkey_var = tk.StringVar(value=app.hotkey_spec)
    tk.Entry(settings_frame, textvariable=app.hotkey_var, width=20).grid(row=2, column=1, sticky="w", padx=4, pady=2)
    tk.Button(settings_frame, text="Применить", command=app.apply_hotkey).grid(row=2, column=2, sticky="w")

    tk.Label(settings_frame, text="Выгружать модель через, с:").grid(row=3, column=0, sticky="w", pady=2)
    idle_inner = tk.Frame(settings_frame)
    idle_inner.grid(row=3, column=1, columnspan=2, sticky="w", padx=4, pady=2)
    app.idle_var = tk.StringVar(value=str(app.idle_unload_sec))
    app.idle_spin = tk.Spinbox(idle_inner, from_=5, to=86400, increment=5, textvariable=app.idle_var, width=8, command=app.apply_idle_timeout)
    app.idle_spin.pack(side="left")
    app.idle_spin.bind("<Return>", lambda _e: app.apply_idle_timeout())
    app.idle_spin.bind("<FocusOut>", lambda _e: app.apply_idle_timeout())
    tk.Button(idle_inner, text="Применить", command=app.apply_idle_timeout).pack(side="left", padx=6)

    audio_row = tk.Frame(settings_frame)
    audio_row.grid(row=4, column=0, columnspan=3, sticky="ew", pady=2)
    app.save_audio_var = tk.BooleanVar(value=bool(app.settings.get("save_audio", True)))
    tk.Checkbutton(audio_row, text="Сохранять аудио", variable=app.save_audio_var, command=app.save_settings).pack(side="left")
    app.audio_var = tk.StringVar(value=app.audio_dir)
    tk.Entry(audio_row, textvariable=app.audio_var).pack(side="left", fill="x", expand=True, padx=4)
    tk.Button(audio_row, text="Папка…", command=app.pick_audio_folder).pack(side="left")
    tk.Button(audio_row, text="Очистить", command=app.clear_audio_files).pack(side="left", padx=(4, 0))

    notes_row = tk.Frame(settings_frame)
    notes_row.grid(row=5, column=0, columnspan=3, sticky="ew", pady=2)
    app.note_files_var = tk.BooleanVar(value=bool(app.settings.get("note_files_enabled", False)))
    tk.Checkbutton(notes_row, text="Сохранять заметки файлами", variable=app.note_files_var, command=app.save_settings).pack(side="left")
    app.notes_var = tk.StringVar(value=app.notes_dir)
    tk.Entry(notes_row, textvariable=app.notes_var).pack(side="left", fill="x", expand=True, padx=4)
    tk.Button(notes_row, text="Папка…", command=app.pick_notes_folder).pack(side="left")

    check_frame = tk.Frame(root)
    check_frame.pack(fill="x", padx=10, pady=(4, 0))
    app.auto_paste_var = tk.BooleanVar(value=bool(app.settings.get("auto_paste", True)))
    tk.Checkbutton(check_frame, text="Вставлять в активное окно (Ctrl+V)", variable=app.auto_paste_var, command=app.save_settings).pack(side="left")
    app.llm_var = tk.BooleanVar(value=bool(app.settings.get("llm_enabled", False)))
    tk.Checkbutton(check_frame, text="Улучшать локальной LLM (GigaEdit)", variable=app.llm_var, command=app.on_llm_toggle).pack(side="left", padx=8)
    app.sound_var = tk.BooleanVar(value=bool(app.settings.get("sound_cues", False)))
    tk.Checkbutton(check_frame, text="Звуковые сигналы", variable=app.sound_var, command=app.save_settings).pack(side="left")

    startup_frame = tk.Frame(root)
    startup_frame.pack(fill="x", padx=10, pady=(2, 0))
    app.autostart_var = tk.BooleanVar(value=win_utils.is_autostart_enabled(AUTOSTART_NAME))
    tk.Checkbutton(startup_frame, text="Автозапуск при входе в Windows", variable=app.autostart_var, command=app.apply_autostart).pack(side="left")
    app.auto_download_var = tk.BooleanVar(value=app.auto_download_models)
    tk.Checkbutton(startup_frame, text="Автоскачивание моделей", variable=app.auto_download_var, command=app.save_settings).pack(side="left", padx=(12, 0))
    tk.Label(startup_frame, text="Режим активации:").pack(side="left", padx=(16, 3))
    app.activation_var = tk.StringVar(value="Удерживать" if app.activation_mode == "hold" else "Переключатель")
    app.activation_combo = ttk.Combobox(startup_frame, textvariable=app.activation_var, values=["Переключатель", "Удерживать"], width=14, state="readonly")
    app.activation_combo.pack(side="left")
    app.activation_combo.bind("<<ComboboxSelected>>", app.on_activation_mode_changed)

    cloud_frame = tk.LabelFrame(root, text="Облачное распознавание (опционально, OpenAI-совместимый API)", padx=6, pady=4)
    cloud_frame.pack(fill="x", padx=10, pady=(4, 0))
    cloud_frame.columnconfigure(1, weight=1)
    app.cloud_var = tk.BooleanVar(value=app.cloud_enabled)
    tk.Checkbutton(cloud_frame, text="Использовать облачный API", variable=app.cloud_var, command=app.save_settings).grid(row=0, column=0, sticky="w")
    tk.Label(cloud_frame, text="Язык:").grid(row=0, column=1, sticky="e")
    app.language_var = tk.StringVar(value=app.language)
    language_combo = ttk.Combobox(cloud_frame, textvariable=app.language_var, values=["ru", "en", "auto"], width=6, state="readonly")
    language_combo.grid(row=0, column=2, sticky="w", padx=4)
    language_combo.bind("<<ComboboxSelected>>", lambda _e: app.save_settings())
    app.cloud_url_var = tk.StringVar(value=app.cloud_base_url)
    app.cloud_model_var = tk.StringVar(value=app.cloud_model)
    app.cloud_key_var = tk.StringVar(value=app.cloud_api_key)
    tk.Label(cloud_frame, text="URL:").grid(row=1, column=0, sticky="w")
    tk.Entry(cloud_frame, textvariable=app.cloud_url_var).grid(row=1, column=1, columnspan=2, sticky="ew", padx=4, pady=1)
    tk.Label(cloud_frame, text="Модель:").grid(row=2, column=0, sticky="w")
    tk.Entry(cloud_frame, textvariable=app.cloud_model_var).grid(row=2, column=1, columnspan=2, sticky="ew", padx=4, pady=1)
    tk.Label(cloud_frame, text="API-ключ:").grid(row=3, column=0, sticky="w")
    tk.Entry(cloud_frame, textvariable=app.cloud_key_var, show="*").grid(row=3, column=1, columnspan=2, sticky="ew", padx=4, pady=1)

    llm_open_frame = tk.LabelFrame(root, text="LLM-постобработка (OpenAI-совместимый сервер)", padx=6, pady=4)
    llm_open_frame.pack(fill="x", padx=10, pady=(4, 0))
    llm_open_frame.columnconfigure(1, weight=1)
    tk.Label(llm_open_frame, text="URL:").grid(row=0, column=0, sticky="w")
    app.open_llm_url_var = tk.StringVar(value=app.open_llm_url)
    tk.Entry(llm_open_frame, textvariable=app.open_llm_url_var).grid(row=0, column=1, sticky="ew", padx=4, pady=1)
    tk.Label(llm_open_frame, text="Модель:").grid(row=0, column=2, sticky="w")
    app.open_llm_model_var = tk.StringVar(value=app.open_llm_model)
    tk.Entry(llm_open_frame, textvariable=app.open_llm_model_var).grid(row=0, column=3, sticky="ew", padx=4, pady=1)

    app.hint = tk.Label(root, text="", anchor="w", fg="#333")
    app.hint.pack(fill="x", padx=10, pady=(4, 0))
    app.update_label = tk.Label(root, text="Обновления: проверка не выполнялась", anchor="w", fg="#555")
    app.update_label.pack(fill="x", padx=10, pady=(2, 4))

    app.text = tk.Text(root, height=8, wrap="word", font=("Segoe UI", 10))
    app.text.pack(fill="both", expand=True, padx=10, pady=(0, 10))

    app.restart_hotkey(app.hotkey_spec, initial=True)

    try:
        app.tray = win_utils.TrayIcon(lambda event: app.events.put(("tray", event)))
        app.tray.start()
        app.tray.ready.wait(2)
        if app.tray.failed.is_set():
            app.tray = None
    except Exception:
        app.tray = None

    for widget in (app.status, app.mem, app.hint, app.update_label):
        app.hook_text(widget)
    app.apply_language()
    app.apply_tooltips(app.root)
    app.add_tooltip(app.mic_combo, TOOLTIPS.get("Микрофон:"))
    app.add_tooltip(app.source_combo, TOOLTIPS.get("Что слушать:"))
    app.add_tooltip(app.output_combo, TOOLTIPS.get("Выход:"))
    app.add_tooltip(app.idle_spin, TOOLTIPS.get("Выгружать модель через, с:"))
    app.add_tooltip(app.llm_model_combo, TOOLTIPS.get("Модель LLM:"))
    app.add_tooltip(app.ui_language_combo, TOOLTIPS.get("Язык интерфейса:"))
    app.add_tooltip(app.asr_provider_combo, TOOLTIPS.get("Движок распознавания:"))

    root.protocol("WM_DELETE_WINDOW", app.on_close)
    app.update_memory()
    app._worker_thread = threading.Thread(target=app._worker_loop, daemon=True)
    app._worker_thread.start()
    root.after(80, app._poll_events)
    root.after(1200, app.check_updates_async)
    if not app.asr_provider:
        root.after(400, app.show_first_run_dialog)

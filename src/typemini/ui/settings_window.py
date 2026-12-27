# Окно настроек TypeMini: вкладки «Основные», «Аудио», «Модели» и «LLM и облако».
import tkinter as tk
from tkinter import ttk
from typing import Any

from ..app_config import AUTOSTART_NAME
from ..platform_win import win_utils


def build_settings_window(app: Any) -> tk.Toplevel:
    """Создаёт скрытое окно настроек и наполняет его вкладками.

    Args:
        app: Экземпляр MiniTypeUI, к которому привязываются виджеты и переменные настроек.

    Returns:
        Созданное окно настроек (скрытое до открытия пользователем).
    """
    window = tk.Toplevel(app.root)
    app.settings_window = window
    window.title("Настройки")
    window.minsize(560, 500)
    try:
        window.transient(app.root)
    except Exception:
        pass
    window.withdraw()

    notebook = ttk.Notebook(window)
    notebook.pack(fill="both", expand=True, padx=10, pady=(10, 6))
    app.settings_notebook = notebook

    tab_main = ttk.Frame(notebook, padding=10)
    tab_audio = ttk.Frame(notebook, padding=10)
    tab_models = ttk.Frame(notebook, padding=10)
    tab_llm = ttk.Frame(notebook, padding=10)
    notebook.add(tab_main, text="Основные")
    notebook.add(tab_audio, text="Аудио")
    notebook.add(tab_models, text="Модели")
    notebook.add(tab_llm, text="LLM и облако")

    _build_general_tab(app, tab_main)
    _build_audio_tab(app, tab_audio)
    _build_models_tab(app, tab_models)
    _build_llm_tab(app, tab_llm)

    bottom = tk.Frame(window)
    bottom.pack(fill="x", padx=10, pady=(0, 10))
    tk.Button(bottom, text="Закрыть", command=app.close_settings).pack(side="right")
    window.protocol("WM_DELETE_WINDOW", app.close_settings)
    return window


def _build_general_tab(app: Any, parent: Any) -> None:
    """Создаёт виджеты вкладки «Основные».

    Args:
        app: Экземпляр MiniTypeUI.
        parent: Родительский фрейм вкладки.
    """
    parent.columnconfigure(1, weight=1)

    tk.Label(parent, text="Язык интерфейса:").grid(row=0, column=0, sticky="w", pady=2)
    language_ui_frame = tk.Frame(parent)
    language_ui_frame.grid(row=0, column=1, sticky="w", padx=4, pady=2)
    app.ui_language_var = tk.StringVar(value="English" if app.ui_language == "en" else "Русский")
    app.ui_language_combo = ttk.Combobox(
        language_ui_frame, textvariable=app.ui_language_var,
        values=["Русский", "English"], state="readonly", width=14,
    )
    app.ui_language_combo.pack(side="left")
    app.ui_language_combo.bind("<<ComboboxSelected>>", app.on_ui_language_changed)

    tk.Label(parent, text="Горячая клавиша:").grid(row=1, column=0, sticky="w", pady=2)
    hotkey_frame = tk.Frame(parent)
    hotkey_frame.grid(row=1, column=1, sticky="ew", padx=4, pady=2)
    app.hotkey_var = tk.StringVar(value=app.hotkey_spec)
    tk.Entry(hotkey_frame, textvariable=app.hotkey_var, width=20).pack(side="left")
    tk.Button(hotkey_frame, text="Применить", command=app.apply_hotkey).pack(side="left", padx=(6, 0))

    tk.Label(parent, text="Режим активации:").grid(row=2, column=0, sticky="w", pady=2)
    activation_frame = tk.Frame(parent)
    activation_frame.grid(row=2, column=1, sticky="w", padx=4, pady=2)
    app.activation_var = tk.StringVar(value="Удерживать" if app.activation_mode == "hold" else "Переключатель")
    app.activation_combo = ttk.Combobox(
        activation_frame, textvariable=app.activation_var,
        values=["Переключатель", "Удерживать"], width=14, state="readonly",
    )
    app.activation_combo.pack(side="left")
    app.activation_combo.bind("<<ComboboxSelected>>", app.on_activation_mode_changed)

    tk.Label(parent, text="Выгружать модель через, с:").grid(row=3, column=0, sticky="w", pady=2)
    idle_inner = tk.Frame(parent)
    idle_inner.grid(row=3, column=1, sticky="w", padx=4, pady=2)
    app.idle_var = tk.StringVar(value=str(app.idle_unload_sec))
    app.idle_spin = tk.Spinbox(
        idle_inner, from_=5, to=86400, increment=5, textvariable=app.idle_var, width=8,
        command=app.apply_idle_timeout,
    )
    app.idle_spin.pack(side="left")
    app.idle_spin.bind("<Return>", lambda _e: app.apply_idle_timeout())
    app.idle_spin.bind("<FocusOut>", lambda _e: app.apply_idle_timeout())
    tk.Button(idle_inner, text="Применить", command=app.apply_idle_timeout).pack(side="left", padx=6)

    check_frame = tk.Frame(parent)
    check_frame.grid(row=4, column=0, columnspan=2, sticky="w", pady=(8, 2))
    app.auto_paste_var = tk.BooleanVar(value=bool(app.settings.get("auto_paste", True)))
    tk.Checkbutton(check_frame, text="Вставлять в активное окно (Ctrl+V)", variable=app.auto_paste_var, command=app.save_settings).pack(side="left")
    app.sound_var = tk.BooleanVar(value=bool(app.settings.get("sound_cues", False)))
    tk.Checkbutton(check_frame, text="Звуковые сигналы", variable=app.sound_var, command=app.save_settings).pack(side="left", padx=(12, 0))

    startup_frame = tk.Frame(parent)
    startup_frame.grid(row=5, column=0, columnspan=2, sticky="w", pady=2)
    app.autostart_var = tk.BooleanVar(value=win_utils.is_autostart_enabled(AUTOSTART_NAME))
    tk.Checkbutton(startup_frame, text="Автозапуск при входе в Windows", variable=app.autostart_var, command=app.apply_autostart).pack(side="left")
    app.auto_download_var = tk.BooleanVar(value=app.auto_download_models)
    tk.Checkbutton(startup_frame, text="Автоскачивание моделей", variable=app.auto_download_var, command=app.save_settings).pack(side="left", padx=(12, 0))


def _build_audio_tab(app: Any, parent: Any) -> None:
    """Создаёт виджеты вкладки «Аудио».

    Args:
        app: Экземпляр MiniTypeUI.
        parent: Родительский фрейм вкладки.
    """
    parent.columnconfigure(1, weight=1)

    tk.Label(parent, text="Микрофон:").grid(row=0, column=0, sticky="w", pady=2)
    mic_frame = tk.Frame(parent)
    mic_frame.grid(row=0, column=1, sticky="ew", padx=4, pady=2)
    app.mic_var = tk.StringVar()
    app.mic_combo = ttk.Combobox(mic_frame, textvariable=app.mic_var, state="readonly")
    app.mic_combo.pack(side="left", fill="x", expand=True)
    app.mic_combo.bind("<<ComboboxSelected>>", app.on_mic_selected)
    tk.Button(mic_frame, text="Обновить", command=app.refresh_mics).pack(side="left", padx=(6, 0))
    app.mic_map = {}
    app.refresh_mics()

    tk.Label(parent, text="Что слушать:").grid(row=1, column=0, sticky="w", pady=2)
    source_frame = tk.Frame(parent)
    source_frame.grid(row=1, column=1, sticky="ew", padx=4, pady=2)
    app.source_labels = {
        "mic": "Микрофон",
        "system": "Системный звук (аудиовыход)",
        "all": "Микрофон + системный звук (все звуки)",
    }
    app.source_label_to_code = {label: code for code, label in app.source_labels.items()}
    app.source_var = tk.StringVar(value=app.source_labels[app.audio_source])
    app.source_combo = ttk.Combobox(
        source_frame, textvariable=app.source_var,
        values=list(app.source_labels.values()), state="readonly", width=32,
    )
    app.source_combo.pack(side="left", fill="x", expand=True)
    app.source_combo.bind("<<ComboboxSelected>>", app.on_audio_source_changed)

    tk.Label(parent, text="Выход:").grid(row=2, column=0, sticky="w", pady=2)
    output_frame = tk.Frame(parent)
    output_frame.grid(row=2, column=1, sticky="ew", padx=4, pady=2)
    app.output_var = tk.StringVar()
    app.output_combo = ttk.Combobox(output_frame, textvariable=app.output_var, state="readonly", width=32)
    app.output_combo.pack(side="left", fill="x", expand=True)
    app.output_combo.bind("<<ComboboxSelected>>", app.on_output_selected)
    tk.Button(output_frame, text="Обновить", command=app.refresh_output_devices).pack(side="left", padx=(6, 0))
    app.output_map = {}
    app.refresh_output_devices()

    audio_row = tk.Frame(parent)
    audio_row.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(10, 2))
    app.save_audio_var = tk.BooleanVar(value=bool(app.settings.get("save_audio", True)))
    tk.Checkbutton(audio_row, text="Сохранять аудио", variable=app.save_audio_var, command=app.save_settings).pack(side="left")
    app.audio_var = tk.StringVar(value=app.audio_dir)
    tk.Entry(audio_row, textvariable=app.audio_var, state="readonly").pack(side="left", fill="x", expand=True, padx=4)
    tk.Button(audio_row, text="Папка…", command=app.pick_audio_folder).pack(side="left")
    tk.Button(audio_row, text="Очистить", command=app.clear_audio_files).pack(side="left", padx=(4, 0))

    notes_row = tk.Frame(parent)
    notes_row.grid(row=4, column=0, columnspan=2, sticky="ew", pady=2)
    app.note_files_var = tk.BooleanVar(value=bool(app.settings.get("note_files_enabled", False)))
    tk.Checkbutton(notes_row, text="Сохранять заметки файлами", variable=app.note_files_var, command=app.save_settings).pack(side="left")
    app.notes_var = tk.StringVar(value=app.notes_dir)
    tk.Entry(notes_row, textvariable=app.notes_var, state="readonly").pack(side="left", fill="x", expand=True, padx=4)
    tk.Button(notes_row, text="Папка…", command=app.pick_notes_folder).pack(side="left")


def _build_models_tab(app: Any, parent: Any) -> None:
    """Создаёт виджеты вкладки «Модели».

    Args:
        app: Экземпляр MiniTypeUI.
        parent: Родительский фрейм вкладки.
    """
    parent.columnconfigure(1, weight=1)

    tk.Label(parent, text="Папка модели:").grid(row=0, column=0, sticky="w", pady=2)
    model_frame = tk.Frame(parent)
    model_frame.grid(row=0, column=1, sticky="ew", padx=4, pady=2)
    app.model_var = tk.StringVar(value=app.model_root)
    tk.Entry(model_frame, textvariable=app.model_var, state="readonly").pack(side="left", fill="x", expand=True)
    tk.Button(model_frame, text="Выбрать…", command=app.pick_model_folder).pack(side="left", padx=(6, 0))
    app.btn_move_models = tk.Button(model_frame, text="Перенести модели…", command=app.move_models_to_new_folder)
    app.btn_move_models.pack(side="left", padx=(6, 0))
    app._move_buttons.append(app.btn_move_models)

    tk.Label(parent, text="Движок распознавания:").grid(row=1, column=0, sticky="w", pady=2)
    asr_frame = tk.Frame(parent)
    asr_frame.grid(row=1, column=1, sticky="w", padx=4, pady=2)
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

    actions_frame = tk.Frame(parent)
    actions_frame.grid(row=2, column=0, columnspan=2, sticky="w", pady=(10, 2))
    app.btn_models = tk.Button(actions_frame, text="Модели…", command=app.open_models_dialog)
    app.btn_models.pack(side="left")
    app.btn_unload = tk.Button(actions_frame, text="Выгрузить движок", command=app.stop_engine, state="disabled")
    app.btn_unload.pack(side="left", padx=(6, 0))


def _build_llm_tab(app: Any, parent: Any) -> None:
    """Создаёт виджеты вкладки «LLM и облако».

    Args:
        app: Экземпляр MiniTypeUI.
        parent: Родительский фрейм вкладки.
    """
    parent.columnconfigure(1, weight=1)

    tk.Label(parent, text="Модель LLM:").grid(row=0, column=0, sticky="w", pady=2)
    llm_model_frame = tk.Frame(parent)
    llm_model_frame.grid(row=0, column=1, sticky="w", padx=4, pady=2)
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

    llm_check_frame = tk.Frame(parent)
    llm_check_frame.grid(row=1, column=0, columnspan=2, sticky="w", pady=2)
    app.llm_var = tk.BooleanVar(value=bool(app.settings.get("llm_enabled", False)))
    tk.Checkbutton(
        llm_check_frame, text="Улучшать локальной LLM (GigaEdit)",
        variable=app.llm_var, command=app.on_llm_toggle,
    ).pack(side="left")

    llm_open_frame = tk.LabelFrame(parent, text="LLM-постобработка (OpenAI-совместимый сервер)", padx=6, pady=4)
    llm_open_frame.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 4))
    llm_open_frame.columnconfigure(1, weight=1)
    tk.Label(llm_open_frame, text="URL:").grid(row=0, column=0, sticky="w")
    app.open_llm_url_var = tk.StringVar(value=app.open_llm_url)
    tk.Entry(llm_open_frame, textvariable=app.open_llm_url_var).grid(row=0, column=1, sticky="ew", padx=4, pady=1)
    tk.Label(llm_open_frame, text="Модель:").grid(row=0, column=2, sticky="w")
    app.open_llm_model_var = tk.StringVar(value=app.open_llm_model)
    tk.Entry(llm_open_frame, textvariable=app.open_llm_model_var).grid(row=0, column=3, sticky="ew", padx=4, pady=1)

    cloud_frame = tk.LabelFrame(parent, text="Облачное распознавание (опционально, OpenAI-совместимый API)", padx=6, pady=4)
    cloud_frame.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(4, 4))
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

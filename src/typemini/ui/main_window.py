# Сборка компактного главного окна TypeMini («диктофон») и запуск фоновых подсистем.
import threading
import tkinter as tk
from typing import Any

from ..platform_win import win_utils
from .settings_window import build_settings_window
from .ui_tooltip import TOOLTIPS


def _build_main_menu(app: Any) -> tk.Menu:
    """Создаёт компактное меню «⋯» с дополнительными действиями.

    Args:
        app: Экземпляр MiniTypeUI.

    Returns:
        Настроенное выпадающее меню Tk.
    """
    menu = tk.Menu(app.root, tearoff=0)
    menu.add_command(label="История", command=app.open_history)
    menu.add_command(label="Календарь…", command=app.open_calendar_window)
    menu.add_command(label="Словарь…", command=app.open_vocab_window)
    menu.add_separator()
    menu.add_command(label="Проверить обновления", command=app.check_updates_async)
    menu.add_command(label="Скрыть в трей", command=app.hide_to_tray)
    menu.add_separator()
    menu.add_command(label="Выход", command=app.exit_app)
    return menu


def build_main_window(app: Any) -> None:
    """Создаёт компактное главное окно и запускает фоновые подсистемы приложения.

    Args:
        app: Экземпляр MiniTypeUI, для которого строится окно.
    """
    root = app.root
    root.title("Type mini — лёгкая оболочка")
    root.minsize(520, 400)
    app.place_main_window(560, 480)

    header = tk.Frame(root)
    header.pack(fill="x", padx=12, pady=(10, 4))
    app.status = tk.Label(header, text="Движок выгружен", anchor="w", font=("Segoe UI", 12, "bold"))
    app.status.pack(side="left", fill="x", expand=True)
    app.btn_settings = tk.Button(header, text="Настройки…", command=app.open_settings)
    app.btn_settings.pack(side="right", padx=(6, 0))
    app.btn_menu = tk.Menubutton(header, text="⋯", relief="raised", padx=4)
    app.main_menu = _build_main_menu(app)
    app.btn_menu.config(menu=app.main_menu)
    app.btn_menu.pack(side="right")

    controls = tk.Frame(root)
    controls.pack(fill="x", padx=12, pady=(2, 4))
    app.btn_dictate = tk.Button(
        controls, text="Начать диктовку", command=app.toggle_recording,
        font=("Segoe UI", 11, "bold"), padx=14, pady=6,
    )
    app.btn_dictate.pack(side="left")
    app.btn_meeting = tk.Button(controls, text="Встреча", command=app.toggle_meeting, padx=10, pady=6)
    app.btn_meeting.pack(side="left", padx=(8, 0))

    app.hint = tk.Label(root, text="", anchor="w", fg="#333")
    app.hint.pack(fill="x", padx=12, pady=(0, 4))

    app.text = tk.Text(root, height=10, wrap="word", font=("Segoe UI", 10))
    app.text.pack(fill="both", expand=True, padx=12, pady=(0, 6))

    actions = tk.Frame(root)
    actions.pack(fill="x", padx=12, pady=(0, 4))
    app.btn_wav = tk.Button(actions, text="Распознать WAV…", command=app.pick_wav)
    app.btn_wav.pack(side="left")
    app.btn_copy = tk.Button(actions, text="Копировать", command=app.copy_text)
    app.btn_copy.pack(side="left", padx=(6, 0))
    app.btn_export = tk.Button(actions, text="Экспорт текста…", command=app.export_current_text)
    app.btn_export.pack(side="left", padx=(6, 0))
    app.btn_improve = tk.Button(actions, text="Улучшить текст (LLM)", command=app.process_current_text)
    app.btn_improve.pack(side="left", padx=(6, 0))

    footer = tk.Frame(root)
    footer.pack(fill="x", padx=12, pady=(0, 8))
    app.mem = tk.Label(footer, text="", anchor="w", fg="#555", font=("Segoe UI", 8))
    app.mem.pack(fill="x")
    app.update_label = tk.Label(
        footer, text="Обновления: проверка не выполнялась", anchor="w", fg="#555", font=("Segoe UI", 8),
    )
    app.update_label.pack(fill="x")

    build_settings_window(app)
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

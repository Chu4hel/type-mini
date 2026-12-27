# Точка входа TypeMini: композиция миксинов, запуск Tkinter-оболочки и совместимые реэкспорты.
import os
import subprocess  # noqa: F401  (используется тестами через mini_ui.subprocess)
import sys
import tkinter as tk  # noqa: F401  (используется тестами через mini_ui.tk)
from tkinter import filedialog, messagebox  # noqa: F401

if not __package__:
    # Прямой запуск файла (например, из автозапуска Windows): делаем пакет импортируемым.
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    __package__ = "typemini"

from .audio import wasapi_audio  # noqa: F401
from .platform_win import win_utils  # noqa: F401
from .speech import model_manager, open_asr  # noqa: F401
from .app_config import (  # noqa: F401
    AUTOSTART_NAME,
    BASE_DIR,
    CREATE_NO_WINDOW,
    DEFAULT_MODEL_ROOT,
    ENGINE,
    HOTKEY_SPEC,
    IDLE_UNLOAD_SEC,
    NODE,
    SEEN_FILE,
    SETTINGS_DIR,
    SETTINGS_FILE,
    SHELL_VERSION,
    UPDATE_URL,
)
from .core.dialogs import install_dialog_translation as _install_dialog_translation
from .core.settings_store import load_settings, save_settings_file  # noqa: F401
from .core.system_info import PROCESS_MEMORY_COUNTERS, private_mb  # noqa: F401
from .platform_win.hotkeys import parse_hotkey  # noqa: F401
from .ui.app_state import init_app_state
from .ui.main_window import build_main_window
from .ui.mixins.calendar import CalendarMixin
from .ui.mixins.engine_events import EngineEventsMixin
from .ui.mixins.engine_worker import EngineWorkerMixin
from .ui.mixins.history import HistoryMixin
from .ui.mixins.language import LanguageMixin
from .ui.mixins.lifecycle import LifecycleMixin
from .ui.mixins.models import ModelsMixin
from .ui.mixins.recording import RecordingMixin
from .ui.mixins.settings import SettingsMixin
from .ui.mixins.text_actions import TextActionsMixin
from .ui.mixins.transcription import TranscriptionMixin
from .ui.mixins.vocab import VocabMixin
from .ui.updates import (  # noqa: F401
    UpdatesMixin,
    fetch_latest_update,
    is_newer_version,
    read_seen_version,
    write_seen_version,
)
from .platform_win.win_utils import (  # noqa: F401
    MOD_ALT,
    MOD_CONTROL,
    MOD_NOREPEAT,
    MOD_SHIFT,
    MOD_WIN,
    GlobalHotkey,
    GlobalKeyHook,
    MicRecorder,
    TrayIcon,
    get_secondary_work_area,
    is_autostart_enabled,
    list_input_devices,
    modifiers_currently_down,
    send_ctrl_v,
    set_autostart,
)

_install_dialog_translation()


class MiniTypeUI(
    SettingsMixin,
    ModelsMixin,
    EngineWorkerMixin,
    EngineEventsMixin,
    TranscriptionMixin,
    RecordingMixin,
    TextActionsMixin,
    HistoryMixin,
    CalendarMixin,
    VocabMixin,
    UpdatesMixin,
    LanguageMixin,
    LifecycleMixin,
):
    """Композиция модульных миксинов приложения TypeMini."""

    def __init__(self, root: tk.Tk) -> None:
        """Инициализирует состояние приложения и строит главное окно.

        Args:
            root: Корневое окно Tkinter.
        """
        init_app_state(self, root)
        build_main_window(self)


def main() -> None:
    """Запускает Tkinter-оболочку TypeMini."""
    application = tk.Tk()
    MiniTypeUI(application)
    application.mainloop()


if __name__ == "__main__":
    main()

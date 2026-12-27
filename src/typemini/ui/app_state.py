# Загрузка сохранённых настроек и инициализация состояния приложения.
import os
import queue
import threading
from typing import Any

from ..app_config import DEFAULT_MODEL_ROOT, HOTKEY_SPEC, IDLE_UNLOAD_SEC
from ..core import i18n
from ..core.settings_store import load_settings
from ..speech import open_asr, semantic_search
from ..storage import history_store as history
from ..storage import vocab_store


def init_app_state(app: Any, root: Any) -> None:
    """Заполняет начальное состояние MiniTypeUI из settings.json и значений по умолчанию.

    Args:
        app: Экземпляр MiniTypeUI, чьё состояние инициализируется.
        root: Корневое окно Tkinter.
    """
    app.root = root
    app.proc = None
    app.next_id = 1
    app.recording = False
    app.recorder = None
    app.events = queue.Queue()
    app.hotkey = None
    app.tray = None
    app.history_window = None
    app.history_entries = []
    app.llm_active = False
    app.llm_error = None
    app.meeting_recording = False
    app.settings = load_settings()
    app.ui_language = str(app.settings.get("ui_language") or "ru")
    if app.ui_language not in ("ru", "en"):
        app.ui_language = "ru"
    i18n.set_language(app.ui_language)

    app.idle_unload_sec = app._int_setting("idle_unload_sec", IDLE_UNLOAD_SEC, minimum=5)
    app.model_root = str(
        app.settings.get("model_root")
        or os.environ.get("GIGATYPE_MODEL_ROOT")
        or DEFAULT_MODEL_ROOT
    )
    app.hotkey_spec = str(app.settings.get("hotkey") or HOTKEY_SPEC)
    app.mic_device = app.settings.get("mic_device", None)
    try:
        app.mic_device = None if app.mic_device in (None, "", "default") else int(app.mic_device)
    except (TypeError, ValueError):
        app.mic_device = None
    app.audio_dir = str(app.settings.get("audio_dir") or history.DEFAULT_AUDIO_DIR)
    app.notes_dir = str(app.settings.get("notes_dir") or history.DEFAULT_NOTES_DIR)
    app.cloud_enabled = bool(app.settings.get("cloud_enabled", False))
    app.cloud_base_url = str(app.settings.get("cloud_base_url") or "https://api.openai.com/v1")
    app.cloud_model = str(app.settings.get("cloud_model") or "whisper-1")
    app.cloud_api_key = str(app.settings.get("cloud_api_key") or "")
    app.language = str(app.settings.get("language") or "ru")
    app.activation_mode = str(app.settings.get("activation_mode") or "toggle")
    if app.activation_mode not in ("toggle", "hold"):
        app.activation_mode = "toggle"
    app.audio_source = str(app.settings.get("audio_source") or "mic")
    if app.audio_source not in ("mic", "system", "all"):
        app.audio_source = "mic"
    app.output_device_id = str(app.settings.get("output_device_id") or "")
    app.auto_download_models = bool(app.settings.get("auto_download_models", True))
    app.asr_provider = str(app.settings.get("asr_provider") or "")
    if app.asr_provider not in ("type", "open"):
        app.asr_provider = ""
    app.open_model_dir = str(app.settings.get("open_model_dir") or open_asr.default_model_dir())
    app.open_llm_url = str(app.settings.get("open_llm_url") or "http://127.0.0.1:11434/v1")
    app.open_llm_model = str(app.settings.get("open_llm_model") or "")
    app._open_unload_after_id = None
    app.first_run_dialog = None
    app._jobs = queue.Queue()
    app._worker_busy = False
    app._engine_lock = threading.Lock()
    app._engine_queue = None
    app._engine_reader = None
    app._processing_text = False
    app._pending_transcripts = 0
    app._paste_pending = []
    app._paste_retry_id = None
    app._paste_restore_text = None
    app._paste_restore_after_id = None
    app._paste_session_mode = None
    app._paste_last_text = None
    app.llm_model = str(app.settings.get("llm_model") or "giga600m")
    if app.llm_model not in ("giga600m", "giga3b"):
        app.llm_model = "giga600m"
    app.llm_active_model = None
    app._mic_recorder = None
    app._sys_recorder = None
    app.model_dialog = None
    app.model_folder_label = None
    app.model_status_vars = {}
    app._model_buttons = {}
    app._model_downloading = set()
    app._moving_models = False
    app._move_buttons = []
    app.calendar_ics = str(app.settings.get("calendar_ics") or "")
    app.calendar_window = None
    app.calendar_entries = []
    app.vocab = vocab_store.load_vocab()
    app.vocab_window = None
    app.history_scores = {}
    app.semantic_index = semantic_search.SemanticIndex()
    app.tooltips = []
    app.settings_window = None
    app.settings_notebook = None
    app.main_menu = None
    app._update_check_running = False

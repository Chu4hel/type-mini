# Лёгкая Tkinter-оболочка для движка GigaType/GigaAM:
# локальное распознавание и LLM-улучшение текста, микрофон по горячей клавише,
# вставка в активное окно, история/заметки/аудио, настройки, трей и проверка обновлений
# без автоматической установки.
import copy
import ctypes
import ctypes.wintypes as wt
import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import wave
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

try:
    import winsound
except ImportError:  # не Windows — звуковые сигналы просто отключаются
    winsound = None

if not __package__:
    # Прямой запуск файла (например, из автозапуска Windows): делаем пакет импортируемым.
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    __package__ = "typemini"

from .win_utils import (
    GlobalHotkey,
    GlobalKeyHook,
    MicRecorder,
    TrayIcon,
    get_secondary_work_area,
    is_autostart_enabled,
    list_input_devices,
    modifiers_currently_down,
    set_autostart,
    send_ctrl_v,
    MOD_ALT,
    MOD_CONTROL,
    MOD_NOREPEAT,
    MOD_SHIFT,
    MOD_WIN,
)
from . import history_store as history
from . import model_manager
from . import open_asr
from . import wasapi_audio
from . import calendar_store
from . import semantic_search
from . import vocab_store
from . import i18n
from .ui_tooltip import ToolTip, TOOLTIPS

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.join(BASE_DIR, "engine.cjs")
NODE = os.environ.get("NODE_EXE", "node")
CREATE_NO_WINDOW = 0x08000000
SHELL_VERSION = "0.4.0"
try:
    IDLE_UNLOAD_SEC = max(1, int(os.environ.get("TYPE_IDLE_UNLOAD_SEC", "120")))
except ValueError:
    IDLE_UNLOAD_SEC = 120
HOTKEY_SPEC = os.environ.get("TYPE_HOTKEY", "Ctrl+Alt+Space")
UPDATE_URL = os.environ.get(
    "TYPE_UPDATE_URL",
    "https://api.github.com/repos/mishanaer/GigaType2/releases/latest",
)
def _install_dialog_translation():
    original_error = messagebox.showerror
    original_info = messagebox.showinfo
    original_warning = messagebox.showwarning
    original_yesno = messagebox.askyesno
    messagebox.showerror = lambda title, message, **kw: original_error(i18n.tr(title), i18n.tr(str(message)), **kw)
    messagebox.showinfo = lambda title, message, **kw: original_info(i18n.tr(title), i18n.tr(str(message)), **kw)
    messagebox.showwarning = lambda title, message, **kw: original_warning(i18n.tr(title), i18n.tr(str(message)), **kw)
    messagebox.askyesno = lambda title, message, **kw: original_yesno(i18n.tr(title), i18n.tr(str(message)), **kw)
    for name in ("askopenfilename", "asksaveasfilename", "askdirectory"):
        original = getattr(filedialog, name)

        def wrapped(*args, _orig=original, **kw):
            if "title" in kw and isinstance(kw["title"], str):
                kw["title"] = i18n.tr(kw["title"])
            return _orig(*args, **kw)

        setattr(filedialog, name, wrapped)


_install_dialog_translation()
SETTINGS_DIR = os.path.join(os.environ.get("APPDATA", ""), "TypeMini")
SETTINGS_FILE = os.path.join(SETTINGS_DIR, "settings.json")
SEEN_FILE = os.path.join(SETTINGS_DIR, "latest_seen.txt")
DEFAULT_MODEL_ROOT = os.path.join(os.environ.get("APPDATA", ""), "Type", "model-cache", "gigatype")
AUTOSTART_NAME = "TypeMini"


def load_settings():
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings_file(data):
    try:
        os.makedirs(SETTINGS_DIR, exist_ok=True)
        with open(SETTINGS_FILE, "w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=2)
    except OSError:
        pass


class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("cb", wt.DWORD),
        ("PageFaultCount", wt.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def private_mb(pid):
    if not pid:
        return 0.0
    k32 = ctypes.windll.kernel32
    psapi = ctypes.windll.psapi
    handle = k32.OpenProcess(0x1000, False, int(pid))
    if not handle:
        return 0.0
    try:
        counters = PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(counters)
        if not psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
            return 0.0
        return counters.PagefileUsage / 1048576.0
    finally:
        k32.CloseHandle(handle)


def parse_hotkey(spec):
    mods = MOD_NOREPEAT
    key = "Space"
    for part in spec.replace("+", " ").split():
        token = part.strip().lower()
        if token in ("ctrl", "control"):
            mods |= MOD_CONTROL
        elif token == "alt":
            mods |= MOD_ALT
        elif token == "shift":
            mods |= MOD_SHIFT
        elif token in ("win", "super"):
            mods |= MOD_WIN
        else:
            key = part.strip()
    key_lower = key.lower()
    vk = {
        "space": 0x20, "enter": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B,
        "f1": 0x70, "f2": 0x71, "f3": 0x72, "f4": 0x73, "f5": 0x74, "f6": 0x75,
        "f7": 0x76, "f8": 0x77, "f9": 0x78, "f10": 0x79, "f11": 0x7A, "f12": 0x7B,
    }.get(key_lower)
    if vk is None:
        if len(key) == 1:
            vk = ord(key.upper())
        else:
            raise ValueError("неизвестная клавиша горячей клавиши: " + key)
    return mods, vk


def fetch_latest_update(url):
    request = urllib.request.Request(
        url,
        headers={"User-Agent": f"TypeMini/{SHELL_VERSION}", "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(request, timeout=8) as response:
        data = json.loads(response.read().decode("utf-8"))
    tag = data.get("tag_name") or data.get("version") or data.get("name")
    if not tag:
        raise ValueError("в ответе нет версии")
    return {"version": str(tag), "url": data.get("html_url") or data.get("url") or ""}


def read_seen_version():
    try:
        with open(SEEN_FILE, "r", encoding="utf-8") as file:
            return file.read().strip()
    except OSError:
        return ""


def write_seen_version(version):
    try:
        os.makedirs(os.path.dirname(SEEN_FILE), exist_ok=True)
        with open(SEEN_FILE, "w", encoding="utf-8") as file:
            file.write(version)
    except OSError:
        pass


class MiniTypeUI:
    def __init__(self, root):
        self.root = root
        self.proc = None
        self.next_id = 1
        self.recording = False
        self.recorder = None
        self.events = queue.Queue()
        self.hotkey = None
        self.tray = None
        self.history_window = None
        self.history_entries = []
        self.llm_active = False
        self.llm_error = None
        self.meeting_recording = False
        self.settings = load_settings()
        self.ui_language = str(self.settings.get("ui_language") or "ru")
        if self.ui_language not in ("ru", "en"):
            self.ui_language = "ru"
        i18n.set_language(self.ui_language)

        self.idle_unload_sec = self._int_setting("idle_unload_sec", IDLE_UNLOAD_SEC, minimum=5)
        self.model_root = str(
            self.settings.get("model_root")
            or os.environ.get("GIGATYPE_MODEL_ROOT")
            or DEFAULT_MODEL_ROOT
        )
        self.hotkey_spec = str(self.settings.get("hotkey") or HOTKEY_SPEC)
        self.mic_device = self.settings.get("mic_device", None)
        try:
            self.mic_device = None if self.mic_device in (None, "", "default") else int(self.mic_device)
        except (TypeError, ValueError):
            self.mic_device = None
        self.audio_dir = str(self.settings.get("audio_dir") or history.DEFAULT_AUDIO_DIR)
        self.notes_dir = str(self.settings.get("notes_dir") or history.DEFAULT_NOTES_DIR)
        self.cloud_enabled = bool(self.settings.get("cloud_enabled", False))
        self.cloud_base_url = str(self.settings.get("cloud_base_url") or "https://api.openai.com/v1")
        self.cloud_model = str(self.settings.get("cloud_model") or "whisper-1")
        self.cloud_api_key = str(self.settings.get("cloud_api_key") or "")
        self.language = str(self.settings.get("language") or "ru")
        self.activation_mode = str(self.settings.get("activation_mode") or "toggle")
        if self.activation_mode not in ("toggle", "hold"):
            self.activation_mode = "toggle"
        self.audio_source = str(self.settings.get("audio_source") or "mic")
        if self.audio_source not in ("mic", "system", "all"):
            self.audio_source = "mic"
        self.output_device_id = str(self.settings.get("output_device_id") or "")
        self.auto_download_models = bool(self.settings.get("auto_download_models", True))
        self.asr_provider = str(self.settings.get("asr_provider") or "")
        if self.asr_provider not in ("type", "open"):
            self.asr_provider = ""
        self.open_model_dir = str(self.settings.get("open_model_dir") or open_asr.default_model_dir())
        self.open_llm_url = str(self.settings.get("open_llm_url") or "http://127.0.0.1:11434/v1")
        self.open_llm_model = str(self.settings.get("open_llm_model") or "")
        self._open_unload_after_id = None
        self.first_run_dialog = None
        self._jobs = queue.Queue()
        self._worker_busy = False
        self._engine_lock = threading.Lock()
        self._pending_transcripts = 0
        self._paste_pending = []
        self._paste_retry_id = None
        self.llm_model = str(self.settings.get("llm_model") or "giga600m")
        if self.llm_model not in ("giga600m", "giga3b"):
            self.llm_model = "giga600m"
        self.llm_active_model = None
        self._mic_recorder = None
        self._sys_recorder = None
        self.model_dialog = None
        self.model_folder_label = None
        self.model_status_vars = {}
        self._model_buttons = {}
        self._model_downloading = set()
        self._moving_models = False
        self._move_buttons = []
        self.calendar_ics = str(self.settings.get("calendar_ics") or "")
        self.calendar_window = None
        self.calendar_entries = []
        self.vocab = vocab_store.load_vocab()
        self.vocab_window = None
        self.history_scores = {}
        self.semantic_index = semantic_search.SemanticIndex()
        self.tooltips = []

        root.title("Type mini — лёгкая оболочка")
        root.minsize(680, 700)
        self.place_main_window(860, 900)

        self.status = tk.Label(root, text="Движок выгружен", anchor="w", font=("Segoe UI", 10, "bold"))
        self.status.pack(fill="x", padx=10, pady=(10, 4))
        self.mem = tk.Label(root, text="", anchor="w", fg="#555")
        self.mem.pack(fill="x", padx=10, pady=(0, 6))

        buttons1 = tk.Frame(root)
        buttons1.pack(fill="x", padx=10)
        self.btn_wav = tk.Button(buttons1, text="Распознать WAV…", command=self.pick_wav)
        self.btn_wav.pack(side="left")
        self.btn_unload = tk.Button(buttons1, text="Выгрузить движок", command=self.stop_engine, state="disabled")
        self.btn_unload.pack(side="left", padx=6)
        self.btn_improve = tk.Button(buttons1, text="Улучшить текст (LLM)", command=self.process_current_text)
        self.btn_improve.pack(side="left", padx=6)
        self.btn_copy = tk.Button(buttons1, text="Копировать", command=self.copy_text)
        self.btn_copy.pack(side="left")
        self.btn_export = tk.Button(buttons1, text="Экспорт текста…", command=self.export_current_text)
        self.btn_export.pack(side="left", padx=6)
        self.btn_meeting = tk.Button(buttons1, text="Встреча", command=self.toggle_meeting)
        self.btn_meeting.pack(side="left")
        self.btn_history = tk.Button(buttons1, text="История", command=self.open_history)
        self.btn_history.pack(side="left", padx=6)

        buttons2 = tk.Frame(root)
        buttons2.pack(fill="x", padx=10, pady=(4, 0))
        self.btn_update = tk.Button(buttons2, text="Проверить обновления", command=self.check_updates_async)
        self.btn_update.pack(side="left")
        self.btn_models = tk.Button(buttons2, text="Модели…", command=self.open_models_dialog)
        self.btn_models.pack(side="left", padx=6)
        self.btn_calendar = tk.Button(buttons2, text="Календарь…", command=self.open_calendar_window)
        self.btn_calendar.pack(side="left")
        self.btn_vocab = tk.Button(buttons2, text="Словарь…", command=self.open_vocab_window)
        self.btn_vocab.pack(side="left", padx=6)
        self.btn_tray = tk.Button(buttons2, text="Скрыть в трей", command=self.hide_to_tray)
        self.btn_tray.pack(side="left", padx=6)
        self.btn_exit = tk.Button(buttons2, text="Выход", command=self.exit_app)
        self.btn_exit.pack(side="left")

        settings_frame = tk.LabelFrame(root, text="Настройки", padx=6, pady=4)
        settings_frame.pack(fill="x", padx=10, pady=(8, 0))
        settings_frame.columnconfigure(1, weight=1)

        tk.Label(settings_frame, text="Папка модели:").grid(row=0, column=0, sticky="w")
        self.model_var = tk.StringVar(value=self.model_root)
        tk.Entry(settings_frame, textvariable=self.model_var).grid(row=0, column=1, sticky="ew", padx=4)
        tk.Button(settings_frame, text="Выбрать…", command=self.pick_model_folder).grid(row=0, column=2)
        self.btn_move_models = tk.Button(settings_frame, text="Перенести модели…", command=self.move_models_to_new_folder)
        self.btn_move_models.grid(row=0, column=3, padx=(4, 0))
        self._move_buttons.append(self.btn_move_models)

        tk.Label(settings_frame, text="Микрофон:").grid(row=1, column=0, sticky="w", pady=2)
        self.mic_var = tk.StringVar()
        self.mic_combo = ttk.Combobox(settings_frame, textvariable=self.mic_var, state="readonly")
        self.mic_combo.grid(row=1, column=1, sticky="ew", padx=4, pady=2)
        self.mic_combo.bind("<<ComboboxSelected>>", self.on_mic_selected)
        tk.Button(settings_frame, text="Обновить", command=self.refresh_mics).grid(row=1, column=2)
        self.mic_map = {}
        self.refresh_mics()

        tk.Label(settings_frame, text="Что слушать:").grid(row=6, column=0, sticky="w", pady=2)
        source_frame = tk.Frame(settings_frame)
        source_frame.grid(row=6, column=1, columnspan=2, sticky="ew", padx=4, pady=2)
        self.source_labels = {
            "mic": "Микрофон",
            "system": "Системный звук (аудиовыход)",
            "all": "Микрофон + системный звук (все звуки)",
        }
        self.source_label_to_code = {label: code for code, label in self.source_labels.items()}
        self.source_var = tk.StringVar(value=self.source_labels[self.audio_source])
        self.source_combo = ttk.Combobox(source_frame, textvariable=self.source_var, values=list(self.source_labels.values()), state="readonly", width=32)
        self.source_combo.pack(side="left")
        self.source_combo.bind("<<ComboboxSelected>>", self.on_audio_source_changed)
        tk.Label(source_frame, text="Выход:").pack(side="left", padx=(8, 2))
        self.output_var = tk.StringVar()
        self.output_combo = ttk.Combobox(source_frame, textvariable=self.output_var, state="readonly", width=32)
        self.output_combo.pack(side="left", fill="x", expand=True)
        self.output_combo.bind("<<ComboboxSelected>>", self.on_output_selected)
        tk.Button(source_frame, text="Обновить", command=self.refresh_output_devices).pack(side="left", padx=(4, 0))
        self.output_map = {}
        self.refresh_output_devices()

        tk.Label(settings_frame, text="Модель LLM:").grid(row=7, column=0, sticky="w", pady=2)
        llm_model_frame = tk.Frame(settings_frame)
        llm_model_frame.grid(row=7, column=1, columnspan=2, sticky="w", padx=4, pady=2)
        self.llm_model_labels = {
            "giga600m": "Лёгкая — giga600m (быстрее)",
            "giga3b": "Точная — giga3b (точнее, дольше)",
        }
        self.llm_model_label_to_id = {label: model_id for model_id, label in self.llm_model_labels.items()}
        self.llm_model_var = tk.StringVar(value=self.llm_model_labels[self.llm_model])
        self.llm_model_combo = ttk.Combobox(
            llm_model_frame, textvariable=self.llm_model_var,
            values=list(self.llm_model_labels.values()), state="readonly", width=34,
        )
        self.llm_model_combo.pack(side="left")
        self.llm_model_combo.bind("<<ComboboxSelected>>", self.on_llm_model_changed)

        tk.Label(settings_frame, text="Язык интерфейса:").grid(row=8, column=0, sticky="w", pady=2)
        language_ui_frame = tk.Frame(settings_frame)
        language_ui_frame.grid(row=8, column=1, columnspan=2, sticky="w", padx=4, pady=2)
        self.ui_language_var = tk.StringVar(value="English" if self.ui_language == "en" else "Русский")
        self.ui_language_combo = ttk.Combobox(
            language_ui_frame, textvariable=self.ui_language_var,
            values=["Русский", "English"], state="readonly", width=14,
        )
        self.ui_language_combo.pack(side="left")
        self.ui_language_combo.bind("<<ComboboxSelected>>", self.on_ui_language_changed)

        tk.Label(settings_frame, text="Движок распознавания:").grid(row=9, column=0, sticky="w", pady=2)
        asr_frame = tk.Frame(settings_frame)
        asr_frame.grid(row=9, column=1, columnspan=2, sticky="w", padx=4, pady=2)
        self.asr_provider_labels = {
            "type": "Установленный Type (GigaAM v4)",
            "open": "Открытая GigaAM-v4 (MIT)",
        }
        self.asr_provider_label_to_code = {label: code for code, label in self.asr_provider_labels.items()}
        self.asr_provider_var = tk.StringVar(value=self.asr_provider_labels[self.current_asr_provider()])
        self.asr_provider_combo = ttk.Combobox(
            asr_frame, textvariable=self.asr_provider_var,
            values=list(self.asr_provider_labels.values()), state="readonly", width=34,
        )
        self.asr_provider_combo.pack(side="left")
        self.asr_provider_combo.bind("<<ComboboxSelected>>", self.on_asr_provider_changed)

        tk.Label(settings_frame, text="Горячая клавиша:").grid(row=2, column=0, sticky="w", pady=2)
        self.hotkey_var = tk.StringVar(value=self.hotkey_spec)
        tk.Entry(settings_frame, textvariable=self.hotkey_var, width=20).grid(row=2, column=1, sticky="w", padx=4, pady=2)
        tk.Button(settings_frame, text="Применить", command=self.apply_hotkey).grid(row=2, column=2, sticky="w")

        tk.Label(settings_frame, text="Выгружать модель через, с:").grid(row=3, column=0, sticky="w", pady=2)
        idle_inner = tk.Frame(settings_frame)
        idle_inner.grid(row=3, column=1, columnspan=2, sticky="w", padx=4, pady=2)
        self.idle_var = tk.StringVar(value=str(self.idle_unload_sec))
        self.idle_spin = tk.Spinbox(idle_inner, from_=5, to=86400, increment=5, textvariable=self.idle_var, width=8, command=self.apply_idle_timeout)
        self.idle_spin.pack(side="left")
        self.idle_spin.bind("<Return>", lambda _e: self.apply_idle_timeout())
        self.idle_spin.bind("<FocusOut>", lambda _e: self.apply_idle_timeout())
        tk.Button(idle_inner, text="Применить", command=self.apply_idle_timeout).pack(side="left", padx=6)

        audio_row = tk.Frame(settings_frame)
        audio_row.grid(row=4, column=0, columnspan=3, sticky="ew", pady=2)
        self.save_audio_var = tk.BooleanVar(value=bool(self.settings.get("save_audio", True)))
        tk.Checkbutton(audio_row, text="Сохранять аудио", variable=self.save_audio_var, command=self.save_settings).pack(side="left")
        self.audio_var = tk.StringVar(value=self.audio_dir)
        tk.Entry(audio_row, textvariable=self.audio_var).pack(side="left", fill="x", expand=True, padx=4)
        tk.Button(audio_row, text="Папка…", command=self.pick_audio_folder).pack(side="left")
        tk.Button(audio_row, text="Очистить", command=self.clear_audio_files).pack(side="left", padx=(4, 0))

        notes_row = tk.Frame(settings_frame)
        notes_row.grid(row=5, column=0, columnspan=3, sticky="ew", pady=2)
        self.note_files_var = tk.BooleanVar(value=bool(self.settings.get("note_files_enabled", False)))
        tk.Checkbutton(notes_row, text="Сохранять заметки файлами", variable=self.note_files_var, command=self.save_settings).pack(side="left")
        self.notes_var = tk.StringVar(value=self.notes_dir)
        tk.Entry(notes_row, textvariable=self.notes_var).pack(side="left", fill="x", expand=True, padx=4)
        tk.Button(notes_row, text="Папка…", command=self.pick_notes_folder).pack(side="left")

        check_frame = tk.Frame(root)
        check_frame.pack(fill="x", padx=10, pady=(4, 0))
        self.auto_paste_var = tk.BooleanVar(value=bool(self.settings.get("auto_paste", True)))
        tk.Checkbutton(check_frame, text="Вставлять в активное окно (Ctrl+V)", variable=self.auto_paste_var, command=self.save_settings).pack(side="left")
        self.llm_var = tk.BooleanVar(value=bool(self.settings.get("llm_enabled", False)))
        tk.Checkbutton(check_frame, text="Улучшать локальной LLM (GigaEdit)", variable=self.llm_var, command=self.on_llm_toggle).pack(side="left", padx=8)
        self.sound_var = tk.BooleanVar(value=bool(self.settings.get("sound_cues", False)))
        tk.Checkbutton(check_frame, text="Звуковые сигналы", variable=self.sound_var, command=self.save_settings).pack(side="left")

        startup_frame = tk.Frame(root)
        startup_frame.pack(fill="x", padx=10, pady=(2, 0))
        self.autostart_var = tk.BooleanVar(value=is_autostart_enabled(AUTOSTART_NAME))
        tk.Checkbutton(startup_frame, text="Автозапуск при входе в Windows", variable=self.autostart_var, command=self.apply_autostart).pack(side="left")
        self.auto_download_var = tk.BooleanVar(value=self.auto_download_models)
        tk.Checkbutton(startup_frame, text="Автоскачивание моделей", variable=self.auto_download_var, command=self.save_settings).pack(side="left", padx=(12, 0))
        tk.Label(startup_frame, text="Режим активации:").pack(side="left", padx=(16, 3))
        self.activation_var = tk.StringVar(value="Удерживать" if self.activation_mode == "hold" else "Переключатель")
        self.activation_combo = ttk.Combobox(startup_frame, textvariable=self.activation_var, values=["Переключатель", "Удерживать"], width=14, state="readonly")
        self.activation_combo.pack(side="left")
        self.activation_combo.bind("<<ComboboxSelected>>", self.on_activation_mode_changed)

        cloud_frame = tk.LabelFrame(root, text="Облачное распознавание (опционально, OpenAI-совместимый API)", padx=6, pady=4)
        cloud_frame.pack(fill="x", padx=10, pady=(4, 0))
        cloud_frame.columnconfigure(1, weight=1)
        self.cloud_var = tk.BooleanVar(value=self.cloud_enabled)
        tk.Checkbutton(cloud_frame, text="Использовать облачный API", variable=self.cloud_var, command=self.save_settings).grid(row=0, column=0, sticky="w")
        tk.Label(cloud_frame, text="Язык:").grid(row=0, column=1, sticky="e")
        self.language_var = tk.StringVar(value=self.language)
        language_combo = ttk.Combobox(cloud_frame, textvariable=self.language_var, values=["ru", "en", "auto"], width=6, state="readonly")
        language_combo.grid(row=0, column=2, sticky="w", padx=4)
        language_combo.bind("<<ComboboxSelected>>", lambda _e: self.save_settings())
        self.cloud_url_var = tk.StringVar(value=self.cloud_base_url)
        self.cloud_model_var = tk.StringVar(value=self.cloud_model)
        self.cloud_key_var = tk.StringVar(value=self.cloud_api_key)
        tk.Label(cloud_frame, text="URL:").grid(row=1, column=0, sticky="w")
        tk.Entry(cloud_frame, textvariable=self.cloud_url_var).grid(row=1, column=1, columnspan=2, sticky="ew", padx=4, pady=1)
        tk.Label(cloud_frame, text="Модель:").grid(row=2, column=0, sticky="w")
        tk.Entry(cloud_frame, textvariable=self.cloud_model_var).grid(row=2, column=1, columnspan=2, sticky="ew", padx=4, pady=1)
        tk.Label(cloud_frame, text="API-ключ:").grid(row=3, column=0, sticky="w")
        tk.Entry(cloud_frame, textvariable=self.cloud_key_var, show="*").grid(row=3, column=1, columnspan=2, sticky="ew", padx=4, pady=1)

        llm_open_frame = tk.LabelFrame(root, text="LLM-постобработка (OpenAI-совместимый сервер)", padx=6, pady=4)
        llm_open_frame.pack(fill="x", padx=10, pady=(4, 0))
        llm_open_frame.columnconfigure(1, weight=1)
        tk.Label(llm_open_frame, text="URL:").grid(row=0, column=0, sticky="w")
        self.open_llm_url_var = tk.StringVar(value=self.open_llm_url)
        tk.Entry(llm_open_frame, textvariable=self.open_llm_url_var).grid(row=0, column=1, sticky="ew", padx=4, pady=1)
        tk.Label(llm_open_frame, text="Модель:").grid(row=0, column=2, sticky="w")
        self.open_llm_model_var = tk.StringVar(value=self.open_llm_model)
        tk.Entry(llm_open_frame, textvariable=self.open_llm_model_var).grid(row=0, column=3, sticky="ew", padx=4, pady=1)

        self.hint = tk.Label(root, text="", anchor="w", fg="#333")
        self.hint.pack(fill="x", padx=10, pady=(4, 0))
        self.update_label = tk.Label(root, text="Обновления: проверка не выполнялась", anchor="w", fg="#555")
        self.update_label.pack(fill="x", padx=10, pady=(2, 4))

        self.text = tk.Text(root, height=8, wrap="word", font=("Segoe UI", 10))
        self.text.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        self.restart_hotkey(self.hotkey_spec, initial=True)

        try:
            self.tray = TrayIcon(lambda event: self.events.put(("tray", event)))
            self.tray.start()
            self.tray.ready.wait(2)
            if self.tray.failed.is_set():
                self.tray = None
        except Exception:
            self.tray = None

        for widget in (self.status, self.mem, self.hint, self.update_label):
            self.hook_text(widget)
        self.apply_language()
        self.apply_tooltips(self.root)
        self.add_tooltip(self.mic_combo, TOOLTIPS.get("Микрофон:"))
        self.add_tooltip(self.source_combo, TOOLTIPS.get("Что слушать:"))
        self.add_tooltip(self.output_combo, TOOLTIPS.get("Выход:"))
        self.add_tooltip(self.idle_spin, TOOLTIPS.get("Выгружать модель через, с:"))
        self.add_tooltip(self.llm_model_combo, TOOLTIPS.get("Модель LLM:"))
        self.add_tooltip(self.ui_language_combo, TOOLTIPS.get("Язык интерфейса:"))
        self.add_tooltip(self.asr_provider_combo, TOOLTIPS.get("Движок распознавания:"))

        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.update_memory()
        self._worker_thread = threading.Thread(target=self._worker_loop, daemon=True)
        self._worker_thread.start()
        self.root.after(80, self._poll_events)
        self.root.after(1200, self.check_updates_async)
        if not self.asr_provider:
            self.root.after(400, self.show_first_run_dialog)

    def hook_text(self, widget):
        if widget is None or getattr(widget, "_text_hooked", False):
            return
        original_config = widget.config

        def config(**kwargs):
            if "text" in kwargs and isinstance(kwargs["text"], str):
                kwargs["text"] = i18n.tr(kwargs["text"])
            return original_config(**kwargs)

        widget.config = config
        widget._text_hooked = True

    def translate_widget_tree(self, container):
        if container is None:
            return
        try:
            cls = container.winfo_class()
        except Exception:
            cls = ""
        if cls in ("Tk", "Toplevel"):
            try:
                title = container.title()
                if not hasattr(container, "_ru_title"):
                    container._ru_title = title
                translated = i18n.tr(container._ru_title)
                if translated != title:
                    container.title(translated)
            except Exception:
                pass
        try:
            children = container.winfo_children()
        except Exception:
            return
        for child in children:
            try:
                cls = child.winfo_class()
                if cls in ("Button", "TButton", "Checkbutton", "TCheckbutton", "Label", "TLabel", "Labelframe", "TLabelframe"):
                    current = str(child.cget("text"))
                    if not hasattr(child, "_ru_text"):
                        child._ru_text = current
                    translated = i18n.tr(child._ru_text)
                    if translated != current:
                        child.config(text=translated)
            except Exception:
                pass
            self.translate_widget_tree(child)

    def apply_language(self):
        i18n.set_language(self.ui_language)
        self.translate_widget_tree(self.root)
        if hasattr(self, "source_combo"):
            labels = [i18n.tr(value) for value in self.source_labels.values()]
            self.source_combo["values"] = labels
            self.source_label_to_code = {label: code for code, label in self.source_labels.items()}
            self.source_label_to_code.update({i18n.tr(label): code for code, label in self.source_labels.items()})
            self.source_var.set(i18n.tr(self.source_labels[self.audio_source]))
        if hasattr(self, "activation_combo"):
            self.activation_combo["values"] = [i18n.tr("Переключатель"), i18n.tr("Удерживать")]
            self.activation_var.set(i18n.tr("Удерживать") if self.activation_mode == "hold" else i18n.tr("Переключатель"))
        if hasattr(self, "llm_model_combo"):
            self.llm_model_combo["values"] = [i18n.tr(value) for value in self.llm_model_labels.values()]
            self.llm_model_label_to_id = {label: model_id for model_id, label in self.llm_model_labels.items()}
            self.llm_model_label_to_id.update({i18n.tr(label): model_id for model_id, label in self.llm_model_labels.items()})
            self.llm_model_var.set(i18n.tr(self.llm_model_labels[self.llm_model]))
        if hasattr(self, "asr_provider_combo"):
            self.asr_provider_combo["values"] = [i18n.tr(value) for value in self.asr_provider_labels.values()]
            self.asr_provider_label_to_code = {label: code for code, label in self.asr_provider_labels.items()}
            self.asr_provider_label_to_code.update(
                {i18n.tr(label): code for code, label in self.asr_provider_labels.items()}
            )
            self.asr_provider_var.set(i18n.tr(self.asr_provider_labels[self.current_asr_provider()]))
        if hasattr(self, "mic_combo"):
            self.refresh_mics()
        if hasattr(self, "output_combo"):
            self.refresh_output_devices()
        for window in (self.history_window, self.model_dialog, self.calendar_window, self.vocab_window, self.first_run_dialog):
            if window is not None:
                try:
                    if window.winfo_exists():
                        self.translate_widget_tree(window)
                except Exception:
                    pass

    def on_ui_language_changed(self, _event=None):
        self.ui_language = "en" if self.ui_language_var.get() == "English" else "ru"
        i18n.set_language(self.ui_language)
        self.save_settings()
        self.apply_language()

    def add_tooltip(self, widget, text):
        if widget is not None and text:
            try:
                self.tooltips.append(ToolTip(widget, text))
            except Exception:
                pass

    def apply_tooltips(self, container):
        try:
            children = container.winfo_children()
        except Exception:
            return
        for child in children:
            try:
                cls = child.winfo_class()
                if cls in ("Button", "TButton", "Checkbutton", "TCheckbutton", "Label", "TLabel", "Labelframe", "TLabelframe"):
                    text = getattr(child, "_ru_text", str(child.cget("text")))
                    tooltip = TOOLTIPS.get(text)
                    if tooltip:
                        self.add_tooltip(child, tooltip)
            except Exception:
                pass
            self.apply_tooltips(child)

    def place_main_window(self, width, height):
        """Размещает окно на дополнительном мониторе, если он подключён."""
        area = get_secondary_work_area()
        if area is None:
            self.root.geometry(f"{width}x{height}")
            return False
        x, y, area_w, area_h = area
        pos_x = x + max(0, (area_w - width) // 2)
        pos_y = y + max(0, (area_h - height) // 2)
        self.root.geometry(f"{width}x{height}+{pos_x}+{pos_y}")
        return True

    def _int_setting(self, key, default, minimum=0):
        try:
            return max(minimum, int(self.settings.get(key, default)))
        except (TypeError, ValueError):
            return default

    def _type_engine_available(self):
        return os.path.exists(model_manager.default_addon_path())

    def current_asr_provider(self):
        if self.asr_provider in ("type", "open"):
            return self.asr_provider
        return "type" if self._type_engine_available() else "open"

    def on_asr_provider_changed(self, _event=None):
        self.asr_provider = self.asr_provider_label_to_code.get(self.asr_provider_var.get(), "type")
        if self.asr_provider == "open":
            if self.proc:
                self.stop_engine()
        else:
            self._cancel_open_unload()
            open_asr.unload()
            self.btn_unload.config(state="disabled")
        self.save_settings()
        if self.asr_provider == "open":
            self.status.config(text="Движок распознавания: открытая GigaAM-v4 (MIT)")
        else:
            self.status.config(text="Движок распознавания: установленный Type (GigaAM v4)")

    def show_first_run_dialog(self):
        if self.asr_provider in ("type", "open"):
            return
        type_available = self._type_engine_available()
        window = tk.Toplevel(self.root)
        window.title("Первый запуск — движок распознавания")
        area = get_secondary_work_area()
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

    def finish_first_run(self, provider, window):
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

    def _model_spec(self, model_id):
        if model_id == open_asr.MODEL_ID:
            return open_asr.MODEL_SPEC
        return model_manager.MODELS.get(model_id)

    def _all_model_ids(self):
        return list(model_manager.MODELS.keys()) + [open_asr.MODEL_ID]

    def _model_status(self, model_id):
        if model_id == open_asr.MODEL_ID:
            return open_asr.status(self.open_model_dir)
        return model_manager.model_status(self.model_root, model_id)

    def save_settings(self):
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

    def pick_model_folder(self):
        initial = self.model_root if os.path.isdir(self.model_root) else os.path.expanduser("~")
        path = filedialog.askdirectory(title="Выберите папку с моделью", initialdir=initial)
        if not path:
            return
        self.model_root = path
        self.model_var.set(path)
        self.save_settings()
        if self.proc:
            self.stop_engine()
        try:
            model_manager.ensure_layout(self.model_root)
        except Exception as error:
            messagebox.showerror("Папка модели", str(error))
            return
        if self.model_dialog is not None and self.model_dialog.winfo_exists():
            self.refresh_models_dialog()
        self.status.config(text="Папка модели изменена — движок загрузит её при следующем запуске")

    def _set_move_buttons_state(self, state):
        alive = []
        for button in self._move_buttons:
            try:
                if button.winfo_exists():
                    button.config(state=state)
                    alive.append(button)
            except Exception:
                pass
        self._move_buttons = alive

    def move_models_to_new_folder(self):
        """Переносит скачанные модели в новую папку и переключает на неё настройку."""
        if self._moving_models:
            return
        if self._model_downloading:
            messagebox.showwarning("Перенос моделей", "Дождитесь окончания загрузки моделей.")
            return
        if self.recording or self.meeting_recording:
            messagebox.showwarning("Перенос моделей", "Остановите запись перед переносом моделей.")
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
            self.stop_engine()
        self._moving_models = True
        self._set_move_buttons_state("disabled")
        self.status.config(text="Переношу модели… 0%")
        source_root = self.model_root

        def worker():
            try:
                def progress(done, total):
                    self.events.put(("move_progress", done, total))
                result = model_manager.move_models(source_root, new_root, extra=extra, progress=progress)
                self.events.put(("move_done", True, "", result))
            except Exception as error:
                self.events.put(("move_done", False, str(error), None))

        threading.Thread(target=worker, daemon=True).start()

    def _handle_move_event(self, event):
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
        try:
            model_manager.ensure_layout(new_root)
        except Exception as layout_error:
            messagebox.showerror("Папка модели", str(layout_error))
        if self.model_dialog is not None and self.model_dialog.winfo_exists():
            self.refresh_models_dialog()
        self.status.config(text=f"Модели перенесены в {new_root} ({result.get('bytes', 0) // 1048576} МБ)")
        warnings = result.get("warnings") or []
        if warnings:
            messagebox.showwarning("Перенос моделей", "\n".join(warnings))

    def open_models_dialog(self):
        if self.model_dialog is not None and self.model_dialog.winfo_exists():
            self.model_dialog.lift()
            self.refresh_models_dialog()
            return
        window = tk.Toplevel(self.root)
        self.model_dialog = window
        window.title("Модели GigaType и GigaAM")
        area = get_secondary_work_area()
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

    def close_models_dialog(self):
        if self.model_dialog is not None:
            try:
                self.model_dialog.destroy()
            except Exception:
                pass
        self.model_dialog = None
        self.model_folder_label = None

    def refresh_models_dialog(self):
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

    def start_model_download(self, model_id):
        if model_id in self._model_downloading:
            return
        if self._model_spec(model_id) is None:
            return
        self._model_downloading.add(model_id)
        self.refresh_models_dialog()

        def worker():
            try:
                def progress(done, total):
                    self.events.put(("model_progress", model_id, done, total))
                if model_id == open_asr.MODEL_ID:
                    open_asr.download_gigaam(self.open_model_dir, progress)
                else:
                    model_manager.download_model(model_id, self.model_root, progress)
                self.events.put(("model_done", model_id, True, ""))
            except Exception as error:
                self.events.put(("model_done", model_id, False, str(error)))

        threading.Thread(target=worker, daemon=True).start()

    def _handle_model_event(self, event):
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

    def pick_audio_folder(self):
        path = filedialog.askdirectory(title="Папка для аудиозаписей", initialdir=self.audio_dir if os.path.isdir(self.audio_dir) else os.path.expanduser("~"))
        if path:
            self.audio_dir = path
            self.audio_var.set(path)
            self.save_settings()

    def pick_notes_folder(self):
        path = filedialog.askdirectory(title="Папка для файлов заметок", initialdir=self.notes_dir if os.path.isdir(self.notes_dir) else os.path.expanduser("~"))
        if path:
            self.notes_dir = path
            self.notes_var.set(path)
            self.save_settings()

    def apply_idle_timeout(self):
        try:
            seconds = max(5, int(self.idle_var.get()))
        except (TypeError, ValueError):
            self.idle_var.set(str(self.idle_unload_sec))
            return
        self.idle_unload_sec = seconds
        self.idle_var.set(str(seconds))
        self.save_settings()
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.stdin.write(json.dumps({"cmd": "set_idle", "id": 0, "seconds": seconds}) + "\n")
                self.proc.stdin.flush()
                self.set_ready_status()
            except Exception:
                pass

    def refresh_mics(self):
        devices = list_input_devices()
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

    def on_mic_selected(self, _event=None):
        self.mic_device = self.mic_map.get(self.mic_var.get())
        self.save_settings()

    def refresh_output_devices(self):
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

    def on_output_selected(self, _event=None):
        self.output_device_id = self.output_map.get(self.output_var.get(), "")
        self.save_settings()

    def on_audio_source_changed(self, _event=None):
        self.audio_source = self.source_label_to_code.get(self.source_var.get(), "mic")
        self.save_settings()

    def start_audio_capture(self):
        self._mic_recorder = None
        self._sys_recorder = None
        if self.audio_source in ("mic", "all"):
            self._mic_recorder = MicRecorder(device_id=self.mic_device)
            self._mic_recorder.start()
        if self.audio_source in ("system", "all"):
            try:
                self._sys_recorder = wasapi_audio.WasapiLoopbackRecorder(device_id=self.output_device_id or None)
                self._sys_recorder.start()
            except Exception:
                if self._mic_recorder:
                    try:
                        self._mic_recorder.stop()
                    except Exception:
                        pass
                    self._mic_recorder = None
                raise

    def stop_audio_capture(self):
        mic_pcm = b""
        system_pcm = b""
        if self._mic_recorder is not None:
            try:
                mic_pcm = self._mic_recorder.stop()
            except Exception:
                pass
            self._mic_recorder = None
        if self._sys_recorder is not None:
            try:
                system_pcm = self._sys_recorder.stop()
            except Exception:
                pass
            self._sys_recorder = None
        if self.audio_source == "all":
            return wasapi_audio.mix_pcm16([mic_pcm, system_pcm])
        if self.audio_source == "system":
            return system_pcm
        return mic_pcm

    def restart_hotkey(self, spec, initial=False):
        try:
            mods, vk = parse_hotkey(spec)
        except Exception as error:
            self.hint.config(text="Горячая клавиша некорректна: " + str(error))
            return False
        if self.hotkey:
            self.hotkey.stop()
            self.hotkey = None
        if self.activation_mode == "hold":
            candidate = GlobalKeyHook(lambda event: self.events.put(("hold", event)), mods, vk)
            mode_text = "удерживайте для записи"
        else:
            candidate = GlobalHotkey(lambda: self.events.put("hotkey"), mods, vk)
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

    def on_activation_mode_changed(self, _event=None):
        self.activation_mode = "hold" if self.activation_var.get() == i18n.tr("Удерживать") else "toggle"
        self.save_settings()
        if not self.restart_hotkey(self.hotkey_spec, initial=True):
            messagebox.showwarning(
                "Режим активации",
                "Не удалось включить выбранный режим горячей клавиши; проверьте комбинацию.",
            )

    def apply_hotkey(self):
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
            self.hotkey_var.set(old_spec)
            self.hotkey_spec = old_spec
            self.restart_hotkey(old_spec, initial=True)
            messagebox.showerror("Горячая клавиша", f"Не удалось занять {new_spec}. Оставлена {old_spec}.")

    def apply_autostart(self):
        enabled = bool(self.autostart_var.get())
        pythonw = sys.executable
        candidate = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        if os.path.exists(candidate):
            pythonw = candidate
        script = os.path.join(BASE_DIR, "mini_ui.py")
        try:
            set_autostart(enabled, f'"{pythonw}" "{script}"', AUTOSTART_NAME)
        except Exception as error:
            self.autostart_var.set(is_autostart_enabled(AUTOSTART_NAME))
            messagebox.showerror("Автозапуск", str(error))
            return
        self.save_settings()

    def on_llm_toggle(self):
        self.save_settings()
        if self.proc:
            self.stop_engine()
            self.status.config(text="Движок выгружен — настройки LLM применятся при следующем запуске")

    def on_llm_model_changed(self, _event=None):
        self.llm_model = self.llm_model_label_to_id.get(self.llm_model_var.get(), "giga600m")
        self.save_settings()
        if self.proc:
            self.stop_engine()
            self.status.config(text="Модель LLM изменена — применится при следующем запуске")

    # --- Фоновый воркер: запуск движка, распознавание, LLM (без обращения к Tk) ---

    def _submit_job(self, job):
        self._jobs.put(job)

    def _shutdown_worker(self):
        try:
            self._jobs.put(("shutdown",))
        except Exception:
            pass

    def _type_engine_config(self):
        return {
            "model_root": self.model_root,
            "llm_enabled": bool(self.llm_var.get()),
            "llm_model": self.llm_model,
            "auto_download": bool(self.auto_download_var.get()),
            "idle_unload_sec": self.idle_unload_sec,
        }

    def _warmup_if_needed(self):
        if self.cloud_var.get():
            return
        if self.current_asr_provider() == "type":
            self._submit_job(("warmup", self._type_engine_config()))

    def _engine_info(self):
        return {
            "pid": self.proc.pid if self.proc else None,
            "llm": bool(self.llm_active),
            "llm_model": self.llm_active_model,
            "llm_error": self.llm_error,
        }

    def _engine_start_blocking(self, config, progress=None):
        """Запускает движок Type; вызывается только из фонового потока."""
        if self.proc and self.proc.poll() is None:
            return self._engine_info()
        model_root = config["model_root"]
        llm_enabled = bool(config.get("llm_enabled"))
        llm_model = config.get("llm_model") or "giga600m"
        try:
            model_manager.ensure_layout(model_root)
        except Exception as error:
            raise RuntimeError("папка моделей: " + str(error))
        if llm_enabled and not model_manager.is_model_downloaded(model_root, llm_model):
            if config.get("auto_download"):
                model_manager.download_model(llm_model, model_root, progress)
            else:
                spec = model_manager.MODELS.get(llm_model, {})
                name = f"{spec.get('label', '')} ({llm_model})".strip()
                raise RuntimeError(
                    f"Модель GigaEdit {name} не скачана. Нажмите «Модели…» или включите автоскачивание."
                )
        engine_env = os.environ.copy()
        engine_env["TYPE_IDLE_UNLOAD_SEC"] = str(config.get("idle_unload_sec") or self.idle_unload_sec)
        engine_env["GIGATYPE_MODEL_ROOT"] = model_root
        engine_env["TYPE_LLM_ENABLED"] = "1" if llm_enabled else "0"
        engine_env["TYPE_LLM_MODEL"] = llm_model
        self.proc = subprocess.Popen(
            [NODE, ENGINE],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            cwd=BASE_DIR,
            env=engine_env,
            creationflags=CREATE_NO_WINDOW,
        )
        answer = None
        while True:
            line = self.proc.stdout.readline()
            if not line:
                self._engine_stop_blocking()
                raise RuntimeError("движок не запустился")
            try:
                candidate = json.loads(line)
            except ValueError:
                # Нативный LLM-движок может печатать свои timing-строки в stdout.
                continue
            if candidate.get("type") == "ready":
                answer = candidate
                break
            if candidate.get("type") in ("error", "auto_unloaded"):
                self._engine_stop_blocking()
                raise RuntimeError("движок ответил: " + str(candidate))
        if answer is None:
            self._engine_stop_blocking()
            raise RuntimeError("движок не прислал ready")
        self.llm_active = bool(answer.get("llm"))
        self.llm_active_model = answer.get("llm_model")
        self.llm_error = answer.get("llm_error")
        return self._engine_info()

    def _engine_ensure_from_config(self, config):
        if self.proc and self.proc.poll() is None:
            return self._engine_info()
        return self._engine_start_blocking(config)

    def _engine_stop_blocking(self):
        """Останавливает движок Type и выгружает открытую модель (без обращения к Tk)."""
        open_asr.unload()
        if not self.proc:
            return
        proc = self.proc
        self.proc = None
        self.llm_active = False
        self.llm_active_model = None
        try:
            if proc.poll() is None and proc.stdin:
                proc.stdin.write(json.dumps({"cmd": "close", "id": 0}) + "\n")
                proc.stdin.flush()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.terminate()
        except Exception:
            try:
                proc.terminate()
            except Exception:
                pass

    def _engine_command_blocking(self, command):
        """Отправляет команду движку и ждёт ответ (в фоновом потоке)."""
        request_id = self.next_id
        self.next_id += 1
        self.proc.stdin.write(json.dumps(dict(command, id=request_id)) + "\n")
        self.proc.stdin.flush()
        return self._read_result(request_id)

    def _make_download_progress(self, context):
        last = [-1]

        def progress(done, total):
            percent = int(done * 100 / total) if total else 100
            if percent != last[0] and (percent >= 100 or percent // 5 != last[0] // 5 or last[0] < 0):
                last[0] = percent
                self.events.put(("download_progress", context, percent))

        return progress

    def _worker_loop(self):
        while True:
            job = self._jobs.get()
            if job[0] == "shutdown":
                try:
                    with self._engine_lock:
                        self._engine_stop_blocking()
                except Exception:
                    pass
                self.events.put(("engine_stopped",))
                return
            self._worker_busy = True
            try:
                with self._engine_lock:
                    self._run_worker_job(job)
            except Exception as error:
                self.events.put(("worker_error", str(error)))
            finally:
                self._worker_busy = False

    def _run_worker_job(self, job):
        kind = job[0]
        if kind == "stop":
            self._engine_stop_blocking()
            self.events.put(("engine_stopped",))
        elif kind == "warmup":
            config = job[1]
            try:
                self._engine_start_blocking(
                    config, progress=self._make_download_progress(("llm", config.get("llm_model")))
                )
                self.events.put(("engine_ready",))
            except Exception as error:
                self.events.put(("engine_failed", str(error)))
        elif kind == "transcribe":
            self._worker_transcribe(job[1])
        elif kind == "process_text":
            self._worker_process_text(job[1])

    def _worker_transcribe(self, job):
        provider = job["provider"]
        text = ""
        asr_text = ""
        error = None
        try:
            if provider == "cloud":
                text = self.transcribe_cloud(job["path"], config=job["config"])
            elif provider == "open":
                text = self._open_transcribe_blocking(job)
                asr_text = text
                config = job["config"]
                if config.get("llm_enabled") and config.get("llm_model"):
                    text = self._request_openai_improvement(
                        text, config.get("llm_url") or "", config.get("llm_model"), config.get("ui_language") or "ru"
                    )
            else:
                config = job["config"]
                self._engine_ensure_from_config(config)
                answer = self._engine_command_blocking({"cmd": "transcribe", "wav": job["path"]})
                if answer.get("ok"):
                    text = answer.get("text", "")
                    asr_text = answer.get("asrText", "")
                else:
                    error = str(answer.get("error", "неизвестно"))
        except Exception as exc:
            error = str(exc)
        finally:
            cleanup = job.get("cleanup_path")
            if cleanup:
                try:
                    os.remove(cleanup)
                except OSError:
                    pass
        self.events.put(("transcribe_done", job, text, asr_text, error))

    def _open_transcribe_blocking(self, job):
        config = job["config"]
        model_dir = config.get("model_dir") or self.open_model_dir
        if not open_asr.is_downloaded(model_dir):
            if not config.get("auto_download"):
                raise RuntimeError("Модель GigaAM-v4 не скачана. Нажмите «Модели…» или включите автоскачивание.")
            open_asr.download_gigaam(model_dir, progress=self._make_download_progress("open"))
        return open_asr.transcribe_wav(model_dir, job["path"])

    def _worker_process_text(self, job):
        provider = job["provider"]
        config = job["config"]
        source_text = job["source_text"]
        improved = None
        kind = None
        message = None
        try:
            if provider == "open":
                improved = self._request_openai_improvement(
                    source_text, config.get("llm_url") or "", config.get("llm_model"), config.get("ui_language") or "ru"
                )
            else:
                self._engine_ensure_from_config(config)
                if not self.llm_active:
                    kind = "warning"
                    message = "LLM-улучшение выключено. Включите галочку «Улучшать локальной LLM» и перезапустите движок."
                else:
                    answer = self._engine_command_blocking({"cmd": "process", "text": source_text})
                    if answer.get("ok"):
                        improved = vocab_store.apply_corrections(answer.get("text", ""), job["vocab"])
                    else:
                        kind = "error"
                        message = str(answer.get("error", "неизвестно"))
        except Exception as exc:
            kind = "error"
            message = str(exc)
        self.events.put(("llm_done", job, improved, kind, message))

    def set_ready_status(self):
        if self.llm_active:
            llm_text = f"LLM вкл ({self.llm_active_model or self.llm_model})"
        else:
            llm_text = "LLM выкл"
        if self.llm_var.get() and not self.llm_active and self.llm_error:
            llm_text = "LLM ошибка"
        self.status.config(
            text=f"Движок готов (PID {self.proc.pid}) · автовыгрузка через {self.idle_unload_sec} с · {llm_text}"
        )

    def stop_engine(self):
        """Останавливает движок. Если воркер занят, остановка выполнится после текущей задачи."""
        self._cancel_open_unload()
        if self._worker_busy or not self._engine_lock.acquire(blocking=False):
            self._submit_job(("stop",))
            return False
        try:
            self._engine_stop_blocking()
        finally:
            self._engine_lock.release()
        self.status.config(text="Движок выгружен")
        self.btn_unload.config(state="disabled")
        return True

    def _read_result(self, request_id):
        while True:
            line = self.proc.stdout.readline()
            if not line:
                raise RuntimeError("движок завершился")
            try:
                answer = json.loads(line)
            except ValueError:
                continue
            if answer.get("id") == request_id and answer.get("type") in ("result", "error"):
                return answer

    def transcribe_cloud(self, path, config=None):
        if config is None:
            config = {
                "base_url": self.cloud_url_var.get().strip() or "https://api.openai.com/v1",
                "model": self.cloud_model_var.get().strip() or "whisper-1",
                "language": self.language_var.get().strip(),
                "api_key": self.cloud_key_var.get().strip(),
            }
        base_url = config.get("base_url") or "https://api.openai.com/v1"
        url = base_url.rstrip("/") + "/audio/transcriptions"
        boundary = "----TypeMini" + os.urandom(12).hex()
        body = bytearray()

        def add_field(name, value):
            body.extend(
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n".encode("utf-8")
            )

        add_field("model", config.get("model") or "whisper-1")
        language = config.get("language") or ""
        if language and language != "auto":
            add_field("language", language)
        add_field("response_format", "json")
        filename = os.path.basename(path) or "audio.wav"
        body.extend(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
            "Content-Type: audio/wav\r\n\r\n".encode("utf-8")
        )
        with open(path, "rb") as file:
            body.extend(file.read())
        body.extend(f"\r\n--{boundary}--\r\n".encode("utf-8"))
        headers = {
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Accept": "application/json",
        }
        api_key = (config.get("api_key") or "").strip()
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        request = urllib.request.Request(url, data=bytes(body), headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")[:300]
            raise RuntimeError(f"облачный API вернул HTTP {error.code}: {detail}")
        except urllib.error.URLError as error:
            raise RuntimeError("не удалось связаться с облачным API: " + str(error.reason))
        text = data.get("text")
        if not isinstance(text, str):
            raise RuntimeError("в ответе облачного API нет поля text")
        return text

    def apply_vocab(self, text):
        return vocab_store.apply_corrections(text, self.vocab)

    def _apply_transcription(self, text, asr_text, paste, source, audio_path, duration_sec):
        text = self.apply_vocab(text)
        self.text.delete("1.0", "end")
        self.text.insert("1.0", text)
        if text.strip():
            entry = history.add_entry(text, asr_text, source, audio_path, duration_sec)
            if self.note_files_var.get():
                try:
                    history.save_note_file(entry, self.notes_dir)
                except OSError:
                    pass
            self.refresh_history_if_open()
        if paste and text:
            self.paste_text(text)

    def transcribe(self, path, paste=False, source="wav", audio_path="", duration_sec=0, cleanup_path=""):
        """Ставит распознавание в очередь фонового воркера и сразу возвращает управление."""
        self._cancel_open_unload()
        if self.cloud_var.get():
            provider = "cloud"
            config = {
                "base_url": self.cloud_url_var.get().strip() or "https://api.openai.com/v1",
                "model": self.cloud_model_var.get().strip() or "whisper-1",
                "language": self.language_var.get().strip(),
                "api_key": self.cloud_key_var.get().strip(),
            }
            status_text = "Распознаю через облачный API…"
        elif self.current_asr_provider() == "open":
            provider = "open"
            config = {
                "model_dir": self.open_model_dir,
                "auto_download": bool(self.auto_download_var.get()),
                "llm_enabled": bool(self.llm_var.get()),
                "llm_model": self.open_llm_model_var.get().strip(),
                "llm_url": self.open_llm_url_var.get().strip() or "http://127.0.0.1:11434/v1",
                "ui_language": self.ui_language,
            }
            status_text = "Распознаю (GigaAM-v4)…"
        else:
            provider = "type"
            config = self._type_engine_config()
            status_text = "Распознаю…"
        job = {
            "path": path,
            "paste": paste,
            "source": source,
            "audio_path": audio_path,
            "duration_sec": duration_sec,
            "provider": provider,
            "config": config,
            "cleanup_path": cleanup_path,
        }
        self._pending_transcripts += 1
        if not (self.recording or self.meeting_recording):
            self.status.config(text=status_text)
            self.root.update_idletasks()
        self._submit_job(("transcribe", job))

    def _schedule_open_unload(self):
        self._cancel_open_unload()
        delay_ms = max(5, int(self.idle_unload_sec)) * 1000
        self._open_unload_after_id = self.root.after(delay_ms, self._idle_unload_open)

    def _cancel_open_unload(self):
        if self._open_unload_after_id is not None:
            try:
                self.root.after_cancel(self._open_unload_after_id)
            except Exception:
                pass
            self._open_unload_after_id = None

    def _idle_unload_open(self):
        self._open_unload_after_id = None
        if self.current_asr_provider() != "open":
            return
        if self.recording or self.meeting_recording:
            self._schedule_open_unload()
            return
        open_asr.unload()
        self.btn_unload.config(state="disabled")
        self.status.config(text="Движок выгружен автоматически (простой)")

    def improve_text_openai(self, text):
        base_url = self.open_llm_url_var.get().strip() or "http://127.0.0.1:11434/v1"
        model = self.open_llm_model_var.get().strip()
        return self._request_openai_improvement(text, base_url, model, self.ui_language)

    def _request_openai_improvement(self, text, base_url, model, language):
        if not model:
            raise RuntimeError("не указана модель LLM для OpenAI-совместимого сервера")
        if language == "en":
            system_prompt = (
                "You are an editor of dictated speech. Fix punctuation, capitalization, and obvious recognition "
                "errors. Do not add new information or paraphrase; return only the corrected text."
            )
        else:
            system_prompt = (
                "Ты — редактор надиктованной речи. Исправь пунктуацию, регистр и явные ошибки распознавания. "
                "Не добавляй новую информацию, не пересказывай, верни только исправленный текст."
            )
        base_url = base_url or "http://127.0.0.1:11434/v1"
        url = base_url.rstrip("/") + "/chat/completions"
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": text},
            ],
            "temperature": 0.2,
            "stream": False,
        }
        request = urllib.request.Request(
            url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=300) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")[:300]
            raise RuntimeError(f"LLM-сервер вернул HTTP {error.code}: {detail}")
        except urllib.error.URLError as error:
            raise RuntimeError("не удалось связаться с LLM-сервером: " + str(error.reason))
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise RuntimeError("в ответе LLM-сервера нет choices[0].message.content")
        return str(content).strip()

    def _save_improved_text(self, improved, source_text):
        self.text.delete("1.0", "end")
        self.text.insert("1.0", improved)
        if improved.strip():
            entry = history.add_entry(improved, source_text, "llm", "", 0)
            if self.note_files_var.get():
                try:
                    history.save_note_file(entry, self.notes_dir)
                except OSError:
                    pass
            self.refresh_history_if_open()

    def process_current_text(self):
        source_text = self.text.get("1.0", "end").strip()
        if not source_text:
            messagebox.showinfo("Улучшение текста", "Сначала распознайте или введите текст.")
            return
        provider = "open" if self.current_asr_provider() == "open" else "type"
        if provider == "open":
            if not self.llm_var.get() or not self.open_llm_model_var.get().strip():
                messagebox.showwarning(
                    "Локальная LLM",
                    "LLM-улучшение выключено. Включите галочку «Улучшать локальной LLM» и укажите модель OpenAI-совместимого сервера в настройках.",
                )
                return
            config = {
                "llm_url": self.open_llm_url_var.get().strip() or "http://127.0.0.1:11434/v1",
                "llm_model": self.open_llm_model_var.get().strip(),
                "ui_language": self.ui_language,
            }
        else:
            if not self.llm_var.get():
                messagebox.showwarning(
                    "Локальная LLM",
                    "LLM-улучшение выключено. Включите галочку «Улучшать локальной LLM» и перезапустите движок.",
                )
                return
            config = self._type_engine_config()
        job = {
            "provider": provider,
            "source_text": source_text,
            "config": config,
            "vocab": copy.deepcopy(self.vocab),
        }
        self.status.config(text="Улучшаю текст локальной LLM…")
        self.root.update_idletasks()
        self._submit_job(("process_text", job))

    def pick_wav(self):
        path = filedialog.askopenfilename(
            title="Выберите WAV для распознавания",
            filetypes=[("WAV-файлы", "*.wav"), ("Все файлы", "*.*")],
            initialdir=self.audio_dir if os.path.isdir(self.audio_dir) else os.path.expanduser("~"),
        )
        if path:
            try:
                with wave.open(path, "rb") as wav:
                    duration = wav.getnframes() / float(wav.getframerate() or 16000)
            except Exception:
                duration = 0
            self.transcribe(path, paste=False, source="wav", audio_path=path, duration_sec=duration)

    def copy_text(self):
        text = self.text.get("1.0", "end").strip()
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.root.update()
        self.status.config(text="Текст скопирован в буфер обмена")

    def export_current_text(self):
        text = self.text.get("1.0", "end").strip()
        if not text:
            messagebox.showinfo("Экспорт текста", "Текст пока пуст.")
            return
        path = filedialog.asksaveasfilename(
            title="Экспорт текста",
            defaultextension=".txt",
            filetypes=[("Текстовые файлы", "*.txt"), ("Все файлы", "*.*")],
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as file:
                file.write(text + "\n")
            self.status.config(text="Текст экспортирован: " + path)
        except OSError as error:
            messagebox.showerror("Экспорт текста", str(error))

    def clear_audio_files(self):
        directory = self.audio_var.get().strip() or self.audio_dir
        if not os.path.isdir(directory):
            return
        files = [name for name in os.listdir(directory) if name.lower().endswith(".wav")]
        if not files:
            messagebox.showinfo("Аудио", "В папке аудио нет WAV-файлов.")
            return
        if not messagebox.askyesno("Удалить аудио", f"Удалить {len(files)} WAV-файлов из {directory}?"):
            return
        removed = 0
        for name in files:
            try:
                os.remove(os.path.join(directory, name))
                removed += 1
            except OSError:
                pass
        self.status.config(text=f"Удалено аудиофайлов: {removed}")

    def toggle_meeting(self):
        if self.recording:
            return
        if not self.meeting_recording:
            self._cancel_open_unload()
            try:
                self.start_audio_capture()
            except Exception as error:
                messagebox.showerror("Запись встречи", str(error))
                return
            self.meeting_recording = True
            self.play_cue()
            self.status.config(text="● Идёт запись встречи… нажмите «Встреча» ещё раз для остановки")
            self.root.update_idletasks()
            self._warmup_if_needed()
        else:
            self.meeting_recording = False
            pcm = self.stop_audio_capture()
            self.play_cue()
            if len(pcm) < 1600:
                self.status.config(text="Слишком короткая запись встречи")
                return
            duration = len(pcm) / 32000.0
            path = ""
            saved = False
            try:
                if self.save_audio_var.get():
                    path = history.save_audio_pcm(pcm, self.audio_dir, prefix="Meeting")
                    saved = True
                else:
                    path = self.save_pcm_to_wav(pcm)
                self.transcribe(
                    path,
                    paste=False,
                    source="meeting",
                    audio_path=path if saved else "",
                    duration_sec=duration,
                    cleanup_path="" if saved else path,
                )
            except Exception as error:
                if path and not saved:
                    try:
                        os.remove(path)
                    except OSError:
                        pass
                self.status.config(text="Ошибка")
                messagebox.showerror("Ошибка", str(error))

    def paste_text(self, text):
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.root.update()
        if not self.auto_paste_var.get():
            return
        self._paste_pending.append(text)
        self._flush_paste_queue()

    def _retry_paste_queue(self):
        self._paste_retry_id = None
        self._flush_paste_queue()

    def _flush_paste_queue(self):
        if not self._paste_pending or self._paste_retry_id is not None:
            return
        if modifiers_currently_down():
            # Режим «Удерживать»: пока физически зажаты модификаторы, Ctrl+V придёт как Ctrl+Alt+V.
            self._paste_retry_id = self.root.after(60, self._retry_paste_queue)
            return
        text = self._paste_pending.pop(0)
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.root.update()
        send_ctrl_v()
        if self._paste_pending:
            self._paste_retry_id = self.root.after(120, self._retry_paste_queue)

    def save_pcm_to_wav(self, pcm):
        fd, path = tempfile.mkstemp(prefix="type-mini-", suffix=".wav")
        os.close(fd)
        with wave.open(path, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(16000)
            wav.writeframes(pcm)
        return path

    def play_cue(self):
        if self.sound_var.get() and winsound is not None:
            try:
                winsound.MessageBeep(winsound.MB_ICONASTERISK)
            except Exception:
                pass

    def toggle_recording(self):
        if self.meeting_recording:
            return
        if not self.recording:
            self._cancel_open_unload()
            try:
                self.start_audio_capture()
            except Exception as error:
                messagebox.showerror("Запись", str(error))
                return
            self.recording = True
            self.play_cue()
            self.status.config(text="● Идёт запись… нажмите горячую клавишу для остановки")
            self.root.update_idletasks()
            self._warmup_if_needed()
        else:
            self.recording = False
            pcm = self.stop_audio_capture()
            self.play_cue()
            if len(pcm) < 1600:
                self.status.config(text="Слишком короткая запись")
                return
            duration = len(pcm) / 32000.0
            path = ""
            saved = False
            try:
                if self.save_audio_var.get():
                    path = history.save_audio_pcm(pcm, self.audio_dir)
                    saved = True
                else:
                    path = self.save_pcm_to_wav(pcm)
                self.transcribe(
                    path,
                    paste=True,
                    source=self.audio_source,
                    audio_path=path if saved else "",
                    duration_sec=duration,
                    cleanup_path="" if saved else path,
                )
            except Exception as error:
                if path and not saved:
                    try:
                        os.remove(path)
                    except OSError:
                        pass
                self.status.config(text="Ошибка")
                messagebox.showerror("Ошибка", str(error))

    def hide_to_tray(self):
        if self.tray is not None:
            self.root.withdraw()
        else:
            self.root.iconify()

    def show_window(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def exit_app(self):
        if self.recording or self.meeting_recording:
            self.recording = False
            self.meeting_recording = False
            try:
                self.stop_audio_capture()
            except Exception:
                pass
        if self.hotkey:
            self.hotkey.stop()
        if self.tray:
            self.tray.stop()
        self.stop_engine()
        open_asr.unload()
        self._shutdown_worker()
        self.root.destroy()

    def open_history(self):
        if self.history_window is not None and self.history_window.winfo_exists():
            self.history_window.lift()
            self.refresh_history_if_open()
            return
        window = tk.Toplevel(self.root)
        self.history_window = window
        window.title("История диктовок")
        area = get_secondary_work_area()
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

    def close_history(self):
        if self.history_window is not None:
            try:
                self.history_window.destroy()
            except Exception:
                pass
        self.history_window = None

    def refresh_history_if_open(self):
        if self.history_window is not None and self.history_window.winfo_exists():
            self.refresh_history()

    def refresh_history(self):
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

    def semantic_history_search(self):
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

    def _selected_history_entry(self):
        selection = self.history_listbox.curselection() if hasattr(self, "history_listbox") else ()
        if not selection:
            return None
        index = selection[0]
        if 0 <= index < len(self.history_entries):
            return self.history_entries[index]
        return None

    def on_history_select(self, _event=None):
        entry = self._selected_history_entry()
        if not entry:
            return
        self.history_preview.delete("1.0", "end")
        score = self.history_scores.get(entry.get("id"))
        prefix = f"Совпадение по смыслу: {score:.2f}\n\n" if score is not None else ""
        self.history_preview.insert("1.0", prefix + history.format_entry(entry))

    def copy_history_selected(self):
        entry = self._selected_history_entry()
        if not entry:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(str(entry.get("text", "")))
        self.root.update()

    def export_history(self):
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

    def delete_history_selected(self):
        entry = self._selected_history_entry()
        if not entry:
            return
        if not messagebox.askyesno("Удалить запись", "Удалить выбранную запись истории?"):
            return
        history.remove_entry(entry.get("id"))
        self.refresh_history()

    def clear_history(self):
        if not messagebox.askyesno("Очистить историю", "Удалить всю историю диктовок? Это действие нельзя отменить."):
            return
        history.clear_history()
        self.refresh_history()

    def rebuild_note_files(self):
        entries = history.load_history(limit=100000)
        saved = history.rebuild_note_files(entries, self.notes_dir)
        messagebox.showinfo("Заметки", f"Сохранено файлов заметок: {len(saved)}")

    def open_calendar_window(self):
        if self.calendar_window is not None and self.calendar_window.winfo_exists():
            self.calendar_window.lift()
            self.refresh_calendar()
            return
        window = tk.Toplevel(self.root)
        self.calendar_window = window
        window.title("Календарь (.ics)")
        area = get_secondary_work_area()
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

    def close_calendar_window(self):
        if self.calendar_window is not None:
            try:
                self.calendar_window.destroy()
            except Exception:
                pass
        self.calendar_window = None

    def pick_calendar_ics(self):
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

    def refresh_calendar(self):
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

    def _selected_calendar_entry(self):
        if not hasattr(self, "calendar_listbox"):
            return None
        selection = self.calendar_listbox.curselection()
        if not selection:
            return None
        index = selection[0]
        if 0 <= index < len(self.calendar_entries):
            return self.calendar_entries[index]
        return None

    def on_calendar_select(self, _event=None):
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

    def start_meeting_from_calendar(self):
        self.close_calendar_window()
        if self.recording or self.meeting_recording:
            messagebox.showinfo("Встреча", "Запись уже идёт.")
            return
        self.toggle_meeting()

    def open_vocab_window(self):
        if self.vocab_window is not None and self.vocab_window.winfo_exists():
            self.vocab_window.lift()
            self.refresh_vocab_lists()
            return
        window = tk.Toplevel(self.root)
        self.vocab_window = window
        window.title("Словарь и автозамены")
        area = get_secondary_work_area()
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

    def close_vocab_window(self):
        if self.vocab_window is not None:
            try:
                self.vocab_window.destroy()
            except Exception:
                pass
        self.vocab_window = None

    def refresh_vocab_lists(self):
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

    def save_vocab_ui(self):
        if self.vocab_window is not None and self.vocab_window.winfo_exists():
            self.vocab["use_replacements"] = bool(self.vocab_use_var.get())
            self.vocab["fuzzy_words"] = bool(self.vocab_fuzzy_var.get())
        try:
            vocab_store.save_vocab(self.vocab)
        except OSError as error:
            messagebox.showerror("Словарь", str(error))

    def add_vocab_word(self):
        word = self.vocab_word_entry.get().strip()
        if not word:
            return
        if word not in self.vocab.setdefault("words", []):
            self.vocab["words"].append(word)
            self.save_vocab_ui()
            self.refresh_vocab_lists()
        self.vocab_word_entry.delete(0, "end")

    def remove_vocab_word(self):
        selection = self.vocab_words_listbox.curselection()
        if not selection:
            return
        index = selection[0]
        words = self.vocab.setdefault("words", [])
        if 0 <= index < len(words):
            words.pop(index)
            self.save_vocab_ui()
            self.refresh_vocab_lists()

    def add_vocab_replacement(self):
        source = self.vocab_from_entry.get().strip()
        target = self.vocab_to_entry.get().strip()
        if not source:
            return
        self.vocab.setdefault("replacements", []).append({"from": source, "to": target})
        self.save_vocab_ui()
        self.refresh_vocab_lists()
        self.vocab_from_entry.delete(0, "end")
        self.vocab_to_entry.delete(0, "end")

    def remove_vocab_replacement(self):
        selection = self.vocab_repl_listbox.curselection()
        if not selection:
            return
        index = selection[0]
        replacements = self.vocab.setdefault("replacements", [])
        if 0 <= index < len(replacements):
            replacements.pop(index)
            self.save_vocab_ui()
            self.refresh_vocab_lists()

    # --- Обработка событий фонового воркера ---

    def _handle_transcribe_done(self, event):
        _, job, text, asr_text, error = event
        self._pending_transcripts = max(0, self._pending_transcripts - 1)
        provider = job.get("provider")
        if error:
            if not (self.recording or self.meeting_recording):
                self.status.config(text="Ошибка распознавания")
            messagebox.showerror("Ошибка распознавания", error)
            return
        self._apply_transcription(
            text, asr_text, job.get("paste"), job.get("source", "wav"),
            job.get("audio_path", ""), job.get("duration_sec", 0),
        )
        if provider == "open":
            self.btn_unload.config(state="normal")
            self._schedule_open_unload()
        elif provider == "type" and self.proc and self.proc.poll() is None:
            self.btn_unload.config(state="normal")
        if self.recording or self.meeting_recording:
            return
        if provider == "cloud":
            self.status.config(text="Готово (облачный API)")
        elif provider == "open":
            self.status.config(text="Готово (GigaAM-v4)")
        elif self._pending_transcripts == 0 and self.proc and self.proc.poll() is None:
            self.set_ready_status()
        else:
            self.status.config(text="Распознаю…")

    def _handle_llm_done(self, event):
        _, job, improved, kind, message = event
        if kind == "warning":
            if not (self.recording or self.meeting_recording) and self.proc and self.proc.poll() is None:
                self.set_ready_status()
            messagebox.showwarning("Локальная LLM", message)
            return
        if kind == "error":
            self.status.config(text="Ошибка LLM")
            messagebox.showerror("Ошибка LLM", message)
            return
        self._save_improved_text(improved, job["source_text"])
        if self.recording or self.meeting_recording:
            return
        if job.get("provider") == "open":
            self.status.config(text="Готово (GigaAM-v4)")
        elif self.proc and self.proc.poll() is None:
            self.set_ready_status()

    def _handle_engine_ready(self):
        self.btn_unload.config(state="normal")
        if self.recording and self.proc:
            self.status.config(
                text=f"● Запись… движок готов (PID {self.proc.pid}) · нажмите горячую клавишу для остановки"
            )
        elif self.meeting_recording and self.proc:
            self.status.config(
                text=f"● Запись встречи… движок готов (PID {self.proc.pid}) · нажмите «Встреча» для остановки"
            )
        elif self.proc and self.proc.poll() is None and self._pending_transcripts == 0:
            self.set_ready_status()

    def _handle_engine_failed(self, message):
        if self.recording or self.meeting_recording:
            self.recording = False
            self.meeting_recording = False
            try:
                self.stop_audio_capture()
            except Exception:
                pass
        self.status.config(text="Ошибка")
        messagebox.showerror("Движок", message)

    def _handle_engine_stopped(self):
        self.btn_unload.config(state="disabled")
        if not (self.recording or self.meeting_recording):
            self.status.config(text="Движок выгружен")

    def _handle_download_progress(self, event):
        _, context, percent = event
        if context == "open":
            label = open_asr.MODEL_SPEC["label"]
        elif isinstance(context, tuple) and len(context) == 2 and context[0] == "llm":
            model_id = context[1]
            label = model_manager.MODELS.get(model_id, {}).get("label", model_id)
        else:
            label = str(context)
        self.status.config(text=f"Скачиваю модель {label}… {percent}%")
        if percent >= 100:
            self.status.config(text=f"Модель {label} скачана")
            if self.model_dialog is not None and self.model_dialog.winfo_exists():
                self.refresh_models_dialog()

    def _poll_events(self):
        while True:
            try:
                event = self.events.get_nowait()
            except queue.Empty:
                break
            if event == "hotkey":
                self.toggle_recording()
            elif isinstance(event, tuple) and event[0] == "hold":
                if event[1] == "down":
                    if not self.recording and not self.meeting_recording:
                        self.toggle_recording()
                elif event[1] == "up":
                    if self.recording:
                        self.toggle_recording()
            elif isinstance(event, tuple) and event[0] == "tray":
                if event[1] == "show":
                    self.show_window()
                elif event[1] == "exit":
                    self.exit_app()
                    return
            elif isinstance(event, tuple) and event[0] in ("model_progress", "model_done"):
                self._handle_model_event(event)
            elif isinstance(event, tuple) and event[0] in ("move_progress", "move_done"):
                self._handle_move_event(event)
            elif isinstance(event, tuple) and event[0] == "transcribe_done":
                self._handle_transcribe_done(event)
            elif isinstance(event, tuple) and event[0] == "llm_done":
                self._handle_llm_done(event)
            elif isinstance(event, tuple) and event[0] == "engine_ready":
                self._handle_engine_ready()
            elif isinstance(event, tuple) and event[0] == "engine_failed":
                self._handle_engine_failed(event[1])
            elif isinstance(event, tuple) and event[0] == "engine_stopped":
                self._handle_engine_stopped()
            elif isinstance(event, tuple) and event[0] == "download_progress":
                self._handle_download_progress(event)
            elif isinstance(event, tuple) and event[0] == "worker_error":
                self.status.config(text="Ошибка")
                messagebox.showerror("Ошибка", str(event[1]))
            elif isinstance(event, tuple):
                self._handle_update_event(event)
        self.root.after(80, self._poll_events)

    def check_updates_async(self):
        self.update_label.config(text="Обновления: проверяю…")

        def worker():
            try:
                info = fetch_latest_update(UPDATE_URL)
                self.events.put(("update", info))
            except Exception as error:
                self.events.put(("update_error", str(error)))

        threading.Thread(target=worker, daemon=True).start()

    def _handle_update_event(self, event):
        kind, payload = event
        if kind == "update_error":
            self.update_label.config(text="Обновления: проверить не удалось (сеть или URL)")
            return
        version = payload.get("version", "")
        url = payload.get("url", "")
        self.update_label.config(text=f"Обновления: доступна версия {version} (автоустановка отключена)")
        if version and version != read_seen_version():
            write_seen_version(version)
            messagebox.showinfo(
                "Доступно обновление",
                f"Опубликована новая версия Type: {version}\n{url}\n\n"
                "Автообновление отключено — скачайте и установите вручную.",
            )

    def update_memory(self):
        if self.proc is not None and self.proc.poll() is not None:
            proc = self.proc
            self.proc = None
            self.llm_active = False
            for stream in (proc.stdin, proc.stdout, proc.stderr):
                try:
                    if stream:
                        stream.close()
                except Exception:
                    pass
            if not self.recording:
                self.status.config(text="Движок выгружен автоматически (простой)")
            self.btn_unload.config(state="disabled")
        shell_mb = private_mb(os.getpid())
        engine_mb = private_mb(self.proc.pid if self.proc and self.proc.poll() is None else 0)
        self.mem.config(text=f"Оболочка: {shell_mb:.1f} МБ private · Движок: {engine_mb:.1f} МБ private")
        self.root.after(1000, self.update_memory)

    def on_close(self):
        # Закрытие окна сворачивает в системный трей; полный выход — через меню трея или кнопку «Выход».
        if self.tray is not None:
            self.hide_to_tray()
        else:
            self.exit_app()


def main():
    """Запускает Tkinter-оболочку TypeMini."""
    application = tk.Tk()
    MiniTypeUI(application)
    application.mainloop()


if __name__ == "__main__":
    main()

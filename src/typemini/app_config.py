# Константы конфигурации TypeMini: пути, имена и значения по умолчанию.
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.join(BASE_DIR, "engine", "engine.cjs")
NODE = os.environ.get("NODE_EXE", "node")
CREATE_NO_WINDOW = 0x08000000
SHELL_VERSION = "0.4.0"
try:
    IDLE_UNLOAD_SEC = max(1, int(os.environ.get("TYPE_IDLE_UNLOAD_SEC", "120")))
except ValueError:
    IDLE_UNLOAD_SEC = 120
HOTKEY_SPEC = os.environ.get("TYPE_HOTKEY", "Ctrl+Alt+Space")
UPDATE_URL = (
    os.environ.get("TYPEMINI_UPDATE_URL")
    or os.environ.get("TYPE_UPDATE_URL")
    or "https://api.github.com/repos/Chu4hel/type-mini/releases/latest"
)
SETTINGS_DIR = os.path.join(os.environ.get("APPDATA", ""), "TypeMini")
SETTINGS_FILE = os.path.join(SETTINGS_DIR, "settings.json")
SEEN_FILE = os.path.join(SETTINGS_DIR, "latest_seen.txt")
DEFAULT_MODEL_ROOT = os.path.join(os.environ.get("APPDATA", ""), "Type", "model-cache", "gigatype")
AUTOSTART_NAME = "TypeMini"

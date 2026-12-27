# Настройка окружения автотестов TypeMini: изолированный APPDATA, фейковый установленный Type
# и пути поиска пакетов. Импортируется первым до загрузки модулей typemini.
import os
import site
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

# Сохраняем доступ к user site-packages (туда ставится onnxruntime) до подмены APPDATA.
_USER_SITE = site.getusersitepackages()
if _USER_SITE and os.path.isdir(_USER_SITE) and _USER_SITE not in sys.path:
    sys.path.append(_USER_SITE)

BASE_TMP = tempfile.mkdtemp(prefix="typemini-tests-")
os.environ["APPDATA"] = BASE_TMP
os.environ["GIGATYPE_MODEL_ROOT"] = os.path.join(BASE_TMP, "model-cache")
os.environ["TYPE_EMBEDDING_DIR"] = os.path.join(BASE_TMP, "no-embeddings")
os.environ["TYPE_UPDATE_URL"] = "http://127.0.0.1:9/none"
os.environ["TYPE_IDLE_UNLOAD_SEC"] = "120"

# Фейковый установленный Type: addon + встроенная раскладка модели.
_FAKE_RESOURCES = os.path.join(BASE_TMP, "fake-type", "resources")
os.makedirs(os.path.join(_FAKE_RESOURCES, "bin"), exist_ok=True)
_ADDON = os.path.join(_FAKE_RESOURCES, "bin", "gigatype_runtime.node")
with open(_ADDON, "w", encoding="utf-8") as _file:
    _file.write("")
_BUNDLED = os.path.join(_FAKE_RESOURCES, "gigatype-model")
os.makedirs(os.path.join(_BUNDLED, "asr"), exist_ok=True)
os.makedirs(os.path.join(_BUNDLED, "llm_passthrough"), exist_ok=True)
with open(os.path.join(_BUNDLED, "core.tar"), "wb") as _file:
    _file.write(b"")
os.environ["GIGATYPE_ADDON"] = _ADDON
os.environ["GIGATYPE_BUNDLED_MODEL_ROOT"] = _BUNDLED

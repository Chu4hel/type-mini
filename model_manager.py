# Менеджер моделей GigaType/GigaEdit: раскладка model-cache в выбранной папке
# и автоматическая загрузка архивов моделей с сервера (как в оригинальном Type).
import hashlib
import json
import os
import urllib.error
import urllib.request

RELEASE_ID = "type.v1.019.20260917"
DEFAULT_ADDON = r"E:\program\type\resources\bin\gigatype_runtime.node"
CDN = "https://obs.ru-moscow-1.hc.sbercloud.ru/d-ssdev-crowd/function_descriptions/gigatype-models"


def default_addon_path():
    candidates = [
        os.environ.get("GIGATYPE_ADDON"),
        os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Type", "resources", "bin", "gigatype_runtime.node"),
        DEFAULT_ADDON,
    ]
    for candidate in candidates:
        if candidate and os.path.exists(candidate):
            return candidate
    return candidates[1]

MODELS = {
    "giga600m": {
        "id": "giga600m",
        "label": "Лёгкая",
        "hint": "быстрее",
        "directory": "giga600m_v1.020_qat",
        "version": "llm.giga600m.v1.020.qat",
        "feature": "llm_small",
        "url": f"{CDN}/llm.giga600m.v1.020.qat/model_fdfa5fbf6ea29b81c71cb059395ccb2e7550c9e19283ebe5a7a2580f98e1015f.tar",
        "sha256": "fdfa5fbf6ea29b81c71cb059395ccb2e7550c9e19283ebe5a7a2580f98e1015f",
        "bytes": 352348160,
    },
    "giga3b": {
        "id": "giga3b",
        "label": "Точная",
        "hint": "точнее",
        "directory": "giga3b_v1.020_qat",
        "version": "llm.giga3b.v1.020.qat",
        "feature": None,
        "url": f"{CDN}/llm.giga3b.v1.020.qat/model_f224010cbf9c018dd6595ed9a9aff0a3c80436b014c5133af59a4454005c96e3.tar",
        "sha256": "f224010cbf9c018dd6595ed9a9aff0a3c80436b014c5133af59a4454005c96e3",
        "bytes": 1927075840,
    },
}


def bundled_model_root():
    override = os.environ.get("GIGATYPE_BUNDLED_MODEL_ROOT")
    if override:
        return override
    addon = default_addon_path()
    resources = os.path.dirname(os.path.dirname(addon))
    return os.path.join(resources, "gigatype-model")


def model_directory(model_root, model_id):
    return os.path.join(model_root, MODELS[model_id]["directory"])


def model_path(model_root, model_id):
    return os.path.join(model_directory(model_root, model_id), "model.tar")


def _write_if_changed(path, text):
    try:
        with open(path, "r", encoding="utf-8") as file:
            if file.read() == text:
                return
    except OSError:
        pass
    with open(path, "w", encoding="utf-8") as file:
        file.write(text)


def ensure_layout(model_root):
    """Создаёт/обновляет раскладку model-cache в выбранной папке, как оригинал."""
    bundled = bundled_model_root()
    bundled_meta_path = os.path.join(bundled, "meta.json")
    if not os.path.isfile(os.path.join(bundled, "core.tar")):
        raise RuntimeError("не найден встроенный движок GigaType: " + bundled)
    release_id = RELEASE_ID
    try:
        with open(bundled_meta_path, "r", encoding="utf-8") as file:
            data = json.load(file)
        release_id = data.get("release_id") or RELEASE_ID
    except (OSError, ValueError):
        pass
    os.makedirs(model_root, exist_ok=True)
    parts = {
        "asr": os.path.join(bundled, "asr"),
        "llm_passthrough": os.path.join(bundled, "llm_passthrough"),
    }
    for model_id, spec in MODELS.items():
        directory = spec["directory"]
        parts[directory] = directory
        target_dir = os.path.join(model_root, directory)
        os.makedirs(target_dir, exist_ok=True)
        meta = {"versions": {spec["version"]: "config.yaml"}}
        _write_if_changed(os.path.join(target_dir, "meta.json"), json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
    meta = {
        "release_id": release_id,
        "core": os.path.join(bundled, "core.tar"),
        "parts": parts,
    }
    _write_if_changed(os.path.join(model_root, "meta.json"), json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
    return model_root


def is_model_downloaded(model_root, model_id):
    spec = MODELS.get(model_id)
    if not spec:
        return False
    target = model_path(model_root, model_id)
    try:
        return os.path.getsize(target) == spec["bytes"]
    except OSError:
        return False


def model_status(model_root, model_id):
    spec = MODELS.get(model_id)
    if not spec:
        return None
    target = model_path(model_root, model_id)
    try:
        size = os.path.getsize(target)
    except OSError:
        size = 0
    return {
        "id": model_id,
        "label": spec["label"],
        "hint": spec["hint"],
        "bytes": spec["bytes"],
        "downloaded": size == spec["bytes"],
        "existing_bytes": size,
        "path": target,
        "url": spec["url"],
    }


def download_model(model_id, model_root, progress=None, cancel_event=None):
    spec = MODELS.get(model_id)
    if not spec:
        raise ValueError("неизвестная модель: " + str(model_id))
    ensure_layout(model_root)
    target = model_path(model_root, model_id)
    part = target + ".part"
    total = spec["bytes"]
    os.makedirs(os.path.dirname(target), exist_ok=True)
    if is_model_downloaded(model_root, model_id):
        if progress:
            progress(total, total)
        return target

    existing = os.path.getsize(part) if os.path.exists(part) else 0
    if existing > total:
        try:
            os.remove(part)
        except OSError:
            pass
        existing = 0

    headers = {"User-Agent": "TypeMini/0.3"}
    if existing:
        headers["Range"] = f"bytes={existing}-"
    request = urllib.request.Request(spec["url"], headers=headers)
    try:
        response = urllib.request.urlopen(request, timeout=60)
    except urllib.error.HTTPError as error:
        if existing and error.code == 416:
            try:
                os.remove(part)
            except OSError:
                pass
            existing = 0
            response = urllib.request.urlopen(urllib.request.Request(spec["url"], headers={"User-Agent": "TypeMini/0.3"}), timeout=60)
        else:
            raise RuntimeError(f"сервер моделей ответил HTTP {error.code}")

    hasher = hashlib.sha256()
    try:
        if existing and getattr(response, "status", 0) == 206:
            with open(part, "rb") as old:
                while True:
                    chunk = old.read(1024 * 1024)
                    if not chunk:
                        break
                    hasher.update(chunk)
            downloaded = existing
            mode = "ab"
        else:
            downloaded = 0
            existing = 0
            mode = "wb"
        if progress:
            progress(downloaded, total)
        with open(part, mode) as file:
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    raise RuntimeError("загрузка отменена")
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                file.write(chunk)
                hasher.update(chunk)
                downloaded += len(chunk)
                if downloaded > total:
                    raise RuntimeError("сервер прислал файл больше ожидаемого")
                if progress:
                    progress(downloaded, total)
    finally:
        try:
            response.close()
        except Exception:
            pass

    if downloaded != total:
        raise RuntimeError(f"загрузка неполная: {downloaded} из {total} байт")
    digest = hasher.hexdigest()
    if spec.get("sha256") and digest != spec["sha256"]:
        try:
            os.remove(part)
        except OSError:
            pass
        raise RuntimeError("контрольная сумма модели не совпала")
    os.replace(part, target)
    stamp = {"sha256": digest, "size": total}
    try:
        with open(target + ".sha256", "w", encoding="utf-8") as file:
            json.dump(stamp, file)
    except OSError:
        pass
    if progress:
        progress(total, total)
    return target

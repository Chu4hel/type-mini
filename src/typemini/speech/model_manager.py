# Менеджер моделей GigaType/GigaEdit: раскладка model-cache в выбранной папке
# и автоматическая загрузка архивов моделей с сервера (как в оригинальном Type).
import hashlib
import json
import os
import shutil
import urllib.error
import urllib.request
from typing import Any, Callable

RELEASE_ID = "type.v1.019.20260917"
DEFAULT_ADDON = r"E:\program\type\resources\bin\gigatype_runtime.node"
CDN = "https://obs.ru-moscow-1.hc.sbercloud.ru/d-ssdev-crowd/function_descriptions/gigatype-models"


def default_addon_path() -> str:
    """Возвращает путь к встроенному аддону GigaType.

    Returns:
        Путь к файлу ``gigatype_runtime.node``; если ничего не найдено,
        возвращается путь по умолчанию в Program Files.
    """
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


def bundled_model_root() -> str:
    """Возвращает папку со встроенными файлами моделей GigaType.

    Returns:
        Путь из переменной окружения ``GIGATYPE_BUNDLED_MODEL_ROOT``
        или папку ``gigatype-model`` рядом с аддоном.
    """
    override = os.environ.get("GIGATYPE_BUNDLED_MODEL_ROOT")
    if override:
        return override
    addon = default_addon_path()
    resources = os.path.dirname(os.path.dirname(addon))
    return os.path.join(resources, "gigatype-model")


def model_directory(model_root: str, model_id: str) -> str:
    """Возвращает папку конкретной модели внутри корня моделей.

    Args:
        model_root: Корневая папка моделей.
        model_id: Идентификатор модели из :data:`MODELS`.

    Returns:
        Путь к папке модели.
    """
    return os.path.join(model_root, MODELS[model_id]["directory"])


def model_path(model_root: str, model_id: str) -> str:
    """Возвращает путь к архиву модели.

    Args:
        model_root: Корневая папка моделей.
        model_id: Идентификатор модели из :data:`MODELS`.

    Returns:
        Путь к файлу ``model.tar`` модели.
    """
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


def ensure_layout(model_root: str) -> str:
    """Создаёт/обновляет раскладку model-cache в выбранной папке, как оригинал.

    Args:
        model_root: Корневая папка моделей.

    Returns:
        Корневая папка моделей после создания раскладки.

    Raises:
        RuntimeError: Если не найден встроенный движок GigaType.
    """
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


COPY_CHUNK_SIZE = 4 * 1024 * 1024


def _normalized_path(path):
    return os.path.normcase(os.path.abspath(path))


def is_subpath(child: str, parent: str) -> bool:
    """Проверяет, находится ли путь ``child`` внутри ``parent`` (или совпадает с ним).

    Args:
        child: Проверяемый путь.
        parent: Предполагаемая родительская папка.

    Returns:
        ``True``, если ``child`` расположен внутри ``parent`` или совпадает с ним.
    """
    child_norm = _normalized_path(child)
    parent_norm = _normalized_path(parent)
    try:
        return os.path.commonpath([child_norm, parent_norm]) == parent_norm
    except ValueError:
        return False


def _has_payload(directory, ignore=("meta.json",)):
    """Return True when the directory contains real model files.

    Args:
        directory: Folder to inspect.
        ignore: Relative file names at the folder root that are generated
            layout metadata rather than model data.
    """
    if not os.path.isdir(directory):
        return False
    ignored = {os.path.normcase(name) for name in ignore}
    for current, _dirs, files in os.walk(directory):
        for name in files:
            relative = os.path.relpath(os.path.join(current, name), directory)
            if os.path.normcase(relative) in ignored:
                continue
            return True
    return False


def available_model_ids(model_root: str) -> list[str]:
    """Возвращает идентификаторы моделей GigaType, файлы которых есть в ``model_root``.

    Args:
        model_root: Корневая папка моделей.

    Returns:
        Список идентификаторов скачанных моделей.
    """
    return [model_id for model_id in MODELS if _has_payload(model_directory(model_root, model_id))]


def _collect_move_items(source_root, dest_root, extra=None):
    items = []
    for model_id in available_model_ids(source_root):
        spec = MODELS[model_id]
        items.append({
            "id": model_id,
            "label": spec["label"],
            "source": os.path.join(source_root, spec["directory"]),
            "dest": os.path.join(dest_root, spec["directory"]),
            "ignore": ("meta.json",),
        })
    for entry in extra or ():
        source = os.path.abspath(entry["source"])
        dest = os.path.abspath(entry["dest"])
        if _normalized_path(source) == _normalized_path(dest):
            items.append({
                "id": entry["id"],
                "label": entry["label"],
                "source": None,
                "dest": dest,
                "ignore": (),
            })
            continue
        if is_subpath(dest, source):
            raise ValueError(f"новую папку нельзя выбрать внутри папки модели «{entry['label']}»")
        if _has_payload(source, ignore=()):
            items.append({
                "id": entry["id"],
                "label": entry["label"],
                "source": source,
                "dest": dest,
                "ignore": (),
            })
    return items


def move_conflicts(source_root: str, dest_root: str, extra: Any = None) -> list[str]:
    """Возвращает названия моделей, которые уже есть в ``dest_root``.

    Args:
        source_root: Текущая папка моделей.
        dest_root: Новая папка моделей.
        extra: Необязательный список дополнительных папок моделей.

    Returns:
        Список названий конфликтующих моделей.
    """
    conflicts = []
    for item in _collect_move_items(source_root, dest_root, extra):
        if item["source"] is None:
            continue
        if _has_payload(item["dest"], ignore=item["ignore"]):
            conflicts.append(item["label"])
    return conflicts


def move_models(
    source_root: str,
    dest_root: str,
    extra: Any = None,
    progress: Callable[[int, int], None] | None = None,
) -> dict[str, Any]:
    """Переносит скачанные модели в новую папку и готовит её раскладку.

    Каждая папка модели копируется в ``dest_root`` с отчётом о прогрессе и
    проверкой размера, затем в новой папке создаётся раскладка, и только после
    этого удаляются старые каталоги. При ошибке копирования изменения в папке
    назначения откатываются, а исходные файлы остаются нетронутыми.

    Args:
        source_root: Текущая папка моделей.
        dest_root: Новая папка моделей.
        extra: Необязательный список словарей ``{"id", "label", "source", "dest"}``
            с дополнительными папками моделей (например, открытой моделью GigaAM).
            Запись, у которой источник и назначение совпадают, остаётся на месте.
        progress: Необязательный колбэк ``progress(done_bytes, total_bytes)``.

    Returns:
        Словарь-сводка с полями ``dest_root``, ``items`` (id, label, dest),
        ``bytes`` (объём перенесённых данных) и ``warnings`` (например, старые
        файлы, которые не удалось удалить).

    Raises:
        ValueError: Если папка назначения совпадает с исходной или лежит внутри
            неё либо уже содержит одну из моделей.
        OSError: Если копирование или создание раскладки не удалось; изменения
            в папке назначения откатываются.
    """
    source_root = os.path.abspath(source_root)
    dest_root = os.path.abspath(dest_root)
    if _normalized_path(source_root) == _normalized_path(dest_root):
        raise ValueError("новая папка совпадает с текущей папкой моделей")
    if is_subpath(dest_root, source_root):
        raise ValueError("новую папку нельзя выбрать внутри текущей папки моделей")
    items = _collect_move_items(source_root, dest_root, extra)
    if not items:
        return {
            "source_root": source_root,
            "dest_root": dest_root,
            "items": [],
            "bytes": 0,
            "warnings": [],
        }
    for item in items:
        if item["source"] is None:
            continue
        if _has_payload(item["dest"], ignore=item["ignore"]):
            raise ValueError(f"в выбранной папке уже есть модель «{item['label']}»")
    ensure_layout(dest_root)
    files = []
    for item in items:
        if item["source"] is None:
            continue
        ignored = {os.path.normcase(name) for name in item["ignore"]}
        for current, _dirs, names in os.walk(item["source"]):
            for name in sorted(names):
                full = os.path.join(current, name)
                relative = os.path.relpath(full, item["source"])
                if os.path.normcase(relative) in ignored:
                    continue
                files.append((full, os.path.join(item["dest"], relative)))
    total = sum(os.path.getsize(full) for full, _dest in files)
    done = 0
    copied = []
    created_dirs = []
    temp = None
    try:
        for full, dest_file in files:
            parent = os.path.dirname(dest_file)
            if not os.path.isdir(parent):
                os.makedirs(parent, exist_ok=True)
                created_dirs.append(parent)
            temp = dest_file + ".moving"
            with open(full, "rb") as reader, open(temp, "wb") as writer:
                while True:
                    chunk = reader.read(COPY_CHUNK_SIZE)
                    if not chunk:
                        break
                    writer.write(chunk)
                    done += len(chunk)
                    if progress:
                        progress(done, total)
            if os.path.getsize(temp) != os.path.getsize(full):
                raise OSError(f"не удалось скопировать файл {full}")
            os.replace(temp, dest_file)
            temp = None
            copied.append(dest_file)
    except Exception:
        if temp is not None:
            try:
                os.remove(temp)
            except OSError:
                pass
        for dest_file in copied:
            try:
                os.remove(dest_file)
            except OSError:
                pass
        for path in sorted(set(created_dirs), key=len, reverse=True):
            try:
                os.rmdir(path)
            except OSError:
                pass
        raise
    warnings = []
    for item in items:
        if item["source"] is None:
            continue
        try:
            shutil.rmtree(item["source"])
        except OSError as error:
            warnings.append(f"не удалось удалить старые файлы модели «{item['label']}»: {error}")
    if progress:
        progress(total, total)
    return {
        "source_root": source_root,
        "dest_root": dest_root,
        "items": [{"id": item["id"], "label": item["label"], "dest": item["dest"]} for item in items],
        "bytes": total,
        "warnings": warnings,
    }


def is_model_downloaded(model_root: str, model_id: str) -> bool:
    """Проверяет, скачана ли модель целиком.

    Args:
        model_root: Корневая папка моделей.
        model_id: Идентификатор модели из :data:`MODELS`.

    Returns:
        ``True``, если файл модели существует и его размер совпадает с ожидаемым.
    """
    spec = MODELS.get(model_id)
    if not spec:
        return False
    target = model_path(model_root, model_id)
    try:
        return os.path.getsize(target) == spec["bytes"]
    except OSError:
        return False


def model_status(model_root: str, model_id: str) -> dict[str, Any] | None:
    """Возвращает состояние модели для диалога управления моделями.

    Args:
        model_root: Корневая папка моделей.
        model_id: Идентификатор модели из :data:`MODELS`.

    Returns:
        Словарь с параметрами модели или ``None``, если модель неизвестна.
    """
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


def download_model(
    model_id: str,
    model_root: str,
    progress: Callable[[int, int], None] | None = None,
    cancel_event: Any = None,
) -> str:
    """Скачивает архив модели с сервера с поддержкой докачки и проверкой SHA-256.

    Args:
        model_id: Идентификатор модели из :data:`MODELS`.
        model_root: Корневая папка моделей.
        progress: Необязательный колбэк ``progress(done_bytes, total_bytes)``.
        cancel_event: Необязательный объект с методом ``is_set()`` для отмены загрузки.

    Returns:
        Путь к скачанному архиву модели.

    Raises:
        ValueError: Если модель с указанным идентификатором неизвестна.
        RuntimeError: При ошибках HTTP, неполной загрузке или несовпадении
            контрольной суммы.
    """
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

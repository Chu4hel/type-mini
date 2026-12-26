import hashlib
import os
import threading

import pytest

from typemini import model_manager
from conftest import sparse_file


def _patch_models(monkeypatch, base_url, files):
    models = {}
    for model_id, data in files.items():
        models[model_id] = {
            "id": model_id,
            "label": "Test " + model_id,
            "hint": "test",
            "directory": model_id + "_dir",
            "version": "llm." + model_id + ".v1",
            "feature": None,
            "url": f"{base_url}/{model_id}.tar",
            "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data),
        }
    monkeypatch.setattr(model_manager, "MODELS", models)
    return models


def test_default_addon_path_uses_existing_env(monkeypatch, tmp_path):
    fake = tmp_path / "bin" / "gigatype_runtime.node"
    fake.parent.mkdir(parents=True)
    fake.write_text("")
    monkeypatch.setenv("GIGATYPE_ADDON", str(fake))
    assert model_manager.default_addon_path() == str(fake)


def test_default_addon_path_falls_back(monkeypatch, tmp_path):
    monkeypatch.setenv("GIGATYPE_ADDON", str(tmp_path / "missing.node"))
    monkeypatch.setenv("ProgramFiles", str(tmp_path / "PF"))
    result = model_manager.default_addon_path()
    assert result.endswith("gigatype_runtime.node")


def test_bundled_model_root_env_and_default(monkeypatch, tmp_path):
    monkeypatch.setenv("GIGATYPE_BUNDLED_MODEL_ROOT", str(tmp_path / "bundled"))
    assert model_manager.bundled_model_root() == str(tmp_path / "bundled")
    monkeypatch.delenv("GIGATYPE_BUNDLED_MODEL_ROOT")
    addon = tmp_path / "resources" / "bin" / "gigatype_runtime.node"
    addon.parent.mkdir(parents=True)
    addon.write_text("")
    monkeypatch.setenv("GIGATYPE_ADDON", str(addon))
    assert model_manager.bundled_model_root() == str(tmp_path / "resources" / "gigatype-model")


def test_ensure_layout_creates_meta(monkeypatch, tmp_path):
    bundled = tmp_path / "bundled"
    bundled.mkdir()
    (bundled / "core.tar").write_bytes(b"")
    (bundled / "meta.json").write_text('{"release_id": "custom.release"}', encoding="utf-8")
    monkeypatch.setenv("GIGATYPE_BUNDLED_MODEL_ROOT", str(bundled))
    root = tmp_path / "cache"
    assert model_manager.ensure_layout(str(root)) == str(root)
    meta = __import__("json").loads((root / "meta.json").read_text(encoding="utf-8"))
    assert meta["release_id"] == "custom.release"
    assert meta["parts"]["asr"] == str(bundled / "asr")
    for model_id, spec in model_manager.MODELS.items():
        target = root / spec["directory"]
        assert target.is_dir()
        model_meta = __import__("json").loads((target / "meta.json").read_text(encoding="utf-8"))
        assert model_meta == {"versions": {spec["version"]: "config.yaml"}}


def test_ensure_layout_without_bundled_core_raises(monkeypatch, tmp_path):
    bundled = tmp_path / "empty-bundled"
    bundled.mkdir()
    monkeypatch.setenv("GIGATYPE_BUNDLED_MODEL_ROOT", str(bundled))
    with pytest.raises(RuntimeError, match="встроенный движок"):
        model_manager.ensure_layout(str(tmp_path / "cache"))


def test_model_paths_and_status(tmp_path):
    root = str(tmp_path / "cache")
    spec = model_manager.MODELS["giga600m"]
    assert model_manager.model_directory(root, "giga600m").endswith(spec["directory"])
    target = model_manager.model_path(root, "giga600m")
    assert target.endswith("model.tar")
    assert model_manager.is_model_downloaded(root, "giga600m") is False
    assert model_manager.is_model_downloaded(root, "unknown") is False
    status = model_manager.model_status(root, "giga600m")
    assert status["downloaded"] is False
    assert status["existing_bytes"] == 0
    assert status["bytes"] == spec["bytes"]
    sparse_file(target, spec["bytes"])
    assert model_manager.is_model_downloaded(root, "giga600m") is True
    status = model_manager.model_status(root, "giga600m")
    assert status["downloaded"] is True
    assert status["existing_bytes"] == spec["bytes"]
    assert model_manager.model_status(root, "unknown") is None


def test_download_model_success(monkeypatch, tmp_path, make_http_server):
    data = b"model-archive-content"
    base_url, log = make_http_server({"/fake.tar": {"data": data}})
    _patch_models(monkeypatch, base_url, {"fake": data})
    root = str(tmp_path / "cache")
    progress = []
    target = model_manager.download_model("fake", root, lambda done, total: progress.append((done, total)))
    assert open(target, "rb").read() == data
    assert model_manager.is_model_downloaded(root, "fake") is True
    stamp = __import__("json").loads(open(target + ".sha256", encoding="utf-8").read())
    assert stamp["sha256"] == hashlib.sha256(data).hexdigest()
    assert stamp["size"] == len(data)
    assert progress[-1] == (len(data), len(data))
    assert log[-1]["path"] == "/fake.tar"


def test_download_model_already_downloaded(monkeypatch, tmp_path, make_http_server):
    data = b"already-there"
    base_url, log = make_http_server({"/fake.tar": {"data": data}})
    _patch_models(monkeypatch, base_url, {"fake": data})
    root = str(tmp_path / "cache")
    target = model_manager.model_path(root, "fake")
    target = model_manager.download_model("fake", root)
    log.clear()
    progress = []
    assert model_manager.download_model("fake", root, lambda done, total: progress.append((done, total))) == target
    assert log == []
    assert progress == [(len(data), len(data))]


def test_download_model_unknown_raises(tmp_path):
    with pytest.raises(ValueError, match="неизвестная модель"):
        model_manager.download_model("nope", str(tmp_path))


def test_download_model_resumes_partial(monkeypatch, tmp_path, make_http_server):
    data = b"0123456789abcdef"
    base_url, log = make_http_server({"/fake.tar": {"data": data}})
    _patch_models(monkeypatch, base_url, {"fake": data})
    root = str(tmp_path / "cache")
    target = model_manager.model_path(root, "fake")
    __import__("os").makedirs(__import__("os").path.dirname(target), exist_ok=True)
    with open(target + ".part", "wb") as file:
        file.write(data[:6])
    model_manager.download_model("fake", root)
    assert open(target, "rb").read() == data
    assert log[-1]["range"] == "bytes=6-"


def test_download_model_retries_after_416(monkeypatch, tmp_path, make_http_server):
    data = b"0123456789abcdef"
    base_url, log = make_http_server({"/fake.tar": {"data": data, "reject_range": True}})
    _patch_models(monkeypatch, base_url, {"fake": data})
    root = str(tmp_path / "cache")
    target = model_manager.model_path(root, "fake")
    __import__("os").makedirs(__import__("os").path.dirname(target), exist_ok=True)
    with open(target + ".part", "wb") as file:
        file.write(data[:6])
    model_manager.download_model("fake", root)
    assert open(target, "rb").read() == data
    assert len(log) == 2
    assert log[0]["range"] == "bytes=6-"
    assert log[1]["range"] is None


def test_download_model_server_ignores_range(monkeypatch, tmp_path, make_http_server):
    data = b"0123456789abcdef"
    base_url, _log = make_http_server({"/fake.tar": {"handler": lambda _req: (data, "application/octet-stream", 200)}})
    _patch_models(monkeypatch, base_url, {"fake": data})
    root = str(tmp_path / "cache")
    target = model_manager.model_path(root, "fake")
    __import__("os").makedirs(__import__("os").path.dirname(target), exist_ok=True)
    with open(target + ".part", "wb") as file:
        file.write(data[:6])
    model_manager.download_model("fake", root)
    assert open(target, "rb").read() == data


def test_download_model_checksum_mismatch(monkeypatch, tmp_path, make_http_server):
    data = b"payload"
    base_url, _log = make_http_server({"/fake.tar": {"data": data}})
    models = _patch_models(monkeypatch, base_url, {"fake": data})
    models["fake"]["sha256"] = "0" * 64
    root = str(tmp_path / "cache")
    with pytest.raises(RuntimeError, match="контрольная сумма"):
        model_manager.download_model("fake", root)
    target = model_manager.model_path(root, "fake")
    assert not __import__("os").path.exists(target)
    assert not __import__("os").path.exists(target + ".part")


def test_download_model_incomplete_and_oversized(monkeypatch, tmp_path, make_http_server):
    data = b"0123456789"
    base_url, _log = make_http_server({"/fake.tar": {"data": data, "truncate": 4}})
    _patch_models(monkeypatch, base_url, {"fake": data})
    with pytest.raises(RuntimeError, match="загрузка неполная"):
        model_manager.download_model("fake", str(tmp_path / "a"))

    base_url2, _log2 = make_http_server({"/fake.tar": {"data": data, "extra": 3}})
    _patch_models(monkeypatch, base_url2, {"fake": data})
    with pytest.raises(RuntimeError, match="больше ожидаемого"):
        model_manager.download_model("fake", str(tmp_path / "b"))


def test_download_model_http_error_and_cancel(monkeypatch, tmp_path, make_http_server):
    data = b"0123456789"
    base_url, _log = make_http_server({})
    _patch_models(monkeypatch, base_url, {"fake": data})
    with pytest.raises(RuntimeError, match="HTTP 404"):
        model_manager.download_model("fake", str(tmp_path / "a"))

    base_url2, _log2 = make_http_server({"/fake.tar": {"data": data}})
    _patch_models(monkeypatch, base_url2, {"fake": data})
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(RuntimeError, match="отменена"):
        model_manager.download_model("fake", str(tmp_path / "b"), cancel_event=cancel)

def _write_model(root, model_id, payload):
    directory = model_manager.model_directory(str(root), model_id)
    os.makedirs(directory, exist_ok=True)
    with open(os.path.join(directory, "model.tar"), "wb") as file:
        file.write(payload)
    with open(os.path.join(directory, "meta.json"), "w", encoding="utf-8") as file:
        file.write("{}")


def test_available_model_ids_and_subpath(tmp_path):
    root = tmp_path / "cache"
    model_manager.ensure_layout(str(root))
    assert model_manager.available_model_ids(str(root)) == []
    _write_model(root, "giga3b", b"x")
    assert model_manager.available_model_ids(str(root)) == ["giga3b"]
    assert model_manager.is_subpath(str(root / "a"), str(root))
    assert not model_manager.is_subpath(str(root), str(root / "a"))


def test_move_models_moves_models_layout_and_extra(tmp_path):
    source = tmp_path / "old"
    dest = tmp_path / "new"
    _write_model(source, "giga600m", b"600m-weights")
    open_source = tmp_path / "open-old"
    os.makedirs(open_source / "model")
    (open_source / "model" / "config.yaml").write_bytes(b"cfg")
    (open_source / "model" / "model.weights").write_bytes(b"open-weights")
    extra = [{
        "id": "gigaam_v4",
        "label": "Открытая GigaAM-v4 (MIT)",
        "source": str(open_source),
        "dest": str(dest / "gigaam-v4"),
    }]
    progress = []
    result = model_manager.move_models(
        str(source), str(dest), extra=extra, progress=lambda done, total: progress.append((done, total))
    )
    assert sorted(item["id"] for item in result["items"]) == ["giga600m", "gigaam_v4"]
    assert result["dest_root"] == str(dest)
    assert (dest / model_manager.MODELS["giga600m"]["directory"] / "model.tar").read_bytes() == b"600m-weights"
    assert (dest / "gigaam-v4" / "model" / "model.weights").read_bytes() == b"open-weights"
    assert not (source / model_manager.MODELS["giga600m"]["directory"]).exists()
    assert not open_source.exists()
    assert (dest / "meta.json").is_file()
    assert result["warnings"] == []
    expected_bytes = len(b"600m-weights") + len(b"cfg") + len(b"open-weights")
    assert result["bytes"] == expected_bytes
    assert progress[-1] == (expected_bytes, expected_bytes)


def test_move_models_extra_same_folder_kept_in_place(tmp_path):
    source = tmp_path / "old"
    _write_model(source, "giga600m", b"x")
    open_dir = source / "gigaam-v4"
    os.makedirs(open_dir / "model")
    (open_dir / "model" / "vocab.txt").write_bytes(b"v")
    dest = tmp_path / "new"
    result = model_manager.move_models(str(source), str(dest), extra=[{
        "id": "gigaam_v4", "label": "GigaAM", "source": str(open_dir), "dest": str(open_dir),
    }])
    assert (open_dir / "model" / "vocab.txt").is_file()
    assert any(item["id"] == "gigaam_v4" and item["dest"] == str(open_dir) for item in result["items"])


def test_move_models_validates_destination(tmp_path):
    source = tmp_path / "old"
    _write_model(source, "giga600m", b"data")
    with pytest.raises(ValueError, match="совпадает"):
        model_manager.move_models(str(source), str(source))
    with pytest.raises(ValueError, match="внутри"):
        model_manager.move_models(str(source), str(source / "nested"))
    dest = tmp_path / "new"
    _write_model(dest, "giga600m", b"other")
    assert model_manager.move_conflicts(str(source), str(dest)) == [model_manager.MODELS["giga600m"]["label"]]
    with pytest.raises(ValueError, match="уже есть модель"):
        model_manager.move_models(str(source), str(dest))
    assert (source / model_manager.MODELS["giga600m"]["directory"] / "model.tar").is_file()


def test_move_models_rolls_back_on_copy_error(monkeypatch, tmp_path):
    source = tmp_path / "old"
    _write_model(source, "giga600m", b"one")
    _write_model(source, "giga3b", b"two")
    dest = tmp_path / "new"
    real_replace = os.replace
    calls = {"count": 0}

    def flaky_replace(src, dst):
        calls["count"] += 1
        if calls["count"] > 1:
            raise OSError("disk full")
        real_replace(src, dst)

    monkeypatch.setattr(model_manager.os, "replace", flaky_replace)
    with pytest.raises(OSError, match="disk full"):
        model_manager.move_models(str(source), str(dest))
    for model_id in ("giga600m", "giga3b"):
        source_dir = model_manager.model_directory(str(source), model_id)
        assert os.path.isfile(os.path.join(source_dir, "model.tar"))
        dest_dir = model_manager.model_directory(str(dest), model_id)
        assert not os.path.exists(os.path.join(dest_dir, "model.tar"))
        assert not os.path.exists(os.path.join(dest_dir, "model.tar.moving"))

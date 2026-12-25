import hashlib
import threading

import pytest

import model_manager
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

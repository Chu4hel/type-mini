import pytest

from typemini import model_manager
from conftest import sparse_file
from model_manager_helpers import write_model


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


def test_available_model_ids_and_subpath(tmp_path):
    root = tmp_path / "cache"
    model_manager.ensure_layout(str(root))
    assert model_manager.available_model_ids(str(root)) == []
    write_model(root, "giga3b", b"x")
    assert model_manager.available_model_ids(str(root)) == ["giga3b"]
    assert model_manager.is_subpath(str(root / "a"), str(root))
    assert not model_manager.is_subpath(str(root), str(root / "a"))

import os

import pytest

from typemini import model_manager
from model_manager_helpers import write_model


def test_move_models_moves_models_layout_and_extra(tmp_path):
    source = tmp_path / "old"
    dest = tmp_path / "new"
    write_model(source, "giga600m", b"600m-weights")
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
    write_model(source, "giga600m", b"x")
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
    write_model(source, "giga600m", b"data")
    with pytest.raises(ValueError, match="совпадает"):
        model_manager.move_models(str(source), str(source))
    with pytest.raises(ValueError, match="внутри"):
        model_manager.move_models(str(source), str(source / "nested"))
    dest = tmp_path / "new"
    write_model(dest, "giga600m", b"other")
    assert model_manager.move_conflicts(str(source), str(dest)) == [model_manager.MODELS["giga600m"]["label"]]
    with pytest.raises(ValueError, match="уже есть модель"):
        model_manager.move_models(str(source), str(dest))
    assert (source / model_manager.MODELS["giga600m"]["directory"] / "model.tar").is_file()


def test_move_models_rolls_back_on_copy_error(monkeypatch, tmp_path):
    source = tmp_path / "old"
    write_model(source, "giga600m", b"one")
    write_model(source, "giga3b", b"two")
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

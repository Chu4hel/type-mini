import hashlib

from typemini import open_asr


def test_default_model_dir_under_appdata(monkeypatch, tmp_path):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert open_asr.default_model_dir() == str(tmp_path / "TypeMini" / "models" / "gigaam-v4")


def test_is_downloaded_existing_bytes_and_status(tmp_path):
    dest = tmp_path / "model"
    assert not open_asr.is_downloaded(str(dest))
    assert open_asr.existing_bytes(str(dest)) == 0
    status = open_asr.status(str(dest))
    assert status["id"] == "gigaam_v4"
    assert status["downloaded"] is False
    assert status["bytes"] == open_asr.TOTAL_BYTES

    for spec in open_asr.FILES:
        target = dest.joinpath(*spec["name"].split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "wb") as file:
            file.truncate(spec["bytes"])
    assert open_asr.is_downloaded(str(dest))
    assert open_asr.existing_bytes(str(dest)) == open_asr.TOTAL_BYTES
    assert open_asr.status(str(dest))["downloaded"] is True


def test_existing_bytes_counts_partial_files(tmp_path):
    dest = tmp_path / "model"
    first = open_asr.FILES[0]
    second = open_asr.FILES[1]
    target0 = dest.joinpath(*first["name"].split("/"))
    target0.parent.mkdir(parents=True, exist_ok=True)
    with open(target0, "wb") as file:
        file.truncate(first["bytes"])
    part1 = dest.joinpath(*second["name"].split("/"))
    part1.parent.mkdir(parents=True, exist_ok=True)
    with open(str(part1) + ".part", "wb") as file:
        file.truncate(1000)
    assert open_asr.existing_bytes(str(dest)) == first["bytes"] + 1000
    assert not open_asr.is_downloaded(str(dest))


def test_verify_checks_size_and_sha(tmp_path):
    path = tmp_path / "blob.bin"
    path.write_bytes(b"hello")
    sha = hashlib.sha256(b"hello").hexdigest()
    assert open_asr._verify(str(path), {"bytes": 5, "sha256": sha})
    assert open_asr._verify(str(path), {"bytes": 5, "sha256": None})
    assert not open_asr._verify(str(path), {"bytes": 5, "sha256": "0" * 64})
    assert not open_asr._verify(str(path), {"bytes": 6, "sha256": None})
    assert not open_asr._verify(str(tmp_path / "missing.bin"), {"bytes": 5, "sha256": None})

import threading

import pytest

from typemini import open_asr
from open_asr_helpers import patch_small_files


def test_download_gigaam_success(monkeypatch, tmp_path, make_http_server):
    files = {"model/a.txt": b"alpha", "model/b.bin": b"beta-content"}
    base_url, log = make_http_server({"/model/a.txt": {"data": files["model/a.txt"]}, "/model/b.bin": {"data": files["model/b.bin"]}})
    patch_small_files(monkeypatch, base_url, files)
    dest = tmp_path / "gigaam-v4"
    progress = []
    result = open_asr.download_gigaam(str(dest), lambda done, total: progress.append((done, total)))
    assert result == str(dest)
    assert dest.joinpath("model", "a.txt").read_bytes() == b"alpha"
    assert dest.joinpath("model", "b.bin").read_bytes() == b"beta-content"
    assert (dest / "stamp.json").is_file()
    assert open_asr.is_downloaded(str(dest))
    assert progress[-1] == (open_asr.TOTAL_BYTES, open_asr.TOTAL_BYTES)
    assert [entry["path"] for entry in log] == ["/model/a.txt", "/model/b.bin"]


def test_download_gigaam_resumes_partial_file(monkeypatch, tmp_path, make_http_server):
    files = {"model/a.txt": b"alpha", "model/b.bin": b"0123456789"}
    base_url, log = make_http_server({"/model/a.txt": {"data": files["model/a.txt"]}, "/model/b.bin": {"data": files["model/b.bin"]}})
    patch_small_files(monkeypatch, base_url, files)
    dest = tmp_path / "gigaam-v4"
    part = dest / "model" / "b.bin.part"
    part.parent.mkdir(parents=True, exist_ok=True)
    part.write_bytes(b"01234")
    open_asr.download_gigaam(str(dest))
    assert dest.joinpath("model", "b.bin").read_bytes() == b"0123456789"
    assert not part.exists()
    assert log[-1]["range"] == "bytes=5-"


def test_download_gigaam_retries_after_416(monkeypatch, tmp_path, make_http_server):
    files = {"model/a.txt": b"alpha", "model/b.bin": b"0123456789"}
    base_url, log = make_http_server({
        "/model/a.txt": {"data": files["model/a.txt"]},
        "/model/b.bin": {"data": files["model/b.bin"], "reject_range": True},
    })
    patch_small_files(monkeypatch, base_url, files)
    dest = tmp_path / "gigaam-v4"
    part = dest / "model" / "b.bin.part"
    part.parent.mkdir(parents=True, exist_ok=True)
    part.write_bytes(b"01234")
    open_asr.download_gigaam(str(dest))
    assert dest.joinpath("model", "b.bin").read_bytes() == b"0123456789"
    b_requests = [entry for entry in log if entry["path"] == "/model/b.bin"]
    assert len(b_requests) == 2
    assert b_requests[0]["range"] == "bytes=5-"
    assert b_requests[1]["range"] is None


def test_download_gigaam_overwrites_when_server_ignores_range(monkeypatch, tmp_path, make_http_server):
    files = {"model/a.txt": b"alpha", "model/b.bin": b"0123456789"}
    base_url, _log = make_http_server({
        "/model/a.txt": {"data": files["model/a.txt"]},
        "/model/b.bin": {"handler": lambda _req: (b"0123456789", "application/octet-stream", 200)},
    })
    patch_small_files(monkeypatch, base_url, files)
    dest = tmp_path / "gigaam-v4"
    part = dest / "model" / "b.bin.part"
    part.parent.mkdir(parents=True, exist_ok=True)
    part.write_bytes(b"01234")
    open_asr.download_gigaam(str(dest))
    assert dest.joinpath("model", "b.bin").read_bytes() == b"0123456789"


def test_download_gigaam_incomplete_raises(monkeypatch, tmp_path, make_http_server):
    files = {"model/a.txt": b"0123456789"}
    base_url, _log = make_http_server({"/model/a.txt": {"data": files["model/a.txt"], "truncate": 3}})
    patch_small_files(monkeypatch, base_url, files)
    with pytest.raises(RuntimeError, match="загрузка неполная"):
        open_asr.download_gigaam(str(tmp_path / "m"))


def test_download_gigaam_oversized_response_raises(monkeypatch, tmp_path, make_http_server):
    files = {"model/a.txt": b"0123456789"}
    base_url, _log = make_http_server({"/model/a.txt": {"data": files["model/a.txt"], "extra": 5}})
    patch_small_files(monkeypatch, base_url, files)
    with pytest.raises(RuntimeError, match="больше ожидаемого"):
        open_asr.download_gigaam(str(tmp_path / "m"))


def test_download_gigaam_checksum_mismatch_raises(monkeypatch, tmp_path, make_http_server):
    files = {"model/a.txt": b"0123456789"}
    base_url, _log = make_http_server({"/model/a.txt": {"data": files["model/a.txt"]}})
    patch_small_files(monkeypatch, base_url, files, wrong_sha_for="model/a.txt")
    dest = tmp_path / "m"
    with pytest.raises(RuntimeError, match="контрольная сумма"):
        open_asr.download_gigaam(str(dest))
    assert not (dest / "model" / "a.txt.part").exists()
    assert not (dest / "model" / "a.txt").exists()


def test_download_gigaam_http_error_raises(monkeypatch, tmp_path, make_http_server):
    files = {"model/missing.bin": b"data"}
    base_url, _log = make_http_server({})
    patch_small_files(monkeypatch, base_url, files)
    with pytest.raises(RuntimeError, match="HTTP 404"):
        open_asr.download_gigaam(str(tmp_path / "m"))


def test_download_gigaam_cancel_event(monkeypatch, tmp_path, make_http_server):
    files = {"model/a.txt": b"0123456789"}
    base_url, _log = make_http_server({"/model/a.txt": {"data": files["model/a.txt"]}})
    patch_small_files(monkeypatch, base_url, files)
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(RuntimeError, match="отменена"):
        open_asr.download_gigaam(str(tmp_path / "m"), cancel_event=cancel)


def test_download_gigaam_skips_verified_files(monkeypatch, tmp_path, make_http_server):
    files = {"model/a.txt": b"alpha"}
    base_url, log = make_http_server({"/model/a.txt": {"data": files["model/a.txt"]}})
    patch_small_files(monkeypatch, base_url, files)
    dest = tmp_path / "m"
    (dest / "model").mkdir(parents=True)
    (dest / "model" / "a.txt").write_bytes(b"alpha")
    open_asr.download_gigaam(str(dest))
    assert log == []

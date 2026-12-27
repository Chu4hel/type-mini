import threading
import hashlib

import pytest

from typemini import model_manager
from model_manager_helpers import patch_models


def test_download_model_success(monkeypatch, tmp_path, make_http_server):
    data = b"model-archive-content"
    base_url, log = make_http_server({"/fake.tar": {"data": data}})
    patch_models(monkeypatch, base_url, {"fake": data})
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
    patch_models(monkeypatch, base_url, {"fake": data})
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
    patch_models(monkeypatch, base_url, {"fake": data})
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
    patch_models(monkeypatch, base_url, {"fake": data})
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
    patch_models(monkeypatch, base_url, {"fake": data})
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
    models = patch_models(monkeypatch, base_url, {"fake": data})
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
    patch_models(monkeypatch, base_url, {"fake": data})
    with pytest.raises(RuntimeError, match="загрузка неполная"):
        model_manager.download_model("fake", str(tmp_path / "a"))

    base_url2, _log2 = make_http_server({"/fake.tar": {"data": data, "extra": 3}})
    patch_models(monkeypatch, base_url2, {"fake": data})
    with pytest.raises(RuntimeError, match="больше ожидаемого"):
        model_manager.download_model("fake", str(tmp_path / "b"))


def test_download_model_http_error_and_cancel(monkeypatch, tmp_path, make_http_server):
    data = b"0123456789"
    base_url, _log = make_http_server({})
    patch_models(monkeypatch, base_url, {"fake": data})
    with pytest.raises(RuntimeError, match="HTTP 404"):
        model_manager.download_model("fake", str(tmp_path / "a"))

    base_url2, _log2 = make_http_server({"/fake.tar": {"data": data}})
    patch_models(monkeypatch, base_url2, {"fake": data})
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(RuntimeError, match="отменена"):
        model_manager.download_model("fake", str(tmp_path / "b"), cancel_event=cancel)

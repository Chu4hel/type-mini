# Фикстуры изоляции состояния и локального HTTP-сервера для автотестов TypeMini.
import os
import shutil
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from env_setup import BASE_TMP


@pytest.fixture(autouse=True)
def isolated_state():
    """Очищает данные TypeMini в изолированном APPDATA и сбрасывает язык перед тестом."""
    app_dir = os.path.join(BASE_TMP, "TypeMini")
    if os.path.isdir(app_dir):
        shutil.rmtree(app_dir, ignore_errors=True)
    from typemini import i18n

    i18n.set_language("ru")
    yield
    from typemini import open_asr

    open_asr.unload()


@pytest.fixture(autouse=True)
def isolated_tk_clipboard(monkeypatch):
    """Подменяет системный буфер обмена Tk на хранилище в памяти.

    Тесты копирования/вставки не должны перезаписывать буфер обмена Windows
    и попадать в его историю.
    """
    try:
        import tkinter as tk
    except Exception:  # pragma: no cover - зависит от окружения
        yield {"text": ""}
        return
    store = {"text": ""}

    def clipboard_clear(_widget):
        store["text"] = ""

    def clipboard_append(_widget, data, **kwargs):
        store["text"] = store["text"] + str(data)

    def clipboard_get(_widget, **kwargs):
        return store["text"]

    monkeypatch.setattr(tk.Misc, "clipboard_clear", clipboard_clear)
    monkeypatch.setattr(tk.Misc, "clipboard_append", clipboard_append)
    monkeypatch.setattr(tk.Misc, "clipboard_get", clipboard_get)
    yield store


@pytest.fixture
def make_http_server():
    """Фабрика локальных HTTP-серверов с поддержкой Range, обрезки и ошибок."""

    servers = []

    def factory(routes):
        """routes: path -> dict(data=bytes, reject_range=bool, truncate=int, extra=int, status=int)."""
        requests_log = []

        class Handler(BaseHTTPRequestHandler):
            def _route(self):
                spec = routes.get(self.path.split("?")[0])
                requests_log.append({
                    "method": self.command,
                    "path": self.path,
                    "range": self.headers.get("Range"),
                    "body": self.rfile.read(int(self.headers.get("Content-Length", "0") or 0))
                    if self.command == "POST" else b"",
                })
                if spec is None or spec.get("status") == 404:
                    self.send_response(404)
                    self.end_headers()
                    return
                if callable(spec.get("handler")):
                    body, content_type, status = spec["handler"](requests_log[-1])
                    self.send_response(status)
                    self.send_header("Content-Type", content_type)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                data = spec["data"]
                range_header = self.headers.get("Range")
                if spec.get("reject_range") and range_header:
                    self.send_response(416)
                    self.end_headers()
                    return
                start = 0
                if range_header and range_header.startswith("bytes="):
                    try:
                        start = int(range_header.split("=", 1)[1].split("-", 1)[0])
                    except ValueError:
                        start = 0
                    if start >= len(data):
                        self.send_response(416)
                        self.end_headers()
                        return
                body = data[start:]
                if spec.get("truncate"):
                    body = body[: spec["truncate"]]
                if spec.get("extra"):
                    body = body + b"x" * spec["extra"]
                self.send_response(206 if start else 200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                self._route()

            def do_POST(self):
                self._route()

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_address[1]}", requests_log

    yield factory
    for server in servers:
        server.shutdown()
        server.server_close()

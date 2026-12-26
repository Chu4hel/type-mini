# Общие фикстуры автотестов TypeMini: изолированный APPDATA, фейковый установленный Type,
# локальный HTTP-сервер и заглушки для Tkinter-окружения.
import json
import os
import shutil
import site
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

# Сохраняем доступ к user site-packages (туда ставится onnxruntime) до подмены APPDATA.
_USER_SITE = site.getusersitepackages()
if _USER_SITE and os.path.isdir(_USER_SITE) and _USER_SITE not in sys.path:
    sys.path.append(_USER_SITE)

BASE_TMP = tempfile.mkdtemp(prefix="typemini-tests-")
os.environ["APPDATA"] = BASE_TMP
os.environ["GIGATYPE_MODEL_ROOT"] = os.path.join(BASE_TMP, "model-cache")
os.environ["TYPE_EMBEDDING_DIR"] = os.path.join(BASE_TMP, "no-embeddings")
os.environ["TYPE_UPDATE_URL"] = "http://127.0.0.1:9/none"
os.environ["TYPE_IDLE_UNLOAD_SEC"] = "120"

# Фейковый установленный Type: addon + встроенная раскладка модели.
_FAKE_RESOURCES = os.path.join(BASE_TMP, "fake-type", "resources")
os.makedirs(os.path.join(_FAKE_RESOURCES, "bin"), exist_ok=True)
_ADDON = os.path.join(_FAKE_RESOURCES, "bin", "gigatype_runtime.node")
with open(_ADDON, "w", encoding="utf-8") as _file:
    _file.write("")
_BUNDLED = os.path.join(_FAKE_RESOURCES, "gigatype-model")
os.makedirs(os.path.join(_BUNDLED, "asr"), exist_ok=True)
os.makedirs(os.path.join(_BUNDLED, "llm_passthrough"), exist_ok=True)
with open(os.path.join(_BUNDLED, "core.tar"), "wb") as _file:
    _file.write(b"")
os.environ["GIGATYPE_ADDON"] = _ADDON
os.environ["GIGATYPE_BUNDLED_MODEL_ROOT"] = _BUNDLED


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


class _FakeEventThread:
    """Заглушка потоков трея/хоткеев."""

    def __init__(self, callback=None, *args, **kwargs):
        self.callback = callback
        self.ready = threading.Event()
        self.failed = threading.Event()
        self.stopped = False

    def start(self):
        self.ready.set()

    def stop(self):
        self.stopped = True


@pytest.fixture(scope="session")
def tk_session():
    """Один скрытый Tk-корень на сессию: Tcl не любит повторное создание Tk()."""
    tk = pytest.importorskip("tkinter")
    try:
        root = tk.Tk()
    except Exception as error:  # pragma: no cover - зависит от окружения
        pytest.skip(f"Tk недоступен: {error}")
    root.withdraw()
    yield root
    try:
        root.destroy()
    except Exception:
        pass


@pytest.fixture
def app_factory(monkeypatch, tk_session):
    """Создаёт MiniTypeUI с заглушками трея, хоткеев и модальных окон.

    settings=None — файл настроек отсутствует (сценарий первого запуска);
    settings=dict — файл настроек предварительно записывается.
    """
    import tkinter as tk

    from typemini import mini_ui, updates, win_utils

    monkeypatch.setattr(win_utils, "TrayIcon", _FakeEventThread)
    monkeypatch.setattr(win_utils, "GlobalHotkey", _FakeEventThread)
    monkeypatch.setattr(win_utils, "GlobalKeyHook", _FakeEventThread)
    monkeypatch.setattr(win_utils, "list_input_devices", lambda: [])
    monkeypatch.setattr(mini_ui.wasapi_audio, "list_output_devices", lambda: [])
    monkeypatch.setattr(win_utils, "modifiers_currently_down", lambda: False)

    def _offline_update(url):
        raise RuntimeError("offline in tests")

    monkeypatch.setattr(updates, "fetch_latest_update", _offline_update)

    created = []
    messages = []

    def _record(kind):
        def fake(title, message, **kwargs):
            messages.append((kind, str(title), str(message)))
            return True

        return fake

    monkeypatch.setattr(mini_ui.messagebox, "showerror", _record("error"))
    monkeypatch.setattr(mini_ui.messagebox, "showinfo", _record("info"))
    monkeypatch.setattr(mini_ui.messagebox, "showwarning", _record("warning"))
    monkeypatch.setattr(mini_ui.messagebox, "askyesno", _record("yesno"))

    def factory(settings=None):
        os.makedirs(mini_ui.SETTINGS_DIR, exist_ok=True)
        if settings is not None:
            with open(mini_ui.SETTINGS_FILE, "w", encoding="utf-8") as file:
                json.dump(settings, file, ensure_ascii=False)
        elif os.path.exists(mini_ui.SETTINGS_FILE):
            os.remove(mini_ui.SETTINGS_FILE)
        root = tk.Toplevel(tk_session)
        root.withdraw()
        app = mini_ui.MiniTypeUI(root)
        root.update()
        created.append((app, root))
        return app, root, messages

    yield factory

    for app, root in created:
        try:
            app._cancel_open_unload()
            app.stop_engine()
            app._shutdown_worker()
            worker = getattr(app, "_worker_thread", None)
            if worker is not None:
                worker.join(timeout=2)
            if app.tray:
                app.tray.stop()
            if app.hotkey:
                app.hotkey.stop()
            root.destroy()
        except Exception:
            pass


@pytest.fixture
def root_update():
    """Ждёт выполнения условия, периодически прокачивая очередь событий Tk."""
    import time

    def wait(root, condition, timeout=5.0, step=0.02):
        deadline = time.time() + timeout
        while time.time() < deadline:
            root.update()
            if condition():
                return True
            time.sleep(step)
        root.update()
        return condition()

    return wait


def sparse_file(path, size):
    """Создаёт файл нужного размера без реальной записи данных."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as file:
        file.truncate(size)
    return path


def make_fake_onnxruntime(monkeypatch, logits_provider):
    """Подменяет модуль onnxruntime на минимальную заглушку для тестов open_asr."""

    class FakeInput:
        def __init__(self, name):
            self.name = name

    class FakeSessionOptions:
        log_severity_level = 0

    class FakeSession:
        def __init__(self, path, sess_options=None, providers=None):
            self.path = path
            self.feeds = None

        def get_inputs(self):
            return [FakeInput("input_ids"), FakeInput("attention_mask")]

        def run(self, _outputs, feeds):
            self.feeds = feeds
            return logits_provider(feeds)

    fake = SimpleNamespace(
        SessionOptions=FakeSessionOptions,
        InferenceSession=FakeSession,
        sessions=[],
    )

    def make_session(path, sess_options=None, providers=None):
        session = FakeSession(path, sess_options=sess_options, providers=providers)
        fake.sessions.append(session)
        return session

    fake.InferenceSession = make_session
    monkeypatch.setitem(sys.modules, "onnxruntime", fake)
    return fake

# Фикстуры Tkinter для автотестов TypeMini: скрытый корень, фабрика приложения и ожидание событий.
import gc
import json
import os
import threading

import pytest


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
    monkeypatch.setattr(win_utils, "clipboard_kind", lambda: "empty")
    monkeypatch.setattr(win_utils, "send_unicode_text", lambda text: True)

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
    # Собираем Tk-объекты, оставшиеся в циклических ссылках, здесь, в главном потоке:
    # иначе GC в фоновом потоке начнёт финализировать Tk-переменные, а каждый вызов
    # Tcl из чужого потока без запущенного mainloop ждёт ~1 с (WaitForMainloop в _tkinter.c).
    created.clear()
    app = root = None
    gc.collect()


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

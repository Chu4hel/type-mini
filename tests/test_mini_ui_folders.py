import json
import os
from types import SimpleNamespace

from typemini import mini_ui
from typemini import win_utils
from mini_ui_helpers import settings


def test_pick_model_folder(app_factory, monkeypatch, tmp_path):
    app, root, messages = app_factory(settings())
    target = tmp_path / "models"
    monkeypatch.setattr(mini_ui.filedialog, "askdirectory", lambda **kwargs: str(target))
    app.pick_model_folder()
    assert app.model_root == str(target)
    assert app.model_var.get() == str(target)
    assert "Папка модели изменена" in app.status.cget("text")
    assert json.load(open(mini_ui.SETTINGS_FILE, encoding="utf-8"))["model_root"] == str(target)

    monkeypatch.setattr(mini_ui.filedialog, "askdirectory", lambda **kwargs: "")
    app.pick_model_folder()
    assert app.model_root == str(target)

    def broken_layout(root_dir):
        raise RuntimeError("layout fail")

    monkeypatch.setattr(mini_ui.model_manager, "ensure_layout", broken_layout)
    monkeypatch.setattr(mini_ui.filedialog, "askdirectory", lambda **kwargs: str(tmp_path / "bad"))
    app.pick_model_folder()
    assert any("layout fail" in message[2] for message in messages)


def test_move_models_to_new_folder(app_factory, root_update, monkeypatch, tmp_path):
    old_root = tmp_path / "old-models"
    old_model_dir = old_root / "giga600m_v1.020_qat"
    os.makedirs(old_model_dir)
    (old_model_dir / "model.tar").write_bytes(b"weights")
    open_dir = tmp_path / "open-gigaam"
    os.makedirs(open_dir / "model")
    (open_dir / "model" / "config.yaml").write_bytes(b"cfg")
    new_root = tmp_path / "new-models"
    app, root, messages = app_factory(settings(model_root=str(old_root), open_model_dir=str(open_dir)))
    app.open_models_dialog()
    root.update()
    assert str(old_root) in app.model_folder_label.cget("text")
    monkeypatch.setattr(mini_ui.filedialog, "askdirectory", lambda **kwargs: str(new_root))
    app.move_models_to_new_folder()
    assert root_update(root, lambda: not app._moving_models and "Модели перенесены" in app.status.cget("text"))
    assert app.model_root == str(new_root)
    assert app.model_var.get() == str(new_root)
    assert app.open_model_dir == str(new_root / "gigaam-v4")
    saved = json.load(open(mini_ui.SETTINGS_FILE, encoding="utf-8"))
    assert saved["model_root"] == str(new_root)
    assert saved["open_model_dir"] == str(new_root / "gigaam-v4")
    assert (new_root / "giga600m_v1.020_qat" / "model.tar").read_bytes() == b"weights"
    assert (new_root / "gigaam-v4" / "model" / "config.yaml").read_bytes() == b"cfg"
    assert not old_model_dir.exists()
    assert not open_dir.exists()
    assert ("Модели перенесены в " + str(new_root)) in app.status.cget("text")
    assert str(new_root) in app.model_folder_label.cget("text")
    assert any(kind == "yesno" for kind, _title, _message in messages)
    app.close_models_dialog()
    assert app.model_folder_label is None


def test_move_models_to_new_folder_validation(app_factory, monkeypatch, tmp_path):
    old_root = tmp_path / "old-models"
    app, root, messages = app_factory(settings(model_root=str(old_root)))
    asks = []
    monkeypatch.setattr(
        mini_ui.filedialog, "askdirectory", lambda **kwargs: asks.append(1) or str(tmp_path / "new-first")
    )
    app.move_models_to_new_folder()
    assert any("нет скачанных моделей" in message[2] for message in messages)
    assert asks == []

    os.makedirs(old_root / "giga600m_v1.020_qat")
    (old_root / "giga600m_v1.020_qat" / "model.tar").write_bytes(b"w")
    monkeypatch.setattr(mini_ui.filedialog, "askdirectory", lambda **kwargs: str(old_root))
    app.move_models_to_new_folder()
    assert any("та же папка" in message[2] for message in messages)

    monkeypatch.setattr(mini_ui.filedialog, "askdirectory", lambda **kwargs: str(old_root / "nested"))
    app.move_models_to_new_folder()
    assert any("внутри текущей" in message[2] for message in messages)

    new_root = tmp_path / "new"
    conflict_dir = new_root / "giga600m_v1.020_qat"
    os.makedirs(conflict_dir)
    (conflict_dir / "model.tar").write_bytes(b"other")
    monkeypatch.setattr(mini_ui.filedialog, "askdirectory", lambda **kwargs: str(new_root))
    app.move_models_to_new_folder()
    assert any("уже есть модели" in message[2] for message in messages)
    assert app.model_root == str(old_root)

    monkeypatch.setattr(mini_ui.messagebox, "askyesno", lambda title, message, **kw: False)
    new_root2 = tmp_path / "new2"
    monkeypatch.setattr(mini_ui.filedialog, "askdirectory", lambda **kwargs: str(new_root2))
    app.move_models_to_new_folder()
    assert app.model_root == str(old_root)
    assert not new_root2.exists()


def test_move_models_guards_and_error_event(app_factory, root_update, monkeypatch, tmp_path):
    old_root = tmp_path / "old-models"
    os.makedirs(old_root / "giga600m_v1.020_qat")
    (old_root / "giga600m_v1.020_qat" / "model.tar").write_bytes(b"w")
    new_root = tmp_path / "new"
    app, root, messages = app_factory(settings(model_root=str(old_root)))
    monkeypatch.setattr(mini_ui.filedialog, "askdirectory", lambda **kwargs: str(new_root))

    app._model_downloading.add("giga600m")
    app.move_models_to_new_folder()
    assert any("Дождитесь окончания" in message[2] for message in messages)
    app._model_downloading.discard("giga600m")

    app.recording = True
    app.move_models_to_new_folder()
    assert any("Остановите запись" in message[2] for message in messages)
    app.recording = False

    def broken(*_args, **_kwargs):
        raise RuntimeError("disk full")

    monkeypatch.setattr(mini_ui.model_manager, "move_models", broken)
    app.move_models_to_new_folder()
    assert root_update(root, lambda: not app._moving_models and "Ошибка переноса" in app.status.cget("text"))
    assert any("disk full" in message[2] for message in messages)
    assert app.model_root == str(old_root)

    app._handle_move_event(("move_progress", 1, 4))
    assert "25%" in app.status.cget("text")
    app._handle_move_event(("move_progress", 1, 0))
    assert "100%" in app.status.cget("text")


def test_apply_idle_timeout(app_factory):
    app, root, messages = app_factory(settings())
    app.idle_var.set("30")
    app.apply_idle_timeout()
    assert app.idle_unload_sec == 30
    assert json.load(open(mini_ui.SETTINGS_FILE, encoding="utf-8"))["idle_unload_sec"] == 30

    app.idle_var.set("abc")
    app.apply_idle_timeout()
    assert app.idle_var.get() == "30"

    app.idle_var.set("3")
    app.apply_idle_timeout()
    assert app.idle_unload_sec == 5

    proc = SimpleNamespace(poll=lambda: None, pid=9, stdin=SimpleNamespace(write=lambda s: proc.writes.append(s), flush=lambda: None), writes=[])
    app.proc = proc
    app.llm_active = False
    app.llm_error = None
    app.idle_var.set("45")
    app.apply_idle_timeout()
    assert app.idle_unload_sec == 45
    assert '"set_idle"' in proc.writes[0]
    assert "автовыгрузка через 45 с" in app.status.cget("text")


def test_pick_audio_and_notes_folders(app_factory, monkeypatch, tmp_path):
    app, root, messages = app_factory(settings())
    monkeypatch.setattr(mini_ui.filedialog, "askdirectory", lambda **kwargs: str(tmp_path / "audio"))
    app.pick_audio_folder()
    assert app.audio_dir == str(tmp_path / "audio")
    assert app.audio_var.get() == str(tmp_path / "audio")
    monkeypatch.setattr(mini_ui.filedialog, "askdirectory", lambda **kwargs: "")
    app.pick_audio_folder()
    monkeypatch.setattr(mini_ui.filedialog, "askdirectory", lambda **kwargs: str(tmp_path / "notes"))
    app.pick_notes_folder()
    assert app.notes_dir == str(tmp_path / "notes")
    saved = json.load(open(mini_ui.SETTINGS_FILE, encoding="utf-8"))
    assert saved["audio_dir"].endswith("audio")
    assert saved["notes_dir"].endswith("notes")


def test_apply_autostart(app_factory, monkeypatch):
    app, root, messages = app_factory(settings())
    recorded = []
    monkeypatch.setattr(win_utils, "set_autostart", lambda enabled, command, name: recorded.append((enabled, command, name)))
    monkeypatch.setattr(win_utils, "is_autostart_enabled", lambda name: False)
    app.autostart_var.set(True)
    app.apply_autostart()
    assert recorded and recorded[0][0] is True
    assert "mini_ui.py" in recorded[0][1]
    assert json.load(open(mini_ui.SETTINGS_FILE, encoding="utf-8"))["autostart"] is True

    def fail(enabled, command, name):
        raise OSError("registry denied")

    monkeypatch.setattr(win_utils, "set_autostart", fail)
    app.autostart_var.set(True)
    app.apply_autostart()
    assert app.autostart_var.get() is False
    assert any("registry denied" in message[2] for message in messages)

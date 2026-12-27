import json
import os
from types import SimpleNamespace

from typemini import mini_ui
from typemini import open_asr
from mini_ui_helpers import buttons, settings, tree_texts


def test_main_window_creation_and_defaults(app_factory):
    app, root, messages = app_factory(settings())
    assert app.current_asr_provider() == "type"
    assert list(app.asr_provider_combo.cget("values")) == ["Установленный Type (GigaAM v4)", "Открытая GigaAM-v4 (MIT)"]
    assert app.asr_provider_var.get() == "Установленный Type (GigaAM v4)"
    assert app.tray is not None
    assert app.tooltips
    assert app.text.winfo_height() > 0
    assert app.root.title() == "Type mini — лёгкая оболочка"
    assert app.mem.cget("text").startswith("Оболочка: ")
    assert "старт/стоп записи с микрофона" in app.hint.cget("text")
    assert app.model_root == os.environ["GIGATYPE_MODEL_ROOT"]


def test_settings_are_saved_with_new_keys(app_factory):
    app, root, messages = app_factory(settings())
    app.cloud_var.set(True)
    app.cloud_url_var.set("http://cloud")
    app.cloud_model_var.set("m")
    app.cloud_key_var.set("k")
    app.open_llm_url_var.set("http://llm")
    app.open_llm_model_var.set("gigachat3-lightning")
    app.language_var.set("en")
    app.save_settings()
    saved = json.load(open(mini_ui.SETTINGS_FILE, encoding="utf-8"))
    assert saved["asr_provider"] == "type"
    assert saved["cloud_enabled"] is True
    assert saved["cloud_base_url"] == "http://cloud"
    assert saved["cloud_model"] == "m"
    assert saved["cloud_api_key"] == "k"
    assert saved["open_llm_url"] == "http://llm"
    assert saved["open_llm_model"] == "gigachat3-lightning"
    assert saved["language"] == "en"
    app.cloud_url_var.set(" ")
    app.cloud_model_var.set(" ")
    app.open_llm_url_var.set("")
    app.save_settings()
    saved = json.load(open(mini_ui.SETTINGS_FILE, encoding="utf-8"))
    assert saved["cloud_base_url"] == "https://api.openai.com/v1"
    assert saved["cloud_model"] == "whisper-1"
    assert saved["open_llm_url"] == "http://127.0.0.1:11434/v1"


def test_settings_are_loaded_from_file(app_factory, tmp_path):
    app, root, messages = app_factory({
        "asr_provider": "open",
        "auto_paste": False,
        "ui_language": "en",
        "llm_model": "giga3b",
        "llm_enabled": True,
        "mic_device": 2,
        "audio_source": "system",
        "output_device_id": "dev-1",
        "activation_mode": "hold",
        "idle_unload_sec": 42,
        "open_llm_model": "test-llm",
        "open_llm_url": "http://127.0.0.1:1234/v1",
        "open_model_dir": str(tmp_path / "open-model"),
        "auto_download_models": False,
        "save_audio": False,
        "sound_cues": True,
        "note_files_enabled": True,
        "auto_paste": False,
    })
    assert app.current_asr_provider() == "open"
    assert app.llm_model == "giga3b"
    assert app.llm_var.get() is True
    assert app.mic_device == 2
    assert app.audio_source == "system"
    assert app.output_device_id == "dev-1"
    assert app.activation_mode == "hold"
    assert app.idle_unload_sec == 42
    assert app.open_llm_model == "test-llm"
    assert app.open_model_dir == str(tmp_path / "open-model")
    assert app.auto_download_var.get() is False
    assert app.save_audio_var.get() is False
    assert app.sound_var.get() is True
    assert app.note_files_var.get() is True
    assert app.ui_language == "en"
    assert app.asr_provider_var.get() == "Open GigaAM-v4 (MIT)"


def test_provider_switch_saves_settings_and_unloads(app_factory, monkeypatch):
    app, root, messages = app_factory(settings())
    unloaded = []
    monkeypatch.setattr(open_asr, "unload", lambda: unloaded.append(1))
    app.asr_provider_var.set("Открытая GigaAM-v4 (MIT)")
    app.on_asr_provider_changed()
    assert app.asr_provider == "open"
    assert "открытая GigaAM-v4" in app.status.cget("text")
    assert json.load(open(mini_ui.SETTINGS_FILE, encoding="utf-8"))["asr_provider"] == "open"

    stopped = []
    app.proc = SimpleNamespace(poll=lambda: None, pid=1)
    monkeypatch.setattr(app, "stop_engine", lambda: stopped.append(1))
    app.on_asr_provider_changed()
    assert stopped == [1]

    app.asr_provider_var.set("Установленный Type (GigaAM v4)")
    app.on_asr_provider_changed()
    assert app.asr_provider == "type"
    assert unloaded == [1]
    assert "установленный Type" in app.status.cget("text")
    assert str(app.btn_unload.cget("state")) == "disabled"


def test_first_run_dialog_with_type_available(app_factory, monkeypatch):
    app, root, messages = app_factory(None)
    assert app.asr_provider == ""
    assert app.current_asr_provider() == "type"
    app.show_first_run_dialog()
    root.update()
    dialog = app.first_run_dialog
    assert dialog is not None and dialog.winfo_exists()
    assert dialog.title() == "Первый запуск — движок распознавания"
    dialog_buttons = buttons(dialog)
    assert dialog_buttons == {"Открытая GigaAM-v4 (MIT)": "normal", "Установленный Type (GigaAM v4)": "normal"}
    downloads = []
    monkeypatch.setattr(app, "start_model_download", lambda model_id: downloads.append(model_id))
    app.finish_first_run("open", dialog)
    assert app.asr_provider == "open"
    assert app.first_run_dialog is None
    assert app.asr_provider_var.get() == "Открытая GigaAM-v4 (MIT)"
    assert json.load(open(mini_ui.SETTINGS_FILE, encoding="utf-8"))["asr_provider"] == "open"
    assert downloads == ["gigaam_v4"]


def test_first_run_dialog_without_type_engine(app_factory, monkeypatch, tmp_path):
    monkeypatch.setattr(mini_ui.model_manager, "default_addon_path", lambda: str(tmp_path / "missing.node"))
    app, root, messages = app_factory(None)
    assert app.current_asr_provider() == "open"
    monkeypatch.setattr(app, "start_model_download", lambda model_id: None)
    app.show_first_run_dialog()
    root.update()
    dialog = app.first_run_dialog
    dialog_buttons = buttons(dialog)
    assert dialog_buttons["Установленный Type (GigaAM v4)"] == "disabled"
    assert dialog_buttons["Открытая GigaAM-v4 (MIT)"] == "normal"
    texts = tree_texts(dialog)
    assert "Установленный Type не найден — доступна открытая модель." in texts
    app.finish_first_run(app.current_asr_provider(), dialog)
    assert app.asr_provider == "open"
    assert app.first_run_dialog is None


def test_first_run_dialog_no_autodownload(app_factory, monkeypatch):
    app, root, messages = app_factory(None)
    monkeypatch.setattr(app, "start_model_download", lambda model_id: (_ for _ in ()).throw(AssertionError("must not download")))
    app.show_first_run_dialog()
    root.update()
    app.auto_download_var.set(False)
    app.finish_first_run("open", app.first_run_dialog)
    assert app.asr_provider == "open"
    assert app.first_run_dialog is None

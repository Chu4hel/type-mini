import json

from typemini import mini_ui
from typemini import win_utils
from mini_ui_helpers import settings


def test_devices_and_audio_source(app_factory, monkeypatch):
    app, root, messages = app_factory(settings())
    monkeypatch.setattr(win_utils, "list_input_devices", lambda: [(0, "Mic A"), (1, "Mic B")])
    app.refresh_mics()
    assert list(app.mic_combo.cget("values")) == ["Система по умолчанию", "Mic A (#0)", "Mic B (#1)"]
    assert app.mic_var.get() == "Система по умолчанию"
    app.mic_var.set("Mic B (#1)")
    app.on_mic_selected()
    assert app.mic_device == 1
    assert json.load(open(mini_ui.SETTINGS_FILE, encoding="utf-8"))["mic_device"] == 1
    app.mic_var.set("Система по умолчанию")
    app.on_mic_selected()
    assert app.mic_device is None

    monkeypatch.setattr(mini_ui.wasapi_audio, "list_output_devices", lambda: [
        {"name": "Speakers", "id": "id1"},
        {"name": "Speakers", "id": "id2"},
        {"name": "", "id": "id3"},
        {"name": "Система по умолчанию", "id": "id4"},
    ])
    app.output_device_id = "id2"
    app.refresh_output_devices()
    values = list(app.output_combo.cget("values"))
    assert values == ["Система по умолчанию", "Speakers", "Speakers (#2)", "Аудиовыход 3", "Система по умолчанию (#4)"]
    assert app.output_var.get() == "Speakers (#2)"
    app.output_var.set("Аудиовыход 3")
    app.on_output_selected()
    assert app.output_device_id == "id3"
    assert json.load(open(mini_ui.SETTINGS_FILE, encoding="utf-8"))["output_device_id"] == "id3"

    app.source_var.set("Микрофон + системный звук (все звуки)")
    app.on_audio_source_changed()
    assert app.audio_source == "all"
    assert json.load(open(mini_ui.SETTINGS_FILE, encoding="utf-8"))["audio_source"] == "all"

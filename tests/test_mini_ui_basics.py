import json
import os

import pytest

from typemini import i18n
from typemini import mini_ui


def test_load_settings_and_save_file_errors():
    assert mini_ui.load_settings() == {}
    mini_ui.save_settings_file({"a": 1, "b": "текст"})
    assert mini_ui.load_settings() == {"a": 1, "b": "текст"}
    with open(mini_ui.SETTINGS_FILE, "w", encoding="utf-8") as file:
        file.write("[1, 2]")
    assert mini_ui.load_settings() == {}
    with open(mini_ui.SETTINGS_FILE, "w", encoding="utf-8") as file:
        file.write("not json")
    assert mini_ui.load_settings() == {}
    os.remove(mini_ui.SETTINGS_FILE)
    os.makedirs(mini_ui.SETTINGS_FILE)
    mini_ui.save_settings_file({"x": 1})
    assert mini_ui.load_settings() == {}


def test_parse_hotkey_variants():
    mods, vk = mini_ui.parse_hotkey("Ctrl+Alt+Space")
    assert mods == mini_ui.MOD_NOREPEAT | mini_ui.MOD_CONTROL | mini_ui.MOD_ALT
    assert vk == 0x20
    assert mini_ui.parse_hotkey("Ctrl+Shift+F9")[1] == 0x78
    assert mini_ui.parse_hotkey("Win+Enter")[0] & mini_ui.MOD_WIN
    assert mini_ui.parse_hotkey("Win+Enter")[1] == 0x0D
    assert mini_ui.parse_hotkey("Alt+A")[1] == ord("A")
    assert mini_ui.parse_hotkey("control+escape")[1] == 0x1B
    with pytest.raises(ValueError, match="неизвестная клавиша"):
        mini_ui.parse_hotkey("Ctrl+Abc")


def test_fetch_latest_update(make_http_server):
    payload = json.dumps({"tag_name": "v1.2.3", "html_url": "https://example.test/r"}).encode()
    base_url, log = make_http_server({"/latest": {"data": payload}})
    assert mini_ui.fetch_latest_update(base_url + "/latest") == {"version": "v1.2.3", "url": "https://example.test/r"}
    assert log[0]["path"] == "/latest"

    base2, _ = make_http_server({"/v": {"data": json.dumps({"version": "9.9", "url": "u"}).encode()}})
    assert mini_ui.fetch_latest_update(base2 + "/v")["version"] == "9.9"
    base3, _ = make_http_server({"/n": {"data": json.dumps({"name": "n"}).encode()}})
    assert mini_ui.fetch_latest_update(base3 + "/n")["version"] == "n"
    base4, _ = make_http_server({"/bad": {"data": json.dumps({"no": "tag"}).encode()}})
    with pytest.raises(ValueError, match="нет версии"):
        mini_ui.fetch_latest_update(base4 + "/bad")


def test_is_newer_version():
    assert mini_ui.is_newer_version("v0.5.0", "0.4.0") is True
    assert mini_ui.is_newer_version("0.4.0", "0.4.0") is False
    assert mini_ui.is_newer_version("v0.3.9", "0.4.0") is False
    assert mini_ui.is_newer_version("1.2.10", "1.2.9") is True
    assert mini_ui.is_newer_version("0.4.1-rc1", "0.4.0") is True
    assert mini_ui.is_newer_version("not-a-version", "0.4.0") is False


def test_default_update_url_targets_typemini_repo(monkeypatch):
    import importlib
    from typemini import app_config

    monkeypatch.delenv("TYPEMINI_UPDATE_URL", raising=False)
    monkeypatch.delenv("TYPE_UPDATE_URL", raising=False)
    try:
        reloaded = importlib.reload(app_config)
        assert reloaded.UPDATE_URL == "https://api.github.com/repos/Chu4hel/type-mini/releases/latest"
    finally:
        importlib.reload(app_config)


def test_seen_version_roundtrip_and_errors():
    assert mini_ui.read_seen_version() == ""
    mini_ui.write_seen_version("1.0.0")
    assert mini_ui.read_seen_version() == "1.0.0"
    os.remove(mini_ui.SEEN_FILE)
    os.makedirs(mini_ui.SEEN_FILE)
    assert mini_ui.read_seen_version() == ""
    mini_ui.write_seen_version("2.0")
    os.rmdir(mini_ui.SEEN_FILE)


def test_private_mb():
    assert mini_ui.private_mb(0) == 0.0
    assert mini_ui.private_mb(os.getpid()) > 0.0
    assert mini_ui.private_mb(999999999) == 0.0


def test_dialog_translation_wrapper(monkeypatch):
    recorded = []
    monkeypatch.setattr(mini_ui.messagebox, "showerror", lambda title, message, **kw: recorded.append(("error", title, message)))
    monkeypatch.setattr(mini_ui.messagebox, "showinfo", lambda title, message, **kw: recorded.append(("info", title, message)))
    monkeypatch.setattr(mini_ui.messagebox, "showwarning", lambda title, message, **kw: recorded.append(("warning", title, message)))
    monkeypatch.setattr(mini_ui.messagebox, "askyesno", lambda title, message, **kw: recorded.append(("yesno", title, message)) or True)
    monkeypatch.setattr(mini_ui.filedialog, "askdirectory", lambda **kw: ("dir", kw.get("title")))
    monkeypatch.setattr(mini_ui.filedialog, "askopenfilename", lambda **kw: ("open", kw.get("title")))
    monkeypatch.setattr(mini_ui.filedialog, "asksaveasfilename", lambda **kw: ("save", kw.get("title")))
    mini_ui._install_dialog_translation()
    i18n.set_language("en")
    mini_ui.messagebox.showerror("Ошибка", "Текст")
    mini_ui.messagebox.showinfo("Ошибка", "Текст")
    mini_ui.messagebox.showwarning("Ошибка", "Текст")
    mini_ui.messagebox.askyesno("Ошибка", "Текст")
    assert recorded == [("error", "Error", "Текст"), ("info", "Error", "Текст"), ("warning", "Error", "Текст"), ("yesno", "Error", "Текст")]
    assert mini_ui.filedialog.askdirectory(title="Выберите папку с моделью") == ("dir", "Choose the model folder")
    assert mini_ui.filedialog.askopenfilename(title="Выберите WAV для распознавания")[1] == "Choose a WAV file to transcribe"
    assert mini_ui.filedialog.asksaveasfilename(title="Экспорт текста")[1] == "Export text"

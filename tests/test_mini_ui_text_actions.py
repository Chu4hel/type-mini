import tkinter as tk

from typemini import mini_ui
from typemini import win_utils
from mini_ui_helpers import settings


def test_tests_use_in_memory_clipboard(isolated_tk_clipboard, tk_session):
    widget = tk.Toplevel(tk_session)
    try:
        widget.withdraw()
        widget.clipboard_clear()
        widget.clipboard_append("тест")
        assert widget.clipboard_get() == "тест"
        assert isolated_tk_clipboard["text"] == "тест"
        widget.clipboard_clear()
        widget.clipboard_append("ещё")
        assert widget.clipboard_get() == "ещё"
    finally:
        widget.destroy()


def test_copy_paste_export_and_clear_audio(app_factory, monkeypatch, tmp_path):
    app, root, messages = app_factory(settings())
    app.text.insert("1.0", "текст для копирования")
    app.copy_text()
    assert app.root.clipboard_get() == "текст для копирования"
    assert "скопирован" in app.status.cget("text")

    pasted = []
    monkeypatch.setattr(win_utils, "send_ctrl_v", lambda: pasted.append(1))
    app.paste_text("вставка")
    assert app.root.clipboard_get() == "вставка"
    assert pasted == []
    app.auto_paste_var.set(True)
    app.paste_text("вставка2")
    assert pasted == [1]

    out = tmp_path / "out.txt"
    monkeypatch.setattr(mini_ui.filedialog, "asksaveasfilename", lambda **kwargs: str(out))
    app.export_current_text()
    assert out.read_text(encoding="utf-8").strip() == "текст для копирования"
    assert "Текст экспортирован" in app.status.cget("text")
    monkeypatch.setattr(mini_ui.filedialog, "asksaveasfilename", lambda **kwargs: "")
    app.export_current_text()
    app.text.delete("1.0", "end")
    app.export_current_text()
    assert any("Текст пока пуст" in message[2] for message in messages)
    app.text.insert("1.0", "x")
    monkeypatch.setattr(mini_ui.filedialog, "asksaveasfilename", lambda **kwargs: str(tmp_path))
    app.export_current_text()
    assert any(message[0] == "error" for message in messages)

    audio_dir = tmp_path / "audio"
    audio_dir.mkdir()
    wav1 = audio_dir / "a.wav"
    wav1.write_bytes(b"x")
    wav2 = audio_dir / "b.WAV"
    wav2.write_bytes(b"x")
    audio_dir.joinpath("keep.txt").write_text("x")
    app.audio_var.set(str(audio_dir))
    ask = []

    def fake_ask(title, message, **kwargs):
        ask.append(message)
        return True

    monkeypatch.setattr(mini_ui.messagebox, "askyesno", fake_ask)
    app.clear_audio_files()
    assert not wav1.exists() and not wav2.exists()
    assert audio_dir.joinpath("keep.txt").exists()
    assert app.status.cget("text") == "Удалено аудиофайлов: 2"
    assert "2" in ask[0]

    app.clear_audio_files()
    assert any("нет WAV-файлов" in message[2] for message in messages)

    app.audio_var.set(str(tmp_path / "missing"))
    app.clear_audio_files()

    audio_dir.joinpath("c.wav").write_bytes(b"x")
    app.audio_var.set(str(audio_dir))
    monkeypatch.setattr(mini_ui.messagebox, "askyesno", lambda title, message, **kwargs: False)
    app.clear_audio_files()
    assert audio_dir.joinpath("c.wav").exists()


def test_paste_waits_for_modifiers_release(app_factory, monkeypatch):
    app, root, messages = app_factory(settings())
    state = {"down": True}
    monkeypatch.setattr(win_utils, "modifiers_currently_down", lambda: state["down"])
    sent = []
    monkeypatch.setattr(win_utils, "send_ctrl_v", lambda: sent.append(1))
    app.auto_paste_var.set(True)

    app.paste_text("A")
    app.paste_text("B")
    assert sent == []
    assert app._paste_retry_id is not None
    assert app._paste_pending == ["A", "B"]
    assert app.root.clipboard_get() == "B"

    state["down"] = False
    app._retry_paste_queue()
    assert sent == [1]
    assert app.root.clipboard_get() == "A"
    assert app._paste_pending == ["B"]
    assert app._paste_retry_id is not None

    app._retry_paste_queue()
    assert sent == [1, 1]
    assert app.root.clipboard_get() == "B"
    assert app._paste_pending == []
    assert app._paste_retry_id is None

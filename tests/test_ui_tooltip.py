import tkinter as tk

import pytest

from typemini import i18n
from typemini.ui_tooltip import ToolTip, TOOLTIPS


@pytest.fixture
def tk_root(tk_session):
    window = tk.Toplevel(tk_session)
    window.withdraw()
    yield window
    try:
        window.destroy()
    except Exception:
        pass


def test_tooltip_show_hide_and_translation(tk_root):
    label = tk.Label(tk_root, text="x")
    label.pack()
    tip = ToolTip(label, "Распознать WAV…", delay=1)
    tip._show()
    assert tip._tip is not None
    inner = tip._tip.winfo_children()[0]
    assert inner.cget("text") == "Распознать WAV…"
    tip._hide()
    assert tip._tip is None

    i18n.set_language("en")
    tip._show()
    assert tip._tip.winfo_children()[0].cget("text") == "Transcribe WAV…"
    tip._hide()
    assert tip._tip is None


def test_tooltip_schedule_and_cancel(tk_root):
    label = tk.Label(tk_root, text="x")
    tip = ToolTip(label, "Привет", delay=5000)
    tip._schedule()
    assert tip._after_id is not None
    tip._hide()
    assert tip._after_id is None
    tip._cancel()
    assert tip._after_id is None


def test_tooltips_registry_is_non_empty():
    assert TOOLTIPS
    assert all(isinstance(text, str) and text for text in TOOLTIPS.values())

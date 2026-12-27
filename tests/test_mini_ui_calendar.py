import datetime as dt

from typemini import mini_ui
from mini_ui_helpers import settings


def test_calendar_window_flow(app_factory, monkeypatch, tmp_path):
    app, root, messages = app_factory(settings())
    app.open_calendar_window()
    root.update()
    assert app.calendar_window.title() == "Календарь (.ics)"
    assert "Укажите путь к файлу .ics" in app.calendar_preview.get("1.0", "end")

    tomorrow = dt.datetime.now() + dt.timedelta(days=1)
    start = tomorrow.strftime("%Y%m%dT100000")
    end = tomorrow.strftime("%Y%m%dT110000")
    ics = tmp_path / "cal.ics"
    ics.write_text(
        "BEGIN:VEVENT\nUID:1\nSUMMARY:Тестовая встреча\n"
        f"DTSTART:{start}\nDTEND:{end}\nLOCATION:Переговорка\nDESCRIPTION:Обсудить проект\nEND:VEVENT\n",
        encoding="utf-8",
    )
    app.calendar_var.set(str(ics))
    app.refresh_calendar()
    assert app.calendar_listbox.size() == 1
    assert "Тестовая встреча" in app.calendar_listbox.get(0)
    app.calendar_listbox.selection_set(0)
    app.on_calendar_select()
    preview = app.calendar_preview.get("1.0", "end")
    assert "Тестовая встреча" in preview
    assert "Место: Переговорка" in preview
    assert "Обсудить проект" in preview

    app.calendar_var.set(str(tmp_path / "missing.ics"))
    app.refresh_calendar()
    assert "Не удалось загрузить календарь:" in app.calendar_preview.get("1.0", "end")

    past = (dt.datetime.now() - dt.timedelta(days=5)).strftime("%Y%m%dT100000")
    past_ics = tmp_path / "past.ics"
    past_ics.write_text(f"BEGIN:VEVENT\nSUMMARY:Прошло\nDTSTART:{past}\nEND:VEVENT\n", encoding="utf-8")
    app.calendar_var.set(str(past_ics))
    app.refresh_calendar()
    assert "Событий на ближайшие 30 дней нет." in app.calendar_preview.get("1.0", "end")

    app.calendar_listbox.selection_clear(0, "end")
    assert app._selected_calendar_entry() is None
    app.on_calendar_select()

    monkeypatch.setattr(mini_ui.filedialog, "askopenfilename", lambda **kwargs: str(ics))
    app.pick_calendar_ics()
    assert app.calendar_ics == str(ics)
    assert app.calendar_var.get() == str(ics)
    assert app.calendar_listbox.size() == 1

    app.recording = True
    app.start_meeting_from_calendar()
    assert any("Запись уже идёт" in message[2] for message in messages)
    app.recording = False

    app.open_calendar_window()
    root.update()
    assert app.calendar_window.title() == "Календарь (.ics)"
    called = []
    monkeypatch.setattr(app, "toggle_meeting", lambda: called.append(1))
    app.start_meeting_from_calendar()
    assert called == [1]
    assert app.calendar_window is None

    app.open_calendar_window()
    root.update()
    window = app.calendar_window
    app.open_calendar_window()
    assert app.calendar_window is window
    app.close_calendar_window()
    assert app.calendar_window is None
    app.refresh_calendar()

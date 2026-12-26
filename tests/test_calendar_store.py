import datetime as dt

import pytest

from typemini import calendar_store


ICS = """BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:test-1
SUMMARY:Тестовая встреча
DTSTART:20260101T100000
DTEND:20260101T110000
LOCATION:Переговорка
DESCRIPTION:Обсудить проект
END:VEVENT
END:VCALENDAR
"""


def test_unfold_joins_continuation_lines():
    lines = calendar_store._unfold("BEGIN:VEVENT\r\nSUMMARY:Длинное\r\n описание\r\n\tи ещё\r\nEND:VEVENT\r\n")
    assert [line for line in lines if line] == ["BEGIN:VEVENT", "SUMMARY:Длинноеописаниеи ещё", "END:VEVENT"]


def test_parse_datetime_variants():
    assert calendar_store._parse_datetime("") is None
    assert calendar_store._parse_datetime("bad") is None
    assert calendar_store._parse_datetime("20260101") == dt.datetime(2026, 1, 1)
    assert calendar_store._parse_datetime("20260101T100000") == dt.datetime(2026, 1, 1, 10, 0, 0)
    assert calendar_store._parse_datetime("20260101T100000;TZID=Europe/Moscow") == dt.datetime(2026, 1, 1, 10, 0, 0)
    utc = calendar_store._parse_datetime("20260101T100000Z")
    expected = dt.datetime(2026, 1, 1, 10, 0, 0, tzinfo=dt.timezone.utc).astimezone().replace(tzinfo=None)
    assert utc == expected


def test_unescape():
    assert calendar_store._unescape("a\\nb\\Nc\\,d\\;e\\\\f") == "a\nb\nc,d;e\\f"


def test_parse_ics_basic_and_defaults():
    events = calendar_store.parse_ics(ICS)
    assert len(events) == 1
    event = events[0]
    assert event["uid"] == "test-1"
    assert event["summary"] == "Тестовая встреча"
    assert event["location"] == "Переговорка"
    assert event["description"] == "Обсудить проект"
    assert event["start"] == dt.datetime(2026, 1, 1, 10)
    assert event["end"] == dt.datetime(2026, 1, 1, 11)


def test_parse_ics_default_end_and_incomplete_events():
    text = (
        "BEGIN:VCALENDAR\n"
        "BEGIN:VEVENT\n"
        "SUMMARY:Без конца\n"
        "DTSTART:20260101T100000\n"
        "END:VEVENT\n"
        "BEGIN:VEVENT\n"
        "SUMMARY:Без старта\n"
        "END:VEVENT\n"
        "BEGIN:VEVENT\n"
        "DTSTART:bad\n"
        "END:VEVENT\n"
        "END:VCALENDAR\n"
    )
    events = calendar_store.parse_ics(text)
    assert len(events) == 1
    assert events[0]["summary"] == "Без конца"
    assert events[0]["end"] == events[0]["start"] + dt.timedelta(hours=1)


def test_parse_ics_escaped_values():
    text = "BEGIN:VEVENT\nSUMMARY:Встреча\\, важная\\nстрока 2\nDTSTART:20260101T100000\nEND:VEVENT\n"
    events = calendar_store.parse_ics(text)
    assert events[0]["summary"] == "Встреча, важная\nстрока 2"


def test_load_ics_local_and_errors(tmp_path):
    path = tmp_path / "cal.ics"
    path.write_bytes(b"\xef\xbb\xbfBEGIN:VCALENDAR\nEND:VCALENDAR\n")
    assert calendar_store.load_ics(str(path)).startswith("BEGIN:VCALENDAR")
    cp1251 = tmp_path / "cp1251.ics"
    cp1251.write_bytes("BEGIN:VEVENT\nSUMMARY:Встреча\nEND:VEVENT\n".encode("cp1251"))
    assert "Встреча" in calendar_store.load_ics(str(cp1251))
    with pytest.raises(ValueError, match="не указан"):
        calendar_store.load_ics("   ")


def test_load_ics_from_url(make_http_server):
    base_url, log = make_http_server({"/cal.ics": {"data": ICS.encode("utf-8")}})
    text = calendar_store.load_ics(base_url + "/cal.ics")
    assert "Тестовая встреча" in text
    assert log[0]["path"] == "/cal.ics"


def test_upcoming_events_filtering_and_sorting(tmp_path):
    text = (
        "BEGIN:VCALENDAR\n"
        "BEGIN:VEVENT\nSUMMARY:Прошедшее\nDTSTART:20260101T090000\nDTEND:20260101T100000\nEND:VEVENT\n"
        "BEGIN:VEVENT\nSUMMARY:Позже\nDTSTART:20260102T120000\nEND:VEVENT\n"
        "BEGIN:VEVENT\nSUMMARY:Раньше\nDTSTART:20260102T080000\nEND:VEVENT\n"
        "BEGIN:VEVENT\nSUMMARY:Далеко\nDTSTART:20260601T080000\nEND:VEVENT\n"
        "END:VCALENDAR\n"
    )
    path = tmp_path / "cal.ics"
    path.write_text(text, encoding="utf-8")
    now = dt.datetime(2026, 1, 2, 7, 0, 0)
    events = calendar_store.upcoming_events(str(path), days=30, now=now)
    assert [event["summary"] for event in events] == ["Раньше", "Позже"]


def test_start_of_day():
    assert calendar_store.start_of_day(dt.datetime(2026, 1, 2, 15, 30)) == dt.datetime(2026, 1, 2, 0, 0)

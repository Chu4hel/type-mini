# Простой локальный календарь .ics: файл или ссылка (например, приватная ссылка Google Календаря).
import calendar as calendar_mod
import datetime as dt
import os
import re
import urllib.request
import uuid
from typing import Any, Dict, List, Optional

_UNESCAPE_RE = re.compile(r"\\([\\nN,;])")
_UNESCAPE_MAP = {"\\": "\\", "n": "\n", "N": "\n", ",": ",", ";": ";"}


def _unfold(text: str) -> List[str]:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    result = []
    for line in lines:
        if line.startswith((" ", "\t")) and result:
            result[-1] += line[1:]
        else:
            result.append(line)
    return result


def _parse_datetime(value: Optional[str]) -> Optional[dt.datetime]:
    value = (value or "").strip()
    if not value:
        return None
    # Убираем параметры TZID/UTC из значения
    value = value.split(";")[0]
    try:
        if value.endswith("Z"):
            base = dt.datetime.strptime(value[:-1], "%Y%m%dT%H%M%S")
            utc = base.replace(tzinfo=dt.timezone.utc)
            return utc.astimezone().replace(tzinfo=None)
        if "T" in value:
            return dt.datetime.strptime(value, "%Y%m%dT%H%M%S")
        return dt.datetime.strptime(value, "%Y%m%d")
    except ValueError:
        return None


def _unescape(value: str) -> str:
    return _UNESCAPE_RE.sub(lambda match: _UNESCAPE_MAP[match.group(1)], value)


def parse_ics(text: str) -> List[Dict[str, Any]]:
    """Разбирает содержимое .ics и возвращает список событий.

    Args:
        text: Текст календаря в формате iCalendar.

    Returns:
        Список словарей событий с полями uid, summary, description,
        location, start и end.
    """
    events = []
    current = None
    for line in _unfold(text):
        upper = line.upper()
        if upper.startswith("BEGIN:VEVENT"):
            current = {"uid": "", "summary": "", "description": "", "location": "", "start": None, "end": None}
            continue
        if upper.startswith("END:VEVENT"):
            if current is not None:
                if current["start"] is not None:
                    if current["end"] is None:
                        current["end"] = current["start"] + dt.timedelta(hours=1)
                    events.append(current)
                current = None
            continue
        if current is None or ":" not in line:
            continue
        name, value = line.split(":", 1)
        prop = name.split(";")[0].upper()
        if prop == "UID":
            current["uid"] = value.strip()
        elif prop == "SUMMARY":
            current["summary"] = _unescape(value.strip())
        elif prop == "DESCRIPTION":
            current["description"] = _unescape(value.strip())
        elif prop == "LOCATION":
            current["location"] = _unescape(value.strip())
        elif prop == "DTSTART":
            current["start"] = _parse_datetime(value)
        elif prop == "DTEND":
            current["end"] = _parse_datetime(value)
    return events


def load_ics(source: str) -> str:
    """Загружает текст .ics из локального файла или по URL.

    Args:
        source: Путь к файлу или URL календаря .ics.

    Returns:
        Текст календаря в формате iCalendar.

    Raises:
        ValueError: Если источник не указан.
    """
    source = (source or "").strip()
    if not source:
        raise ValueError("не указан путь или URL .ics")
    if source.lower().startswith(("http://", "https://")):
        request = urllib.request.Request(source, headers={"User-Agent": "TypeMini/0.3"})
        with urllib.request.urlopen(request, timeout=15) as response:
            raw = response.read()
    else:
        path = os.path.expanduser(source)
        with open(path, "rb") as file:
            raw = file.read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1251", errors="replace")
    return text


def upcoming_events(
    source: str,
    days: int = 30,
    now: Optional[dt.datetime] = None,
) -> List[Dict[str, Any]]:
    """Возвращает ближайшие события из календаря .ics.

    Args:
        source: Путь к файлу или URL календаря .ics.
        days: Горизонт поиска в днях.
        now: Текущая дата и время (по умолчанию текущий момент).

    Returns:
        Список ближайших событий, отсортированный по времени начала.
    """
    now = now or dt.datetime.now()
    events = parse_ics(load_ics(source))
    horizon = now + dt.timedelta(days=days)
    result = []
    for event in events:
        start = event.get("start")
        end = event.get("end") or start
        if start is None:
            continue
        if end >= now and start <= horizon:
            result.append(event)
    result.sort(key=lambda item: item["start"])
    return result


def start_of_day(value: dt.datetime) -> dt.datetime:
    """Возвращает начало суток для указанной даты.

    Args:
        value: Дата и время.

    Returns:
        Дата и время начала соответствующих суток.
    """
    return dt.datetime.combine(value.date(), dt.time.min)

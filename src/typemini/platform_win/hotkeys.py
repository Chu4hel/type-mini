# Разбор строкового описания горячей клавиши ("Ctrl+Alt+Space") в модификаторы и VK-код.
from typing import Tuple

from .win_utils import MOD_ALT, MOD_CONTROL, MOD_NOREPEAT, MOD_SHIFT, MOD_WIN


def parse_hotkey(spec: str) -> Tuple[int, int]:
    """Разбирает строковое описание горячей клавиши в модификаторы и VK-код.

    Args:
        spec: Строка вида "Ctrl+Alt+Space".

    Returns:
        Кортеж (битовая маска модификаторов, виртуальный код клавиши).
    """
    mods = MOD_NOREPEAT
    key = None
    for part in str(spec or "").replace("+", " ").split():
        token = part.strip().lower()
        if token in ("ctrl", "control"):
            mods |= MOD_CONTROL
        elif token == "alt":
            mods |= MOD_ALT
        elif token == "shift":
            mods |= MOD_SHIFT
        elif token in ("win", "super"):
            mods |= MOD_WIN
        else:
            if key is not None:
                raise ValueError("в горячей клавише должна быть одна клавиша: " + key + " и " + part.strip())
            key = part.strip()
    if key is None:
        raise ValueError("не указана клавиша горячей клавиши")
    key_lower = key.lower()
    vk = {
        "space": 0x20, "enter": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B,
        "f1": 0x70, "f2": 0x71, "f3": 0x72, "f4": 0x73, "f5": 0x74, "f6": 0x75,
        "f7": 0x76, "f8": 0x77, "f9": 0x78, "f10": 0x79, "f11": 0x7A, "f12": 0x7B,
    }.get(key_lower)
    if vk is None:
        if len(key) == 1 and key.isascii():
            vk = ord(key.upper())
        else:
            raise ValueError("неизвестная клавиша горячей клавиши: " + key)
    if not (mods & ~MOD_NOREPEAT):
        raise ValueError("нужен хотя бы один модификатор: Ctrl, Alt, Shift или Win")
    return mods, vk

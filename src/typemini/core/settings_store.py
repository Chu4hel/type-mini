# Сохранение и загрузка локальных настроек TypeMini (settings.json).
import json
import os

from ..app_config import SETTINGS_DIR, SETTINGS_FILE


def load_settings() -> dict:
    """Загружает настройки приложения из settings.json.

    Returns:
        Словарь настроек или пустой словарь, если файл отсутствует или повреждён.
    """
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings_file(data: dict) -> None:
    """Сохраняет настройки приложения в settings.json.

    Args:
        data: Словарь настроек для записи.
    """
    try:
        os.makedirs(SETTINGS_DIR, exist_ok=True)
        with open(SETTINGS_FILE, "w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=2)
    except OSError:
        pass

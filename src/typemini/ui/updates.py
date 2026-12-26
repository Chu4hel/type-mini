# Проверка обновлений Type и учёт уже показанных версий + UI-миксин для обновлений.
import json
import os
import threading
import urllib.request
from tkinter import messagebox

from ..app_config import SEEN_FILE, SHELL_VERSION, UPDATE_URL


def fetch_latest_update(url: str) -> dict:
    """Получает информацию о последнем доступном релизе.

    Args:
        url: URL JSON-эндпоинта с данными о релизе.

    Returns:
        Словарь с ключами ``version`` и ``url``.
    """
    request = urllib.request.Request(
        url,
        headers={"User-Agent": f"TypeMini/{SHELL_VERSION}", "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(request, timeout=8) as response:
        data = json.loads(response.read().decode("utf-8"))
    tag = data.get("tag_name") or data.get("version") or data.get("name")
    if not tag:
        raise ValueError("в ответе нет версии")
    return {"version": str(tag), "url": data.get("html_url") or data.get("url") or ""}


def read_seen_version() -> str:
    """Читает версию, о которой пользователь уже уведомлялся.

    Returns:
        Строка версии или пустая строка, если файл отсутствует.
    """
    try:
        with open(SEEN_FILE, "r", encoding="utf-8") as file:
            return file.read().strip()
    except OSError:
        return ""


def write_seen_version(version: str) -> None:
    """Сохраняет версию, о которой пользователь уже уведомлялся.

    Args:
        version: Строка версии для сохранения.
    """
    try:
        os.makedirs(os.path.dirname(SEEN_FILE), exist_ok=True)
        with open(SEEN_FILE, "w", encoding="utf-8") as file:
            file.write(version)
    except OSError:
        pass


class UpdatesMixin:
    """Фоновая проверка обновлений без автоматической установки."""

    def check_updates_async(self) -> None:
        """Запускает фоновую проверку обновлений и обновляет статус в интерфейсе."""
        self.update_label.config(text="Обновления: проверяю…")

        def worker():
            try:
                info = fetch_latest_update(UPDATE_URL)
                self.events.put(("update", info))
            except Exception as error:
                self.events.put(("update_error", str(error)))

        threading.Thread(target=worker, daemon=True).start()

    def _handle_update_event(self, event):
        kind, payload = event
        if kind == "update_error":
            self.update_label.config(text="Обновления: проверить не удалось (сеть или URL)")
            return
        version = payload.get("version", "")
        url = payload.get("url", "")
        self.update_label.config(text=f"Обновления: доступна версия {version} (автоустановка отключена)")
        if version and version != read_seen_version():
            write_seen_version(version)
            messagebox.showinfo(
                "Доступно обновление",
                f"Опубликована новая версия Type: {version}\n{url}\n\n"
                "Автообновление отключено — скачайте и установите вручную.",
            )

# Проверка обновлений TypeMini и учёт уже показанных версий + UI-миксин для обновлений.
import json
import os
import re
import threading
import urllib.request
from tkinter import messagebox
from typing import Any

from ..app_config import SEEN_FILE, SHELL_VERSION, UPDATE_URL


def _version_parts(version: str) -> tuple[int, ...] | None:
    """Разбирает строку версии в кортеж чисел для сравнения.

    Префикс ``v`` и суффиксы предварительных выпусков (``-beta``, ``+build``)
    отбрасываются. Возвращает ``None``, если в строке нет чисел.
    """
    text = str(version or "").strip().lower()
    if not text:
        return None
    match = re.match(r"^v?(\d+(?:\.\d+)*)", text)
    if not match:
        return None
    return tuple(int(part) for part in match.group(1).split("."))


def is_newer_version(candidate: str, current: str = SHELL_VERSION) -> bool:
    """Проверяет, новее ли доступная версия текущей версии оболочки TypeMini.

    Args:
        candidate: Версия из ответа сервера (например, ``v0.5.0``).
        current: Текущая версия оболочки (по умолчанию ``SHELL_VERSION``).

    Returns:
        ``True``, если ``candidate`` новее ``current``.
    """
    newer = _version_parts(candidate)
    if newer is None:
        return False
    older = _version_parts(current)
    if older is None:
        return True
    width = max(len(newer), len(older))
    newer = newer + (0,) * (width - len(newer))
    older = older + (0,) * (width - len(older))
    return newer > older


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
        if getattr(self, "_update_check_running", False):
            return
        self._update_check_running = True
        self.update_label.config(text="Обновления: проверяю…")

        def worker():
            try:
                info = fetch_latest_update(UPDATE_URL)
                self.events.put(("update", info))
            except Exception as error:
                self.events.put(("update_error", str(error)))
            finally:
                self._update_check_running = False

        threading.Thread(target=worker, daemon=True).start()

    def _handle_update_event(self, event: Any) -> None:
        kind, payload = event
        self._update_check_running = False
        if kind == "update_error":
            self.update_label.config(text="Обновления: проверить не удалось (сеть или URL)")
            return
        version = str(payload.get("version", "") or "").strip()
        url = payload.get("url", "")
        if not version:
            self.update_label.config(text="Обновления: проверить не удалось (сеть или URL)")
            return
        if not is_newer_version(version, SHELL_VERSION):
            self.update_label.config(text=f"Обновления: у вас последняя версия ({SHELL_VERSION})")
            return
        self.update_label.config(text=f"Обновления: доступна версия {version} (автоустановка отключена)")
        if version != read_seen_version():
            write_seen_version(version)
            messagebox.showinfo(
                "Доступно обновление",
                f"Опубликована новая версия TypeMini: {version}\n{url}\n\n"
                "Автообновление отключено — скачайте и установите вручную.",
            )

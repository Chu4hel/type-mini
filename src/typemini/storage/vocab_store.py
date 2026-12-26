# Индивидуальный словарь: свои слова/термины и автозамены для плохо распознаваемых слов.
import difflib
import json
import os
import re
from typing import Any, Dict

APP_DIR = os.path.join(os.environ.get("APPDATA", ""), "TypeMini")
VOCAB_FILE = os.path.join(APP_DIR, "vocab.json")


def _default_data() -> Dict[str, Any]:
    return {
        "words": [],
        "replacements": [],
        "use_replacements": True,
        "fuzzy_words": False,
    }


def load_vocab() -> Dict[str, Any]:
    """Загружает индивидуальный словарь из файла.

    Returns:
        Словарь с полями words, replacements, use_replacements и fuzzy_words.
    """
    data = _default_data()
    try:
        with open(VOCAB_FILE, "r", encoding="utf-8") as file:
            loaded = json.load(file)
        if isinstance(loaded, dict):
            words = loaded.get("words")
            if isinstance(words, list):
                data["words"] = [str(item).strip() for item in words if str(item).strip()]
            replacements = loaded.get("replacements")
            if isinstance(replacements, list):
                clean = []
                for item in replacements:
                    if isinstance(item, dict) and str(item.get("from", "")).strip():
                        clean.append({
                            "from": str(item.get("from", "")).strip(),
                            "to": str(item.get("to", "")).strip(),
                        })
                data["replacements"] = clean
            data["use_replacements"] = bool(loaded.get("use_replacements", True))
            data["fuzzy_words"] = bool(loaded.get("fuzzy_words", False))
    except (OSError, ValueError):
        pass
    return data


def save_vocab(data: Dict[str, Any]) -> None:
    """Сохраняет индивидуальный словарь в файл.

    Args:
        data: Словарь с полями words, replacements, use_replacements и fuzzy_words.
    """
    os.makedirs(APP_DIR, exist_ok=True)
    clean = {
        "words": [str(item).strip() for item in data.get("words", []) if str(item).strip()],
        "replacements": [
            {"from": str(item.get("from", "")).strip(), "to": str(item.get("to", "")).strip()}
            for item in data.get("replacements", [])
            if str(item.get("from", "")).strip()
        ],
        "use_replacements": bool(data.get("use_replacements", True)),
        "fuzzy_words": bool(data.get("fuzzy_words", False)),
    }
    with open(VOCAB_FILE, "w", encoding="utf-8") as file:
        json.dump(clean, file, ensure_ascii=False, indent=2)


def _word_pattern(word: str) -> re.Pattern:
    escaped = re.escape(word)
    left = r"(?<!\w)" if word[:1].isalnum() else ""
    right = r"(?!\w)" if word[-1:].isalnum() else ""
    return re.compile(left + escaped + right, re.IGNORECASE)


def _match_case(original: str, replacement: str) -> str:
    if not replacement:
        return replacement
    if original.isupper():
        return replacement.upper()
    if original[:1].isupper() and not replacement[:1].isupper():
        return replacement[:1].upper() + replacement[1:]
    # Для строчного совпадения сохраняем написание из словаря (например, GigaType).
    return replacement


def apply_corrections(text: Any, data: Dict[str, Any]) -> Any:
    """Применяет автозамены и (опционально) исправление похожих слов из словаря.

    Args:
        text: Исходный текст для обработки.
        data: Словарь с полями words, replacements, use_replacements и fuzzy_words.

    Returns:
        Текст после применения автозамен и исправлений.
    """
    if not isinstance(text, str) or not text:
        return text
    if data.get("use_replacements", True):
        for item in data.get("replacements", []):
            source = item.get("from", "").strip()
            target = item.get("to", "")
            if not source:
                continue
            pattern = _word_pattern(source)
            text = pattern.sub(lambda match, target=target: _match_case(match.group(0), target), text)
    if data.get("fuzzy_words", False):
        words = [word for word in data.get("words", []) if len(word) >= 4]
        if words:
            tokens = list(re.finditer(r"[A-Za-zА-Яа-яЁё0-9]+", text))
            for match in reversed(tokens):
                token = match.group(0)
                if len(token) < 4 or token.lower() in {w.lower() for w in words}:
                    continue
                best = None
                best_ratio = 0.0
                for word in words:
                    if abs(len(token) - len(word)) > 2:
                        continue
                    ratio = difflib.SequenceMatcher(None, token.lower(), word.lower()).ratio()
                    if ratio > best_ratio:
                        best_ratio = ratio
                        best = word
                if best is not None and best_ratio >= 0.86:
                    replacement = _match_case(token, best)
                    text = text[: match.start()] + replacement + text[match.end():]
    return text

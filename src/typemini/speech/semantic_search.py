# Локальный семантический поиск по истории и заметкам на эмбеддингах MiniLM.
import hashlib
import json
import os
import re
import threading
from typing import Any

import numpy as np

DEFAULT_MODEL_DIR = os.path.join(
    os.path.expanduser("~"), ".cache", "openwhispr", "embedding-models", "all-MiniLM-L6-v2"
)

_RU_ENDINGS = (
    "иями", "ями", "ами", "ией", "иях", "ов", "ев", "ах", "ях", "ого", "его", "ому", "ему",
    "ыми", "ими", "ая", "яя", "ое", "ее", "ые", "ие", "ой", "ей", "ий", "ый", "ую", "юю",
    "ом", "ем", "ам", "ям", "а", "я", "о", "е", "ы", "и", "у", "ю", "ь",
)
_SYNONYM_GROUPS = (
    {"звук", "звуком", "звука", "аудио", "микрофон", "микрофона", "наушники", "наушников", "динамик", "динамики", "громкость", "голос", "говорить", "запись", "диктовка"},
    {"встреча", "встречи", "собрание", "собрания", "созвон", "созвона", "коллеги", "коллег", "команда", "команды", "совещание", "совещания", "расписание"},
    {"рецепт", "рецепта", "суп", "супа", "борщ", "борща", "готовить", "приготовить", "приготовление", "еда", "кухня"},
    {"календарь", "календаря", "событие", "события", "встреча", "расписание", "напоминание"},
    {"телефон", "звонок", "позвонить", "номер", "контакт", "связь"},
    {"письмо", "почта", "email", "отправить", "сообщение"},
    {"файл", "документ", "папка", "сохранить", "экспорт"},
)


def _stem(word: str) -> str:
    word = word.lower().replace("ё", "е")
    for ending in _RU_ENDINGS:
        if word.endswith(ending) and len(word) - len(ending) >= 3:
            return word[: -len(ending)]
    return word


def _tokens(text: Any) -> list[str]:
    words = re.findall(r"[а-яa-z0-9]+", str(text or "").lower().replace("ё", "е"))
    return [_stem(word) for word in words if len(word) > 1]


def _synonym_groups() -> dict[str, set[int]]:
    mapping = {}
    for index, group in enumerate(_SYNONYM_GROUPS):
        for word in group:
            for form in (word, _stem(word)):
                mapping.setdefault(form, set()).add(index)
    return mapping


_SYNONYM_MAP = _synonym_groups()


def _lexical_score(query_tokens: Any, text: Any) -> float:
    if not query_tokens:
        return 0.0
    doc_tokens = _tokens(text)
    doc_set = set(doc_tokens)
    query_set = set(query_tokens)
    if not query_set:
        return 0.0
    score = 0.0
    for token in query_set:
        if token in doc_set:
            score += 1.0
            continue
        groups = _SYNONYM_MAP.get(token)
        if groups:
            matched = False
            for doc_token in doc_set:
                doc_groups = _SYNONYM_MAP.get(doc_token)
                if doc_groups and groups & doc_groups:
                    matched = True
                    break
            if matched:
                score += 0.65
                continue
        # Частичное совпадение по началу слова (однокоренные формы)
        if len(token) >= 4 and any(doc_token.startswith(token[:4]) or token.startswith(doc_token[:4]) for doc_token in doc_set if len(doc_token) >= 4):
            score += 0.55
    score /= len(query_set)
    # Дополнительно: совпадение символьных триграмм
    q_text = " ".join(query_tokens)
    d_text = " ".join(doc_tokens)
    def grams(value):
        return {value[i:i + 3] for i in range(max(0, len(value) - 2))}
    qg, dg = grams(q_text), grams(d_text)
    if qg and dg:
        score += 0.15 * len(qg & dg) / max(1, len(qg))
    return min(1.0, score)


def _entry_text(entry: dict[str, Any]) -> str:
    """Возвращает текст записи строкой; None превращается в пустую строку."""
    value = entry.get("text")
    return "" if value is None else str(value)


class SemanticSearchError(RuntimeError):
    """Ошибка локального семантического поиска и загрузки модели эмбеддингов."""


class SemanticIndex:
    """Локальный индекс семантического поиска на эмбеддингах MiniLM."""

    def __init__(self, model_dir: str | None = None) -> None:
        self.model_dir = model_dir or os.environ.get("TYPE_EMBEDDING_DIR") or DEFAULT_MODEL_DIR
        self._tokenizer = None
        self._session = None
        self._cache = {}
        self._id_to_vector = {}
        self._lock = threading.RLock()
        self.last_error = None

    def unload(self) -> None:
        """Освобождает загруженную модель эмбеддингов и кэш векторов."""
        with self._lock:
            self._session = None
            self._tokenizer = None
            self._cache.clear()

    def available(self) -> bool:
        """Проверяет наличие файлов локальной модели эмбеддингов.

        Returns:
            ``True``, если в папке модели есть ``model.onnx`` и ``tokenizer.json``.
        """
        return (
            os.path.isfile(os.path.join(self.model_dir, "model.onnx"))
            and os.path.isfile(os.path.join(self.model_dir, "tokenizer.json"))
        )

    def _load(self) -> None:
        with self._lock:
            if self._session is not None:
                return
            if not self.available():
                raise SemanticSearchError(
                    "не найдена локальная модель эмбеддингов: " + self.model_dir
                )
            try:
                import onnxruntime as ort
                from tokenizers import Tokenizer
            except Exception as error:
                raise SemanticSearchError("нет onnxruntime/tokenizers: " + str(error))
            try:
                tokenizer = Tokenizer.from_file(os.path.join(self.model_dir, "tokenizer.json"))
                tokenizer.enable_truncation(max_length=256)
                session = ort.InferenceSession(
                    os.path.join(self.model_dir, "model.onnx"), providers=["CPUExecutionProvider"]
                )
            except Exception as error:
                raise SemanticSearchError("не удалось загрузить модель эмбеддингов: " + str(error))
            self._tokenizer = tokenizer
            self._session = session

    def embed(self, texts: list[str]) -> np.ndarray:
        """Вычисляет нормированные эмбеддинги для списка текстов.

        Args:
            texts: Список текстов для векторизации.

        Returns:
            Массив формы ``(len(texts), 384)`` типа ``float32``.
        """
        if not texts:
            return np.zeros((0, 384), dtype=np.float32)
        with self._lock:
            self._load()
            encodings = self._tokenizer.encode_batch([str(text or "") for text in texts])
            max_len = max(1, max(len(item.ids) for item in encodings))
            batch = len(encodings)
            input_ids = np.zeros((batch, max_len), dtype=np.int64)
            attention = np.zeros((batch, max_len), dtype=np.int64)
            for index, item in enumerate(encodings):
                length = min(len(item.ids), max_len)
                input_ids[index, :length] = item.ids[:length]
                attention[index, :length] = item.attention_mask[:length]
            feeds = {"input_ids": input_ids, "attention_mask": attention}
            for model_input in self._session.get_inputs():
                if model_input.name == "token_type_ids":
                    feeds["token_type_ids"] = np.zeros_like(input_ids)
            output = self._session.run(None, feeds)[0]
            mask = attention[..., None].astype(np.float32)
            summed = (output * mask).sum(axis=1)
            counts = np.clip(mask.sum(axis=1), 1e-9, None)
            vectors = summed / counts
            norms = np.linalg.norm(vectors, axis=1, keepdims=True)
            vectors = vectors / np.clip(norms, 1e-9, None)
            return vectors.astype(np.float32)

    def search(
        self,
        query: str,
        entries: list[dict[str, Any]],
        limit: int = 20,
        threshold: float = 0.12,
    ) -> list[tuple[dict[str, Any], float]]:
        """Ищет наиболее релевантные записи по строке запроса.

        Args:
            query: Поисковый запрос.
            entries: Список записей, каждая с текстом в поле ``text``.
            limit: Максимальное число возвращаемых результатов.
            threshold: Минимальная итоговая оценка релевантности.

        Returns:
            Список пар ``(запись, оценка)``, отсортированный по убыванию оценки.
        """
        query = str(query or "").strip()
        if not query or limit <= 0:
            return []
        entries = [entry for entry in entries if _entry_text(entry).strip()]
        if not entries:
            return []
        query_tokens = _tokens(query)
        lexical_scores = [_lexical_score(query_tokens, _entry_text(entry)) for entry in entries]
        embedding_scores = None
        try:
            query_vector = self.embed([query])[0]
            vectors = []
            missing_indexes = []
            missing_texts = []
            for index, entry in enumerate(entries):
                text = _entry_text(entry)
                key = hashlib.sha1(text.encode("utf-8", errors="ignore")).hexdigest()
                if key in self._cache:
                    vectors.append(self._cache[key])
                else:
                    vectors.append(None)
                    missing_indexes.append(index)
                    missing_texts.append(text)
            if missing_texts:
                computed = self.embed(missing_texts)
                if len(self._cache) > 4000:
                    self._cache.clear()
                for position, index in enumerate(missing_indexes):
                    text = missing_texts[position]
                    key = hashlib.sha1(text.encode("utf-8", errors="ignore")).hexdigest()
                    self._cache[key] = computed[position]
                    vectors[index] = computed[position]
            matrix = np.vstack(vectors)
            embedding_scores = matrix @ query_vector
            self.last_error = None
        except Exception as error:
            # Если модель эмбеддингов недоступна, остаётся гибридный лексический поиск.
            self.last_error = str(error)
            embedding_scores = np.zeros(len(entries), dtype=np.float32)
        combined = []
        for index in range(len(entries)):
            lexical = float(lexical_scores[index])
            semantic = float(embedding_scores[index])
            # Эмбеддинги MiniLM англоязычные и шумны для русского, поэтому основной вклад
            # даёт лексика/синонимы/однокоренные формы, а эмбеддинги дополняют оценку.
            score = 0.78 * lexical + 0.22 * max(0.0, semantic - 0.25)
            combined.append((index, score, lexical, semantic))
        combined.sort(key=lambda item: (-item[1], -item[3]))
        results = []
        for index, score, lexical, semantic in combined:
            if score < threshold:
                continue
            if lexical <= 0.0 and semantic < 0.55:
                continue
            results.append((entries[index], score))
            if len(results) >= limit:
                break
        return results

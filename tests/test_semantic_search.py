import numpy as np
import pytest

from typemini import semantic_search


class _FakeEncoding:
    def __init__(self, ids):
        self.ids = ids
        self.attention_mask = [1] * len(ids)


class _FakeTokenizer:
    def encode_batch(self, texts):
        return [_FakeEncoding([2] + [10 + index for index in range(len(str(text)) % 5 + 1)]) for text in texts]


class _FakeInput:
    def __init__(self, name):
        self.name = name


class _FakeSession:
    def __init__(self):
        self.feeds = None

    def get_inputs(self):
        return [_FakeInput("input_ids"), _FakeInput("attention_mask"), _FakeInput("token_type_ids")]

    def run(self, _outputs, feeds):
        self.feeds = feeds
        batch, seq = feeds["input_ids"].shape
        rng = np.random.default_rng(7)
        return [rng.random((batch, seq, 384)).astype(np.float32)]


def _fake_index():
    index = semantic_search.SemanticIndex(model_dir="unused")
    index._session = _FakeSession()
    index._tokenizer = _FakeTokenizer()
    return index


def test_stem_and_tokens():
    assert semantic_search._stem("микрофона") == "микрофон"
    assert semantic_search._stem("звуком") == "звук"
    assert semantic_search._stem("ёжик") == "ежик"
    assert semantic_search._stem("дом") == "дом"
    assert semantic_search._tokens("Привет, МИР! 123 ёж") == ["привет", "мир", "123", "еж"]
    assert semantic_search._tokens(None) == []


def test_lexical_score_matches():
    tokens = semantic_search._tokens("рецепт супа")
    exact = semantic_search._lexical_score(tokens, "Рецепт супа с борщом")
    synonym = semantic_search._lexical_score(tokens, "Как приготовить борщ")
    prefix = semantic_search._lexical_score(semantic_search._tokens("микрофоны"), "настройка микрофона")
    unrelated = semantic_search._lexical_score(tokens, "совершенно посторонний текст")
    assert exact >= 0.9
    assert 0.3 < synonym < exact
    assert prefix > 0.2
    assert unrelated < 0.2
    assert semantic_search._lexical_score([], "любой текст") == 0.0


def test_synonym_map_contains_stems():
    assert semantic_search._SYNONYM_MAP
    assert 0 in semantic_search._SYNONYM_MAP.get("звук", set())
    assert 2 in semantic_search._SYNONYM_MAP.get("рецепт", set())


def test_semantic_index_available(tmp_path):
    index = semantic_search.SemanticIndex(model_dir=str(tmp_path))
    assert index.available() is False
    assert index.model_dir == str(tmp_path)
    (tmp_path / "model.onnx").write_bytes(b"")
    assert index.available() is False
    (tmp_path / "tokenizer.json").write_bytes(b"{}")
    assert index.available() is True


def test_semantic_index_load_errors(tmp_path):
    index = semantic_search.SemanticIndex(model_dir=str(tmp_path / "missing"))
    with pytest.raises(semantic_search.SemanticSearchError, match="не найдена"):
        index._load()
    (tmp_path / "model.onnx").write_bytes(b"garbage")
    (tmp_path / "tokenizer.json").write_bytes(b"garbage")
    broken = semantic_search.SemanticIndex(model_dir=str(tmp_path))
    with pytest.raises(semantic_search.SemanticSearchError, match="не удалось загрузить"):
        broken._load()


def test_semantic_index_load_returns_when_session_ready():
    index = _fake_index()
    index._load()
    assert index._session is not None


def test_embed_computes_normalized_vectors():
    index = _fake_index()
    vectors = index.embed(["привет", "мир"])
    assert vectors.shape == (2, 384)
    assert vectors.dtype == np.float32
    norms = np.linalg.norm(vectors, axis=1)
    np.testing.assert_allclose(norms, np.ones(2), atol=1e-5)
    assert "token_type_ids" in index._session.feeds
    assert index.embed([]).shape == (0, 384)


def test_search_uses_lexical_and_embeddings_with_cache():
    index = _fake_index()
    entries = [
        {"text": "Рецепт борща со свёклой"},
        {"text": "Настройка микрофона и наушников"},
        {"text": "Встреча команды по проекту"},
        {"text": "   "},
    ]
    results = index.search("рецепт супа", entries, limit=2, threshold=0.0)
    assert results
    assert results[0][0]["text"].startswith("Рецепт борща")
    assert len(results) <= 2
    assert all(isinstance(score, float) for _entry, score in results)
    assert index._cache
    again = index.search("рецепт супа", entries, limit=2, threshold=0.0)
    assert [entry["text"] for entry, _score in again] == [entry["text"] for entry, _score in results]
    assert index.search("", entries) == []
    assert index.search("рецепт", [{"text": ""}]) == []
    high = index.search("рецепт борща", entries, limit=5, threshold=2.0)
    assert high == []


def test_search_falls_back_when_embeddings_unavailable():
    index = semantic_search.SemanticIndex(model_dir="missing-dir")
    entries = [{"text": "Рецепт борща"}, {"text": "Настройка микрофона"}]
    results = index.search("рецепт", entries, limit=5, threshold=0.1)
    assert results
    assert results[0][0]["text"] == "Рецепт борща"

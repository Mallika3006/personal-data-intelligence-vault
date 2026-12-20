"""Unit tests for BAAI/bge-small-en-v1.5 EmbeddingService and vector normalization."""

import math

import numpy as np
import pytest
from app.ai.embeddings import BGE_QUERY_PREFIX, EmbeddingService, _l2_normalize


class _DummyTokenizer:
    def encode(self, text: str, add_special_tokens: bool = False) -> list[int]:
        del add_special_tokens
        return [i for i, _ in enumerate(text.split())]

    def decode(self, token_ids: list[int], skip_special_tokens: bool = True) -> str:
        del skip_special_tokens
        return " ".join(f"tok{i}" for i in token_ids)


class _DummySentenceTransformer:
    def __init__(self, dim: int = 384, max_seq_length: int = 512) -> None:
        self._dim = dim
        self.max_seq_length = max_seq_length
        self.tokenizer = _DummyTokenizer()
        self.encoded_calls: list[list[str]] = []

    def get_embedding_dimension(self) -> int:
        return self._dim

    def encode(self, inputs, **_kwargs) -> np.ndarray:
        texts = list(inputs)
        self.encoded_calls.append(texts)
        rows = []
        for idx, item in enumerate(texts):
            vec = np.zeros(self._dim, dtype=np.float32)
            vec[0] = float(len(item) % 17 + 1)
            vec[1] = float(idx + 1)
            vec /= np.linalg.norm(vec)
            rows.append(vec)
        return np.vstack(rows)


def test_l2_normalize_produces_unit_vector() -> None:
    normed = _l2_normalize([3.0, 4.0, 0.0])
    assert math.isclose(normed[0], 0.6, rel_tol=1e-6)
    assert math.isclose(normed[1], 0.8, rel_tol=1e-6)
    assert math.isclose(math.sqrt(sum(x * x for x in normed)), 1.0, rel_tol=1e-6)


def test_embed_documents_pools_long_passages_and_query_uses_prefix() -> None:
    service = EmbeddingService(dimension=384)
    dummy = _DummySentenceTransformer(dim=384, max_seq_length=20)
    service._model = dummy  # type: ignore[assignment]

    short_text = "concise passage"
    long_text = " ".join(f"word{i}" for i in range(45))

    vectors = service.embed_documents([short_text, long_text])
    assert len(vectors) == 2
    assert len(vectors[0]) == 384
    assert len(vectors[1]) == 384
    assert math.isclose(math.sqrt(sum(x * x for x in vectors[1])), 1.0, rel_tol=1e-5)
    # 1 window for short_text + >= 3 sub-windows for long_text
    assert len(dummy.encoded_calls[0]) >= 4

    q_vec = service.embed_query("vector database indexing")
    assert len(q_vec) == 384
    assert dummy.encoded_calls[1][0].startswith(BGE_QUERY_PREFIX)


def test_dimension_mismatch_raises_value_error(monkeypatch) -> None:
    service = EmbeddingService(dimension=384)
    monkeypatch.setattr(
        "app.ai.embeddings.SentenceTransformer",
        lambda *_args, **_kwargs: _DummySentenceTransformer(dim=768),
    )
    with pytest.raises(ValueError, match="Expected embedding dimension 384, got 768"):
        service._get_model()

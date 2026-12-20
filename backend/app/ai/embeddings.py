"""Sentence Transformers embedding service for BAAI/bge-small-en-v1.5 (384-d)."""

import math
from collections.abc import Sequence
from functools import lru_cache
from threading import Lock

from sentence_transformers import SentenceTransformer

from app.core.config import Settings
from app.core.logging import get_logger

logger = get_logger(__name__)

BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


def _l2_normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vector))
    if norm <= 0.0:
        return vector
    return [v / norm for v in vector]


class EmbeddingService:
    """Thread-safe lazy loader and batched encoder for BAAI/bge-small-en-v1.5."""

    def __init__(
        self,
        *,
        model_name: str = "BAAI/bge-small-en-v1.5",
        dimension: int = 384,
        device: str = "cpu",
        batch_size: int = 32,
    ) -> None:
        self.model_name = model_name
        self.dimension = dimension
        self.device = device
        self.batch_size = batch_size
        self._model: SentenceTransformer | None = None
        self._lock = Lock()

    def _get_model(self) -> SentenceTransformer:
        if self._model is not None:
            return self._model
        with self._lock:
            if self._model is None:
                logger.info(
                    "Loading SentenceTransformer model",
                    extra={"model_name": self.model_name, "device": self.device},
                )
                try:
                    model = SentenceTransformer(
                        self.model_name,
                        device=self.device,
                        local_files_only=True,
                    )
                except Exception:
                    model = SentenceTransformer(self.model_name, device=self.device)
                dim_getter = (
                    getattr(model, "get_embedding_dimension", None)
                    or model.get_sentence_embedding_dimension
                )
                actual_dim = dim_getter()
                if actual_dim != self.dimension:
                    raise ValueError(
                        f"Expected embedding dimension {self.dimension}, got {actual_dim} "
                        f"for model '{self.model_name}'."
                    )
                self._model = model
        return self._model

    def _split_long_passage(self, text: str, model: SentenceTransformer) -> list[str]:
        """Split passages exceeding the model's 512-token window into overlapping sub-windows.

        Chunk storage targets ~700 cl100k_base tokens for rich LLM context, while
        BAAI/bge-small-en-v1.5 has a 512-WordPiece context window. Mean-pooling
        overlapping sub-windows preserves tail semantics without truncation.
        """
        tokenizer = getattr(model, "tokenizer", None)
        max_seq = int(getattr(model, "max_seq_length", 512) or 512)
        content_limit = max(4, max_seq - 2)  # reserve [CLS] and [SEP]
        if tokenizer is None:
            return [text]

        token_ids: list[int] = tokenizer.encode(text, add_special_tokens=False)
        if len(token_ids) <= content_limit:
            return [text]

        overlap = min(96, max(1, content_limit // 5))
        stride = max(2, content_limit - overlap)
        windows: list[str] = []
        for start in range(0, len(token_ids), stride):
            slice_ids = token_ids[start : start + content_limit]
            decoded = tokenizer.decode(slice_ids, skip_special_tokens=True).strip()
            if decoded:
                windows.append(decoded)
            if start + content_limit >= len(token_ids):
                break
        return windows or [text]

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        """Generate L2-normalized 384-d embeddings for a batch of document chunks."""
        if not texts:
            return []

        model = self._get_model()
        expanded_inputs: list[str] = []
        doc_slices: list[tuple[int, int]] = []

        for text in texts:
            windows = self._split_long_passage(text, model)
            start_idx = len(expanded_inputs)
            expanded_inputs.extend(windows)
            doc_slices.append((start_idx, len(expanded_inputs)))

        raw_vectors = model.encode(
            expanded_inputs,
            batch_size=self.batch_size,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )

        results: list[list[float]] = []
        for start_idx, end_idx in doc_slices:
            if end_idx - start_idx == 1:
                vec = [float(x) for x in raw_vectors[start_idx].tolist()]
                results.append(_l2_normalize(vec))
            else:
                window_vecs = raw_vectors[start_idx:end_idx]
                mean_vec = window_vecs.mean(axis=0).tolist()
                results.append(_l2_normalize([float(x) for x in mean_vec]))

        return results

    def embed_query(self, query: str) -> list[float]:
        """Generate L2-normalized 384-d retrieval embedding for a user search query."""
        cleaned = query.strip()
        if not cleaned:
            raise ValueError("Search query cannot be empty.")

        model = self._get_model()
        prefixed = f"{BGE_QUERY_PREFIX}{cleaned}"
        raw = model.encode(
            [prefixed],
            batch_size=1,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return _l2_normalize([float(x) for x in raw[0].tolist()])


@lru_cache(maxsize=4)
def _cached_embedding_service(model_name: str, dimension: int, device: str) -> EmbeddingService:
    return EmbeddingService(
        model_name=model_name,
        dimension=dimension,
        device=device,
    )


def get_embedding_service(settings: Settings) -> EmbeddingService:
    """Return a cached EmbeddingService configured from application Settings."""
    return _cached_embedding_service(
        settings.embedding_model_name,
        settings.embedding_dimension,
        settings.embedding_device,
    )

"""Replaceable embedding provider interfaces and factory."""

from functools import lru_cache

from app.core.config import get_settings
from app.infrastructure.embeddings.base import EmbeddingProvider
from app.infrastructure.embeddings.sentence_transformer import SentenceTransformerEmbeddingProvider


@lru_cache
def get_embedding_provider() -> EmbeddingProvider:
    """Return a cached embedding provider configured from Settings."""
    settings = get_settings()
    return SentenceTransformerEmbeddingProvider(
        model_name=settings.embedding_model,
        dimension=settings.embedding_dimension,
    )


__all__ = [
    "EmbeddingProvider",
    "SentenceTransformerEmbeddingProvider",
    "get_embedding_provider",
]

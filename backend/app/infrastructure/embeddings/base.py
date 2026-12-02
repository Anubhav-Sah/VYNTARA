"""Abstract contract for text embedding providers."""

from abc import ABC, abstractmethod


class EmbeddingProvider(ABC):
    """Decouples chunk indexing and semantic retrieval from specific embedding models."""

    model_name: str
    dimension: int

    @abstractmethod
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Generate normalized embedding vectors for document chunks."""

    @abstractmethod
    def embed_query(self, query: str) -> list[float]:
        """Generate a normalized embedding vector for a search query."""

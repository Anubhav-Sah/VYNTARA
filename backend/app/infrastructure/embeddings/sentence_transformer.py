"""Local Sentence Transformers embedding adapter (supports BGE, E5, etc.)."""

from functools import lru_cache
from typing import TYPE_CHECKING

from app.infrastructure.embeddings.base import EmbeddingProvider

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

BGE_QUERY_INSTRUCTION = "Represent this sentence for searching relevant passages: "


@lru_cache(maxsize=2)
def _load_sentence_transformer(model_name: str) -> "SentenceTransformer":
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(model_name)


class SentenceTransformerEmbeddingProvider(EmbeddingProvider):
    """Generates normalized embeddings locally via Sentence Transformers."""

    def __init__(self, model_name: str, dimension: int) -> None:
        self.model_name = model_name
        self.dimension = dimension

    def _validate_dimension(self, vector: list[float]) -> list[float]:
        if len(vector) != self.dimension:
            raise ValueError(
                f"Embedding model '{self.model_name}' produced {len(vector)} dimensions, "
                f"expected {self.dimension}. Update EMBEDDING_DIMENSION to match."
            )
        return vector

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        model = _load_sentence_transformer(self.model_name)
        formatted = (
            [f"passage: {t}" for t in texts]
            if "e5" in self.model_name.lower()
            else texts
        )
        vectors = model.encode(formatted, normalize_embeddings=True, convert_to_numpy=True)
        return [self._validate_dimension(vec.tolist()) for vec in vectors]

    def embed_query(self, query: str) -> list[float]:
        model = _load_sentence_transformer(self.model_name)
        lower_name = self.model_name.lower()
        if lower_name.startswith("baai/bge"):
            formatted = f"{BGE_QUERY_INSTRUCTION}{query}"
        elif "e5" in lower_name:
            formatted = f"query: {query}"
        else:
            formatted = query
        vector = model.encode(formatted, normalize_embeddings=True, convert_to_numpy=True)
        return self._validate_dimension(vector.tolist())

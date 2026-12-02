"""Abstract LLM adapter contract shared across Ollama, vLLM, and test doubles."""

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Literal

from app.core.exceptions import AppError


class LLMProviderError(AppError):
    """Raised when the configured self-hosted model server is unreachable or errors."""

    def __init__(self, message: str, status_code: int = 502, code: str = "llm_provider_error") -> None:
        super().__init__(message=message, status_code=status_code, code=code)


@dataclass(frozen=True)
class LLMMessage:
    """Single role-annotated chat message passed to an LLM adapter."""

    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(frozen=True)
class LLMResponse:
    """Completed non-streaming LLM generation result."""

    content: str
    model: str
    provider: str
    usage: dict[str, int] = field(default_factory=dict)


class LLMProvider(ABC):
    """Replaceable model adapter interface decoupling business logic from model servers."""

    provider_name: str
    model_name: str

    @abstractmethod
    async def generate(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        """Generate a complete response for the given message sequence."""

    @abstractmethod
    async def stream(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> AsyncIterator[str]:
        """Yield response text deltas incrementally."""

    @abstractmethod
    async def health_check(self) -> tuple[bool, str]:
        """Probe whether the model server is reachable."""

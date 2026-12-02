"""Replaceable LLM model adapter interfaces and provider factory."""

from app.core.config import get_settings
from app.infrastructure.llm.base import LLMMessage, LLMProvider, LLMProviderError, LLMResponse
from app.infrastructure.llm.ollama import OllamaLLMProvider
from app.infrastructure.llm.openai_compatible import OpenAICompatibleLLMProvider
from app.infrastructure.llm.vllm import VLLMLLMProvider


def get_llm_provider() -> LLMProvider:
    """Instantiate the configured open-weight LLM adapter."""
    settings = get_settings()
    provider = settings.llm_provider.strip().lower()
    if provider == "openai_compatible":
        return OpenAICompatibleLLMProvider(
            base_url=settings.llm_api_base_url,
            model=settings.llm_model,
            api_key=settings.llm_api_key,
            timeout_seconds=settings.llm_timeout_seconds,
            require_api_key=True,
        )
    if provider == "ollama":
        return OllamaLLMProvider(
            base_url=settings.ollama_base_url,
            model=settings.ollama_model,
            timeout_seconds=settings.llm_timeout_seconds,
        )
    if provider == "vllm":
        return VLLMLLMProvider(
            base_url=settings.vllm_base_url,
            model=settings.vllm_model,
            api_key=settings.vllm_api_key or None,
            timeout_seconds=settings.llm_timeout_seconds,
        )
    raise ValueError(f"Unsupported LLM_PROVIDER: {settings.llm_provider!r}")


__all__ = [
    "LLMMessage",
    "LLMProvider",
    "LLMProviderError",
    "LLMResponse",
    "OllamaLLMProvider",
    "OpenAICompatibleLLMProvider",
    "VLLMLLMProvider",
    "get_llm_provider",
]

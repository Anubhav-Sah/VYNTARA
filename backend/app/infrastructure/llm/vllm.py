"""vLLM OpenAI-compatible open-weight model adapter for production serving."""

from app.infrastructure.llm.openai_compatible import OpenAICompatibleLLMProvider


class VLLMLLMProvider(OpenAICompatibleLLMProvider):
    """Calls a self-hosted vLLM OpenAI-compatible `/chat/completions` endpoint."""

    provider_name = "vllm"

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str | None = None,
        timeout_seconds: float = 60.0,
    ) -> None:
        super().__init__(
            base_url=base_url,
            model=model,
            api_key=api_key,
            timeout_seconds=timeout_seconds,
            require_api_key=False,
        )

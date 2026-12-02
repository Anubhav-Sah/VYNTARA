"""Ollama open-weight model adapter for local development and experimentation."""

from collections.abc import AsyncIterator
import json
from typing import Any

import httpx

from app.infrastructure.llm.base import LLMMessage, LLMProvider, LLMProviderError, LLMResponse


class OllamaLLMProvider(LLMProvider):
    """Calls Ollama's `/api/chat` HTTP endpoint for streaming and non-streaming chat."""

    provider_name = "ollama"

    def __init__(self, base_url: str, model: str, timeout_seconds: float = 60.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.model_name = model
        self.timeout_seconds = timeout_seconds

    def _build_payload(
        self,
        messages: list[LLMMessage],
        *,
        stream: bool,
        temperature: float,
        max_tokens: int | None,
    ) -> dict[str, Any]:
        options: dict[str, Any] = {"temperature": temperature}
        if max_tokens is not None:
            options["num_predict"] = max_tokens
        return {
            "model": self.model_name,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": stream,
            "options": options,
        }

    async def generate(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        payload = self._build_payload(
            messages, stream=False, temperature=temperature, max_tokens=max_tokens
        )
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                response = await client.post(f"{self.base_url}/api/chat", json=payload)
                response.raise_for_status()
                data = response.json()
        except httpx.HTTPError as exc:
            raise LLMProviderError(
                f"Ollama server at {self.base_url} is unavailable: {exc}",
                status_code=503,
                code="ollama_unavailable",
            ) from exc

        content = str(data.get("message", {}).get("content", ""))
        usage = {
            "prompt_tokens": int(data.get("prompt_eval_count", 0) or 0),
            "completion_tokens": int(data.get("eval_count", 0) or 0),
        }
        return LLMResponse(
            content=content,
            model=str(data.get("model", self.model_name)),
            provider=self.provider_name,
            usage=usage,
        )

    async def stream(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> AsyncIterator[str]:
        payload = self._build_payload(
            messages, stream=True, temperature=temperature, max_tokens=max_tokens
        )
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                async with client.stream(
                    "POST", f"{self.base_url}/api/chat", json=payload
                ) as response:
                    response.raise_for_status()
                    async for line in response.aiter_lines():
                        if not line:
                            continue
                        chunk = json.loads(line)
                        delta = chunk.get("message", {}).get("content")
                        if delta:
                            yield str(delta)
                        if chunk.get("done"):
                            break
        except httpx.HTTPError as exc:
            raise LLMProviderError(
                f"Ollama server at {self.base_url} is unavailable: {exc}",
                status_code=503,
                code="ollama_unavailable",
            ) from exc

    async def health_check(self) -> tuple[bool, str]:
        try:
            async with httpx.AsyncClient(timeout=2.0) as client:
                res = await client.get(f"{self.base_url}/api/tags")
                res.raise_for_status()
            return True, "connected"
        except Exception as exc:
            return False, f"unavailable: {type(exc).__name__}"

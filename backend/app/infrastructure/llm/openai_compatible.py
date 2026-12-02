"""OpenAI-compatible open-weight LLM API adapter (Groq, OpenRouter, Together, HF, vLLM)."""

from collections.abc import AsyncIterator
import json
from typing import Any

import httpx

from app.infrastructure.llm.base import LLMMessage, LLMProvider, LLMProviderError, LLMResponse


class OpenAICompatibleLLMProvider(LLMProvider):
    """Adapter for any OpenAI-compatible open-weight model API endpoint."""

    provider_name = "openai_compatible"

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str | None = None,
        timeout_seconds: float = 60.0,
        require_api_key: bool = True,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model_name = model
        self.api_key = (api_key or "").strip() or None
        self.timeout_seconds = timeout_seconds
        self.require_api_key = require_api_key

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _ensure_configured(self) -> None:
        if self.require_api_key and not self.api_key:
            raise LLMProviderError(
                "LLM_API_KEY is not configured in .env for the hosted open-weight API provider.",
                status_code=503,
                code="missing_llm_api_key",
            )

    def _build_payload(
        self,
        messages: list[LLMMessage],
        *,
        stream: bool,
        temperature: float,
        max_tokens: int | None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.model_name,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": stream,
            "temperature": temperature,
        }
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens
        return payload

    async def generate(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        self._ensure_configured()
        payload = self._build_payload(
            messages, stream=False, temperature=temperature, max_tokens=max_tokens
        )
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                response = await client.post(
                    f"{self.base_url}/chat/completions",
                    headers=self._headers(),
                    json=payload,
                )
                response.raise_for_status()
                data = response.json()
        except httpx.HTTPError as exc:
            raise LLMProviderError(
                f"Model API at {self.base_url} failed or is unavailable: {exc}",
                status_code=503,
                code="llm_api_unavailable",
            ) from exc

        choices = data.get("choices") or []
        content = str(choices[0].get("message", {}).get("content", "")) if choices else ""
        raw_usage = data.get("usage") or {}
        usage = {
            "prompt_tokens": int(raw_usage.get("prompt_tokens", 0) or 0),
            "completion_tokens": int(raw_usage.get("completion_tokens", 0) or 0),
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
        self._ensure_configured()
        payload = self._build_payload(
            messages, stream=True, temperature=temperature, max_tokens=max_tokens
        )
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                async with client.stream(
                    "POST",
                    f"{self.base_url}/chat/completions",
                    headers=self._headers(),
                    json=payload,
                ) as response:
                    response.raise_for_status()
                    async for line in response.aiter_lines():
                        if not line or not line.startswith("data:"):
                            continue
                        raw_data = line.removeprefix("data:").strip()
                        if raw_data == "[DONE]":
                            break
                        chunk = json.loads(raw_data)
                        choices = chunk.get("choices") or []
                        if choices:
                            delta = choices[0].get("delta", {}).get("content")
                            if delta:
                                yield str(delta)
        except httpx.HTTPError as exc:
            raise LLMProviderError(
                f"Model API at {self.base_url} failed or is unavailable: {exc}",
                status_code=503,
                code="llm_api_unavailable",
            ) from exc

    async def health_check(self) -> tuple[bool, str]:
        if self.require_api_key and not self.api_key:
            return False, "missing_api_key"
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                res = await client.get(f"{self.base_url}/models", headers=self._headers())
                res.raise_for_status()
            return True, "connected"
        except Exception as exc:
            return False, f"unavailable: {type(exc).__name__}"

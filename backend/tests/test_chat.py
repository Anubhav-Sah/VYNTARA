"""Tests for Milestone 3 Chat Foundation, LLM adapters, SSE streaming, and RLS."""

from collections.abc import AsyncIterator
import json

from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import text

from app.core.database import SessionLocal, set_rls_context
from app.infrastructure.llm import (
    LLMMessage,
    LLMProvider,
    LLMProviderError,
    LLMResponse,
    OllamaLLMProvider,
    OpenAICompatibleLLMProvider,
    VLLMLLMProvider,
    get_llm_provider,
)
from app.main import app
from tests.conftest import auth_headers, register_and_login


class _FakeLLMProvider(LLMProvider):
    provider_name = "fake"
    model_name = "fake-llama-8b"

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.calls: list[list[LLMMessage]] = []

    async def generate(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        self.calls.append(messages)
        if self.fail:
            raise LLMProviderError("Model server offline", status_code=503, code="ollama_unavailable")
        last_user = messages[-1].content
        return LLMResponse(
            content=f"Verified reply to: {last_user}",
            model=self.model_name,
            provider=self.provider_name,
            usage={"prompt_tokens": 12, "completion_tokens": 6},
        )

    async def stream(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> AsyncIterator[str]:
        self.calls.append(messages)
        if self.fail:
            raise LLMProviderError("Model server offline", status_code=503, code="ollama_unavailable")
        for part in ["Streaming ", "answer ", "complete."]:
            yield part

    async def health_check(self) -> tuple[bool, str]:
        return (not self.fail), ("connected" if not self.fail else "unavailable")


def _parse_sse(raw_body: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for frame in raw_body.strip().split("\n\n"):
        if not frame.strip():
            continue
        event_name = "message"
        data_lines: list[str] = []
        for line in frame.split("\n"):
            if line.startswith("event:"):
                event_name = line.slice(6) if hasattr(line, "slice") else line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].strip())
        if data_lines:
            events.append((event_name, json.loads("\n".join(data_lines))))
    return events


def test_conversation_crud_message_persistence_and_streaming(client: TestClient) -> None:
    fake_llm = _FakeLLMProvider()
    app.dependency_overrides[get_llm_provider] = lambda: fake_llm
    try:
        user = register_and_login(client, email="chat@acme.io", full_name="Chat User")
        hdrs = auth_headers(user["tokens"]["access_token"])
        org = client.post("/api/v1/organizations", json={"name": "Acme Chat"}, headers=hdrs).json()

        # Create & list conversation
        conv = client.post(
            f"/api/v1/organizations/{org['id']}/conversations",
            json={},
            headers=hdrs,
        )
        assert conv.status_code == 201
        conv_id = conv.json()["id"]
        assert conv.json()["title"] == "New Conversation"

        # Non-streaming turn auto-titles conversation and persists messages
        turn1 = client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={"content": "Why did Q4 revenue dip?"},
            headers=hdrs,
        )
        assert turn1.status_code == 200
        assert turn1.json()["assistant_message"]["content"] == "Verified reply to: Why did Q4 revenue dip?"

        fetched_conv = client.get(f"/api/v1/conversations/{conv_id}", headers=hdrs).json()
        assert fetched_conv["title"] == "Why did Q4 revenue dip?"

        # Streaming follow-up turn includes turn 1 in context and persists assistant response
        stream_res = client.post(
            f"/api/v1/conversations/{conv_id}/messages/stream",
            json={"content": "Break it down by region"},
            headers=hdrs,
        )
        assert stream_res.status_code == 200
        events = _parse_sse(stream_res.text)
        event_names = [name for name, _ in events]
        assert event_names[0] == "user_message"
        assert "token" in event_names
        assert event_names[-1] == "done"
        assert events[-1][1]["assistant_message"]["content"] == "Streaming answer complete."

        # Context builder included system prompt + 2 prior messages + latest prompt
        second_call_roles = [m.role for m in fake_llm.calls[1]]
        assert second_call_roles == ["system", "user", "assistant", "user"]
        assert "Acme Chat" in fake_llm.calls[1][0].content

        # Persisted history has all 4 messages
        history = client.get(f"/api/v1/conversations/{conv_id}/messages", headers=hdrs).json()
        assert len(history) == 4

        # Rename and delete conversation
        renamed = client.patch(
            f"/api/v1/conversations/{conv_id}",
            json={"title": "Q4 Revenue Investigation"},
            headers=hdrs,
        )
        assert renamed.status_code == 200
        assert renamed.json()["title"] == "Q4 Revenue Investigation"

        deleted = client.delete(f"/api/v1/conversations/{conv_id}", headers=hdrs)
        assert deleted.status_code == 204
        assert client.get(f"/api/v1/conversations/{conv_id}", headers=hdrs).status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_llm_unavailable_returns_honest_error_on_sync_and_stream(client: TestClient) -> None:
    fake_llm = _FakeLLMProvider(fail=True)
    app.dependency_overrides[get_llm_provider] = lambda: fake_llm
    try:
        user = register_and_login(client, email="offline@acme.io", full_name="Offline User")
        hdrs = auth_headers(user["tokens"]["access_token"])
        org = client.post("/api/v1/organizations", json={"name": "Acme Offline"}, headers=hdrs).json()
        conv_id = client.post(
            f"/api/v1/organizations/{org['id']}/conversations", json={}, headers=hdrs
        ).json()["id"]

        status_res = client.get("/api/v1/llm/status", headers=hdrs)
        assert status_res.status_code == 200
        assert status_res.json()["healthy"] is False

        sync_err = client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={"content": "Hello"},
            headers=hdrs,
        )
        assert sync_err.status_code == 503

        stream_err = client.post(
            f"/api/v1/conversations/{conv_id}/messages/stream",
            json={"content": "Hello again"},
            headers=hdrs,
        )
        assert stream_err.status_code == 200
        events = _parse_sse(stream_err.text)
        assert events[-1][0] == "error"
        assert events[-1][1]["code"] == "ollama_unavailable"
    finally:
        app.dependency_overrides.clear()


def test_conversation_sharing_and_cross_tenant_rls_isolation(client: TestClient) -> None:
    owner_a = register_and_login(client, email="ca@a.io", full_name="Owner A")
    member_a = register_and_login(client, email="ma@a.io", full_name="Member A")
    owner_b = register_and_login(client, email="cb@b.io", full_name="Owner B")

    hdrs_a = auth_headers(owner_a["tokens"]["access_token"])
    hdrs_ma = auth_headers(member_a["tokens"]["access_token"])
    hdrs_b = auth_headers(owner_b["tokens"]["access_token"])

    org_a = client.post("/api/v1/organizations", json={"name": "Org A"}, headers=hdrs_a).json()
    client.post(
        f"/api/v1/organizations/{org_a['id']}/members",
        json={"email": "ma@a.io", "role": "member"},
        headers=hdrs_a,
    )
    client.post("/api/v1/organizations", json={"name": "Org B"}, headers=hdrs_b)

    conv_id = client.post(
        f"/api/v1/organizations/{org_a['id']}/conversations",
        json={"title": "Private Analysis", "is_shared": False},
        headers=hdrs_a,
    ).json()["id"]

    # Member A cannot see private conversation of Owner A
    assert client.get(f"/api/v1/conversations/{conv_id}", headers=hdrs_ma).status_code == 404

    # Share with organization -> Member A can read, still cannot delete
    client.patch(
        f"/api/v1/conversations/{conv_id}",
        json={"is_shared": True},
        headers=hdrs_a,
    )
    assert client.get(f"/api/v1/conversations/{conv_id}", headers=hdrs_ma).status_code == 200
    assert client.delete(f"/api/v1/conversations/{conv_id}", headers=hdrs_ma).status_code == 403

    # Org B cannot access Org A conversation
    assert client.get(f"/api/v1/conversations/{conv_id}", headers=hdrs_b).status_code == 404
    assert client.get(f"/api/v1/conversations/{conv_id}/messages", headers=hdrs_b).status_code == 404

    # Direct PostgreSQL RLS enforcement
    with SessionLocal() as db:
        set_rls_context(db, org_id=None, user_id=None)
        assert db.execute(text("SELECT id FROM conversations")).fetchall() == []
        assert db.execute(text("SELECT id FROM messages")).fetchall() == []
        db.rollback()


@pytest.mark.anyio
async def test_ollama_and_vllm_adapters_parse_responses(monkeypatch) -> None:
    def _mock_ollama(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/chat":
            body = json.loads(request.content.decode())
            if body.get("stream"):
                ndjson = (
                    json.dumps({"message": {"content": "Hi "}, "done": False})
                    + "\n"
                    + json.dumps({"message": {"content": "there"}, "done": True})
                    + "\n"
                )
                return httpx.Response(200, content=ndjson.encode())
            return httpx.Response(
                200,
                json={
                    "model": "llama3.1:8b",
                    "message": {"content": "Hello from Ollama"},
                    "prompt_eval_count": 10,
                    "eval_count": 5,
                },
            )
        return httpx.Response(200, json={"models": []})

    def _mock_vllm(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/chat/completions"):
            body = json.loads(request.content.decode())
            if body.get("stream"):
                sse = (
                    'data: {"choices":[{"delta":{"content":"Hi "}}]}\n\n'
                    'data: {"choices":[{"delta":{"content":"vLLM"}}]}\n\n'
                    "data: [DONE]\n\n"
                )
                return httpx.Response(200, content=sse.encode())
            return httpx.Response(
                200,
                json={
                    "model": "llama-3.1-8b-instruct",
                    "choices": [{"message": {"content": "Hello from vLLM"}}],
                    "usage": {"prompt_tokens": 8, "completion_tokens": 4},
                },
            )
        return httpx.Response(200, json={"data": []})

    orig_async_client = httpx.AsyncClient

    class _PatchedClient(orig_async_client):
        def __init__(self, *args, **kwargs):
            kwargs["transport"] = (
                httpx.MockTransport(_mock_ollama)
                if "11434" in str(kwargs.get("base_url", "")) or not args
                else kwargs.get("transport")
            )
            super().__init__(*args, **kwargs)

    # Patch per-provider by routing URL inside MockTransport
    def _combined_transport(request: httpx.Request) -> httpx.Response:
        if request.url.port == 11434:
            return _mock_ollama(request)
        return _mock_vllm(request)

    class _RoutedAsyncClient(orig_async_client):
        def __init__(self, *args, **kwargs):
            kwargs["transport"] = httpx.MockTransport(_combined_transport)
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", _RoutedAsyncClient)

    msgs = [LLMMessage(role="user", content="Ping")]
    ollama = OllamaLLMProvider("http://localhost:11434", "llama3.1:8b")
    res_o = await ollama.generate(msgs)
    assert res_o.content == "Hello from Ollama"
    chunks_o = [c async for c in ollama.stream(msgs)]
    assert "".join(chunks_o) == "Hi there"

    vllm = VLLMLLMProvider("http://localhost:8001/v1", "llama-3.1-8b-instruct")
    res_v = await vllm.generate(msgs)
    assert res_v.content == "Hello from vLLM"
    chunks_v = [c async for c in vllm.stream(msgs)]
    assert "".join(chunks_v) == "Hi vLLM"

    # Hosted OpenAI-compatible open-weight API requires API key when configured
    missing_key_api = OpenAICompatibleLLMProvider(
        base_url="https://api.groq.com/openai/v1",
        model="llama-3.1-8b-instant",
        api_key="",
        require_api_key=True,
    )
    ok, detail = await missing_key_api.health_check()
    assert ok is False and detail == "missing_api_key"
    with pytest.raises(LLMProviderError):
        await missing_key_api.generate(msgs)

    hosted_api = OpenAICompatibleLLMProvider(
        base_url="https://api.groq.com/openai/v1",
        model="llama-3.1-8b-instant",
        api_key="test-key",
        require_api_key=True,
    )
    ok_hosted, _ = await hosted_api.health_check()
    assert ok_hosted is True
    res_h = await hosted_api.generate(msgs)
    assert res_h.provider == "openai_compatible"
    assert res_h.content == "Hello from vLLM"

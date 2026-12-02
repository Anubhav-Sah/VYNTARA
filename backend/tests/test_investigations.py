"""Tests for Milestone 6 Root-Cause Investigation Engine, evidence quality, and RLS."""

from collections.abc import AsyncIterator
import math
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import get_settings
from app.core.database import SessionLocal, set_rls_context
from app.infrastructure.embeddings import EmbeddingProvider, get_embedding_provider
from app.infrastructure.llm import LLMMessage, LLMProvider, LLMResponse, get_llm_provider
from app.main import app
from app.modules.ingestion import service as ingestion_service
from tests.conftest import auth_headers, register_and_login


class _KeywordEmbedder(EmbeddingProvider):
    model_name = "test/inv-384"
    dimension = 384

    def _vec(self, txt: str) -> list[float]:
        lower = txt.lower()
        v = [0.0] * self.dimension
        if any(k in lower for k in ("west", "sales", "revenue", "decline", "decrease", "renewal")):
            v[0] = 1.0
        else:
            v[1] = 1.0
        norm = math.sqrt(sum(x * x for x in v))
        return [x / norm for x in v]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]

    def embed_query(self, query: str) -> list[float]:
        return self._vec(query)


class _InvestigationLLM(LLMProvider):
    provider_name = "fake-inv"
    model_name = "fake-inv-8b"

    async def generate(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        return LLMResponse(
            content=(
                "Verified observation: revenue dropped in 2026-10 primarily driven by West region, "
                "while North grew slightly. Operational delays in west_ops_memo.txt correlate with the drop; "
                "controlled validation is required to confirm causation."
            ),
            model=self.model_name,
            provider=self.provider_name,
        )

    async def stream(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> AsyncIterator[str]:
        yield "Investigation summary."

    async def health_check(self) -> tuple[bool, str]:
        return True, "connected"


def test_root_cause_investigation_trends_anomalies_hypotheses_and_chat_path_c(
    client: TestClient, tmp_path: Path, monkeypatch
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "local_storage_path", str(tmp_path))
    monkeypatch.setattr(settings, "ingestion_dispatch_mode", "inline")

    embedder = _KeywordEmbedder()
    orig_index = ingestion_service.index_document_chunks
    monkeypatch.setattr(
        ingestion_service,
        "index_document_chunks",
        lambda db, *, asset, extracted_text, embedding_provider=None: orig_index(
            db, asset=asset, extracted_text=extracted_text, embedding_provider=embedder
        ),
    )

    llm = _InvestigationLLM()
    app.dependency_overrides[get_embedding_provider] = lambda: embedder
    app.dependency_overrides[get_llm_provider] = lambda: llm

    try:
        owner = register_and_login(client, email="inv@acme.io", full_name="Owner Inv")
        hdrs = auth_headers(owner["tokens"]["access_token"])
        org = client.post("/api/v1/organizations", json={"name": "Acme Inv"}, headers=hdrs).json()

        # Insufficient data before uploading datasets
        empty_inv = client.post(
            f"/api/v1/organizations/{org['id']}/investigate",
            json={"question": "Why did revenue decrease?"},
            headers=hdrs,
        )
        assert empty_inv.status_code == 201
        assert empty_inv.json()["status"] == "insufficient_data"
        assert len(empty_inv.json()["limitations_json"]) >= 1

        src = client.post(
            f"/api/v1/organizations/{org['id']}/data-sources",
            json={"name": "Monthly Performance", "source_type": "file_upload"},
            headers=hdrs,
        ).json()

        csv_bytes = (
            "month,region,revenue,orders\n"
            "2026-08,North,1000.0,40\n"
            "2026-08,West,2000.0,80\n"
            "2026-09,North,1020.0,41\n"
            "2026-09,West,1980.0,79\n"
            "2026-10,North,1050.0,42\n"
            "2026-10,West,600.0,24\n"
        ).encode("utf-8")
        client.post(
            f"/api/v1/data-sources/{src['id']}/upload",
            files={"file": ("monthly_sales.csv", csv_bytes, "text/csv")},
            headers=hdrs,
        )
        client.post(
            f"/api/v1/data-sources/{src['id']}/upload",
            files={
                "file": (
                    "west_ops_memo.txt",
                    b"West region experienced enterprise renewal delays during October.",
                    "text/plain",
                )
            },
            headers=hdrs,
        )

        inv_res = client.post(
            f"/api/v1/organizations/{org['id']}/investigate",
            json={"question": "Why did our revenue decrease in October?"},
            headers=hdrs,
        )
        assert inv_res.status_code == 201, inv_res.text
        data = inv_res.json()
        assert data["status"] == "completed"
        assert data["metric_name"] == "revenue"
        assert data["findings_json"]["overall_delta"]["delta"] == -1350.0
        assert any(a["period"] == "2026-10" and a["direction"] == "drop" for a in data["findings_json"]["anomalies"])

        hypotheses = data["findings_json"]["hypotheses"]
        assert len(hypotheses) >= 2
        west_h = hypotheses[0]
        assert "West" in west_h["title"]
        assert west_h["evidence_strength"] == "strong"
        assert any("west_ops_memo.txt" in s for s in west_h["supporting_evidence"])
        assert any("North" in c for c in west_h["contradicting_evidence"])
        assert "causation" in west_h["correlation_vs_causation_note"].lower()

        # Verify persisted analysis & evidence retrieval
        analysis_id = data["id"]
        assert client.get(f"/api/v1/analyses/{analysis_id}", headers=hdrs).status_code == 200
        ev_list = client.get(f"/api/v1/analyses/{analysis_id}/evidence", headers=hdrs).json()
        assert len(ev_list) >= 3

        # Verify Chat Path C (QueryIntent.INVESTIGATION)
        conv_id = client.post(
            f"/api/v1/organizations/{org['id']}/conversations", json={}, headers=hdrs
        ).json()["id"]
        chat_res = client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={"content": "Why did our sales decrease this month?"},
            headers=hdrs,
        )
        assert chat_res.status_code == 200
        meta = chat_res.json()["assistant_message"]["metadata_json"]
        assert meta["intent"] == "investigation"
        assert meta["investigation"]["metric_name"] == "revenue"
        assert len(meta["investigation"]["hypotheses"]) >= 1
    finally:
        app.dependency_overrides.clear()


def test_investigation_rbac_and_cross_tenant_rls_isolation(
    client: TestClient, tmp_path: Path, monkeypatch
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "local_storage_path", str(tmp_path))
    monkeypatch.setattr(settings, "ingestion_dispatch_mode", "inline")

    owner_a = register_and_login(client, email="inva@a.io", full_name="Owner A")
    viewer_a = register_and_login(client, email="invva@a.io", full_name="Viewer A")
    owner_b = register_and_login(client, email="invb@b.io", full_name="Owner B")

    hdrs_a = auth_headers(owner_a["tokens"]["access_token"])
    hdrs_va = auth_headers(viewer_a["tokens"]["access_token"])
    hdrs_b = auth_headers(owner_b["tokens"]["access_token"])

    org_a = client.post("/api/v1/organizations", json={"name": "Org A"}, headers=hdrs_a).json()
    client.post(
        f"/api/v1/organizations/{org_a['id']}/members",
        json={"email": "invva@a.io", "role": "viewer"},
        headers=hdrs_a,
    )
    client.post("/api/v1/organizations", json={"name": "Org B"}, headers=hdrs_b)

    # Viewer cannot create investigation (403)
    assert (
        client.post(
            f"/api/v1/organizations/{org_a['id']}/investigate",
            json={"question": "Why did sales drop?"},
            headers=hdrs_va,
        ).status_code
        == 403
    )

    app.dependency_overrides[get_llm_provider] = lambda: _InvestigationLLM()
    try:
        created = client.post(
            f"/api/v1/organizations/{org_a['id']}/investigate",
            json={"question": "Why did sales drop?"},
            headers=hdrs_a,
        ).json()
    finally:
        app.dependency_overrides.clear()

    analysis_id = created["id"]
    # Viewer A can read, Org B cannot
    assert client.get(f"/api/v1/analyses/{analysis_id}", headers=hdrs_va).status_code == 200
    assert client.get(f"/api/v1/analyses/{analysis_id}", headers=hdrs_b).status_code == 404
    assert client.get(f"/api/v1/analyses/{analysis_id}/evidence", headers=hdrs_b).status_code == 404

    with SessionLocal() as db:
        set_rls_context(db, org_id=None, user_id=None)
        assert db.execute(text("SELECT id FROM analyses")).fetchall() == []
        assert db.execute(text("SELECT id FROM analysis_evidence")).fetchall() == []
        db.rollback()

"""Tests for Milestone 7 Recommendation Engine, Reports, RBAC, and RLS isolation."""

from collections.abc import AsyncIterator
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import get_settings
from app.core.database import SessionLocal, set_rls_context
from app.infrastructure.llm import LLMMessage, LLMProvider, LLMResponse, get_llm_provider
from app.main import app
from tests.conftest import auth_headers, register_and_login


class _RecLLM(LLMProvider):
    provider_name = "fake-rec"
    model_name = "fake-rec-8b"

    async def generate(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        prompt = messages[-1].content
        if "Rewrite ONLY the `recommended_action`" in prompt:
            return LLMResponse(
                content="Prioritize enterprise renewal outreach in West region accounts to recover lost revenue.",
                model=self.model_name,
                provider=self.provider_name,
            )
        return LLMResponse(
            content="Verified decline in 2026-10 concentrated in West region.",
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
        yield "Ok"

    async def health_check(self) -> tuple[bool, str]:
        return True, "connected"


def test_recommendations_generation_status_and_reports_workflow(
    client: TestClient, tmp_path: Path, monkeypatch
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "local_storage_path", str(tmp_path))
    monkeypatch.setattr(settings, "ingestion_dispatch_mode", "inline")

    app.dependency_overrides[get_llm_provider] = lambda: _RecLLM()
    try:
        owner = register_and_login(client, email="rec@acme.io", full_name="Owner Rec")
        hdrs = auth_headers(owner["tokens"]["access_token"])
        org = client.post("/api/v1/organizations", json={"name": "Acme Recs"}, headers=hdrs).json()

        # Insufficient-data analysis cannot produce generic recommendations
        insufficient = client.post(
            f"/api/v1/organizations/{org['id']}/investigate",
            json={"question": "Why did revenue drop?"},
            headers=hdrs,
        ).json()
        bad_rec = client.post(
            f"/api/v1/analyses/{insufficient['id']}/recommendations",
            json={},
            headers=hdrs,
        )
        assert bad_rec.status_code == 400

        # Upload CSV and run real investigation
        src = client.post(
            f"/api/v1/organizations/{org['id']}/data-sources",
            json={"name": "Sales History", "source_type": "file_upload"},
            headers=hdrs,
        ).json()
        csv_bytes = (
            "month,region,revenue,orders\n"
            "2026-09,North,1000.0,40\n"
            "2026-09,West,2000.0,80\n"
            "2026-10,North,1050.0,42\n"
            "2026-10,West,800.0,32\n"
        ).encode("utf-8")
        client.post(
            f"/api/v1/data-sources/{src['id']}/upload",
            files={"file": ("sales.csv", csv_bytes, "text/csv")},
            headers=hdrs,
        )

        analysis = client.post(
            f"/api/v1/organizations/{org['id']}/investigate",
            json={"question": "Why did revenue decrease in October?"},
            headers=hdrs,
        ).json()
        assert analysis["status"] == "completed"

        # Generate evidence-backed recommendations
        rec_res = client.post(
            f"/api/v1/analyses/{analysis['id']}/recommendations",
            json={},
            headers=hdrs,
        )
        assert rec_res.status_code == 201, rec_res.text
        recs = rec_res.json()
        assert len(recs) >= 2
        top_rec = recs[0]
        assert top_rec["priority"] == "high"
        assert "West" in top_rec["problem_identified"]
        assert "West" in top_rec["recommended_action"]
        assert len(top_rec["supporting_evidence"]) >= 1
        assert len(top_rec["potential_risks"]) >= 1
        assert top_rec["expected_benefit"] is not None
        assert top_rec["status"] == "proposed"

        # Update recommendation status
        patched = client.patch(
            f"/api/v1/recommendations/{top_rec['id']}",
            json={"status": "accepted"},
            headers=hdrs,
        )
        assert patched.status_code == 200
        assert patched.json()["status"] == "accepted"

        # List and get recommendation
        assert len(client.get(f"/api/v1/recommendations?organization_id={org['id']}", headers=hdrs).json()) >= 2
        assert client.get(f"/api/v1/recommendations/{top_rec['id']}", headers=hdrs).status_code == 200

        # Generate report bundling investigation and recommendations
        rep_res = client.post(
            "/api/v1/reports",
            json={
                "organization_id": org["id"],
                "analysis_id": analysis["id"],
                "title": "October Revenue Investigation Report",
            },
            headers=hdrs,
        )
        assert rep_res.status_code == 201, rep_res.text
        report = rep_res.json()
        assert "October Revenue Investigation Report" in report["content_markdown"]
        assert "Prioritized Recommendations" in report["content_markdown"]
        assert "Limitations & Uncertainty" in report["content_markdown"]

        # Retrieve report list & detail
        rep_list = client.get(f"/api/v1/reports?organization_id={org['id']}", headers=hdrs).json()
        assert len(rep_list) == 1
        assert client.get(f"/api/v1/reports/{report['id']}", headers=hdrs).status_code == 200
    finally:
        app.dependency_overrides.clear()


def test_recommendations_and_reports_rbac_and_rls_isolation(
    client: TestClient, tmp_path: Path, monkeypatch
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "local_storage_path", str(tmp_path))
    monkeypatch.setattr(settings, "ingestion_dispatch_mode", "inline")

    app.dependency_overrides[get_llm_provider] = lambda: _RecLLM()
    try:
        owner_a = register_and_login(client, email="ra@a.io", full_name="Owner A")
        member_a = register_and_login(client, email="ma@a.io", full_name="Member A")
        owner_b = register_and_login(client, email="rb@b.io", full_name="Owner B")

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

        src = client.post(
            f"/api/v1/organizations/{org_a['id']}/data-sources",
            json={"name": "Data", "source_type": "file_upload"},
            headers=hdrs_a,
        ).json()
        client.post(
            f"/api/v1/data-sources/{src['id']}/upload",
            files={"file": ("s.csv", b"month,region,revenue\n2026-09,West,100\n2026-10,West,50\n", "text/csv")},
            headers=hdrs_a,
        )
        analysis = client.post(
            f"/api/v1/organizations/{org_a['id']}/investigate",
            json={"question": "Why did revenue drop?"},
            headers=hdrs_a,
        ).json()
        recs = client.post(
            f"/api/v1/analyses/{analysis['id']}/recommendations", json={}, headers=hdrs_a
        ).json()

        # Member lacks Permission.REPORTS_GENERATE (403)
        assert (
            client.post(
                "/api/v1/reports",
                json={"organization_id": org_a["id"], "analysis_id": analysis["id"]},
                headers=hdrs_ma,
            ).status_code
            == 403
        )

        report = client.post(
            "/api/v1/reports",
            json={"organization_id": org_a["id"], "analysis_id": analysis["id"]},
            headers=hdrs_a,
        ).json()

        # Org B cannot access Org A recommendations or reports
        assert client.get(f"/api/v1/recommendations/{recs[0]['id']}", headers=hdrs_b).status_code == 404
        assert client.get(f"/api/v1/reports/{report['id']}", headers=hdrs_b).status_code == 404

        with SessionLocal() as db:
            set_rls_context(db, org_id=None, user_id=None)
            assert db.execute(text("SELECT id FROM recommendations")).fetchall() == []
            assert db.execute(text("SELECT id FROM reports")).fetchall() == []
            db.rollback()
    finally:
        app.dependency_overrides.clear()

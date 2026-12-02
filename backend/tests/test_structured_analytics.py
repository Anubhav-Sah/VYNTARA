"""Tests for Milestone 5 Structured Data Intelligence, SQL security, DuckDB, and /query."""

from collections.abc import AsyncIterator
from pathlib import Path

from fastapi.testclient import TestClient
import pymupdf
import pytest

from app.core.config import get_settings
from app.infrastructure.embeddings import EmbeddingProvider, get_embedding_provider
from app.infrastructure.llm import LLMMessage, LLMProvider, LLMResponse, get_llm_provider
from app.main import app
from app.modules.analytics.sql_validator import SQLValidationError, validate_read_only_sql
from app.modules.ingestion import service as ingestion_service
from app.modules.intelligence.classifier import QueryIntent, classify_query_intent
from tests.conftest import auth_headers, register_and_login


class _DummyEmbedder(EmbeddingProvider):
    model_name = "test/dummy-384"
    dimension = 384

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [[1.0] + [0.0] * 383 for _ in texts]

    def embed_query(self, query: str) -> list[float]:
        return [1.0] + [0.0] * 383


class _ScriptedAnalyticsLLM(LLMProvider):
    provider_name = "fake-analytics"
    model_name = "fake-analytics-8b"

    def __init__(self, *, simulate_repair: bool = False) -> None:
        self.simulate_repair = simulate_repair
        self.sql_attempts = 0
        self.captured_prompts: list[list[LLMMessage]] = []

    async def generate(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        self.captured_prompts.append(messages)
        system_msg = messages[0].content
        if "senior data engineer writing read-only DuckDB SQL" in system_msg:
            self.sql_attempts += 1
            if self.simulate_repair and self.sql_attempts == 1:
                return LLMResponse(
                    content='{"sql": "SELECT * FROM nonexistent_table", "chart_title": "Bad"}',
                    model=self.model_name,
                    provider=self.provider_name,
                )
            return LLMResponse(
                content=(
                    '{"sql": "SELECT region, SUM(revenue) AS total_revenue '
                    'FROM sales_q4 GROUP BY region ORDER BY total_revenue DESC", '
                    '"chart_title": "Revenue by Region"}'
                ),
                model=self.model_name,
                provider=self.provider_name,
            )

        return LLMResponse(
            content="North led with 3000.0 total revenue, followed by South at 1200.0.",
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
        self.captured_prompts.append(messages)
        yield "North led with 3000.0 total revenue."

    async def health_check(self) -> tuple[bool, str]:
        return True, "connected"


@pytest.mark.parametrize(
    "bad_sql",
    [
        "DROP TABLE sales_q4",
        "DELETE FROM sales_q4 WHERE region = 'North'",
        "INSERT INTO sales_q4 VALUES ('West', 100)",
        "UPDATE sales_q4 SET revenue = 0",
        "ALTER TABLE sales_q4 ADD COLUMN hacked TEXT",
        "SELECT * FROM sales_q4; DROP TABLE sales_q4",
        "SELECT * FROM users",
        "SELECT * FROM public.sales_q4",
        "SELECT * FROM read_parquet('/etc/passwd')",
        "SELECT * FROM read_csv_auto('secret.csv')",
        "SELECT * FROM duckdb_secrets()",
        "PRAGMA show_tables",
        "COPY sales_q4 TO '/tmp/leak.csv'",
    ],
)
def test_sql_validator_blocks_unsafe_and_unauthorized_queries(bad_sql: str) -> None:
    with pytest.raises(SQLValidationError):
        validate_read_only_sql(bad_sql, allowed_tables={"sales_q4"}, max_rows=200)


def test_sql_validator_allows_cte_and_clamps_limit() -> None:
    sql = (
        "WITH regional AS (SELECT region, SUM(revenue) AS rev FROM sales_q4 GROUP BY region) "
        "SELECT region, rev FROM regional ORDER BY rev DESC LIMIT 5000"
    )
    validated = validate_read_only_sql(sql, allowed_tables={"sales_q4"}, max_rows=100)
    assert validated.referenced_tables == ("sales_q4",)
    assert validated.applied_limit == 100
    assert "LIMIT 100" in validated.sql


def test_query_classifier_routes_intents() -> None:
    assert (
        classify_query_intent("What was total revenue last quarter?", has_datasets=True, has_documents=True)
        == QueryIntent.STRUCTURED
    )
    assert (
        classify_query_intent("Summarize the HR leave policy document", has_datasets=True, has_documents=True)
        == QueryIntent.DOCUMENT
    )
    assert (
        classify_query_intent(
            "Compare revenue and summarize what the Q4 report says", has_datasets=True, has_documents=True
        )
        == QueryIntent.MIXED
    )
    assert (
        classify_query_intent(
            "Why did revenue decrease in October?", has_datasets=True, has_documents=True
        )
        == QueryIntent.INVESTIGATION
    )
    assert classify_query_intent("Hello!", has_datasets=True, has_documents=True) == QueryIntent.GENERAL


def test_end_to_end_structured_query_repair_chart_and_mixed_chat(
    client: TestClient, tmp_path: Path, monkeypatch
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "local_storage_path", str(tmp_path))
    monkeypatch.setattr(settings, "ingestion_dispatch_mode", "inline")

    dummy_embedder = _DummyEmbedder()
    orig_index = ingestion_service.index_document_chunks
    monkeypatch.setattr(
        ingestion_service,
        "index_document_chunks",
        lambda db, *, asset, extracted_text, embedding_provider=None: orig_index(
            db, asset=asset, extracted_text=extracted_text, embedding_provider=dummy_embedder
        ),
    )

    scripted_llm = _ScriptedAnalyticsLLM(simulate_repair=True)
    app.dependency_overrides[get_embedding_provider] = lambda: dummy_embedder
    app.dependency_overrides[get_llm_provider] = lambda: scripted_llm

    try:
        user_a = register_and_login(client, email="ana@acme.io", full_name="Analyst A")
        user_b = register_and_login(client, email="bob@other.io", full_name="Other B")
        hdrs_a = auth_headers(user_a["tokens"]["access_token"])
        hdrs_b = auth_headers(user_b["tokens"]["access_token"])

        org_a = client.post("/api/v1/organizations", json={"name": "Acme Analytics"}, headers=hdrs_a).json()
        org_b = client.post("/api/v1/organizations", json={"name": "Other Org"}, headers=hdrs_b).json()

        src_a = client.post(
            f"/api/v1/organizations/{org_a['id']}/data-sources",
            json={"name": "Sales & Docs", "source_type": "file_upload"},
            headers=hdrs_a,
        ).json()

        csv_bytes = (
            "region,revenue,cost\n"
            "North,1800.0,600.0\n"
            "North,1200.0,400.0\n"
            "South,1200.0,500.0\n"
        ).encode("utf-8")
        up_csv = client.post(
            f"/api/v1/data-sources/{src_a['id']}/upload",
            files={"file": ("sales_q4.csv", csv_bytes, "text/csv")},
            headers=hdrs_a,
        )
        assert up_csv.status_code == 201
        assert up_csv.json()["job"]["status"] == "completed"

        # Test direct /query endpoint (includes 1 SQL repair turn -> succeeds)
        query_res = client.post(
            f"/api/v1/organizations/{org_a['id']}/query",
            json={"query": "Which region had the highest total revenue?"},
            headers=hdrs_a,
        )
        assert query_res.status_code == 200, query_res.text
        q_data = query_res.json()
        assert q_data["intent"] == "structured"
        assert scripted_llm.sql_attempts == 2
        assert q_data["analytics"]["row_count"] == 2
        assert q_data["analytics"]["rows"][0] == {"region": "North", "total_revenue": 3000.0}
        assert q_data["analytics"]["rows"][1] == {"region": "South", "total_revenue": 1200.0}
        assert q_data["analytics"]["chart_spec"]["chart_type"] == "bar"
        assert q_data["analytics"]["chart_spec"]["x_key"] == "region"

        # Upload PDF too so chat can execute MIXED (SQL + RAG) path
        pdf_doc = pymupdf.open()
        page = pdf_doc.new_page()
        page.insert_text((72, 72), "North region benefited from enterprise renewals.")
        pdf_bytes = pdf_doc.tobytes()
        pdf_doc.close()
        client.post(
            f"/api/v1/data-sources/{src_a['id']}/upload",
            files={"file": ("q4_notes.pdf", pdf_bytes, "application/pdf")},
            headers=hdrs_a,
        )

        conv_id = client.post(
            f"/api/v1/organizations/{org_a['id']}/conversations", json={}, headers=hdrs_a
        ).json()["id"]

        chat_res = client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={"content": "Why did revenue perform best in North according to the Q4 report?"},
            headers=hdrs_a,
        )
        assert chat_res.status_code == 200
        meta = chat_res.json()["assistant_message"]["metadata_json"]
        assert meta["intent"] == "mixed"
        assert meta["analytics"]["rows"][0]["region"] == "North"
        assert len(meta["citations"]) >= 1
        assert meta["citations"][0]["filename"] == "q4_notes.pdf"

        # Cross-tenant isolation on /query
        assert (
            client.post(
                f"/api/v1/organizations/{org_a['id']}/query",
                json={"query": "Total revenue?"},
                headers=hdrs_b,
            ).status_code
            == 403
        )
        org_b_query = client.post(
            f"/api/v1/organizations/{org_b['id']}/query",
            json={"query": "Total revenue?"},
            headers=hdrs_b,
        )
        assert org_b_query.status_code == 200
        assert org_b_query.json()["analytics"] is None
    finally:
        app.dependency_overrides.clear()

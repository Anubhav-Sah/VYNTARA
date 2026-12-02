"""Tests for Milestone 4 Document Intelligence (chunking, pgvector RAG, citations, RLS)."""

from collections.abc import AsyncIterator
import io
import math
from pathlib import Path

import docx
from fastapi.testclient import TestClient
import pymupdf
import pytest
from sqlalchemy import text

from app.core.config import get_settings
from app.core.database import SessionLocal, set_rls_context
from app.infrastructure.embeddings import EmbeddingProvider, get_embedding_provider
from app.infrastructure.llm import LLMMessage, LLMProvider, LLMResponse, get_llm_provider
from app.main import app
from app.modules.documents.chunker import chunk_document_text
from app.modules.ingestion import service as ingestion_service
from tests.conftest import auth_headers, register_and_login


class _TopicEmbeddingProvider(EmbeddingProvider):
    """Deterministic 384-dim topic-orthogonal embedding provider for fast RAG tests."""

    model_name = "test/topic-384"
    dimension = 384

    def _encode(self, text_val: str) -> list[float]:
        lower = text_val.lower()
        vec = [0.0] * self.dimension
        # Map domain topics to orthogonal unit basis dimensions
        if any(k in lower for k in ("revenue", "sales", "west", "decline", "discount")):
            vec[0] += 1.0
        if any(k in lower for k in ("retention", "churn", "onboarding", "support")):
            vec[1] += 1.0
        if any(k in lower for k in ("leave", "holiday", "vacation", "hr", "policy")):
            vec[2] += 1.0
        if all(v == 0.0 for v in vec):
            vec[3] = 1.0
        norm = math.sqrt(sum(v * v for v in vec))
        return [v / norm for v in vec]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._encode(t) for t in texts]

    def embed_query(self, query: str) -> list[float]:
        return self._encode(query)


class _GroundedCaptureLLM(LLMProvider):
    provider_name = "fake-rag"
    model_name = "fake-rag-8b"

    def __init__(self) -> None:
        self.captured_messages: list[list[LLMMessage]] = []

    async def generate(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        self.captured_messages.append(messages)
        system_text = messages[0].content
        if "Retrieved Company Document Evidence:" in system_text:
            reply = "Sales declined in the West region due to delayed renewals [1]."
        else:
            reply = "Insufficient evidence was found in the uploaded company documents."
        return LLMResponse(content=reply, model=self.model_name, provider=self.provider_name)

    async def stream(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> AsyncIterator[str]:
        self.captured_messages.append(messages)
        yield "Grounded response [1]."

    async def health_check(self) -> tuple[bool, str]:
        return True, "connected"


def test_document_chunker_preserves_pages_and_overlap() -> None:
    sample = (
        "[Page 1]\n" + ("Revenue declined in West region. " * 20) + "\n\n"
        "[Page 2]\n" + ("Customer retention improved after onboarding updates. " * 10)
    )
    chunks = chunk_document_text(sample, chunk_size=250, chunk_overlap=40)
    assert len(chunks) >= 3
    assert chunks[0].page_number == 1
    assert any(c.page_number == 2 for c in chunks)
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))


def test_rag_indexing_retrieval_reranking_citations_and_insufficient_evidence(
    client: TestClient, tmp_path: Path, monkeypatch
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "local_storage_path", str(tmp_path))
    monkeypatch.setattr(settings, "ingestion_dispatch_mode", "inline")

    fake_embedder = _TopicEmbeddingProvider()
    fake_llm = _GroundedCaptureLLM()

    # Use deterministic embedder inside ingestion indexing and FastAPI DI
    orig_index = ingestion_service.index_document_chunks

    def _patched_index(db, *, asset, extracted_text, embedding_provider=None):
        return orig_index(
            db,
            asset=asset,
            extracted_text=extracted_text,
            embedding_provider=embedding_provider or fake_embedder,
        )

    monkeypatch.setattr(ingestion_service, "index_document_chunks", _patched_index)
    app.dependency_overrides[get_embedding_provider] = lambda: fake_embedder
    app.dependency_overrides[get_llm_provider] = lambda: fake_llm

    try:
        user = register_and_login(client, email="rag@acme.io", full_name="RAG User")
        hdrs = auth_headers(user["tokens"]["access_token"])
        org = client.post("/api/v1/organizations", json={"name": "Acme RAG"}, headers=hdrs).json()
        source = client.post(
            f"/api/v1/organizations/{org['id']}/data-sources",
            json={"name": "Company Reports", "source_type": "file_upload"},
            headers=hdrs,
        ).json()

        # Upload 2-page PDF with sales/retention findings
        pdf_doc = pymupdf.open()
        p1 = pdf_doc.new_page()
        p1.insert_text((72, 72), "Q4 Sales Analysis: West region revenue declined 18 percent due to delayed renewals.")
        p2 = pdf_doc.new_page()
        p2.insert_text((72, 72), "Support onboarding changes reduced customer churn by 5 percent.")
        pdf_bytes = pdf_doc.tobytes()
        pdf_doc.close()

        pdf_up = client.post(
            f"/api/v1/data-sources/{source['id']}/upload",
            files={"file": ("q4_sales_report.pdf", pdf_bytes, "application/pdf")},
            headers=hdrs,
        )
        assert pdf_up.status_code == 201
        assert pdf_up.json()["job"]["status"] == "completed"
        assert pdf_up.json()["job"]["quality_report"]["chunk_count"] == 2
        pdf_asset_id = pdf_up.json()["asset"]["id"]

        # Upload distractor HR DOCX
        word_doc = docx.Document()
        word_doc.add_paragraph("Annual leave and public holiday policy applies to all full-time staff.")
        docx_buf = io.BytesIO()
        word_doc.save(docx_buf)

        docx_up = client.post(
            f"/api/v1/data-sources/{source['id']}/upload",
            files={
                "file": (
                    "hr_leave_policy.docx",
                    docx_buf.getvalue(),
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
            headers=hdrs,
        )
        assert docx_up.status_code == 201
        assert docx_up.json()["job"]["quality_report"]["chunk_count"] == 1

        # Document listing reports chunk counts
        docs = client.get(f"/api/v1/organizations/{org['id']}/documents", headers=hdrs).json()
        assert len(docs) == 2
        assert {d["original_filename"]: d["chunk_count"] for d in docs} == {
            "q4_sales_report.pdf": 2,
            "hr_leave_policy.docx": 1,
        }

        # Retrieval precision: sales query ranks page 1 of q4_sales_report.pdf #1
        search_res = client.post(
            f"/api/v1/organizations/{org['id']}/documents/search",
            json={"query": "Why did West region sales decline?", "top_k": 3},
            headers=hdrs,
        )
        assert search_res.status_code == 200
        results = search_res.json()["results"]
        assert len(results) >= 1
        assert results[0]["filename"] == "q4_sales_report.pdf"
        assert results[0]["page_number"] == 1

        # Metadata filtering: restricting file_types to docx excludes PDF
        docx_only = client.post(
            f"/api/v1/organizations/{org['id']}/documents/search",
            json={"query": "What is the holiday leave policy?", "file_types": ["docx"]},
            headers=hdrs,
        ).json()["results"]
        assert len(docx_only) == 1
        assert docx_only[0]["filename"] == "hr_leave_policy.docx"

        # Grounded Chat turn attaches verified citations
        conv_id = client.post(
            f"/api/v1/organizations/{org['id']}/conversations", json={}, headers=hdrs
        ).json()["id"]

        chat_res = client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={"content": "Why did West region revenue decline?"},
            headers=hdrs,
        )
        assert chat_res.status_code == 200
        citations = chat_res.json()["assistant_message"]["metadata_json"]["citations"]
        assert len(citations) >= 1
        assert citations[0]["data_asset_id"] == pdf_asset_id
        assert citations[0]["filename"] == "q4_sales_report.pdf"
        assert citations[0]["page_number"] == 1
        assert "Retrieved Company Document Evidence:" in fake_llm.captured_messages[-1][0].content

        # Insufficient evidence honesty: unrelated topic yields empty citations & explicit guard
        ungrounded = client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={"content": "Explain quantum astrophysics black holes"},
            headers=hdrs,
        )
        assert ungrounded.status_code == 200
        assert ungrounded.json()["assistant_message"]["metadata_json"]["citations"] == []
        assert "Document Retrieval Status:" in fake_llm.captured_messages[-1][0].content
    finally:
        app.dependency_overrides.clear()


def test_document_chunks_cross_tenant_rls_isolation(
    client: TestClient, tmp_path: Path, monkeypatch
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "local_storage_path", str(tmp_path))
    monkeypatch.setattr(settings, "ingestion_dispatch_mode", "inline")

    fake_embedder = _TopicEmbeddingProvider()
    orig_index = ingestion_service.index_document_chunks
    monkeypatch.setattr(
        ingestion_service,
        "index_document_chunks",
        lambda db, *, asset, extracted_text, embedding_provider=None: orig_index(
            db, asset=asset, extracted_text=extracted_text, embedding_provider=fake_embedder
        ),
    )
    app.dependency_overrides[get_embedding_provider] = lambda: fake_embedder
    try:
        user_a = register_and_login(client, email="raga@a.io", full_name="RAG A")
        user_b = register_and_login(client, email="ragb@b.io", full_name="RAG B")
        hdrs_a = auth_headers(user_a["tokens"]["access_token"])
        hdrs_b = auth_headers(user_b["tokens"]["access_token"])

        org_a = client.post("/api/v1/organizations", json={"name": "Org A"}, headers=hdrs_a).json()
        org_b = client.post("/api/v1/organizations", json={"name": "Org B"}, headers=hdrs_b).json()

        src_a = client.post(
            f"/api/v1/organizations/{org_a['id']}/data-sources",
            json={"name": "Org A Docs", "source_type": "file_upload"},
            headers=hdrs_a,
        ).json()
        client.post(
            f"/api/v1/data-sources/{src_a['id']}/upload",
            files={"file": ("secret_sales.txt", b"Secret West region revenue numbers.", "text/plain")},
            headers=hdrs_a,
        )

        # Org B cannot search Org A documents via API
        assert (
            client.post(
                f"/api/v1/organizations/{org_a['id']}/documents/search",
                json={"query": "revenue"},
                headers=hdrs_b,
            ).status_code
            == 403
        )
        # Org B searching its own org finds 0 chunks
        assert (
            client.post(
                f"/api/v1/organizations/{org_b['id']}/documents/search",
                json={"query": "revenue"},
                headers=hdrs_b,
            ).json()["results"]
            == []
        )

        # Direct PostgreSQL RLS check on document_chunks
        with SessionLocal() as db:
            set_rls_context(db, org_id=None, user_id=None)
            assert db.execute(text("SELECT id FROM document_chunks")).fetchall() == []
            db.rollback()
    finally:
        app.dependency_overrides.clear()

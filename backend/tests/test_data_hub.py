"""Tests for Milestone 2 Centralized Data Hub, storage, ingestion, quality, and RLS."""

import io
from pathlib import Path
import uuid

import docx
from fastapi.testclient import TestClient
import pandas as pd
import pymupdf
import pytest
from sqlalchemy import text

from app.core.config import get_settings
from app.core.database import SessionLocal, set_rls_context
from app.infrastructure.embeddings.base import EmbeddingProvider
from app.infrastructure.storage.local import LocalStorageBackend
from app.modules.ingestion import service as ingestion_service
from app.workers.ingestion_tasks import process_ingestion_job
from tests.conftest import auth_headers, register_and_login


class _FastDummyEmbedder(EmbeddingProvider):
    model_name = "test/dummy-384"
    dimension = 384

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [[1.0] + [0.0] * 383 for _ in texts]

    def embed_query(self, query: str) -> list[float]:
        return [1.0] + [0.0] * 383


@pytest.fixture()
def isolated_ingestion_env(tmp_path: Path, monkeypatch):
    """Use isolated temporary storage and inline ingestion dispatch for tests."""
    settings = get_settings()
    monkeypatch.setattr(settings, "local_storage_path", str(tmp_path))
    monkeypatch.setattr(settings, "ingestion_dispatch_mode", "inline")
    orig_index = ingestion_service.index_document_chunks
    dummy_embedder = _FastDummyEmbedder()
    monkeypatch.setattr(
        ingestion_service,
        "index_document_chunks",
        lambda db, *, asset, extracted_text, embedding_provider=None: orig_index(
            db, asset=asset, extracted_text=extracted_text, embedding_provider=dummy_embedder
        ),
    )
    return tmp_path


def _create_org_and_source(client: TestClient, email: str, org_name: str):
    user = register_and_login(client, email=email, full_name=org_name)
    hdrs = auth_headers(user["tokens"]["access_token"])
    org = client.post("/api/v1/organizations", json={"name": org_name}, headers=hdrs).json()
    source = client.post(
        f"/api/v1/organizations/{org['id']}/data-sources",
        json={"name": f"{org_name} Files", "source_type": "file_upload"},
        headers=hdrs,
    ).json()
    return user, hdrs, org, source


def test_csv_ingestion_parquet_quality_and_idempotency(
    client: TestClient, isolated_ingestion_env: Path
) -> None:
    _, hdrs, org, source = _create_org_and_source(client, "csv@acme.io", "Acme CSV")

    csv_bytes = (
        "region,revenue,notes\n"
        "North,1200.50,ok\n"
        "North,1200.50,ok\n"
        "South,850.00,\n"
        "East,430.25,\n"
    ).encode("utf-8")

    upload = client.post(
        f"/api/v1/data-sources/{source['id']}/upload",
        files={"file": ("../../monthly_sales.csv", csv_bytes, "text/csv")},
        headers=hdrs,
    )
    assert upload.status_code == 201, upload.text
    payload = upload.json()
    assert payload["deduplicated"] is False
    assert payload["asset"]["original_filename"] == "monthly_sales.csv"
    assert payload["job"]["status"] == "completed"
    assert payload["job"]["quality_report"]["duplicate_rows"] == 1
    assert any("duplicate row" in w for w in payload["job"]["quality_report"]["warnings"])

    # Re-uploading identical bytes is idempotent
    dup_upload = client.post(
        f"/api/v1/data-sources/{source['id']}/upload",
        files={"file": ("monthly_sales.csv", csv_bytes, "text/csv")},
        headers=hdrs,
    )
    assert dup_upload.status_code == 201
    assert dup_upload.json()["deduplicated"] is True

    # Dataset schema & preview endpoints
    datasets = client.get(f"/api/v1/datasets?organization_id={org['id']}", headers=hdrs).json()
    assert len(datasets) == 1
    ds_id = datasets[0]["id"]
    assert datasets[0]["row_count"] == 4
    assert datasets[0]["column_count"] == 3

    schema = client.get(f"/api/v1/datasets/{ds_id}/schema", headers=hdrs).json()
    col_types = {c["name"]: c["data_type"] for c in schema["columns"]}
    assert col_types["region"] == "string"
    assert col_types["revenue"] == "float"

    preview = client.get(f"/api/v1/datasets/{ds_id}/preview?limit=2", headers=hdrs).json()
    assert preview["total_rows"] == 4
    assert preview["returned_rows"] == 2
    assert preview["rows"][0]["region"] == "North"

    # Freshness timestamp updated on data source
    detail = client.get(f"/api/v1/data-sources/{source['id']}", headers=hdrs).json()
    assert detail["last_synced_at"] is not None


def test_excel_pdf_and_docx_ingestion(
    client: TestClient, isolated_ingestion_env: Path
) -> None:
    _, hdrs, org, source = _create_org_and_source(client, "docs@acme.io", "Acme Docs")

    # 1. Excel upload
    xlsx_buf = io.BytesIO()
    pd.DataFrame({"product": ["A", "B"], "units": [10, 25]}).to_excel(
        xlsx_buf, index=False, engine="openpyxl"
    )
    xlsx_res = client.post(
        f"/api/v1/data-sources/{source['id']}/upload",
        files={
            "file": (
                "inventory.xlsx",
                xlsx_buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        headers=hdrs,
    )
    assert xlsx_res.status_code == 201
    assert xlsx_res.json()["job"]["status"] == "completed"

    # 2. PDF upload
    pdf_doc = pymupdf.open()
    page = pdf_doc.new_page()
    page.insert_text((72, 72), "Quarterly executive summary: revenue grew 14 percent.")
    pdf_bytes = pdf_doc.tobytes()
    pdf_doc.close()

    pdf_res = client.post(
        f"/api/v1/data-sources/{source['id']}/upload",
        files={"file": ("q4_summary.pdf", pdf_bytes, "application/pdf")},
        headers=hdrs,
    )
    assert pdf_res.status_code == 201
    pdf_payload = pdf_res.json()
    assert pdf_payload["job"]["status"] == "completed"
    assert pdf_payload["asset"]["metadata_json"]["page_count"] == 1
    assert "Quarterly executive summary" in pdf_payload["asset"]["metadata_json"]["text_preview"]

    # 3. DOCX upload
    word_doc = docx.Document()
    word_doc.add_paragraph("Customer retention dropped in West region during October.")
    docx_buf = io.BytesIO()
    word_doc.save(docx_buf)

    docx_res = client.post(
        f"/api/v1/data-sources/{source['id']}/upload",
        files={
            "file": (
                "retention_memo.docx",
                docx_buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        headers=hdrs,
    )
    assert docx_res.status_code == 201
    assert docx_res.json()["job"]["status"] == "completed"
    assert "West region" in docx_res.json()["asset"]["metadata_json"]["text_preview"]

    # Confirm Excel created 1 structured dataset
    datasets = client.get(f"/api/v1/datasets?organization_id={org['id']}", headers=hdrs).json()
    assert len(datasets) == 1
    assert datasets[0]["table_name"] == "inventory"


def test_file_validation_corrupt_handling_and_storage_traversal_guard(
    client: TestClient, isolated_ingestion_env: Path
) -> None:
    _, hdrs, _, source = _create_org_and_source(client, "sec@acme.io", "Acme Sec")

    # Disallowed extension
    bad_ext = client.post(
        f"/api/v1/data-sources/{source['id']}/upload",
        files={"file": ("malware.exe", b"MZ...", "application/octet-stream")},
        headers=hdrs,
    )
    assert bad_ext.status_code == 400

    # Empty file
    empty_file = client.post(
        f"/api/v1/data-sources/{source['id']}/upload",
        files={"file": ("empty.csv", b"", "text/csv")},
        headers=hdrs,
    )
    assert empty_file.status_code == 400

    # Corrupt Excel transitions job to failed cleanly
    corrupt = client.post(
        f"/api/v1/data-sources/{source['id']}/upload",
        files={"file": ("broken.xlsx", b"not-a-valid-zip-excel", "application/octet-stream")},
        headers=hdrs,
    )
    assert corrupt.status_code == 201
    assert corrupt.json()["job"]["status"] == "failed"
    assert corrupt.json()["job"]["error_message"]

    # Storage backend blocks path traversal
    storage = LocalStorageBackend(isolated_ingestion_env)
    with pytest.raises(ValueError):
        storage.save_bytes("../escape.txt", b"bad")


def test_rbac_and_cross_tenant_isolation_for_data_hub(
    client: TestClient, isolated_ingestion_env: Path
) -> None:
    _, hdrs_a, org_a, source_a = _create_org_and_source(client, "owner-a@a.io", "Org A")
    _, hdrs_b, _, _ = _create_org_and_source(client, "owner-b@b.io", "Org B")

    viewer = register_and_login(client, email="viewer-a@a.io", full_name="Viewer A")
    viewer_hdrs = auth_headers(viewer["tokens"]["access_token"])
    client.post(
        f"/api/v1/organizations/{org_a['id']}/members",
        json={"email": "viewer-a@a.io", "role": "viewer"},
        headers=hdrs_a,
    )

    # Viewer cannot create source or upload
    assert (
        client.post(
            f"/api/v1/organizations/{org_a['id']}/data-sources",
            json={"name": "Blocked", "source_type": "file_upload"},
            headers=viewer_hdrs,
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/data-sources/{source_a['id']}/upload",
            files={"file": ("a.csv", b"x\n1\n", "text/csv")},
            headers=viewer_hdrs,
        ).status_code
        == 403
    )

    # Owner A uploads dataset; Viewer A can view it
    client.post(
        f"/api/v1/data-sources/{source_a['id']}/upload",
        files={"file": ("sales.csv", b"item,qty\nWidget,5\n", "text/csv")},
        headers=hdrs_a,
    )
    ds_list = client.get(f"/api/v1/datasets?organization_id={org_a['id']}", headers=viewer_hdrs).json()
    assert len(ds_list) == 1
    ds_id = ds_list[0]["id"]

    # Org B cannot access Org A data source, upload, delete, or dataset preview
    assert client.get(f"/api/v1/data-sources/{source_a['id']}", headers=hdrs_b).status_code == 404
    assert client.delete(f"/api/v1/data-sources/{source_a['id']}", headers=hdrs_b).status_code == 404
    assert client.get(f"/api/v1/datasets/{ds_id}/schema", headers=hdrs_b).status_code == 404
    assert client.get(f"/api/v1/datasets/{ds_id}/preview", headers=hdrs_b).status_code == 404

    # Direct PostgreSQL RLS enforcement on data_sources & datasets
    with SessionLocal() as db:
        set_rls_context(db, org_id=None, user_id=None)
        assert db.execute(text("SELECT id FROM data_sources")).fetchall() == []
        assert db.execute(text("SELECT id FROM datasets")).fetchall() == []
        db.rollback()


def test_celery_task_wrapper_processes_queued_job(
    client: TestClient, tmp_path: Path, monkeypatch
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "local_storage_path", str(tmp_path))

    _, hdrs, org, source = _create_org_and_source(client, "celery@acme.io", "Acme Celery")

    # Stub Celery .delay to verify queued state first, then execute task synchronously via .apply()
    dispatched: list[tuple[str, str]] = []

    class _FakeAsyncResult:
        id = "fake-celery-task-123"

    def _fake_delay(job_id: str, org_id: str):
        dispatched.append((job_id, org_id))
        return _FakeAsyncResult()

    monkeypatch.setattr(settings, "ingestion_dispatch_mode", "celery")
    monkeypatch.setattr(process_ingestion_job, "delay", _fake_delay)

    upload = client.post(
        f"/api/v1/data-sources/{source['id']}/upload",
        files={"file": ("queued.csv", b"col_a,col_b\n1,hello\n", "text/csv")},
        headers=hdrs,
    )
    assert upload.status_code == 201
    assert upload.json()["job"]["status"] == "queued"
    assert upload.json()["job"]["celery_task_id"] == "fake-celery-task-123"
    assert len(dispatched) == 1

    # Execute the actual Celery task implementation
    result = process_ingestion_job.apply(args=[dispatched[0][0], dispatched[0][1]]).get()
    assert result["status"] == "completed"

    datasets = client.get(f"/api/v1/datasets?organization_id={org['id']}", headers=hdrs).json()
    assert len(datasets) == 1
    assert datasets[0]["row_count"] == 1

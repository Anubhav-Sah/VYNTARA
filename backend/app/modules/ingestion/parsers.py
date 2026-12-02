"""File validation, structured dataset parsing, and document text extraction."""

import io
import os
from pathlib import Path
import re
from typing import Any

import docx
import pandas as pd
import pymupdf

from app.core.exceptions import AppError

ALLOWED_STRUCTURED_EXTENSIONS: frozenset[str] = frozenset({"csv", "xlsx", "xls"})
ALLOWED_DOCUMENT_EXTENSIONS: frozenset[str] = frozenset({"pdf", "docx", "txt"})
ALLOWED_EXTENSIONS: frozenset[str] = ALLOWED_STRUCTURED_EXTENSIONS | ALLOWED_DOCUMENT_EXTENSIONS


def sanitize_filename(filename: str) -> str:
    """Strip directory paths and unsafe characters from an uploaded filename."""
    basename = os.path.basename(filename or "upload")
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", basename).strip("._")
    return cleaned[:180] or "upload"


def detect_file_type(filename: str) -> tuple[str, str]:
    """Validate extension and return (file_type, asset_kind)."""
    ext = Path(filename).suffix.lower().lstrip(".")
    if ext in ALLOWED_STRUCTURED_EXTENSIONS:
        return ext, "structured"
    if ext in ALLOWED_DOCUMENT_EXTENSIONS:
        return ext, "document"
    raise AppError(
        f"Unsupported file type '.{ext}'. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        status_code=400,
        code="unsupported_file_type",
    )


def sanitize_table_name(filename: str) -> str:
    """Derive a SQL-safe lowercase identifier from a filename."""
    stem = Path(filename).stem.lower()
    cleaned = re.sub(r"[^a-z0-9_]+", "_", stem).strip("_")
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"ds_{cleaned}" if cleaned else "dataset"
    return cleaned[:64]


def _infer_logical_type(series: pd.Series) -> str:
    if pd.api.types.is_bool_dtype(series):
        return "boolean"
    if pd.api.types.is_integer_dtype(series):
        return "integer"
    if pd.api.types.is_float_dtype(series):
        return "float"
    if pd.api.types.is_datetime64_any_dtype(series):
        return "datetime"
    return "string"


def _serialize_sample(val: Any) -> Any:
    if pd.isna(val):
        return None
    if hasattr(val, "isoformat"):
        return val.isoformat()
    if hasattr(val, "item"):
        return val.item()
    return str(val) if not isinstance(val, (int, float, bool, str)) else val


def parse_structured_bytes(raw_bytes: bytes, file_type: str) -> pd.DataFrame:
    """Parse CSV or Excel bytes into a pandas DataFrame."""
    buffer = io.BytesIO(raw_bytes)
    if file_type == "csv":
        try:
            df = pd.read_csv(buffer, encoding="utf-8")
        except UnicodeDecodeError:
            buffer.seek(0)
            df = pd.read_csv(buffer, encoding="latin-1")
    elif file_type in {"xlsx", "xls"}:
        df = pd.read_excel(buffer, engine="openpyxl")
    else:
        raise ValueError(f"Unsupported structured format: {file_type}")

    if df.columns.empty:
        raise ValueError("Uploaded tabular file contains no columns")
    df.columns = [str(col).strip() or f"column_{idx}" for idx, col in enumerate(df.columns)]
    return df


def analyze_and_export_parquet(df: pd.DataFrame) -> tuple[bytes, list[dict[str, Any]], dict[str, Any]]:
    """Inspect schema & data quality metrics, then serialize DataFrame to Parquet bytes."""
    row_count = int(len(df))
    column_count = int(len(df.columns))
    duplicate_rows = int(df.duplicated().sum()) if row_count > 0 else 0

    schema: list[dict[str, Any]] = []
    null_pct_by_col: dict[str, float] = {}
    warnings: list[str] = []

    if row_count == 0:
        warnings.append("Dataset contains headers only (0 data rows).")
    if duplicate_rows > 0:
        warnings.append(f"Detected {duplicate_rows} duplicate row(s).")

    for col in df.columns:
        series = df[col]
        null_count = int(series.isna().sum())
        null_pct = round((null_count / row_count) * 100, 2) if row_count > 0 else 0.0
        null_pct_by_col[col] = null_pct

        if str(col).startswith("Unnamed:"):
            warnings.append(f"Column '{col}' has an auto-generated unnamed header.")
        if row_count > 0 and null_pct >= 50.0:
            warnings.append(f"Column '{col}' has {null_pct}% missing values.")

        samples = [_serialize_sample(v) for v in series.dropna().head(3).tolist()]
        schema.append(
            {
                "name": col,
                "data_type": _infer_logical_type(series),
                "nullable": bool(null_count > 0),
                "null_count": null_count,
                "sample_values": samples,
            }
        )

    parquet_buf = io.BytesIO()
    df.to_parquet(parquet_buf, engine="pyarrow", index=False)

    quality_report = {
        "row_count": row_count,
        "column_count": column_count,
        "duplicate_rows": duplicate_rows,
        "null_percentage_by_column": null_pct_by_col,
        "warnings": warnings,
    }
    return parquet_buf.getvalue(), schema, quality_report


def extract_document_text(raw_bytes: bytes, file_type: str) -> tuple[str, dict[str, Any]]:
    """Extract and normalize text from PDF, DOCX, or TXT files with quality checks."""
    warnings: list[str] = []
    page_count: int | None = None

    if file_type == "pdf":
        parts: list[str] = []
        empty_pages = 0
        with pymupdf.open(stream=raw_bytes, filetype="pdf") as pdf_doc:
            page_count = pdf_doc.page_count
            for idx, page in enumerate(pdf_doc, start=1):
                text = page.get_text("text").strip()
                if not text:
                    empty_pages += 1
                else:
                    parts.append(f"[Page {idx}]\n{text}")
        raw_text = "\n\n".join(parts)
        if empty_pages > 0:
            warnings.append(f"{empty_pages} of {page_count} PDF page(s) contained no extractable text.")
    elif file_type == "docx":
        document = docx.Document(io.BytesIO(raw_bytes))
        paragraphs = [p.text.strip() for p in document.paragraphs if p.text.strip()]
        table_lines: list[str] = []
        for table in document.tables:
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if cells:
                    table_lines.append(" | ".join(cells))
        raw_text = "\n\n".join(paragraphs + table_lines)
    elif file_type == "txt":
        try:
            raw_text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            raw_text = raw_bytes.decode("latin-1")
    else:
        raise ValueError(f"Unsupported document format: {file_type}")

    normalized = raw_text.replace("\x00", "")
    normalized = re.sub(r"[ \t]+", " ", normalized)
    normalized = re.sub(r"\n{3,}", "\n\n", normalized).strip()

    char_count = len(normalized)
    word_count = len(normalized.split()) if normalized else 0
    if char_count == 0:
        warnings.append("Document yielded 0 extractable characters (possibly scanned or empty).")

    quality_report: dict[str, Any] = {
        "char_count": char_count,
        "word_count": word_count,
        "page_count": page_count,
        "warnings": warnings,
    }
    return normalized, quality_report

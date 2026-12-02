"""SSRF-protected REST API connector flattening JSON payloads into tabular DataFrames."""

import re
from typing import Any
from urllib.parse import urlparse

import httpx
import pandas as pd

from app.core.config import get_settings
from app.infrastructure.connectors.base import (
    ConnectorError,
    ConnectorResult,
    ExternalConnector,
    validate_http_url,
)

MAX_RESPONSE_BYTES = 20 * 1024 * 1024


def _extract_records_by_path(payload: Any, records_path: str | None) -> list[dict[str, Any]]:
    current = payload
    if records_path:
        for key in records_path.split("."):
            key = key.strip()
            if not key:
                continue
            if not isinstance(current, dict) or key not in current:
                raise ConnectorError(
                    f"REST response JSON missing expected key '{key}' in records_path '{records_path}'",
                    code="invalid_rest_payload",
                )
            current = current[key]

    if isinstance(current, list):
        if not current:
            raise ConnectorError("REST endpoint returned an empty record list", code="empty_rest_payload")
        if not all(isinstance(item, dict) for item in current):
            return [{"value": item} for item in current]
        return current
    if isinstance(current, dict):
        return [current]
    raise ConnectorError(
        "REST endpoint JSON must resolve to an object or array of objects",
        code="invalid_rest_payload",
    )


class RestAPIConnector(ExternalConnector):
    """Synchronizes read-only JSON REST APIs into versioned Parquet datasets."""

    def validate_config(self, config: dict[str, Any]) -> None:
        endpoint = str(config.get("endpoint_url") or "").strip()
        if not endpoint:
            raise ConnectorError("REST connector requires 'endpoint_url'", code="missing_endpoint_url")
        settings = get_settings()
        validate_http_url(endpoint, allow_private=settings.allow_private_connector_urls)

    def fetch_dataframe(self, config: dict[str, Any]) -> ConnectorResult:
        self.validate_config(config)
        settings = get_settings()
        endpoint = str(config["endpoint_url"]).strip()
        records_path = str(config.get("records_path") or "").strip() or None
        auth_token = str(config.get("auth_token") or "").strip() or None
        custom_headers = config.get("headers") or {}

        headers = {"Accept": "application/json"}
        if isinstance(custom_headers, dict):
            for k, v in custom_headers.items():
                headers[str(k)] = str(v)
        if auth_token:
            headers["Authorization"] = f"Bearer {auth_token}"

        try:
            with httpx.Client(
                timeout=settings.connector_timeout_seconds,
                follow_redirects=False,
            ) as client:
                response = client.get(endpoint, headers=headers)
                if 300 <= response.status_code < 400:
                    raise ConnectorError(
                        "HTTP redirects are disabled for REST connectors",
                        status_code=400,
                        code="redirect_blocked",
                    )
                response.raise_for_status()
                if len(response.content) > MAX_RESPONSE_BYTES:
                    raise ConnectorError(
                        "REST API response exceeds 20 MB sync limit",
                        status_code=413,
                        code="payload_too_large",
                    )
                payload = response.json()
        except ConnectorError:
            raise
        except httpx.HTTPError as exc:
            raise ConnectorError(
                f"REST API request failed: {exc}",
                status_code=502,
                code="rest_connector_failed",
            ) from exc
        except ValueError as exc:
            raise ConnectorError(
                "REST API did not return valid JSON",
                status_code=502,
                code="invalid_rest_json",
            ) from exc

        records = _extract_records_by_path(payload, records_path)
        df = pd.json_normalize(records[: settings.connector_max_rows])
        if df.empty or df.columns.empty:
            raise ConnectorError("REST payload produced an empty table", code="empty_rest_payload")

        parsed = urlparse(endpoint)
        stem = re.sub(r"[^a-zA-Z0-9_]+", "_", parsed.path.strip("/") or parsed.netloc).strip("_")
        filename = f"{stem[:48] or 'rest_api'}.csv"
        return ConnectorResult(
            dataframe=df,
            source_filename=filename,
            metadata={
                "connector": "rest_api",
                "endpoint_host": parsed.netloc,
                "records_fetched": int(len(df)),
            },
        )

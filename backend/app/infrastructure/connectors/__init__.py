"""External connector registry and secret redaction utilities."""

from typing import Any
from urllib.parse import urlparse

from app.infrastructure.connectors.base import ConnectorError, ConnectorResult, ExternalConnector
from app.infrastructure.connectors.rest_api_connector import RestAPIConnector
from app.infrastructure.connectors.sql_connector import SQLDatabaseConnector
from app.modules.data_sources.models import DataSourceType


def get_connector(source_type: DataSourceType) -> ExternalConnector:
    """Return the connector implementation for an external data source type."""
    if source_type == DataSourceType.REST_API:
        return RestAPIConnector()
    if source_type == DataSourceType.SQL_DATABASE:
        return SQLDatabaseConnector()
    raise ConnectorError(
        f"Data source type '{source_type.value}' does not support external sync",
        code="sync_not_supported",
    )


def redact_connector_config(source_type: DataSourceType, config: dict[str, Any]) -> dict[str, Any]:
    """Return safe, secret-free connector summary for API responses."""
    if source_type == DataSourceType.REST_API:
        endpoint = str(config.get("endpoint_url") or "")
        parsed = urlparse(endpoint)
        return {
            "endpoint_preview": f"{parsed.scheme}://{parsed.netloc}{parsed.path}" if parsed.netloc else "",
            "records_path": config.get("records_path"),
            "has_auth_token": bool(config.get("auth_token")),
        }
    if source_type == DataSourceType.SQL_DATABASE:
        conn_url = str(config.get("connection_url") or "")
        parsed = urlparse(conn_url)
        return {
            "dialect": parsed.scheme,
            "host_preview": parsed.hostname or "",
            "database": parsed.path.lstrip("/"),
            "table_name": config.get("table_name"),
            "has_custom_query": bool(config.get("query")),
        }
    return {}


__all__ = [
    "ConnectorError",
    "ConnectorResult",
    "ExternalConnector",
    "RestAPIConnector",
    "SQLDatabaseConnector",
    "get_connector",
    "redact_connector_config",
]

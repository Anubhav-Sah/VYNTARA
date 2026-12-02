"""Base connector interface, SSRF host guard, and config redaction utilities."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
import ipaddress
import socket
from typing import Any
from urllib.parse import urlparse

import pandas as pd

from app.core.exceptions import AppError


class ConnectorError(AppError):
    """Raised when an external connector configuration or synchronization fails."""

    def __init__(self, message: str, status_code: int = 400, code: str = "connector_error") -> None:
        super().__init__(message=message, status_code=status_code, code=code)


@dataclass(frozen=True)
class ConnectorResult:
    """Tabular data and metadata extracted by an external connector."""

    dataframe: pd.DataFrame
    source_filename: str
    metadata: dict[str, Any] = field(default_factory=dict)


def validate_external_host(hostname: str | None, *, allow_private: bool = False) -> None:
    """Block loopback, private, link-local, and cloud metadata IPs to prevent SSRF."""
    if not hostname:
        raise ConnectorError("Connector target must specify a hostname", code="invalid_connector_url")

    lower_host = hostname.strip().lower()
    if not allow_private and lower_host in {"localhost", "metadata.google.internal"}:
        raise ConnectorError(
            f"Access to internal host '{hostname}' is blocked for security.",
            code="ssrf_blocked",
        )

    if allow_private:
        return

    try:
        ip_obj = ipaddress.ip_address(lower_host)
        addrs = [ip_obj]
    except ValueError:
        try:
            infos = socket.getaddrinfo(lower_host, None)
            addrs = [ipaddress.ip_address(info[4][0]) for info in infos]
        except socket.gaierror as exc:
            raise ConnectorError(
                f"Could not resolve connector host '{hostname}'",
                code="unresolvable_host",
            ) from exc

    for addr in addrs:
        if (
            addr.is_private
            or addr.is_loopback
            or addr.is_link_local
            or addr.is_multicast
            or addr.is_reserved
            or addr.is_unspecified
        ):
            raise ConnectorError(
                f"Connector target IP '{addr}' is restricted (private/loopback/link-local).",
                code="ssrf_blocked",
            )


def validate_http_url(url: str, *, allow_private: bool = False) -> str:
    """Validate an HTTP/HTTPS REST endpoint URL against SSRF rules."""
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"}:
        raise ConnectorError(
            "REST connector URL must use http:// or https://",
            code="invalid_connector_url",
        )
    validate_external_host(parsed.hostname, allow_private=allow_private)
    return url.strip()


class ExternalConnector(ABC):
    """Abstract contract for synchronizing external systems into Data Hub."""

    @abstractmethod
    def validate_config(self, config: dict[str, Any]) -> None:
        """Validate connector config before persisting or syncing."""

    @abstractmethod
    def fetch_dataframe(self, config: dict[str, Any]) -> ConnectorResult:
        """Fetch records from the external source into a pandas DataFrame."""

"""Connector plugins. Importing this package registers all built-in connectors."""

from app.connectors import json_importer, mock_connector, rest_connector, telegram_bot  # noqa: F401
from app.connectors.base import (
    BaseConnector,
    ConnectorAuthError,
    ConnectorConfigError,
    ConnectorContext,
    ConnectorError,
    FetchResult,
    HealthStatus,
    ValidationResult,
)
from app.connectors.registry import build_connector, get_connector_class, list_connector_classes

__all__ = [
    "BaseConnector",
    "ConnectorAuthError",
    "ConnectorConfigError",
    "ConnectorContext",
    "ConnectorError",
    "FetchResult",
    "HealthStatus",
    "ValidationResult",
    "build_connector",
    "get_connector_class",
    "list_connector_classes",
]

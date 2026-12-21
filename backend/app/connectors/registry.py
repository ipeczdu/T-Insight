"""Connector plugin registry. New connectors register themselves with @register_connector."""

from app.connectors.base import BaseConnector, ConnectorConfigError, ConnectorContext

_REGISTRY: dict[str, type[BaseConnector]] = {}


def register_connector(cls: type[BaseConnector]) -> type[BaseConnector]:
    if cls.connector_type in _REGISTRY and _REGISTRY[cls.connector_type] is not cls:
        raise RuntimeError(f"duplicate connector_type {cls.connector_type!r}")
    _REGISTRY[cls.connector_type] = cls
    return cls


def get_connector_class(connector_type: str) -> type[BaseConnector]:
    try:
        return _REGISTRY[connector_type]
    except KeyError as exc:
        raise ConnectorConfigError(f"unknown connector_type {connector_type!r}") from exc


def build_connector(connector_type: str, ctx: ConnectorContext) -> BaseConnector:
    return get_connector_class(connector_type)(ctx)


def list_connector_classes() -> list[type[BaseConnector]]:
    return [_REGISTRY[k] for k in sorted(_REGISTRY)]

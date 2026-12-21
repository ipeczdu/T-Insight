import uuid

from app.connectors import ConnectorContext, build_connector
from app.schemas.enums import SourceType

SOURCE_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


def make(connector_type: str, source_type: SourceType, config: dict, **ctx):
    return build_connector(
        connector_type,
        ConnectorContext(source_id=SOURCE_ID, source_type=source_type, config=config, **ctx),
    )

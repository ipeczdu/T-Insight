from fastapi import APIRouter

from app.api.deps import PrincipalDep
from app.connectors import list_connector_classes
from app.schemas.source import ConnectorTypeOut

router = APIRouter(prefix="/connectors", tags=["connectors"])


@router.get("", response_model=list[ConnectorTypeOut])
async def list_connectors(_: PrincipalDep) -> list[ConnectorTypeOut]:
    """Registered connector plugins with the JSON Schema of their config."""
    return [
        ConnectorTypeOut(
            connector_type=c.connector_type,
            source_type=c.source_type,
            description=c.description,
            supports_polling=c.supports_polling,
            supports_webhook=c.supports_webhook,
            config_schema=c.config_model.model_json_schema(),
        )
        for c in list_connector_classes()
    ]

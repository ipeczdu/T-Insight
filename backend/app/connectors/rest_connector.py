"""Generic REST API connector (doc section 4.4) for sources with an official API.

Configurable pagination ("cursor" | "page" | "none") and field mapping. Incremental sync
prefers the server's cursor/increment token; the cursor is persisted after every stored page.
When the server reports no next cursor, the cursor that fetched the last page is kept, so the
next run re-reads that page (deduplicated) and continues with anything appended since.
"""

from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field, HttpUrl

from app.connectors.base import (
    BaseConnector,
    ConnectorAuthError,
    ConnectorError,
    FetchResult,
    HealthStatus,
    ValidationResult,
)
from app.connectors.registry import register_connector
from app.ingestion.governance import parse_time
from app.schemas.document import RawRecord, StandardDocument
from app.schemas.enums import ContentType, SourceType


class RestAuth(BaseModel):
    type: Literal["none", "bearer", "api_key"] = "none"
    token_env: str | None = None
    header_name: str = "X-API-Key"


class RestPagination(BaseModel):
    type: Literal["cursor", "page", "none"] = "cursor"
    cursor_param: str = "cursor"
    next_cursor_field: str = "next_cursor"
    page_param: str = "page"
    start_page: int = 1
    page_size_param: str | None = "limit"
    page_size: int = Field(default=100, ge=1, le=1000)


class RestFieldMapping(BaseModel):
    external_id: str = "id"
    content: str = "content"
    event_time: str | None = "created_at"
    content_type: str | None = None  # path to a field holding a ContentType value
    metadata_fields: list[str] = Field(default_factory=list)


class RestConnectorConfig(BaseModel):
    base_url: HttpUrl
    endpoint: str = "/"
    items_field: str = "items"
    health_endpoint: str | None = None
    auth: RestAuth = Field(default_factory=RestAuth)
    pagination: RestPagination = Field(default_factory=RestPagination)
    mapping: RestFieldMapping = Field(default_factory=RestFieldMapping)
    extra_params: dict[str, str] = Field(default_factory=dict)
    timeout_seconds: float = Field(default=30, gt=0, le=300)
    mask_pii: bool = False


def get_path(obj: Any, path: str | None) -> Any:
    """Read a dotted path ("data.items", "meta.next") from nested dicts."""
    if not path:
        return None
    cur = obj
    for part in path.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur


@register_connector
class RestConnector(BaseConnector):
    connector_type = "rest_api"
    source_type = SourceType.REST_API
    description = "Generic REST/JSON API with cursor or page pagination and field mapping."
    config_model = RestConnectorConfig
    supports_polling = True

    config: RestConnectorConfig

    def _headers(self) -> dict[str, str]:
        auth = self.config.auth
        if auth.type == "none":
            return {}
        token = self.secret(auth.token_env)
        if auth.type == "bearer":
            return {"Authorization": f"Bearer {token}"}
        return {auth.header_name: token}

    def _url(self, endpoint: str) -> str:
        return str(self.config.base_url).rstrip("/") + "/" + endpoint.lstrip("/")

    async def authenticate(self) -> None:
        """Resolve credentials. Token-based APIs need no handshake; override for OAuth etc."""
        self._auth_headers = self._headers()

    async def connect(self) -> None:
        await self.authenticate()

    async def _get(self, endpoint: str, params: dict[str, Any]) -> Any:
        try:
            resp = await self.http().get(
                self._url(endpoint),
                params=params,
                headers=self._auth_headers,
                timeout=self.config.timeout_seconds,
            )
        except httpx.HTTPError as exc:
            raise ConnectorError(f"rest: {type(exc).__name__} calling {endpoint}") from None
        if resp.status_code in (401, 403):
            raise ConnectorAuthError(f"rest: {resp.status_code} from {endpoint}")
        if resp.status_code == 429 or resp.status_code >= 500:
            raise ConnectorError(f"rest: {resp.status_code} from {endpoint}", transient=True)
        if resp.status_code >= 400:
            raise ConnectorError(f"rest: {resp.status_code} from {endpoint}", transient=False)
        try:
            return resp.json()
        except ValueError:
            raise ConnectorError(
                f"rest: non-JSON response from {endpoint}", transient=False
            ) from None

    async def fetch(self) -> FetchResult:
        pg = self.config.pagination
        params: dict[str, Any] = dict(self.config.extra_params)
        if pg.page_size_param:
            params[pg.page_size_param] = pg.page_size
        cursor = self._staged_checkpoint.get("cursor")
        page = int(self._staged_checkpoint.get("page", pg.start_page))
        if pg.type == "cursor" and cursor:
            params[pg.cursor_param] = cursor
        elif pg.type == "page":
            params[pg.page_param] = page

        body = await self._get(self.config.endpoint, params)
        items = get_path(body, self.config.items_field) if self.config.items_field else body
        if not isinstance(items, list):
            raise ConnectorError(
                f"rest: '{self.config.items_field}' is not a list", transient=False
            )

        records = []
        for item in items:
            ext = (
                get_path(item, self.config.mapping.external_id) if isinstance(item, dict) else None
            )
            records.append(
                RawRecord(
                    external_id=str(ext) if ext not in (None, "") else "<missing>",
                    payload=item if isinstance(item, dict) else {"value": item},
                    origin={"cursor": cursor, "page": page if pg.type == "page" else None},
                )
            )

        has_more = False
        if pg.type == "cursor":
            nxt = get_path(body, pg.next_cursor_field)
            if nxt:
                self._staged_checkpoint = {"cursor": nxt}
                has_more = True
            else:
                self._staged_checkpoint = {"cursor": cursor} if cursor else {}
        elif pg.type == "page":
            if len(items) >= pg.page_size:
                self._staged_checkpoint = {"page": page + 1}
                has_more = True
            else:
                self._staged_checkpoint = {"page": page}
        return FetchResult(records=records, has_more=has_more)

    async def validate(self, data: RawRecord) -> ValidationResult:
        m = self.config.mapping
        errors: list[str] = []
        if data.external_id == "<missing>":
            errors.append(f"missing external id field '{m.external_id}'")
        content = get_path(data.payload, m.content)
        if content is not None and not isinstance(content, str):
            errors.append(f"field '{m.content}' must be a string")
        if m.event_time:
            try:
                parse_time(get_path(data.payload, m.event_time))
            except (ValueError, TypeError):
                errors.append(f"field '{m.event_time}' is not a valid timestamp")
        if m.content_type:
            value = get_path(data.payload, m.content_type)
            if value is not None and value not in {c.value for c in ContentType}:
                errors.append(f"unknown content type {value!r}")
        return ValidationResult(errors)

    async def normalize(self, data: RawRecord) -> StandardDocument:
        m = self.config.mapping
        ctype = get_path(data.payload, m.content_type) if m.content_type else None
        return StandardDocument(
            source_id=self.source_id,
            source_type=SourceType.REST_API,
            external_id=data.external_id,
            content_type=ContentType(ctype) if ctype else ContentType.TEXT,
            content=get_path(data.payload, m.content) or "",
            event_time=parse_time(get_path(data.payload, m.event_time)) if m.event_time else None,
            metadata={f: get_path(data.payload, f) for f in m.metadata_fields},
        )

    async def health_check(self) -> HealthStatus:
        await self.authenticate()
        endpoint = self.config.health_endpoint or self.config.endpoint
        params = (
            {self.config.pagination.page_size_param: 1}
            if (not self.config.health_endpoint and self.config.pagination.page_size_param)
            else {}
        )
        await self._get(endpoint, params)
        return HealthStatus(ok=True, detail=f"GET {endpoint} succeeded")

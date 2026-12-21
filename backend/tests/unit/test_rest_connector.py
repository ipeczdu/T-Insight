import httpx
import pytest

from app.connectors import ConnectorAuthError, ConnectorError
from app.schemas.enums import SourceType
from tests.unit.helpers import make

ITEMS = [{"id": i, "content": f"m{i}", "created_at": "2024-01-01T00:00:00Z"} for i in range(5)]


def cursor_api(request: httpx.Request) -> httpx.Response:
    start = int(request.url.params.get("cursor") or 0)
    limit = int(request.url.params["limit"])
    page = ITEMS[start : start + limit]
    nxt = str(start + limit) if start + limit < len(ITEMS) else None
    return httpx.Response(200, json={"items": page, "next_cursor": nxt})


def rest(config: dict, handler, checkpoint=None, env=None):
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    base = {"base_url": "https://api.example.org", "endpoint": "/messages"}
    return make(
        "rest_api",
        SourceType.REST_API,
        {**base, **config},
        http_client=client,
        checkpoint=checkpoint,
        env=env or {},
    )


async def test_cursor_pagination_keeps_last_cursor_when_caught_up():
    c = rest({"pagination": {"type": "cursor", "page_size": 2}}, cursor_api)
    await c.connect()
    pages = []
    while True:
        b = await c.fetch()
        pages.append([r.external_id for r in b.records])
        cp = await c.checkpoint()
        if not b.has_more:
            break
    assert pages == [["0", "1"], ["2", "3"], ["4"]]
    assert cp == {"cursor": "4"}  # next run re-reads the last page and continues


async def test_page_pagination():
    def handler(request):
        page = int(request.url.params["page"])
        return httpx.Response(200, json={"items": ITEMS[(page - 1) * 2 : page * 2]})

    c = rest({"pagination": {"type": "page", "page_size": 2}}, handler)
    await c.connect()
    count = 0
    while True:
        b = await c.fetch()
        count += len(b.records)
        await c.checkpoint()
        if not b.has_more:
            break
    assert count == 5 and await c.checkpoint() == {"page": 3}


async def test_bearer_auth_header_from_env():
    seen = {}

    def handler(request):
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(200, json={"items": []})

    c = rest({"auth": {"type": "bearer", "token_env": "API_T"}}, handler, env={"API_T": "s3"})
    await c.connect()
    await c.fetch()
    assert seen["auth"] == "Bearer s3"


@pytest.mark.parametrize(
    ("code", "exc_type", "transient"),
    [
        (401, ConnectorAuthError, False),
        (503, ConnectorError, True),
        (429, ConnectorError, True),
        (404, ConnectorError, False),
    ],
)
async def test_http_errors(code, exc_type, transient):
    c = rest({}, lambda _: httpx.Response(code, json={}))
    await c.connect()
    with pytest.raises(exc_type) as exc:
        await c.fetch()
    assert exc.value.transient is transient


async def test_mapping_and_validation():
    items = [
        {"data": {"uid": "a"}, "body": "hello", "ts": 1709283600, "kind": "text"},
        {"body": 5, "ts": "bad"},
    ]
    c = rest(
        {
            "items_field": "results",
            "pagination": {"type": "none"},
            "mapping": {
                "external_id": "data.uid",
                "content": "body",
                "event_time": "ts",
                "content_type": "kind",
                "metadata_fields": ["kind"],
            },
        },
        lambda _: httpx.Response(200, json={"results": items}),
    )
    await c.connect()
    good, bad = (await c.fetch()).records
    assert (await c.validate(good)).ok
    d = await c.normalize(good)
    assert d.external_id == "a" and d.content == "hello" and d.metadata == {"kind": "text"}
    assert len((await c.validate(bad)).errors) == 3

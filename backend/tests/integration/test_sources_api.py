import httpx

from tests.integration.conftest import create_source

MOCK_CFG = {"total_messages": 10, "page_size": 5}


async def test_requires_bearer_token(app):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        assert (await c.get("/api/v1/sources")).status_code == 401
        bad = {"Authorization": "Bearer wrong"}
        assert (await c.get("/api/v1/sources", headers=bad)).status_code == 401
        assert (await c.get("/api/v1/health")).status_code == 200


async def test_connector_catalog(client):
    r = await client.get("/api/v1/connectors")
    types = {c["connector_type"]: c for c in r.json()}
    assert set(types) == {"mock", "rest_api", "telegram_bot", "telegram_json_import"}
    assert types["telegram_bot"]["supports_webhook"] is True
    assert "properties" in types["rest_api"]["config_schema"]


async def test_source_crud_config_versioning_and_audit(client):
    src = await create_source(client, "Mock A", "mock", "mock", MOCK_CFG)
    assert src["authorization_status"] == "authorized"

    dup = await client.post(
        "/api/v1/sources", json={"name": "Mock A", "source_type": "mock", "connector_type": "mock"}
    )
    assert dup.status_code == 409

    r = await client.patch(f"/api/v1/sources/{src['id']}", json={"enabled": False})
    assert r.json()["enabled"] is False

    cfg = await client.put(
        f"/api/v1/sources/{src['id']}/config", json={"config": {"total_messages": 99}}
    )
    assert cfg.status_code == 200 and cfg.json()["version"] == 2
    assert cfg.json()["config"]["total_messages"] == 99
    assert cfg.json()["config"]["page_size"] == 20  # defaults are materialized

    listed = (await client.get("/api/v1/sources")).json()
    assert [s["name"] for s in listed] == ["Mock A"] and listed[0]["document_count"] == 0

    audit = (await client.get("/api/v1/audit-logs")).json()["items"]
    assert {a["action"] for a in audit} >= {
        "source.create",
        "source.update",
        "source.config_update",
    }

    assert (await client.delete(f"/api/v1/sources/{src['id']}")).status_code == 204
    assert (await client.get(f"/api/v1/sources/{src['id']}")).status_code == 404


async def test_invalid_config_and_type_mismatch_rejected(client):
    r = await client.post(
        "/api/v1/sources",
        json={
            "name": "x",
            "source_type": "mock",
            "connector_type": "mock",
            "config": {"page_size": 0},
        },
    )
    assert r.status_code == 422
    r = await client.post(
        "/api/v1/sources", json={"name": "y", "source_type": "rest_api", "connector_type": "mock"}
    )
    assert r.status_code == 422
    r = await client.post(
        "/api/v1/sources", json={"name": "z", "source_type": "mock", "connector_type": "nope"}
    )
    assert r.status_code == 422


async def test_health_check(client):
    ok = await create_source(client, "ok", "mock", "mock", {})
    down = await create_source(client, "down", "mock", "mock", {"fail_on_connect": True})
    assert (await client.post(f"/api/v1/sources/{ok['id']}/health")).json()["ok"] is True
    assert (await client.post(f"/api/v1/sources/{down['id']}/health")).json()["ok"] is False

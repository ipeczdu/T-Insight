"""Minimal in-memory Telegram Bot API used by integration tests (no network)."""

import json

import httpx


class FakeTelegram:
    def __init__(self, token: str):
        self.token = token
        self.updates: list[dict] = []
        self.calls: list[tuple[str, dict]] = []

    def add_message(
        self,
        update_id: int,
        chat_id: int,
        message_id: int,
        text: str,
        kind: str = "message",
        date: int = 1709283600,
        **extra,
    ) -> dict:
        msg = {
            "message_id": message_id,
            "date": date,
            "chat": {"id": chat_id, "type": "supergroup", "title": "Test Group"},
            "from": {"id": 42, "is_bot": False, "username": "tester"},
            "text": text,
            **extra,
        }
        if kind.startswith("edited_"):
            msg["edit_date"] = date + 60
        update = {"update_id": update_id, kind: msg}
        self.updates.append(update)
        return update

    def handle(self, request: httpx.Request) -> httpx.Response:
        prefix = f"/bot{self.token}/"
        if not request.url.path.startswith(prefix):
            return httpx.Response(
                401, json={"ok": False, "error_code": 401, "description": "Unauthorized"}
            )
        method = request.url.path[len(prefix) :]
        params = json.loads(request.content or b"{}")
        self.calls.append((method, params))
        if method == "getMe":
            return httpx.Response(
                200,
                json={
                    "ok": True,
                    "result": {
                        "id": 123,
                        "is_bot": True,
                        "username": "tinsight_test_bot",
                        "can_read_all_group_messages": False,
                    },
                },
            )
        if method == "getWebhookInfo":
            return httpx.Response(
                200, json={"ok": True, "result": {"url": "", "pending_update_count": 0}}
            )
        if method == "getUpdates":
            offset = params.get("offset", 0)
            limit = params.get("limit", 100)
            result = [u for u in self.updates if u["update_id"] >= offset][:limit]
            return httpx.Response(200, json={"ok": True, "result": result})
        return httpx.Response(
            404, json={"ok": False, "error_code": 404, "description": "Not Found"}
        )

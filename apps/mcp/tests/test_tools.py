import asyncio
import json
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

import httpx

from main import create_app
from settings.config import settings

TASK = {"subject": "Физика", "homework": "Лабораторная", "date": "2026-12-18"}


class ToolTests(IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.calls: list[httpx.Request] = []
        self.tokens = {"Bearer first": 1, "Bearer second": 2}
        app = create_app(httpx.MockTransport(self.respond))
        self.lifespan = app.router.lifespan_context(app)
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://localhost:8001",
            headers={"Accept": "application/json, text/event-stream"},
        )

    def respond(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/mcp/verify/":
            token = request.headers["authorization"]
            if token == "Bearer offline":
                raise httpx.ConnectError("unavailable")
            if token not in self.tokens:
                return httpx.Response(401, json={"detail": "invalid"})
            return httpx.Response(200, json={"tg_uid": self.tokens[token]})
        self.assertNotIn("authorization", request.headers)
        self.assertNotIn("x-bot-secret", request.headers)
        self.calls.append(request)
        uid = int(request.url.params["tg_uid"])
        if path in ("/api/user/get/", "/api/user/"):
            return httpx.Response(
                200,
                json={
                    "tg_uid": uid,
                    "id": uid,
                    "group": "221-361",
                    "fio": "Тест",
                    "reminder_enabled": True,
                    "reminder_time": "08:00",
                },
            )
        if path == "/api/schedule/":
            return httpx.Response(200, json={"lessons": []})
        if path == "/api/deadlines/parse/":
            return httpx.Response(200, json=TASK)
        if path == "/api/deadlines/":
            data = {**TASK, "id": 7}
            return httpx.Response(200, json=[data] if request.method == "GET" else data)
        if path == "/api/deadlines/7/":
            return httpx.Response(204)
        return httpx.Response(
            404,
            json={"name": "DEADLINE_NOT_FOUND", "detail": "private backend message"},
        )

    async def rpc(
        self, method: str, params: dict, token: str = "first"
    ) -> httpx.Response:
        return await self.client.post(
            "/mcp",
            headers={"Authorization": f"Bearer {token}"} if token else {},
            json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
        )

    async def call(self, name: str, token: str = "first", **arguments: object) -> dict:
        response = await self.rpc(
            "tools/call", {"name": name, "arguments": arguments}, token
        )
        self.assertEqual(response.status_code, 200)
        return response.json()["result"]

    async def test_protocol(self) -> None:
        async with self.lifespan, self.client:
            response = await self.rpc(
                "initialize",
                {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "test", "version": "1"},
                },
            )
            self.assertEqual(
                response.json()["result"]["serverInfo"]["name"], "Polytech Plan"
            )
            tools = (await self.rpc("tools/list", {})).json()["result"]["tools"]
            self.assertEqual(
                {tool["name"] for tool in tools},
                {
                    "get_schedule",
                    "get_deadlines",
                    "parse_deadline",
                    "create_deadline",
                    "delete_deadline",
                    "get_profile",
                    "update_reminders",
                },
            )
            for tool in tools:
                self.assertNotIn("tg_uid", str(tool["inputSchema"]))
                self.assertNotIn("ctx", tool["inputSchema"]["properties"])

    async def test_auth(self) -> None:
        async with self.lifespan, self.client:
            for token, status in [
                ("", 401),
                ("invalid", 401),
                ("offline", 503),
                ("first", 200),
            ]:
                self.assertEqual(
                    (await self.rpc("tools/list", {}, token)).status_code, status
                )
            self.tokens.clear()
            self.assertEqual((await self.rpc("tools/list", {})).status_code, 401)
            self.assertFalse(self.calls)

    async def test_isolation(self) -> None:
        async with self.lifespan, self.client:
            results = await asyncio.gather(
                self.call("get_profile", tg_uid=42), self.call("get_profile", "second")
            )
            self.assertEqual(
                [r["structuredContent"]["tg_uid"] for r in results], [1, 2]
            )

    async def test_filters_and_reminders(self) -> None:
        async with self.lifespan, self.client:
            for name in ("get_schedule", "get_deadlines"):
                result = await self.call(
                    name,
                    "second",
                    start="2026-12-15",
                    session=True,
                    tg_uid=42,
                    group="221-362",
                )
                self.assertFalse(result["isError"], result)
                params = self.calls[-1].url.params
                self.assertEqual(params["tg_uid"], "2")
                self.assertNotIn("group", params)
                self.assertEqual(params["start"], params["end"])
                self.assertEqual(params["session"], "true")
                self.assertTrue(
                    (await self.call(name, start="2026-12-15", end="2026-12-14"))[
                        "isError"
                    ]
                )
            result = await self.call("update_reminders", enabled=False)
            self.assertFalse(result["isError"], result)
            self.assertEqual(
                json.loads(self.calls[-1].content), {"reminder_enabled": False}
            )

    async def test_writes(self) -> None:
        async with self.lifespan, self.client:
            self.assertTrue(
                (await self.call("create_deadline", request=TASK))["isError"]
            )
            self.assertTrue(
                (await self.call("delete_deadline", deadline_id=7))["isError"]
            )
            self.assertFalse(self.calls)
            self.assertFalse(
                (await self.call("parse_deadline", request={"text": "Физика"}))[
                    "isError"
                ]
            )
            self.assertFalse(
                (await self.call("create_deadline", request=TASK, confirmed=True))[
                    "isError"
                ]
            )
            self.assertFalse(
                (await self.call("delete_deadline", deadline_id=7, confirmed=True))[
                    "isError"
                ]
            )
            self.assertEqual(self.calls[-1].method, "DELETE")
            error = await self.call("delete_deadline", deadline_id=8, confirmed=True)
            self.assertTrue(error["isError"])
            self.assertNotIn("private backend message", str(error))

    async def test_oauth_discovery(self) -> None:
        async with self.lifespan, self.client:
            with patch.object(settings.app, "oauth_issuer", "https://plan.example"):
                response = await self.rpc("tools/list", {}, "")
                self.assertEqual(response.status_code, 401)
                self.assertIn(
                    'resource_metadata="https://plan.example/.well-known/oauth-protected-resource/mcp"',
                    response.headers["www-authenticate"],
                )
                self.assertEqual((await self.rpc("tools/list", {})).status_code, 200)

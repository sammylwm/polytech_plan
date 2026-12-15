from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

import httpx
from aiogram import Bot
from aiogram.types import Message
from pydantic import SecretStr
from shared.api import ApiClient, McpTokenApi

from handlers.mcp import router


class McpCommandTests(IsolatedAsyncioTestCase):
    async def test_private_commands(self) -> None:
        methods: list[str] = []

        def respond(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.headers["x-bot-secret"], "test")
            self.assertEqual(request.url.path, "/api/mcp/")
            self.assertEqual(request.url.params["tg_uid"], "123")
            methods.append(request.method)
            if request.method == "DELETE":
                return httpx.Response(204)
            return httpx.Response(200, json={"token": "example"})

        async with (
            Bot("100:offline") as bot,
            httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http,
        ):
            api = McpTokenApi(
                ApiClient("http://test", http), bot_secret=SecretStr("test")
            )
            with patch.object(Bot, "__call__", new_callable=AsyncMock) as send:
                for kind in ("group", "private"):
                    for command in ("mcp", "mcp_rotate", "mcp_revoke"):
                        message = Message.model_validate(
                            {
                                "message_id": 1,
                                "date": 1,
                                "chat": {
                                    "type": kind,
                                    "id": 123 if kind == "private" else -55,
                                },
                                "from": {
                                    "id": 123,
                                    "is_bot": False,
                                    "first_name": "Тест",
                                },
                                "text": f"/{command}",
                            },
                            context={"bot": bot},
                        )
                        await router.propagate_event(
                            "message", message, bot=bot, mcp_api=api
                        )
                        if kind == "group":
                            send.assert_not_awaited()
                        elif command != "mcp_revoke":
                            self.assertTrue(send.call_args.args[0].protect_content)
                            self.assertIn("example", send.call_args.args[0].text)
            self.assertEqual(methods, ["POST", "PATCH", "DELETE"])

from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

import httpx
from aiogram import Bot
from aiogram.types import CallbackQuery, Message
from pydantic import SecretStr
from shared.api import ApiClient, AppApiError, McpTokenApi
from shared.schemas.mcp import McpConnection

from handlers.mcp import chatgpt_guide, mcp_action, router, terminal_guide


class McpCommandTests(IsolatedAsyncioTestCase):
    async def test_private_commands(self) -> None:
        methods: list[str] = []

        def respond(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.headers["x-bot-secret"], "test")
            if request.url.path == "/api/mcp/connection/":
                self.assertEqual(request.method, "GET")
                return httpx.Response(
                    200,
                    json={"url": "https://plan.example.org/mcp", "oauth_enabled": True},
                )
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

                async def click(message: Message, data: str, uid: int = 123) -> None:
                    callback = CallbackQuery.model_validate(
                        {
                            "id": "1",
                            "from": {"id": uid, "is_bot": False, "first_name": "Тест"},
                            "chat_instance": "test",
                            "message": message,
                            "data": data,
                        },
                        context={"bot": bot},
                    )
                    await router.propagate_event(
                        "callback_query", callback, bot=bot, mcp_api=api
                    )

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
                            continue
                        if command == "mcp":
                            buttons = send.call_args.args[
                                0
                            ].reply_markup.inline_keyboard
                            self.assertEqual(len(buttons), 2)
                            await click(message, buttons[0][0].callback_data)
                            guide = send.call_args.args[0]
                            self.assertIn("DCR", guide.text)
                            self.assertIn("https://plan.example.org/mcp", guide.text)
                            self.assertIsNone(guide.reply_markup)
                            await click(message, buttons[1][0].callback_data)
                            guide = send.call_args.args[0]
                            self.assertIn(
                                "codex mcp add polytech-plan --url https://plan.example.org/mcp",
                                guide.text,
                            )
                            self.assertIn(
                                "--bearer-token-env-var POLYTECH_MCP_TOKEN", guide.text
                            )
                            action = guide.reply_markup.inline_keyboard[0][
                                0
                            ].callback_data
                            await click(message, action, 456)
                            self.assertTrue(send.call_args.args[0].show_alert)
                            self.assertEqual(methods, [])
                            await click(message, action)
                        if command != "mcp_revoke":
                            self.assertTrue(send.call_args.args[0].protect_content)
                            self.assertIn("example", send.call_args.args[0].text)
            self.assertEqual(methods, ["POST", "PATCH", "DELETE"])

    async def test_existing_token(self) -> None:
        callback = AsyncMock()
        callback.message = AsyncMock(spec=Message)
        callback.message.chat = AsyncMock()
        callback.message.answer = AsyncMock()
        callback.message.chat.type = "private"
        callback.message.chat.id = callback.from_user.id = 123
        callback.data = "mcp:token"
        api = AsyncMock()
        api.create.side_effect = AppApiError(409, "exists", "MCP_TOKEN_ALREADY_EXISTS")
        await mcp_action(callback, api)
        api.rotate.assert_not_awaited()
        self.assertIn("/mcp_rotate", callback.message.answer.await_args.args[0])

    def test_no_issuer(self) -> None:
        connection = McpConnection(url=None, oauth_enabled=False)
        self.assertIn("не настроен", chatgpt_guide(connection))
        self.assertIn("Замени MCP_URL", terminal_guide(connection))

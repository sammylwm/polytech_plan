from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from aiogram import Bot
from aiogram.types import CallbackQuery, Message
from shared.api import AppApiError
from shared.schemas.auth import AuthResponse
from shared.schemas.mcp import OAuthDecision, OAuthDecisionResult

from handlers import oauth


class OAuthTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.bot = Bot("100:offline")
        self.addAsyncCleanup(self.bot.session.close)
        self.send = self.enterContext(
            patch.object(Bot, "__call__", new_callable=AsyncMock)
        )
        self.identifier = "a" * 32
        self.sender = {"id": 123, "is_bot": False, "first_name": "Тест"}
        self.message = Message.model_validate(
            {
                "message_id": 1,
                "date": 1,
                "chat": {"type": "private", "id": 123},
                "from": self.sender,
                "text": "/start oauth_" + self.identifier,
            },
            context={"bot": self.bot},
        )

    async def test_login(self) -> None:
        user = AsyncMock()
        await oauth.router.propagate_event(
            "message", self.message, bot=self.bot, user_api=user, auth_api=AsyncMock()
        )
        user.get_user.assert_awaited_once_with(123)
        button = self.send.call_args.args[0].reply_markup.inline_keyboard[0][0]
        self.assertEqual(button.callback_data, "oauth:yes:" + self.identifier)
        client = AsyncMock()
        client.decide_oauth.return_value = OAuthDecisionResult(pin="12345678")
        callback = CallbackQuery.model_validate(
            {
                "id": "1",
                "from": self.sender,
                "chat_instance": "test",
                "message": self.message,
                "data": button.callback_data,
            },
            context={"bot": self.bot},
        )
        await oauth.router.propagate_event(
            "callback_query", callback, bot=self.bot, mcp_api=client
        )
        client.decide_oauth.assert_awaited_once_with(
            123, OAuthDecision(identifier=self.identifier, allow=True)
        )
        self.assertTrue(self.send.call_args_list[-2].args[0].protect_content)
        await oauth.confirm(
            callback.model_copy(
                update={"from_user": callback.from_user.model_copy(update={"id": 456})}
            ),
            client,
        )
        self.assertEqual(client.decide_oauth.await_count, 1)

    async def test_new_user(self) -> None:
        user = AsyncMock()
        user.get_user.side_effect = AppApiError(404, "missing", "USER_NOT_FOUND")
        with patch.object(oauth, "start_web_login", new_callable=AsyncMock) as login:
            await oauth.router.propagate_event(
                "message",
                self.message,
                bot=self.bot,
                user_api=user,
                auth_api=AsyncMock(),
            )
            self.send.assert_not_called()
            await login.await_args.kwargs["on_success"](
                self.message, AuthResponse(fio="Test", group="221-361")
            )
            self.assertIn("ChatGPT", self.send.call_args.args[0].text)

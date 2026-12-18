import unittest
from unittest.mock import AsyncMock, call, patch

from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter
from aiogram.methods import SendMessage
from shared.schemas.admin import BROADCAST, BROADCAST_STATUS, Broadcast

from broadcast import process


class BroadcastTests(unittest.IsolatedAsyncioTestCase):
    async def test_resume_retry_and_skip_blocked(self) -> None:
        bot = AsyncMock()
        redis = AsyncMock()
        job = Broadcast(text="<hello>", recipients=[1, 2, 3], job_id="test")
        redis.hgetall.return_value = {"job_id": "test", "sent": "1", "failed": "0"}
        method = SendMessage(chat_id=2, text=job.text)
        bot.send_message.side_effect = [
            TelegramForbiddenError(method=method, message="blocked"),
            TelegramRetryAfter(method=method, message="slow", retry_after=5),
            None,
        ]
        with patch("broadcast.asyncio.sleep", new_callable=AsyncMock) as sleep:
            await process(redis, bot, job)
        sleep.assert_any_await(5)
        self.assertEqual(
            bot.send_message.await_args_list,
            [call(uid, job.text, parse_mode=None) for uid in (2, 3, 3)],
        )
        redis.hset.assert_awaited_with(
            BROADCAST_STATUS, mapping={"sent": 2, "failed": 1}
        )
        redis.delete.assert_awaited_once_with(BROADCAST)

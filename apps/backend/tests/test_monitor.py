import unittest
from unittest.mock import AsyncMock, patch

import httpx
from pydantic import SecretStr
from shared.schemas.admin import STREAM

from lib.alerts import report
from main import app
from routers.admin import crud
from settings.config import settings


class MonitorTests(unittest.IsolatedAsyncioTestCase):
    async def test_secret_and_input(self) -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="https://test"
        ) as client:
            with (
                patch.object(settings.core.admin, "api_secret", SecretStr("a" * 32)),
                patch.object(crud, "counts", return_value={"users": 3}) as counts,
            ):
                self.assertEqual(
                    (await client.get("/api/admin/counts/")).status_code, 403
                )
                counts.assert_not_called()
                client.headers["X-Admin-Secret"] = "a" * 32
                self.assertEqual(
                    (await client.get("/api/admin/counts/")).json(), {"users": 3}
                )
                self.assertEqual(
                    (await client.get("/api/admin/rows/login_sessions/")).status_code,
                    422,
                )
                self.assertEqual(
                    (await client.post("/api/admin/import/", json={})).status_code, 422
                )
            with patch.object(settings.core.admin, "api_secret", SecretStr("")):
                self.assertEqual(
                    (await client.get("/api/admin/counts/")).status_code, 403
                )

    async def test_report(self) -> None:
        redis = AsyncMock()
        await report(redis, "API", "RuntimeError")
        redis.xadd.assert_awaited_once_with(
            STREAM,
            {"source": "API", "error": "RuntimeError"},
            maxlen=100,
            approximate=False,
        )

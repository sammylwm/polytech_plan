import unittest
from unittest.mock import patch

import httpx
from pydantic import SecretStr

from admin import create_app
from main import app
from settings.config import settings
from settings.core import AdminConfig


class AdminTests(unittest.IsolatedAsyncioTestCase):
    def test_missing_credentials(self) -> None:
        for config in (
            AdminConfig(username="test"),
            AdminConfig(password=SecretStr("test")),
        ):
            with (
                patch.object(settings.core, "admin", config),
                self.assertRaises(ValueError),
            ):
                create_app()

    async def test_api_has_no_admin(self) -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            self.assertEqual((await client.get("/admin/")).status_code, 404)

    async def test_login_and_logout(self) -> None:
        data = {"username": "тест", "password": "тестовый пароль"}
        with patch.object(settings.core, "admin", AdminConfig.model_validate(data)):
            panel = create_app()
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=panel), base_url="https://test"
        ) as client:
            for path in ("/docs", "/openapi.json", "/api/user/"):
                self.assertEqual((await client.get(path)).status_code, 404)
            for path in ("/admin/", "/admin/user/list"):
                response = await client.get(path)
                self.assertEqual(response.status_code, 302)
                self.assertEqual(
                    response.headers["location"], "https://test/admin/login"
                )
            for field in data:
                response = await client.post(
                    "/admin/login", data={**data, field: "wrong"}
                )
                self.assertEqual(response.status_code, 400)
                self.assertEqual((await client.get("/admin/")).status_code, 302)
            response = await client.post("/admin/login", data=data)
            self.assertEqual(response.status_code, 302)
            cookie = response.headers["set-cookie"].lower()
            for flag in ("httponly", "secure", "samesite=strict"):
                self.assertIn(flag, cookie)
            self.assertEqual((await client.get("/admin/")).status_code, 200)
            await client.get("/admin/logout")
            self.assertEqual((await client.get("/admin/")).status_code, 302)

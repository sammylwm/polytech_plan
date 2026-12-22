import unittest
from unittest.mock import patch

import httpx
from pydantic import SecretStr

from core.models import User, db_helper
from main import app
from settings.config import settings


class PostgresTests(unittest.IsolatedAsyncioTestCase):
    async def test_roundtrip(self) -> None:
        self.assertEqual(db_helper.engine.url.database, "monitor_test")
        self.assertEqual(db_helper.engine.url.host, "db")
        self.addAsyncCleanup(db_helper.dispose)
        with patch.object(settings.core.admin, "api_secret", SecretStr("x" * 32)):
            await self.check_transfers()

    async def check_transfers(self) -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="https://test"
        ) as client:
            assert (await client.get("/api/admin/counts/")).status_code == 403
            assert (await client.get("/api/admin/export/all/")).status_code == 403
            client.headers["X-Admin-Secret"] = "x" * 32
            u = {
                "id": 42,
                "group": "123-456",
                "tg_uid": 42,
                "fio": "Гость",
                "is_guest": True,
                "reminder_time": "08:00:00",
                "reminder_enabled": True,
            }
            for table, row in {
                "users": u,
                "deadlines": {
                    "id": 42,
                    "group": "123-456",
                    "subject": "Тест",
                    "date": "2026-01-01",
                    "description": "Test",
                    "session": False,
                    "teacher_id": None,
                    "attachments": ["abc"],
                },
                "week_schedules": {
                    "id": 42,
                    "kind": "student",
                    "owner": "123-456",
                    "week_start": "2026-01-05",
                    "lessons": [],
                    "updated_at": "2026-01-01T00:00:00Z",
                },
                "owner_subjects": {
                    "id": 42,
                    "owner": "123-456",
                    "subjects": {"student": ["Тест"]},
                    "updated_at": "2026-01-01T00:00:00Z",
                },
            }.items():
                data = {"table": table, "rows": [row], "version": 1}
                r = await client.post("/api/admin/import/", json=data)
                assert r.status_code == 200, r.text
                self.assertEqual(
                    (await client.get(f"/api/admin/export/{table}/")).json(), data
                )
                assert (await client.get(f"/api/admin/rows/{table}/?q=123-456")).json()[
                    "rows"
                ] == [row]

            backup = (await client.get("/api/admin/export/all/")).json()
            tables = {item["table"]: item for item in backup["tables"]}
            self.assertEqual(
                set(tables), {"users", "deadlines", "owner_subjects", "week_schedules"}
            )
            for table, item in tables.items():
                self.assertEqual(
                    (await client.get(f"/api/admin/export/{table}/")).json(), item
                )
            tables["deadlines"]["rows"][0]["id"] = 142
            for table in ("users", "owner_subjects"):
                tables[table]["rows"] = []
            result = await client.post("/api/admin/import/", json=backup)
            self.assertEqual(result.status_code, 409)
            self.assertEqual(
                (await client.get("/api/admin/counts/")).json()["deadlines"], 1
            )
            tables["week_schedules"]["rows"] = []
            result = await client.post("/api/admin/import/", json=backup)
            self.assertEqual(result.json(), {"added": 1})
            self.assertEqual(
                (await client.get("/api/admin/counts/")).json()["deadlines"], 2
            )

            r = await client.post(
                "/api/admin/import/",
                json={
                    "table": "users",
                    "version": 1,
                    "rows": [dict(u, id=99, tg_uid=99), u],
                },
            )
            assert r.status_code == 409
            assert (await client.get("/api/admin/counts/")).json()["users"] == 1
            async with db_helper.session_factory() as session:
                user = User(group="123-456", tg_uid=43, fio="Тест")
                session.add(user)
                await session.commit()
                assert user.id > 42
                self.assertIs(user.is_guest, False)
            self.assertEqual(
                (await client.get("/api/admin/audience/")).json(),
                {"recipients": [42, 43]},
            )

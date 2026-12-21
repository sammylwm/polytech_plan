import json
import unittest
from datetime import date
from unittest.mock import AsyncMock, patch

import httpx
from sqlalchemy import and_, delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.models import Deadline, User, db_helper
from lib.deps import get_user
from main import app
from routers.deadlines import crud

TASK = {"subject": "Физика", "date": "2026-12-18", "homework": "Сдать отчёт"}


class TeacherDeadlines(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.db = AsyncMock(spec=AsyncSession)
        self.user = User(group="12345")

        async def session() -> AsyncSession:
            return self.db

        async def user() -> User:
            return self.user

        self.enterContext(
            patch.dict(
                app.dependency_overrides,
                {
                    db_helper.session_getter: session,
                    get_user: user,
                },
            )
        )
        self.client = await self.enterAsyncContext(
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test/api/deadlines/",
            )
        )
        self.subjects = self.enterContext(
            patch.object(crud, "get_subjects", return_value=["Физика"])
        )
        self.schedule = self.enterContext(
            patch.object(crud, "_nearest_lessons", return_value={})
        )
        self.ai = self.enterContext(
            patch.object(
                crud, "complete_json", return_value=json.dumps({**TASK, "subject": 0})
            )
        )

    async def test_guest_deadlines(self) -> None:
        self.user.group = "221-361"
        self.user.is_guest = True
        self.db.scalars.return_value = []
        dates = {"start": TASK["date"], "end": TASK["date"]}
        for flag in (True, False):
            result = await self.client.get("", params={**dates, "session": flag})
            self.assertEqual(result.status_code, 200)
        for response in (
            await self.client.get("", params={**dates, "deletable_only": True}),
            await self.client.post("parse/", json={"text": "Физика"}),
            await self.client.post("", json=TASK),
            await self.client.post("", json={**TASK, "session": True}),
            await self.client.delete("1/"),
        ):
            self.assertEqual(response.status_code, 403)
            self.assertEqual(response.json()["name"], "GUEST_FORBIDDEN")
        self.ai.assert_not_awaited()
        self.db.commit.assert_not_awaited()

    async def test_session(self) -> None:
        self.user.group = "221-361"
        response = await self.client.post(
            "parse/", json={"text": "Физика, отчёт", "session": True}
        )
        self.assertTrue(response.json()["session"])
        self.subjects.assert_awaited_once_with(self.db, "221-361", session=True)
        self.assertTrue(self.schedule.await_args.kwargs["session"])
        self.db.add.side_effect = lambda row: setattr(row, "id", 1)
        saved = await self.client.post("", json=response.json())
        self.assertEqual(saved.status_code, 201)
        self.assertTrue(saved.json()["session"])
        self.assertTrue(self.db.add.call_args.args[0].session)
        self.db.scalars.return_value = []
        day = date.fromisoformat(TASK["date"])
        for flag in (True, False):
            result = await self.client.get(
                "", params={"session": flag, "start": TASK["date"], "end": TASK["date"]}
            )
            self.assertEqual(result.status_code, 200)
            predicate = self.db.scalars.await_args.args[0].whereclause
            expected = and_(
                Deadline.group == "221-361",
                Deadline.session.is_(flag),
                Deadline.date.between(day, day),
            )
            self.assertTrue(predicate.compare(expected))

    async def test_teacher_session_subject(self) -> None:
        self.subjects.side_effect = [["Физика"], ["Алгебра"]]
        response = await self.client.post(
            "", json={**TASK, "session": True, "group": "221-361"}
        )
        self.assertEqual(response.json()["name"], "SUBJECT_NOT_FOUND")
        self.db.add.assert_not_called()

    async def test_teacher(self) -> None:
        response = await self.client.post(
            "parse/", json={"text": "Физика, 221-3610, сдать отчёт"}
        )
        self.assertEqual(response.json(), {**TASK, "group": "221-3610"})
        self.assertEqual(self.schedule.await_args.args[1], "221-3610")
        self.assertNotIn("221-3610", self.ai.await_args.args[1])
        self.db.add.side_effect = lambda row: setattr(row, "id", 1)
        body = {**response.json(), "attachments": ["photo:pic"]}
        saved = await self.client.post("", json=body)
        self.assertEqual(saved.status_code, 201)
        self.assertEqual(saved.json(), {**body, "id": 1})
        self.db.add.assert_called_once()
        row = self.db.add.call_args.args[0]
        self.assertEqual((row.group, row.teacher_id), ("221-3610", "12345"))
        self.db.scalars.return_value = [row]
        for owner in ("12345", "221-3610"):
            self.user.group = owner
            result = await self.client.get(
                "", params={"start": TASK["date"], "end": TASK["date"]}
            )
            self.assertEqual(result.json(), [saved.json()])
            statement = self.db.scalars.await_args.args[0]
            visible = Deadline.group == owner
            if owner == "12345":
                visible = visible | (Deadline.teacher_id == owner)
            expected = and_(visible, Deadline.date.between(row.date, row.date))
            self.assertTrue(statement.whereclause.compare(expected))

    async def test_teacher_requires_one_group(self) -> None:
        for text in (
            "физика",
            "221-36 физика",
            "221-36100 физика",
            "221-361 и 221-362 физика",
        ):
            response = await self.client.post("parse/", json={"text": text})
            self.assertEqual(response.status_code, 422)
            self.assertEqual(response.json()["name"], "DEADLINE_GROUP_REQUIRED")
        response = await self.client.post("", json=TASK)
        self.assertEqual(response.json()["name"], "DEADLINE_GROUP_REQUIRED")
        response = await self.client.post("", json={**TASK, "group": "12345"})
        self.assertEqual(response.status_code, 422)
        self.ai.assert_not_awaited()
        self.db.add.assert_not_called()

    async def test_student_uses_profile(self) -> None:
        self.user.group = "221-361"
        response = await self.client.post(
            "parse/", json={"text": "Физика, сдать отчёт"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json().get("group"))
        self.db.add.side_effect = lambda row: setattr(row, "id", 2)
        response = await self.client.post("", json=TASK)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["group"], "221-361")
        row = self.db.add.call_args.args[0]
        self.assertEqual(row.group, "221-361")
        self.assertIsNone(row.teacher_id)

    async def test_delete_permissions(self) -> None:
        for owner in ("12345", "221-361"):
            self.user.group = owner
            self.db.scalars.return_value = []
            result = await self.client.get(
                "",
                params={
                    "deletable_only": "true",
                    "start": "2026-01-01",
                    "end": "2026-01-01",
                },
            )
            self.assertEqual(result.status_code, 200)
            visible = self.db.scalars.await_args.args[0].whereclause
            self.db.scalar.return_value = 7
            result = await self.client.delete("7/")
            self.assertEqual(result.status_code, 204)
            allowed = Deadline.group == owner
            if owner == "12345":
                allowed = allowed | (Deadline.teacher_id == owner)
            else:
                allowed = allowed & Deadline.teacher_id.is_(None)
            predicate = self.db.scalar.await_args.args[0].whereclause
            expected_delete = delete(Deadline).where(Deadline.id == 7, allowed)
            self.assertTrue(predicate.compare(expected_delete.whereclause))
            day = date(2026, 1, 1)
            expected_list = select(Deadline).where(
                allowed, Deadline.date.between(day, day)
            )
            self.assertTrue(visible.compare(expected_list.whereclause))
        self.db.commit.reset_mock()
        self.db.scalar.return_value = None
        result = await self.client.delete("7/")
        self.assertEqual(result.status_code, 404)
        self.assertEqual(result.json()["name"], "DEADLINE_NOT_FOUND")
        self.db.commit.assert_not_awaited()

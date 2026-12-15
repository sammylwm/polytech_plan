from unittest import IsolatedAsyncioTestCase
from unittest.mock import create_autospec, patch

from asyncpg.exceptions import UniqueViolationError
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from core.models import User, db_helper
from lib.token import token_hash
from main import app
from settings.config import settings


def duplicate(constraint: str) -> IntegrityError:
    error = UniqueViolationError()
    error.constraint_name = constraint
    return IntegrityError(None, None, error)


class McpTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.db = create_autospec(AsyncSession, instance=True)
        self.db.scalar.return_value = User(id=42, tg_uid=123)
        self.enterContext(
            patch.dict(
                app.dependency_overrides, {db_helper.session_getter: lambda: self.db}
            )
        )
        self.enterContext(
            patch.object(settings.core.auth, "bot_secret", SecretStr("test"))
        )
        self.client = await self.enterAsyncContext(
            AsyncClient(
                transport=ASGITransport(app=app),
                base_url="http://test",
                headers={"X-Bot-Secret": "test"},
            )
        )
        self.url = "/api/mcp/?tg_uid=123"

    async def test_create(self) -> None:
        response = await self.client.post(self.url)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(set(response.json()), {"token"})
        row = self.db.add.call_args.args[0]
        self.assertEqual(row.user_id, 42)
        self.assertEqual(row.token_hash, token_hash(response.json()["token"]))
        self.db.commit.assert_awaited_once()

    async def test_duplicate_user(self) -> None:
        self.db.commit.side_effect = duplicate("uq_mcp_tokens_user_id")
        response = await self.client.post(self.url)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["name"], "MCP_TOKEN_ALREADY_EXISTS")
        self.db.rollback.assert_awaited_once()

    async def test_duplicate_hash_propagates(self) -> None:
        error = duplicate("mcp_tokens_token_hash_key")
        self.db.commit.side_effect = error
        with self.assertRaises(IntegrityError) as caught:
            await self.client.post(self.url)
        self.assertIs(caught.exception, error)
        self.db.rollback.assert_awaited_once()

    async def test_missing_secret(self) -> None:
        self.client.headers.clear()
        for method in ("POST", "PATCH", "DELETE"):
            with self.subTest(method=method):
                response = await self.client.request(method, self.url)
                self.assertEqual(response.status_code, 403)
                self.db.scalar.assert_not_awaited()

    async def test_unknown_user(self) -> None:
        self.db.scalar.return_value = None
        for method in ("POST", "PATCH", "DELETE"):
            with self.subTest(method=method):
                response = await self.client.request(method, self.url)
                self.assertEqual(response.status_code, 404)
                self.db.add.assert_not_called()
                self.assertEqual(response.json()["name"], "USER_NOT_FOUND")
                self.db.commit.assert_not_awaited()

    async def test_update(self) -> None:
        self.db.scalar.side_effect = [User(id=42), 1]
        response = await self.client.patch(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(set(response.json()), {"token"})
        statement = self.db.scalar.await_args.args[0]
        self.assertTrue(statement.is_update)
        params = statement.compile().params
        self.assertEqual(params["token_hash"], token_hash(response.json()["token"]))
        self.assertEqual(params["user_id_1"], 42)
        self.db.commit.assert_awaited_once()

    async def test_delete(self) -> None:
        self.db.scalar.side_effect = [User(id=42), 1]
        response = await self.client.delete(self.url)
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.content, b"")
        statement = self.db.scalar.await_args.args[0]
        self.assertTrue(statement.is_delete)
        self.assertEqual(statement.compile().params["user_id_1"], 42)
        self.db.commit.assert_awaited_once()

    async def test_missing_token(self) -> None:
        for method in ("PATCH", "DELETE"):
            with self.subTest(method=method):
                self.db.scalar.side_effect = [User(id=42), None]
                response = await self.client.request(method, self.url)
                self.assertEqual(response.status_code, 404)
                self.assertEqual(response.json()["name"], "MCP_TOKEN_NOT_FOUND")
                self.db.commit.assert_not_awaited()

    async def test_verify(self) -> None:
        self.client.headers.clear()
        self.db.scalar.return_value = 123
        response = await self.client.post(
            "/api/mcp/verify/?tg_uid=42", headers={"Authorization": "Bearer example"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"tg_uid": 123})
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(
            list(self.db.scalar.await_args.args[0].compile().params.values()),
            [token_hash("example")],
        )

    async def test_invalid_token(self) -> None:
        self.db.scalar.return_value = None
        for header in ("", "Basic example", "Bearer revoked"):
            response = await self.client.post(
                "/api/mcp/verify/", headers={"Authorization": header}
            )
            self.assertEqual(response.status_code, 401)
            self.assertEqual(response.headers["www-authenticate"], "Bearer")
        self.db.scalar.assert_awaited_once()

    async def test_connection(self) -> None:
        with patch.multiple(
            settings.core.oauth,
            issuer="https://plan.example.org",
            bot_username="ExampleBot",
            client_secret=SecretStr("x" * 64),
        ):
            response = await self.client.get("/api/mcp/connection/")
            self.assertEqual(
                response.json(),
                {"url": "https://plan.example.org/mcp", "oauth_enabled": True},
            )
        with patch.object(settings.core.oauth, "issuer", ""):
            response = await self.client.get("/api/mcp/connection/")
            self.assertEqual(response.json(), {"url": None, "oauth_enabled": False})
        self.client.headers.clear()
        self.assertEqual(
            (await self.client.get("/api/mcp/connection/")).status_code, 403
        )
        self.db.scalar.assert_not_awaited()

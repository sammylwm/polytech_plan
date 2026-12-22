import asyncio
import json
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, create_autospec, patch
from urllib.parse import parse_qs, urlsplit

from bs4 import BeautifulSoup
from httpx import ASGITransport, AsyncClient, Response
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from core.models import User, db_helper
from lib.token import token_hash
from main import app
from routers.oauth.crud import CLIENT, config
from settings.config import settings

ISSUER = "https://plan.example.org"
SECRET = "x" * 64
VERIFIER = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
CHALLENGE = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
BOT = {"X-Bot-Secret": "test"}


class OAuthTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.db = create_autospec(AsyncSession, instance=True)
        self.db.scalar.side_effect = lambda stmt: (
            User(id=42, tg_uid=123)
            if stmt.column_descriptions[0]["expr"] is User
            else self.db.scalar.return_value
        )
        self.db.scalar.return_value = 123
        self.enterContext(
            patch.dict(
                app.dependency_overrides, {db_helper.session_getter: lambda: self.db}
            )
        )
        self.enterContext(
            patch.multiple(
                config,
                issuer=ISSUER,
                client_secret=SecretStr(SECRET),
                bot_username="ExampleBot",
                redirect_uri="https://chatgpt.com/connector_platform_oauth_redirect",
            )
        )
        self.enterContext(
            patch.object(settings.core.auth, "bot_secret", SecretStr("test"))
        )
        self.data: dict[str, str] = {}
        self.redis = AsyncMock()
        self.redis.set.side_effect = self.put
        self.redis.get.side_effect = self.data.get
        self.redis.getdel.side_effect = lambda key: self.data.pop(key, None)
        self.redis.incr.side_effect = self.incr
        self.redis.delete.side_effect = self.delete
        self.enterContext(patch.object(app.state, "redis", self.redis, create=True))
        self.client = await self.enterAsyncContext(
            AsyncClient(transport=ASGITransport(app=app), base_url=ISSUER)
        )
        self.params = {
            "client_id": CLIENT,
            "redirect_uri": config.redirect_uri,
            "response_type": "code",
            "resource": ISSUER + "/mcp",
            "scope": "mcp offline_access",
            "state": "test+&state",
            "code_challenge": CHALLENGE,
            "code_challenge_method": "S256",
        }

    def put(self, key: str, value: str, *, ex: int, nx: bool = False) -> bool:
        self.assertGreater(ex, 0)
        if nx and key in self.data:
            return False
        self.data[key] = value
        return True

    def incr(self, key: str) -> int:
        value = int(self.data.get(key, "0")) + 1
        self.data[key] = str(value)
        return value

    def delete(self, *keys: str) -> None:
        for key in keys:
            self.data.pop(key, None)

    async def begin(self) -> tuple[str, str]:
        result = await self.client.get("/oauth/authorize", params=self.params)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.headers["cache-control"], "no-store")
        page = BeautifulSoup(result.text, "html.parser")
        proof = str(page.select_one("[name=proof]")["value"])
        link = str(page.select_one("a")["href"])
        self.assertTrue(link.startswith("https://t.me/ExampleBot?start=oauth_"))
        self.assertNotIn(proof, link)
        return proof, link.split("oauth_")[1]

    async def decision(self, identifier: str, allow: bool = True) -> Response:
        return await self.client.post(
            "/api/mcp/oauth/decision/?tg_uid=123",
            headers=BOT,
            json={"identifier": identifier, "allow": allow},
        )

    async def approved(self) -> dict[str, str]:
        proof, identifier = await self.begin()
        response = await self.decision(identifier)
        self.assertEqual(response.status_code, 200)
        self.assertEqual((await self.decision(identifier)).status_code, 400)
        form = {"proof": proof, "pin": response.json()["pin"]}
        denied = await self.client.post(
            "/oauth/complete", data=form, headers={"Origin": "https://other.example"}
        )
        self.assertEqual(denied.status_code, 400)
        result = await self.client.post(
            "/oauth/complete", data=form, headers={"Origin": ISSUER}
        )
        self.assertEqual(result.status_code, 303)
        self.assertEqual(
            (await self.client.post("/oauth/complete", data=form)).status_code, 400
        )
        redirect = urlsplit(result.headers["location"])
        self.assertEqual(redirect.hostname, "chatgpt.com")
        query = parse_qs(redirect.query)
        self.assertEqual(query["state"], [self.params["state"]])
        self.assertEqual(query["iss"], [ISSUER])
        return {
            "grant_type": "authorization_code",
            "code": query["code"][0],
            "code_verifier": VERIFIER,
            "redirect_uri": config.redirect_uri,
            "resource": ISSUER + "/mcp",
        }

    async def exchange(self, form: dict[str, str]) -> Response:
        return await self.client.post("/oauth/token", data=form, auth=(CLIENT, SECRET))

    async def test_flow(self) -> None:
        form = await self.approved()
        self.assertEqual(
            (await self.client.post("/oauth/token", data=form)).status_code, 401
        )
        first, second = await asyncio.gather(self.exchange(form), self.exchange(form))
        self.assertEqual(sorted([first.status_code, second.status_code]), [200, 400])
        tokens = (first if first.status_code == 200 else second).json()
        self.assertEqual(tokens["expires_in"], 900)
        self.assertNotIn(tokens["access_token"], str(self.data))
        self.assertNotIn(tokens["refresh_token"], str(self.data))
        self.db.scalar.return_value = 123
        headers = {"Authorization": "Bearer " + tokens["access_token"]}
        verify = await self.client.post("/api/mcp/verify/", headers=headers)
        self.assertEqual(verify.json(), {"tg_uid": 123})
        refresh = {
            "grant_type": "refresh_token",
            "refresh_token": tokens["refresh_token"],
        }
        result = await self.client.post(
            "/oauth/token",
            data={**refresh, "client_id": CLIENT, "client_secret": SECRET},
        )
        self.assertEqual(result.status_code, 200)
        self.assertNotEqual(result.json()["refresh_token"], refresh["refresh_token"])
        self.assertEqual((await self.exchange(refresh)).status_code, 400)
        revoked = await self.client.delete("/api/mcp/oauth/?tg_uid=123", headers=BOT)
        self.assertEqual(revoked.status_code, 204)
        self.assertEqual(
            (await self.client.post("/api/mcp/verify/", headers=headers)).status_code,
            401,
        )
        refresh["refresh_token"] = result.json()["refresh_token"]
        self.assertEqual((await self.exchange(refresh)).status_code, 400)

    async def test_identity_change(self) -> None:
        for uid, reason in [(None, "USER_NOT_FOUND"), (456, "USER_MISMATCH")]:
            self.db.scalar.return_value = 123
            form = await self.approved()
            with self.assertLogs("uvicorn.error.oauth", level="INFO") as logs:
                tokens = (await self.exchange(form)).json()
                token = tokens["access_token"]
                self.db.scalar.return_value = uid
                response = await self.client.post(
                    "/api/mcp/verify/", headers={"Authorization": "Bearer " + token}
                )
                self.assertEqual(response.status_code, 401)
                result = await self.exchange(
                    {
                        "grant_type": "refresh_token",
                        "refresh_token": tokens["refresh_token"],
                    }
                )
                self.assertEqual(result.status_code, 400)
                self.assertEqual(result.json()["error"], "invalid_grant")
            output = " ".join(logs.output)
            self.assertIn(reason, output)
            self.assertEqual(output.count(token_hash(token)[:12]), 2)
            self.assertNotIn(token, output)
            self.assertNotIn(tokens["refresh_token"], output)

    async def test_unbound_grant(self) -> None:
        tokens = (await self.exchange(await self.approved())).json()
        token = tokens["access_token"]
        key = "oauth:access:" + token_hash(token)
        grant = json.loads(self.data[key])
        del grant["tg_uid"]
        self.data[key] = json.dumps(grant)
        with self.assertLogs("uvicorn.error.oauth") as logs:
            response = await self.client.post(
                "/api/mcp/verify/", headers={"Authorization": "Bearer " + token}
            )
        self.assertEqual(response.status_code, 401)
        self.assertIn("REAUTH_REQUIRED", logs.output[0])

    async def test_metadata(self) -> None:
        response = await self.client.get("/.well-known/oauth-protected-resource/mcp")
        self.assertEqual(response.json()["resource"], ISSUER + "/mcp")
        metadata = await self.client.get("/.well-known/oauth-authorization-server")
        self.assertEqual(metadata.json()["code_challenge_methods_supported"], ["S256"])
        with patch.object(config, "client_secret", SecretStr("")):
            self.assertEqual(
                (
                    await self.client.get("/oauth/authorize", params=self.params)
                ).status_code,
                503,
            )

    async def test_binding(self) -> None:
        for field in (
            "client_id",
            "redirect_uri",
            "code_challenge_method",
            "resource",
            "scope",
            "state",
        ):
            params = {**self.params, field: "" if field == "state" else "invalid"}
            result = await self.client.get("/oauth/authorize", params=params)
            self.assertEqual(result.status_code, 400)
            self.assertNotIn("location", result.headers)
        form = await self.approved()
        for field in ("resource", "redirect_uri", "code_verifier"):
            result = await self.exchange({**form, field: "x" * 43})
            self.assertEqual(result.status_code, 400)

    async def test_pin_and_cancel(self) -> None:
        proof, identifier = await self.begin()
        response = await self.client.post(
            "/api/mcp/oauth/decision/?tg_uid=123",
            json={"identifier": identifier, "allow": True},
        )
        self.assertEqual(response.status_code, 403)
        pin = (await self.decision(identifier)).json()["pin"]
        for _ in range(5):
            result = await self.client.post(
                "/oauth/complete", data={"proof": proof, "pin": "wrong"}
            )
            self.assertNotIn("location", result.headers)
        result = await self.client.post(
            "/oauth/complete", data={"proof": proof, "pin": pin}
        )
        self.assertEqual(result.status_code, 400)
        self.assertIn("Запрос больше не действует", result.text)
        proof, identifier = await self.begin()
        result = await self.client.post(
            "/oauth/complete", data={"proof": proof, "cancel": "yes"}
        )
        self.assertIn("error=access_denied", result.headers["location"])
        self.assertEqual((await self.decision(identifier)).status_code, 400)
        proof, identifier = await self.begin()
        self.assertEqual((await self.decision(identifier, False)).status_code, 200)
        self.assertEqual((await self.decision(identifier)).status_code, 400)

    async def register(self, method: str = "none") -> dict[str, str]:
        result = await self.client.post(
            "/oauth/register",
            json={
                "redirect_uris": [config.redirect_uri],
                "grant_types": ["authorization_code", "refresh_token"],
                "response_types": ["code"],
                "token_endpoint_auth_method": method,
                "client_name": "ChatGPT",
            },
        )
        self.assertEqual(result.status_code, 201)
        self.assertEqual(result.headers["cache-control"], "no-store")
        self.assertNotIn(SECRET, result.text)
        return result.json()

    async def test_dynamic_public_client(self) -> None:
        metadata = (
            await self.client.get("/.well-known/oauth-authorization-server")
        ).json()
        self.assertEqual(metadata["registration_endpoint"], ISSUER + "/oauth/register")
        self.assertIn("none", metadata["token_endpoint_auth_methods_supported"])
        first = await self.register()
        second = await self.register()
        self.assertNotIn("client_secret", first)
        self.assertNotEqual(first["client_id"], second["client_id"])
        self.params["client_id"] = first["client_id"]
        form = await self.approved()
        for other in (second["client_id"], "unknown"):
            result = await self.client.post(
                "/oauth/token", data={**form, "client_id": other}
            )
            self.assertIn(result.status_code, [400, 401])
        self.assertEqual((await self.exchange(form)).status_code, 400)
        result = await self.client.post(
            "/oauth/token", data={**form, "client_id": first["client_id"]}
        )
        self.assertEqual(result.status_code, 200)
        refresh = {
            "grant_type": "refresh_token",
            "refresh_token": result.json()["refresh_token"],
        }
        self.assertEqual(
            (
                await self.client.post(
                    "/oauth/token", data={**refresh, "client_id": second["client_id"]}
                )
            ).status_code,
            400,
        )
        refresh["client_id"] = first["client_id"]
        updated = await self.client.post("/oauth/token", data=refresh)
        self.assertEqual(updated.status_code, 200)
        self.assertNotEqual(updated.json()["refresh_token"], refresh["refresh_token"])
        self.assertEqual(
            (await self.client.post("/oauth/token", data=refresh)).status_code, 400
        )

    async def test_dynamic_confidential_clients(self) -> None:
        for method in ("client_secret_post", "client_secret_basic"):
            client = await self.register(method)
            name, secret = client["client_id"], client["client_secret"]
            self.assertNotIn(secret, str(self.data))
            self.params["client_id"] = name
            form = await self.approved()
            self.assertEqual(
                (
                    await self.client.post(
                        "/oauth/token", data={**form, "client_id": name}
                    )
                ).status_code,
                401,
            )
            self.assertEqual(
                (
                    await self.client.post(
                        "/oauth/token", data=form, auth=(name, SECRET)
                    )
                ).status_code,
                401,
            )
            post = {**form, "client_id": name, "client_secret": secret}
            if method == "client_secret_post":
                self.assertEqual(
                    (
                        await self.client.post(
                            "/oauth/token", data=form, auth=(name, secret)
                        )
                    ).status_code,
                    401,
                )
                result = await self.client.post("/oauth/token", data=post)
            else:
                self.assertEqual(
                    (await self.client.post("/oauth/token", data=post)).status_code, 401
                )
                result = await self.client.post(
                    "/oauth/token", data=form, auth=(name, secret)
                )
            self.assertEqual(result.status_code, 200)

    async def test_registration_validation(self) -> None:
        valid = {"redirect_uris": [config.redirect_uri]}
        for fields in (
            {"redirect_uris": []},
            {"redirect_uris": [config.redirect_uri, "https://other.example"]},
            {"redirect_uris": [config.redirect_uri + "?next=test"]},
            {"scope": "mcp admin"},
            {"grant_types": ["password"]},
            {"response_types": ["token"]},
            {"token_endpoint_auth_method": "other"},
        ):
            result = await self.client.post("/oauth/register", json={**valid, **fields})
            self.assertEqual(result.status_code, 400)
            self.assertNotIn("client_id", result.json())
        self.assertEqual(
            (
                await self.client.post(
                    "/oauth/register", json={**valid, "ignored": "x" * 17000}
                )
            ).status_code,
            400,
        )
        result = await self.client.post("/oauth/register", json=valid)
        self.assertEqual(result.status_code, 201)
        self.assertEqual(
            result.json()["token_endpoint_auth_method"], "client_secret_basic"
        )
        self.params["client_id"] = result.json()["client_id"]
        self.assertEqual(
            (await self.client.get("/oauth/authorize", params=self.params)).json()[
                "error"
            ],
            "invalid_scope",
        )
        self.params["scope"] = "mcp"
        self.params["redirect_uri"] = "https://other.example"
        self.assertEqual(
            (await self.client.get("/oauth/authorize", params=self.params)).status_code,
            400,
        )

    async def test_public_pkce(self) -> None:
        self.params["client_id"] = (await self.register())["client_id"]
        form = await self.approved()
        form["client_id"] = self.params["client_id"]
        invalid = await self.client.post(
            "/oauth/token", data={**form, "code_verifier": "x" * 43}
        )
        self.assertEqual(invalid.json()["error"], "invalid_grant")
        results = await asyncio.gather(
            *(self.client.post("/oauth/token", data=form) for _ in range(2))
        )
        self.assertEqual(sorted(r.status_code for r in results), [200, 400])

    async def test_registration_limit(self) -> None:
        with patch("routers.oauth.registration.time") as clock:
            clock.time.return_value = 600
            for _ in range(60):
                await self.register()
            limited = await self.client.post(
                "/oauth/register", json={"redirect_uris": [config.redirect_uri]}
            )
            self.assertEqual(limited.status_code, 429)
            clock.time.return_value = 660
            await self.register()

import hmac
import re
import time
from typing import Literal

from pydantic import BaseModel, Field
from redis.asyncio import Redis

from lib.token import generate_token, token_hash
from settings.config import settings

CLIENT = "polytech-chatgpt"
SCOPE = "mcp"
OFFLINE = "offline_access"
CLIENT_TTL = 180 * 86400
AUTH_METHODS = ("client_secret_basic", "client_secret_post", "none")
config = settings.core.oauth


class OAuthError(Exception):
    def __init__(self, error: str, status: int = 400) -> None:
        self.error = error
        self.status = status
        super().__init__(error)


class Registration(BaseModel):
    redirect_uris: list[str]
    token_endpoint_auth_method: Literal[
        "client_secret_basic", "client_secret_post", "none"
    ] = "client_secret_basic"
    grant_types: list[Literal["authorization_code", "refresh_token"]] = Field(
        default_factory=lambda: ["authorization_code"]
    )
    response_types: list[str] = Field(default_factory=lambda: ["code"])
    scope: str = "mcp offline_access"
    client_name: str | None = Field(default=None, max_length=256)


class RegisteredClient(BaseModel):
    issuer: str
    redirect_uri: str
    method: str
    secret_hash: str | None
    scope: str


async def register(redis: Redis, data: Registration) -> dict[str, object]:
    if data.redirect_uris != [config.redirect_uri]:
        raise OAuthError("invalid_redirect_uri")
    if (
        data.response_types != ["code"]
        or "authorization_code" not in data.grant_types
        or len(set(data.grant_types)) != len(data.grant_types)
    ):
        raise OAuthError("invalid_client_metadata")
    scopes = set(data.scope.split())
    if SCOPE not in scopes or scopes - {SCOPE, OFFLINE}:
        raise OAuthError("invalid_client_metadata")
    if "refresh_token" not in data.grant_types:
        scopes.discard(OFFLINE)
    now = int(time.time())
    bucket = f"oauth:dcr:rate:{now // 60}"
    count = await redis.incr(bucket)
    if count == 1:
        await redis.expire(bucket, 120)
    if count > 60:
        raise OAuthError("temporarily_unavailable", 429)
    client_id = "dcr_" + generate_token()
    secret = None if data.token_endpoint_auth_method == "none" else generate_token()
    client = RegisteredClient(
        issuer=config.issuer,
        redirect_uri=config.redirect_uri,
        method=data.token_endpoint_auth_method,
        secret_hash=token_hash(secret) if secret else None,
        scope=" ".join(sorted(scopes)),
    )
    await redis.set(
        "oauth:client:" + client_id, client.model_dump_json(), ex=CLIENT_TTL
    )
    result = data.model_dump(exclude_none=True)
    result.update(client_id=client_id, client_id_issued_at=now, scope=client.scope)
    if secret:
        result.update(client_secret=secret, client_secret_expires_at=0)
    return result


async def lookup(redis: Redis, client_id: str) -> RegisteredClient:
    if client_id == CLIENT:
        return RegisteredClient(
            issuer=config.issuer,
            redirect_uri=config.redirect_uri,
            method="static",
            secret_hash=token_hash(config.client_secret.get_secret_value()),
            scope=f"{SCOPE} {OFFLINE}",
        )
    if not re.fullmatch(r"dcr_[a-zA-Z0-9_-]{43}", client_id):
        raise OAuthError("invalid_client", 401)
    raw = await redis.get("oauth:client:" + client_id)
    if not raw:
        raise OAuthError("invalid_client", 401)
    client = RegisteredClient.model_validate_json(raw)
    if client.issuer != config.issuer or client.redirect_uri != config.redirect_uri:
        raise OAuthError("invalid_client", 401)
    return client


async def authenticate(
    redis: Redis, client_id: str, secret: str | None, method: str
) -> None:
    client = await lookup(redis, client_id)
    if client.method not in ("static", method):
        raise OAuthError("invalid_client", 401)
    if client.secret_hash is not None:
        if not secret or not hmac.compare_digest(
            token_hash(secret), client.secret_hash
        ):
            raise OAuthError("invalid_client", 401)
    elif secret is not None:
        raise OAuthError("invalid_client", 401)
    if client_id != CLIENT:
        await redis.expire("oauth:client:" + client_id, CLIENT_TTL)

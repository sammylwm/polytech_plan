import base64
import hashlib
import hmac
import logging
import re
import secrets
from urllib.parse import urlencode

from pydantic import BaseModel
from redis.asyncio import Redis
from shared.status import MCP_TOKEN_INVALID
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.models import User
from lib.token import generate_token, token_hash

from .registration import CLIENT, OFFLINE, SCOPE, OAuthError, config, lookup

logger = logging.getLogger("uvicorn.error.oauth")

LOGIN_TTL = 600
ACCESS_TTL = 900
REFRESH_TTL = 30 * 86400


class Login(BaseModel):
    client_id: str = CLIENT
    challenge: str
    state: str
    scope: str
    redirect_uri: str
    resource: str


class Grant(BaseModel):
    client_id: str = CLIENT
    user_id: int
    tg_uid: int | None = None
    generation: str
    scope: str
    resource: str


class Code(BaseModel):
    login: Login
    grant: Grant


class Approval(BaseModel):
    pin_hash: str
    grant: Grant


def resource() -> str:
    return f"{config.issuer}/mcp"


def challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


async def validate_login(redis: Redis, params: dict[str, str]) -> Login:
    client_id = params.get("client_id", "")
    try:
        client = await lookup(redis, client_id)
    except OAuthError as exc:
        raise OAuthError("invalid_request") from exc
    if params.get("redirect_uri") != client.redirect_uri:
        raise OAuthError("invalid_request")
    if params.get("response_type") != "code":
        raise OAuthError("unsupported_response_type")
    if params.get("resource") != resource():
        raise OAuthError("invalid_target")
    pkce = params.get("code_challenge", "")
    if params.get("code_challenge_method") != "S256" or not re.fullmatch(
        r"[A-Za-z0-9_-]{43}", pkce
    ):
        raise OAuthError("invalid_request")
    scopes = set(params.get("scope", SCOPE).split())
    if SCOPE not in scopes or scopes - set(client.scope.split()):
        raise OAuthError("invalid_scope")
    state = params.get("state", "")
    if not state or len(state) > 2048:
        raise OAuthError("invalid_request")
    return Login(
        client_id=client_id,
        challenge=pkce,
        state=state,
        scope=" ".join(sorted(scopes)),
        redirect_uri=config.redirect_uri,
        resource=resource(),
    )


def login_id(proof: str) -> str:
    return token_hash(proof)[:32]


async def begin(redis: Redis, params: dict[str, str]) -> str:
    login = await validate_login(redis, params)
    proof = generate_token()
    await redis.set(
        f"oauth:login:{login_id(proof)}", login.model_dump_json(), ex=LOGIN_TTL
    )
    return proof


def generation_key(user_id: int) -> str:
    return f"oauth:generation:{user_id}"


async def revoke(redis: Redis, user_id: int) -> None:
    await redis.delete(generation_key(user_id))


def hash_pin(identifier: str, pin: str) -> str:
    return hmac.digest(
        config.client_secret.get_secret_value().encode(),
        f"{identifier}:{pin}".encode(),
        "sha256",
    ).hex()


async def decide(redis: Redis, identifier: str, user: User, allow: bool) -> str | None:
    key = f"oauth:login:{identifier}"
    raw = await redis.get(key)
    if not raw:
        raise OAuthError("expired_request")
    login = Login.model_validate_json(raw)
    if not allow:
        await redis.delete(key)
        return None
    generation_id = generation_key(user.id)
    await redis.set(
        generation_id, generate_token(), nx=True, ex=REFRESH_TTL + LOGIN_TTL
    )
    generation = await redis.get(generation_id)
    if not isinstance(generation, str) or not generation:
        raise OAuthError("expired_request")
    pin = f"{secrets.randbelow(100_000_000):08d}"
    approval = Approval(
        pin_hash=hash_pin(identifier, pin),
        grant=Grant(
            client_id=login.client_id,
            user_id=user.id,
            tg_uid=user.tg_uid,
            generation=generation,
            scope=login.scope,
            resource=login.resource,
        ),
    )
    if not await redis.set(
        f"oauth:approval:{identifier}",
        approval.model_dump_json(),
        nx=True,
        ex=LOGIN_TTL,
    ):
        raise OAuthError("expired_request")
    return pin


async def finish(redis: Redis, proof: str, pin: str, cancel: bool) -> str:
    identifier = login_id(proof)
    key = f"oauth:login:{identifier}"
    raw = await redis.get(key)
    if not raw:
        raise OAuthError("expired_request")
    login = Login.model_validate_json(raw)
    if login.redirect_uri != config.redirect_uri or login.resource != resource():
        raise OAuthError("invalid_request")
    params = {"state": login.state, "iss": config.issuer}
    if cancel:
        await redis.delete(key)
        params["error"] = "access_denied"
    else:
        approval_key = f"oauth:approval:{identifier}"
        data = await redis.get(approval_key)
        if not data:
            raise OAuthError("pending")
        attempts = f"oauth:attempts:{identifier}"
        count = await redis.incr(attempts)
        if count == 1:
            await redis.expire(attempts, LOGIN_TTL)
        if count > 5:
            await redis.delete(key)
            raise OAuthError("expired_request")
        approval = Approval.model_validate_json(data)
        if not hmac.compare_digest(approval.pin_hash, hash_pin(identifier, pin)):
            raise OAuthError("invalid_pin")
        if not await redis.getdel(key):
            raise OAuthError("expired_request")
        await redis.delete(approval_key, attempts)
        code = generate_token()
        await redis.set(
            credential_key("code", login.client_id, code),
            Code(login=login, grant=approval.grant).model_dump_json(),
            ex=60,
        )
        params["code"] = code
    return f"{config.redirect_uri}?{urlencode(params)}"


async def rejection_reason(redis: Redis, db: AsyncSession, grant: Grant) -> str | None:
    if grant.resource != resource():
        return "RESOURCE_MISMATCH"
    if await redis.get(generation_key(grant.user_id)) != grant.generation:
        return "GENERATION_MISMATCH"
    if grant.tg_uid is None:
        return "REAUTH_REQUIRED"
    uid = await db.scalar(select(User.tg_uid).where(User.id == grant.user_id))
    if uid is None:
        return "USER_NOT_FOUND"
    if uid != grant.tg_uid:
        return "USER_MISMATCH"
    return None


def credential_key(kind: str, client_id: str, value: str) -> str:
    prefix = "" if client_id == CLIENT else client_id + ":"
    return f"oauth:{kind}:{prefix}{token_hash(value)}"


async def exchange(
    redis: Redis, db: AsyncSession, form: dict[str, str], client_id: str
) -> dict[str, str | int]:
    kind = form.get("grant_type")
    if (
        form.get("resource", resource() if kind == "refresh_token" else "")
        != resource()
    ):
        raise OAuthError("invalid_target")
    if kind == "authorization_code":
        verifier = form.get("code_verifier", "")
        if (
            not re.fullmatch(r"[A-Za-z0-9._~-]{43,128}", verifier)
            or form.get("redirect_uri") != config.redirect_uri
        ):
            raise OAuthError("invalid_grant")
        key = credential_key("code", client_id, form.get("code", ""))
        raw = await redis.get(key)
        if not raw:
            raise OAuthError("invalid_grant")
        code = Code.model_validate_json(raw)
        if code.login.redirect_uri != config.redirect_uri or not hmac.compare_digest(
            challenge(verifier), code.login.challenge
        ):
            raise OAuthError("invalid_grant")
        if await redis.getdel(key) != raw:
            raise OAuthError("invalid_grant")
        grant = code.grant
    elif kind == "refresh_token":
        raw = await redis.getdel(
            credential_key("refresh", client_id, form.get("refresh_token", ""))
        )
        if not raw:
            raise OAuthError("invalid_grant")
        grant = Grant.model_validate_json(raw)
        if "scope" in form and set(form["scope"].split()) != set(grant.scope.split()):
            raise OAuthError("invalid_scope")
    else:
        raise OAuthError("unsupported_grant_type")
    if grant.client_id != client_id:
        raise OAuthError("invalid_grant")
    if reason := await rejection_reason(redis, db, grant):
        logger.warning("OAuth exchange kind=%s reason=%s", kind, reason)
        raise OAuthError("invalid_grant")
    access = "oa1_" + generate_token()
    result: dict[str, str | int] = {
        "access_token": access,
        "token_type": "Bearer",
        "expires_in": ACCESS_TTL,
        "scope": grant.scope,
    }
    data = grant.model_dump_json()
    await redis.set("oauth:access:" + token_hash(access), data, ex=ACCESS_TTL)
    if OFFLINE in grant.scope.split():
        refresh = generate_token()
        await redis.set(
            credential_key("refresh", client_id, refresh), data, ex=REFRESH_TTL
        )
        result["refresh_token"] = refresh
    await redis.expire(generation_key(grant.user_id), REFRESH_TTL + LOGIN_TTL)
    logger.info("OAuth issued kind=%s fp=%s", kind, token_hash(access)[:12])
    return result


async def verify(redis: Redis, db: AsyncSession, token: str) -> int:
    digest = token_hash(token)
    raw = await redis.get("oauth:access:" + digest) if config.enabled else None
    if raw:
        grant = Grant.model_validate_json(raw)
        reason = await rejection_reason(redis, db, grant)
        if reason is None and grant.tg_uid is not None:
            logger.info("OAuth verify fp=%s result=OK", digest[:12])
            return grant.tg_uid
    else:
        reason = "TOKEN_NOT_FOUND" if config.enabled else "OAUTH_DISABLED"
    logger.warning("OAuth verify fp=%s reason=%s", digest[:12], reason)
    raise MCP_TOKEN_INVALID.fresh()

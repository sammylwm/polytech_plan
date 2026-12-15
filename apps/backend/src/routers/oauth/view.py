import base64
import binascii
import hmac
from typing import Annotated
from urllib.parse import parse_qsl, unquote_plus

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from redis.asyncio import Redis
from shared.schemas.mcp import OAuthDecision, OAuthDecisionResult

from lib.deps import UserDep, require_bot

from . import crud
from .crud import CLIENT, OFFLINE, SCOPE, OAuthError, config
from .page import NO_STORE, page


def require_config() -> None:
    if not config.enabled:
        raise OAuthError("temporarily_unavailable", 503)


def redis_client(request: Request) -> Redis:
    return request.app.state.redis


RedisDep = Annotated[Redis, Depends(redis_client)]
router = APIRouter(tags=["OAuth"], dependencies=[Depends(require_config)])
internal = APIRouter(
    prefix="/api/mcp/oauth",
    tags=["mcp"],
    dependencies=[Depends(require_bot), Depends(require_config)],
)


async def oauth_error(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, OAuthError):
        raise exc
    headers = NO_STORE.copy()
    if exc.status == 401:
        headers["WWW-Authenticate"] = 'Basic realm="Polytech Plan"'
    return JSONResponse({"error": exc.error}, status_code=exc.status, headers=headers)


@router.get("/.well-known/oauth-protected-resource")
@router.get("/.well-known/oauth-protected-resource/mcp")
async def protected_resource() -> dict[str, object]:
    return {
        "resource": crud.resource(),
        "authorization_servers": [config.issuer],
        "scopes_supported": [SCOPE, OFFLINE],
        "bearer_methods_supported": ["header"],
    }


@router.get("/.well-known/oauth-authorization-server")
async def metadata() -> dict[str, object]:
    return {
        "issuer": config.issuer,
        "authorization_endpoint": config.issuer + "/oauth/authorize",
        "token_endpoint": config.issuer + "/oauth/token",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "token_endpoint_auth_methods_supported": [
            "client_secret_basic",
            "client_secret_post",
        ],
        "code_challenge_methods_supported": ["S256"],
        "authorization_response_iss_parameter_supported": True,
        "scopes_supported": [SCOPE, OFFLINE],
    }


@router.get("/oauth/authorize")
async def authorize(request: Request, redis: RedisDep) -> Response:
    params = request.query_params
    if len(params.multi_items()) != len(params):
        raise OAuthError("invalid_request")
    return page(await crud.begin(redis, dict(params)))


async def read_form(request: Request) -> dict[str, str]:
    if (
        request.headers.get("content-type", "").split(";")[0].strip().lower()
        != "application/x-www-form-urlencoded"
    ):
        raise OAuthError("invalid_request")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 16384:
            raise OAuthError("invalid_request")
        body.extend(chunk)
    try:
        pairs = parse_qsl(
            body.decode(), keep_blank_values=True, max_num_fields=32, errors="strict"
        )
    except ValueError as exc:
        raise OAuthError("invalid_request") from exc
    if len(dict(pairs)) != len(pairs):
        raise OAuthError("invalid_request")
    return dict(pairs)


@router.post("/oauth/complete")
async def complete(request: Request, redis: RedisDep) -> Response:
    if request.headers.get("origin", config.issuer) != config.issuer:
        raise OAuthError("invalid_request")
    form = await read_form(request)
    proof = form.get("proof", "")
    try:
        redirect = await crud.finish(
            redis, proof, form.get("pin", ""), form.get("cancel") == "yes"
        )
    except OAuthError as exc:
        if exc.error == "expired_request":
            return page("", expired=True)
        if exc.error == "pending":
            return page(proof, "Сначала подтверди подключение в Telegram.")
        if exc.error == "invalid_pin":
            return page(proof, "Неверный код. Проверь сообщение в Telegram.")
        raise
    return RedirectResponse(redirect, status_code=303, headers=NO_STORE)


def authenticate(request: Request, form: dict[str, str]) -> None:
    headers = request.headers.getlist("authorization")
    client = form.get("client_id", "")
    secret = form.get("client_secret", "")
    if headers:
        scheme, _, value = headers[0].partition(" ")
        if len(headers) != 1 or scheme.lower() != "basic" or "client_secret" in form:
            raise OAuthError("invalid_client", 401)
        try:
            raw = base64.b64decode(value, validate=True).decode()
        except (ValueError, binascii.Error) as exc:
            raise OAuthError("invalid_client", 401) from exc
        name, _, password = raw.partition(":")
        if client and client != unquote_plus(name):
            raise OAuthError("invalid_client", 401)
        client, secret = unquote_plus(name), unquote_plus(password)
    if client != CLIENT or not hmac.compare_digest(
        secret.encode(), config.client_secret.get_secret_value().encode()
    ):
        raise OAuthError("invalid_client", 401)


@router.post("/oauth/token")
async def token(request: Request, redis: RedisDep) -> Response:
    form = await read_form(request)
    authenticate(request, form)
    return JSONResponse(await crud.exchange(redis, form), headers=NO_STORE)


@internal.post("/decision/")
async def decision(
    body: OAuthDecision, user: UserDep, redis: RedisDep, response: Response
) -> OAuthDecisionResult:
    response.headers.update(NO_STORE)
    return OAuthDecisionResult(
        pin=await crud.decide(redis, body.identifier, user.id, body.allow)
    )


@internal.delete("/", status_code=204)
async def revoke(user: UserDep, redis: RedisDep) -> None:
    await crud.revoke(redis, user.id)

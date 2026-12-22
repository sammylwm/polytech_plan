import base64
import binascii
from typing import Annotated
from urllib.parse import parse_qsl, unquote_plus

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import ValidationError
from redis.asyncio import Redis
from shared.schemas.mcp import OAuthDecision, OAuthDecisionResult

from lib.deps import SessionDep, UserDep, require_bot

from . import crud, registration
from .page import NO_STORE, page
from .registration import OFFLINE, SCOPE, OAuthError, config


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
        "registration_endpoint": config.issuer + "/oauth/register",
        "token_endpoint": config.issuer + "/oauth/token",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "token_endpoint_auth_methods_supported": registration.AUTH_METHODS,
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


async def read_body(request: Request, media_type: str) -> bytearray:
    if (
        request.headers.get("content-type", "").split(";")[0].strip().lower()
        != media_type
    ):
        raise OAuthError("invalid_request")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 16384:
            raise OAuthError("invalid_request")
        body.extend(chunk)
    return body


@router.post("/oauth/register", status_code=201)
async def register(request: Request, redis: RedisDep) -> Response:
    body = await read_body(request, "application/json")
    try:
        data = registration.Registration.model_validate_json(body)
    except ValidationError as exc:
        raise OAuthError("invalid_client_metadata") from exc
    return JSONResponse(
        await registration.register(redis, data), status_code=201, headers=NO_STORE
    )


async def read_form(request: Request) -> dict[str, str]:
    body = await read_body(request, "application/x-www-form-urlencoded")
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


async def authenticate(request: Request, form: dict[str, str], redis: Redis) -> str:
    headers = request.headers.getlist("authorization")
    client = form.get("client_id", "")
    secret = form.get("client_secret")
    method = "client_secret_post" if secret is not None else "none"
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
        method = "client_secret_basic"
    await registration.authenticate(redis, client, secret, method)
    return client


@router.post("/oauth/token")
async def token(request: Request, redis: RedisDep, session: SessionDep) -> Response:
    form = await read_form(request)
    client_id = await authenticate(request, form, redis)
    return JSONResponse(
        await crud.exchange(redis, session, form, client_id), headers=NO_STORE
    )


@internal.post("/decision/")
async def decision(
    body: OAuthDecision, user: UserDep, redis: RedisDep, response: Response
) -> OAuthDecisionResult:
    response.headers.update(NO_STORE)
    return OAuthDecisionResult(
        pin=await crud.decide(redis, body.identifier, user, body.allow)
    )


@internal.delete("/", status_code=204)
async def revoke(user: UserDep, redis: RedisDep) -> None:
    await crud.revoke(redis, user.id)

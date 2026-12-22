from secrets import compare_digest
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import ValidationError
from shared.lib import AppHTTPException, build_responses
from shared.schemas.admin import (
    MAX_BACKUP_BYTES,
    MAX_BYTES,
    TRANSFER_FILE,
    Audience,
    Backup,
    Table,
    Transfer,
)
from shared.status import BOT_FORBIDDEN

from lib.deps import SessionDep
from settings.config import settings

from . import crud


async def require_admin(
    response: Response, x_admin_secret: Annotated[str, Header()] = ""
) -> None:
    expected = settings.core.admin.api_secret.get_secret_value()
    if len(expected) < 32 or not compare_digest(
        expected.encode(), x_admin_secret.encode()
    ):
        raise BOT_FORBIDDEN.fresh()
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(
    dependencies=[Depends(require_admin)],
    responses=build_responses(BOT_FORBIDDEN),
    include_in_schema=False,
)


@router.get("/counts/")
async def counts(session: SessionDep) -> dict[str, int]:
    return await crud.counts(session)


@router.get("/rows/{table}/")
async def records(
    session: SessionDep,
    table: Table,
    page: Annotated[int, Query(ge=0, le=1000000)] = 0,
    q: Annotated[str, Query(max_length=100)] = "",
) -> dict:
    return await crud.read_rows(session, table, page, q)


@router.get("/export/all/", responses=build_responses(crud.TOO_LARGE))
async def backup(session: SessionDep) -> Backup:
    return await crud.export_backup(session)


@router.get("/export/{table}/", responses=build_responses(crud.TOO_LARGE))
async def export(session: SessionDep, table: Table) -> Transfer:
    return await crud.export_rows(session, table)


@router.post("/import/", responses=build_responses(crud.CONFLICT, crud.TOO_LARGE))
async def restore(session: SessionDep, request: Request) -> dict[str, int]:
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_BACKUP_BYTES:
            raise crud.TOO_LARGE.fresh()
        body.extend(chunk)
    try:
        data = TRANSFER_FILE.validate_json(body, strict=True)
    except (ValidationError, AppHTTPException):
        raise AppHTTPException(422, "Некорректный файл", "INVALID_TRANSFER") from None
    if isinstance(data, Transfer) and len(body) > MAX_BYTES:
        raise crud.TOO_LARGE.fresh()
    return {"added": await crud.import_rows(session, data)}


@router.get("/audience/")
async def audience(session: SessionDep) -> Audience:
    return Audience(recipients=await crud.recipients(session))

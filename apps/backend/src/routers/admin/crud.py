from shared.lib import AppHTTPException
from shared.schemas.admin import (
    MAX_BYTES,
    MAX_ROWS,
    PAGE_SIZE,
    ROWS,
    Backup,
    Table,
    Transfer,
)
from sqlalchemy import String, cast, func, insert, or_, select, text
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from core.models import Deadline, OwnerSubjects, User, WeekSchedule

MODELS = {
    Table.USERS: User,
    Table.DEADLINES: Deadline,
    Table.WEEKS: WeekSchedule,
    Table.SUBJECTS: OwnerSubjects,
}
CONFLICT = AppHTTPException(409, "Конфликт записей. Импорт отменён.", "ADMIN_CONFLICT")
TOO_LARGE = AppHTTPException(413, "Превышен лимит экспорта.", "ADMIN_LIMIT")


async def counts(session: AsyncSession) -> dict[str, int]:
    query = select(
        *(
            select(func.count()).select_from(model).scalar_subquery().label(table.value)
            for table, model in MODELS.items()
        )
    )
    return dict((await session.execute(query)).mappings().one())


async def read_rows(session: AsyncSession, table: Table, page: int, q: str) -> dict:
    model = MODELS[table]
    query = select(model).order_by(model.id.desc())
    if q:
        query = query.where(
            or_(
                *(
                    cast(column, String).icontains(q, autoescape=True)
                    for column in model.__table__.columns
                )
            )
        )
    records = (
        await session.scalars(query.offset(page * PAGE_SIZE).limit(PAGE_SIZE + 1))
    ).all()
    return {
        "more": len(records) > PAGE_SIZE,
        "rows": [
            ROWS[table].model_validate(row).model_dump(mode="json")
            for row in records[:PAGE_SIZE]
        ],
    }


async def export_rows(session: AsyncSession, table: Table) -> Transfer:
    model = MODELS[table]
    records = await session.stream_scalars(
        select(model)
        .order_by(model.id)
        .limit(MAX_ROWS + 1)
        .execution_options(yield_per=100)
    )
    rows = []
    size = 0
    async for record in records:
        row = ROWS[table].model_validate(record)
        size += len(row.model_dump_json().encode())
        if size > MAX_BYTES or len(rows) >= MAX_ROWS:
            raise TOO_LARGE.fresh()
        rows.append(row)
    result = Transfer(version=1, table=table, rows=rows)
    if len(result.model_dump_json().encode()) > MAX_BYTES:
        raise TOO_LARGE.fresh()
    return result


async def export_backup(session: AsyncSession) -> Backup:
    async with session.begin():
        await session.execute(
            text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        )
        return Backup(
            version=1, tables=[await export_rows(session, table) for table in Table]
        )


async def import_rows(session: AsyncSession, data: Transfer | Backup) -> int:
    transfers = data.tables if isinstance(data, Backup) else [data]
    try:
        async with session.begin():
            for item in sorted(transfers, key=lambda item: item.table):
                if item.rows:
                    await insert_rows(session, item)
    except (IntegrityError, DataError):
        raise CONFLICT.fresh() from None
    return sum(len(item.rows) for item in transfers)


async def insert_rows(session: AsyncSession, data: Transfer) -> None:
    model = MODELS[data.table]
    rows = [row.model_dump() for row in data.rows]
    if data.table == Table.WEEKS:
        for record, row in zip(rows, data.rows, strict=True):
            record["lessons"] = row.model_dump(mode="json")["lessons"]
    await session.execute(
        text(f"LOCK TABLE {data.table.value} IN SHARE ROW EXCLUSIVE MODE")
    )
    await session.execute(insert(model).execution_options(render_nulls=True), rows)
    await session.execute(
        text("""
        WITH seq AS (SELECT pg_get_serial_sequence(:table, 'id')::regclass AS name)
        SELECT setval(name, greatest(nextval(name), :highest)) FROM seq
    """),
        {
            "table": data.table.value,
            "highest": max(row.id for row in data.rows),
        },
    )


async def recipients(session: AsyncSession) -> list[int]:
    return list(
        await session.scalars(
            select(User.tg_uid)
            .where(User.tg_uid > 0, User.tg_uid < 2**52)
            .order_by(User.id)
        )
    )

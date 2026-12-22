from datetime import date, time
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    TypeAdapter,
    model_validator,
)

from shared.schemas.schedule import Lesson

STREAM = "admin:errors"
MAX_BYTES = 8 * 1024 * 1024
MAX_ROWS = 10000
PAGE_SIZE = 20


class Table(StrEnum):
    USERS = "users"
    DEADLINES = "deadlines"
    WEEKS = "week_schedules"
    SUBJECTS = "owner_subjects"


Name = Annotated[str, Field(min_length=1, max_length=64)]
Kind = Literal["student", "session", "teacher"]


class Row(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)
    id: StrictInt = Field(gt=0, lt=2**53)


class UserRow(Row):
    tg_uid: StrictInt = Field(gt=0, lt=2**52)
    group: Name
    is_guest: StrictBool = False
    reminder_enabled: StrictBool
    reminder_time: time
    fio: str


class DeadlineRow(Row):
    session: StrictBool
    group: Name
    teacher_id: Name | None
    date: date
    subject: str = Field(min_length=1, max_length=255)
    description: str
    attachments: list[str]


class WeekRow(Row):
    owner: Name
    kind: Kind
    week_start: date
    lessons: list[Lesson]
    updated_at: AwareDatetime


class SubjectsRow(Row):
    owner: Name
    subjects: dict[Kind, list[str]]
    updated_at: AwareDatetime


ROWS = {
    Table.USERS: UserRow,
    Table.DEADLINES: DeadlineRow,
    Table.WEEKS: WeekRow,
    Table.SUBJECTS: SubjectsRow,
}


class Transfer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal[1]
    table: Table
    rows: list[UserRow | DeadlineRow | WeekRow | SubjectsRow] = Field(
        max_length=MAX_ROWS
    )

    @model_validator(mode="after")
    def check_rows(self) -> "Transfer":
        if any(not isinstance(row, ROWS[self.table]) for row in self.rows):
            raise ValueError("Неверная таблица")
        if len({row.id for row in self.rows}) != len(self.rows):
            raise ValueError("Повторяющийся ID")
        return self


MAX_BACKUP_BYTES = len(Table) * MAX_BYTES + 1024


class Backup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal[1]
    tables: list[Transfer] = Field(min_length=len(Table), max_length=len(Table))

    @model_validator(mode="after")
    def check_tables(self) -> "Backup":
        if {item.table for item in self.tables} != set(Table):
            raise ValueError("Нужны все таблицы без повторов")
        if any(
            len(item.model_dump_json().encode()) > MAX_BYTES for item in self.tables
        ):
            raise ValueError("Превышен размер таблицы")
        return self

    @property
    def count(self) -> int:
        return sum(len(item.rows) for item in self.tables)


TRANSFER_FILE = TypeAdapter(Transfer | Backup)


BROADCAST = "tg:broadcast"
BROADCAST_STATUS = "tg:broadcast:status"


class Audience(BaseModel):
    recipients: list[Annotated[int, Field(gt=0, lt=2**52)]]


class Broadcast(Audience):
    text: str = Field(min_length=1, max_length=4096)
    job_id: str

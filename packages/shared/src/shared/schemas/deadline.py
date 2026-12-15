import datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator

from shared.lib import STUDENT_GROUP
from shared.status import END_AFTER_START


class DeadlineRequest(BaseModel):
    start: datetime.date = Field(default_factory=lambda: datetime.date.today())
    end: datetime.date = Field(default_factory=lambda: datetime.date.today())

    session: bool | None = None
    deletable_only: bool = Field(default=False, exclude_if=lambda value: not value)

    @model_validator(mode="after")
    def check_dates(self) -> "DeadlineRequest":
        if self.end < self.start:
            raise END_AFTER_START
        return self


class DeadlineParse(BaseModel):
    session: bool = Field(default=False, exclude_if=lambda value: not value)
    text: str = Field(min_length=1, max_length=2000)


class DeadlineParsed(BaseModel):
    session: bool = Field(default=False, exclude_if=lambda value: not value)
    subject: str
    date: datetime.date
    homework: str
    group: str | None = Field(default=None, pattern=rf"^{STUDENT_GROUP}$")


class DeadlineCreate(DeadlineParsed):
    subject: str = Field(min_length=1, max_length=255)
    homework: str = Field(min_length=1, max_length=2000)
    attachments: list[str] = Field(default_factory=list, max_length=10)


class DeadlineRead(DeadlineParsed):
    id: int
    attachments: list[str] = Field(default_factory=list)


class AIDeadline(BaseModel):
    model_config = ConfigDict(extra="ignore")

    subject: int | None = None
    date: datetime.date | None = None
    homework: str = ""

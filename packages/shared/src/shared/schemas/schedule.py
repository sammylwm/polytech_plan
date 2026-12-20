from datetime import date, time

from pydantic import BaseModel, ConfigDict, Field, field_serializer, model_validator

from shared.status import END_AFTER_START, LESSON_REQUIRES_DATE


class ScheduleRequest(BaseModel):
    session: bool = Field(default=False)
    start: date = Field(default_factory=date.today)
    end: date = Field(default_factory=date.today)

    @model_validator(mode="after")
    def check_dates(self) -> "ScheduleRequest":
        if self.end < self.start:
            raise END_AFTER_START
        return self


class PairTime(BaseModel):
    model_config = ConfigDict(frozen=True)

    start: time
    end: time

    @field_serializer("start", "end", when_used="json")
    def serialize_time(self, value: time) -> str:
        return value.strftime("%H:%M")


class Lesson(BaseModel):
    subject: str
    pair: int = Field(ge=1, le=7)
    pair_time: PairTime
    teacher: str = ""
    groups: list[str] = Field(default_factory=list)
    rooms: list[str] = Field(default_factory=list)
    type: str = ""
    weekday: int | None = Field(default=None, ge=1, le=7)
    date_from: date | None = None
    date_to: date | None = None
    date_lesson: date | None = None
    link: str | None = None

    @model_validator(mode="after")
    def validate_dates(self) -> "Lesson":
        if self.date_lesson is None and self.weekday is None:
            raise LESSON_REQUIRES_DATE
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise END_AFTER_START
        return self


class ScheduleResponse(BaseModel):
    lessons: list[Lesson]


SCHEDULE_CHANGES = "tg:schedule_changes"


class ScheduleChanges(BaseModel):
    recipients: list[int]
    removed: list[Lesson]
    added: list[Lesson]

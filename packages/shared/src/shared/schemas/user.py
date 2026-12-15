from datetime import time

from pydantic import BaseModel, ConfigDict, Field

from shared.lib import GROUP_PATTERN


class UserRemindersRequest(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    reminder_enabled: bool | None = None
    reminder_time: time | None = None


class UserRequest(BaseModel):
    tg_uid: int
    model_config = ConfigDict(from_attributes=True)
    group: str = Field(pattern=GROUP_PATTERN)
    fio: str


class UserResponse(UserRequest):
    id: int
    reminder_enabled: bool
    reminder_time: time

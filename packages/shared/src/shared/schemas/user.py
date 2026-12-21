from datetime import time

from pydantic import BaseModel, ConfigDict, Field

from shared.lib import GROUP_PATTERN, STUDENT_GROUP


class GuestRequest(BaseModel):
    tg_uid: int = Field(gt=0)
    group: str = Field(pattern=rf"^{STUDENT_GROUP}$")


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
    is_guest: bool = False
    reminder_enabled: bool
    reminder_time: time

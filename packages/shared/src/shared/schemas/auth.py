from typing import Literal

from pydantic import BaseModel, Field


class AuthInLk(BaseModel):
    login: str
    password: str


class AuthResponse(BaseModel):
    fio: str
    group: str


class LoginCreate(BaseModel):
    owner: int
    user_id: int | None = None


class LoginLink(BaseModel):
    id: str
    login_url: str
    expires_in: int


class LoginStatus(BaseModel):
    status: Literal["pending", "ready", "failed", "expired"]
    fio: str | None = None
    group: str | None = None


class LoginSubmit(BaseModel):
    sid: str = Field(min_length=16, max_length=128)
    login: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=256)
    init_data: str = Field(default="", max_length=4096)

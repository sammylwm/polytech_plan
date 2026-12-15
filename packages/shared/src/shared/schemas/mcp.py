from pydantic import BaseModel


class McpTokenResponse(BaseModel):
    token: str


class McpIdentity(BaseModel):
    tg_uid: int

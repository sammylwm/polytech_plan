from pydantic import BaseModel, Field


class McpTokenResponse(BaseModel):
    token: str


class McpIdentity(BaseModel):
    tg_uid: int


class OAuthDecision(BaseModel):
    identifier: str = Field(pattern=r"^[a-f0-9]{32}$")
    allow: bool


class OAuthDecisionResult(BaseModel):
    pin: str | None = Field(default=None, pattern=r"^[0-9]{8}$")


class McpConnection(BaseModel):
    url: str | None = Field(pattern=r"^https://[a-zA-Z0-9.-]+(?::[0-9]+)?/mcp$")
    oauth_enabled: bool

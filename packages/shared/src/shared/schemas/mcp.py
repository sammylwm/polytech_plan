from pydantic import BaseModel


class McpTokenResponse(BaseModel):
    token: str

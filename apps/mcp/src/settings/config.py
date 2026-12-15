from pathlib import Path

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

CURRENT_DIR = Path(__file__).resolve().parent


class AppConfig(BaseModel):
    oauth_issuer: str = Field(
        default="", pattern=r"^(?:https://[a-zA-Z0-9.-]+(?::[0-9]+)?)?$"
    )
    host: str = "127.0.0.1"
    port: int = Field(default=8001, ge=1, le=65535)
    allowed_hosts: list[str] = Field(
        default_factory=lambda: ["localhost:8001", "127.0.0.1:8001"]
    )
    allowed_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:8001", "http://127.0.0.1:8001"]
    )


class ApiConfig(BaseModel):
    path: str = "http://127.0.0.1:8000"


class CoreConfig(BaseModel):
    api: ApiConfig = ApiConfig()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(CURRENT_DIR / "template.env", CURRENT_DIR / ".env"),
        env_prefix="APP__",
        env_nested_delimiter="__",
    )
    app: AppConfig = AppConfig()
    core: CoreConfig = CoreConfig()


settings = Settings()

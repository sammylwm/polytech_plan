from pathlib import Path

from pydantic import BaseModel, Field, HttpUrl, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class AppConfig(BaseModel):
    token: SecretStr = Field(min_length=1)
    owner_id: int = Field(gt=0, lt=2**52)
    public_url: HttpUrl

    @field_validator("public_url")
    @classmethod
    def check_public_url(cls, url: HttpUrl) -> HttpUrl:
        if (
            url.scheme != "https"
            or url.query is not None
            or url.fragment is not None
            or url.username
            or url.password
        ):
            raise ValueError(
                "Укажи HTTPS-адрес без логина, пароля, параметров и фрагмента"
            )
        return HttpUrl(str(url).rstrip("/") + "/")


class CoreConfig(BaseModel):
    api_url: HttpUrl = HttpUrl("http://localhost:8000")
    api_secret: SecretStr = Field(min_length=32)
    redis_host: str = "localhost"
    redis_port: int = 6379
    redis_password: SecretStr = SecretStr("")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="APP__",
        env_nested_delimiter="__",
        env_file=Path(__file__).with_name(".env"),
        hide_input_in_errors=True,
    )
    app: AppConfig
    core: CoreConfig

from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import URL


class DatabaseConfig(BaseModel):
    host: str = "localhost"
    port: int = 5432
    user: str = "user"
    password: SecretStr = SecretStr("")
    database: str = "database"

    @property
    def url(self) -> URL:
        return URL.create(
            drivername="postgresql+asyncpg",
            username=self.user,
            password=self.password.get_secret_value(),
            host=self.host,
            port=self.port,
            database=self.database,
        )


class RedisConfig(BaseModel):
    host: str = "localhost"
    port: int = 6379
    password: SecretStr = SecretStr("")


class AIConfig(BaseModel):
    token: SecretStr = SecretStr("")
    url: str = "https://api.deepseek.com/chat/completions"
    model: str = "deepseek-flash"
    timeout: float = 30.0


class AuthConfig(BaseModel):
    bot_token: SecretStr = SecretStr("")
    bot_secret: SecretStr = SecretStr("")
    public_url: str = "http://localhost:8000"
    session_ttl: int = 600
    max_attempts: int = 5
    init_data_ttl: int = 86400


class OAuthConfig(BaseModel):
    issuer: str = Field(
        default="", pattern=r"^(?:https://[a-zA-Z0-9.-]+(?::[0-9]+)?)?$"
    )
    bot_username: str = Field(default="", pattern=r"^(?:[a-zA-Z0-9_]{5,32})?$")
    client_secret: SecretStr = SecretStr("")
    redirect_uri: str = Field(
        default="https://chatgpt.com/connector_platform_oauth_redirect",
        pattern=r"^https://chatgpt\.com/(?:connector_platform_oauth_redirect|connector/oauth/[A-Za-z0-9_-]+)$",
    )

    @property
    def enabled(self) -> bool:
        return bool(
            self.issuer
            and self.bot_username
            and len(self.client_secret.get_secret_value()) >= 32
        )


class AdminConfig(BaseModel):
    api_secret: SecretStr = SecretStr("")
    username: str = ""
    password: SecretStr = SecretStr("")


class CoreConfig(BaseModel):
    admin: AdminConfig = AdminConfig()
    database: DatabaseConfig = DatabaseConfig()
    redis: RedisConfig = RedisConfig()
    ai: AIConfig = AIConfig()
    auth: AuthConfig = AuthConfig()
    oauth: OAuthConfig = OAuthConfig()

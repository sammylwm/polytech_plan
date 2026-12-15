from pydantic import BaseModel, SecretStr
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


class AdminConfig(BaseModel):
    username: str = ""
    password: SecretStr = SecretStr("")


class CoreConfig(BaseModel):
    admin: AdminConfig = AdminConfig()
    database: DatabaseConfig = DatabaseConfig()
    redis: RedisConfig = RedisConfig()
    ai: AIConfig = AIConfig()
    auth: AuthConfig = AuthConfig()

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    log_level: str = "INFO"
    log_format: str = "plain"
    app_host: str = Field(default="localhost")
    app_port: int = Field(default=8000)
    app_scheme: str = Field(default="http")
    database_url: str = Field(default="sqlite://:memory:")
    migration_database_url: str = Field(default="sqlite://")
    cognito_issuer: str | None = None
    cognito_client_id: str | None = None
    cognito_internal_client_id: str | None = None
    cognito_internal_scope: str = "aftercart/internal.read"
    internal_delegation_secret: SecretStr | None = None
    cors_origins: str = "http://localhost:5173"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @property
    def base_url(self) -> str:
        default_port = (self.app_scheme == "http" and self.app_port == 80) or (
            self.app_scheme == "https" and self.app_port == 443
        )
        if default_port:
            return f"{self.app_scheme}://{self.app_host}"
        return f"{self.app_scheme}://{self.app_host}:{self.app_port}"


settings = Settings()


def postgres_database_url(database_url: str) -> str:
    if database_url.startswith("postgresql+asyncpg://"):
        return database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    if database_url.startswith("psycopg://"):
        return database_url.replace("psycopg://", "postgresql://", 1)
    return database_url


def tortoise_database_url(database_url: str) -> str:
    database_url = postgres_database_url(database_url)
    for scheme in ("postgresql://", "postgres://"):
        if database_url.startswith(scheme):
            return database_url.replace(scheme, "asyncpg://", 1)
    return database_url


TORTOISE_ORM = {
    "connections": {"default": tortoise_database_url(settings.migration_database_url)},
    "apps": {
        "models": {
            "models": ["app.db.models"],
            "default_connection": "default",
            "migrations": "app.migrations",
        }
    },
    "use_tz": True,
    "timezone": "UTC",
}

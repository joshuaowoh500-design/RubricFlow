from functools import cached_property
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = (
        "postgresql+psycopg://rubricflow:local_development_only@localhost:5432/rubricflow"
    )
    jwt_signing_secret: SecretStr = Field(min_length=32)
    jwt_algorithm: Literal["HS256", "HS384", "HS512"] = "HS256"
    access_token_minutes: int = Field(default=15, gt=0)
    refresh_token_days: int = Field(default=7, gt=0)
    auth_cookie_secure: bool = False
    cors_origins: str = "http://localhost:3000"
    login_rate_limit_attempts: int = Field(default=5, gt=0)
    login_rate_limit_window_seconds: int = Field(default=60, gt=0)
    admin_bootstrap_email: str | None = None
    admin_bootstrap_username: str | None = None
    admin_bootstrap_password: SecretStr | None = None

    model_config = SettingsConfigDict(env_file=(".env", "../../.env"), extra="ignore")

    @cached_property
    def cors_origin_list(self) -> list[str]:
        origins = [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]
        if "*" in origins:
            raise ValueError("Wildcard CORS origins are not allowed with credentialed requests")
        return origins


settings = Settings()

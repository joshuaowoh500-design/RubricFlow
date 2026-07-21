from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = (
        "postgresql+psycopg://rubricflow:local_development_only@localhost:5432/rubricflow"
    )

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()

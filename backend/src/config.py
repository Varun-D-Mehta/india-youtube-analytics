"""Application configuration loaded from environment variables."""
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All environment-driven config for the backend.

    Loaded once on startup; import the `settings` singleton elsewhere.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    database_url: str = Field(..., description="SQLAlchemy connection URL")
    frontend_url: str = Field(
        default="http://localhost:3000",
        description="For CORS allow-list",
    )
    log_level: str = Field(default="INFO")
    tz: str = Field(default="Asia/Kolkata")


settings = Settings()

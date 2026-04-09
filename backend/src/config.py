"""Application configuration loaded from environment variables."""
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Resolve .env relative to the project root, not the cwd. Layout:
#   <project_root>/.env
#   <project_root>/backend/src/config.py  <-- this file
# .parent.parent.parent gives us <project_root>.
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_ENV_FILE = _PROJECT_ROOT / ".env"


class Settings(BaseSettings):
    """All environment-driven config for the backend.

    Loaded once on startup; import the `settings` singleton elsewhere.
    """

    model_config = SettingsConfigDict(
        env_file=str(_ENV_FILE) if _ENV_FILE.exists() else None,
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

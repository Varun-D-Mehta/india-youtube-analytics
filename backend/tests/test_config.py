"""Tests for config module."""
from src.config import Settings


def test_settings_reads_database_url(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@host:5432/db")
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    s = Settings()
    assert s.database_url == "postgresql+psycopg://u:p@host:5432/db"
    assert s.log_level == "DEBUG"


def test_settings_defaults(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@host:5432/db")
    monkeypatch.delenv("LOG_LEVEL", raising=False)
    s = Settings()
    assert s.log_level == "INFO"
    assert s.frontend_url == "http://localhost:3000"

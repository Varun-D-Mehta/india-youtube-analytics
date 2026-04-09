"""Shared pytest fixtures — spins up a real Postgres via testcontainers."""
# Top of conftest.py, before other imports:
# Set a placeholder DATABASE_URL so that `settings = Settings()` at import time
# in src/config.py doesn't raise "field required". The real URL is set by the
# `database_url` fixture before src.db is actually imported and used.
import os

os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+psycopg://placeholder:placeholder@placeholder:5432/placeholder",
)

from collections.abc import Generator

import pytest
from sqlalchemy.orm import Session, sessionmaker
from testcontainers.postgres import PostgresContainer


@pytest.fixture(scope="session")
def postgres_container() -> Generator[PostgresContainer, None, None]:
    """Start a Postgres 16 container for the test session."""
    container = PostgresContainer(
        image="postgres:16-alpine",
        username="ytindia",
        password="testpw",
        dbname="ytindia_test",
        driver="psycopg",
    )
    container.start()
    yield container
    container.stop()


@pytest.fixture(scope="session")
def database_url(postgres_container: PostgresContainer) -> str:
    url = postgres_container.get_connection_url()
    # testcontainers returns a URL with +psycopg driver
    os.environ["DATABASE_URL"] = url
    return url


@pytest.fixture(scope="session")
def engine(database_url: str):
    from src.db import make_engine

    return make_engine(database_url)


@pytest.fixture()
def db_session(engine) -> Generator[Session, None, None]:
    """Per-test session. Rolls back at teardown."""
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()

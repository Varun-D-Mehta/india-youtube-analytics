"""Database engine, session factory, and declarative Base."""
from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from src.config import settings


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


def make_engine(database_url: str) -> Engine:
    """Build a SQLAlchemy engine. Factored out so tests can pass a
    testcontainers URL without mutating global state."""
    return create_engine(
        database_url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
    )


# Module-level singletons built from settings at import time
engine: Engine = make_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def get_session() -> Generator[Session, None, None]:
    """FastAPI dependency that yields a DB session.

    Does NOT auto-commit on the happy path — routes that write must call
    session.commit() explicitly. This keeps write semantics obvious in
    route handlers and prevents accidental writes from read routes.
    Rolls back on any exception so a failed request cannot leak a partial
    transaction into the next one.
    """
    session = SessionLocal()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()

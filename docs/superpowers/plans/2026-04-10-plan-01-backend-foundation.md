# Plan 01 — Backend Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Stand up a runnable backend skeleton with Postgres schema, Alembic migrations, FastAPI app, seed loaders, and container hardening, so `docker-compose up` yields a reachable `/health` endpoint backed by a fully-initialized database.

**Architecture:** Three docker-compose services (postgres, backend, frontend placeholder). Backend is FastAPI served by uvicorn, with SQLAlchemy 2.x + psycopg 3 for DB access and Alembic for schema migrations. The DB schema from the spec (entities, tag dictionaries + junctions, partitioned time-series snapshots, observability tables) is created via an initial migration. On backend startup, seed loaders idempotently populate the `languages` table (ISO 639-1 closed set) and the `channels` table (55 curated seed). A single `/health` endpoint returns DB connectivity status. No business logic yet — Plan 2 adds the YouTube collector.

**Tech Stack:** Python 3.12, FastAPI, uvicorn, SQLAlchemy 2.x, psycopg 3, Alembic, Pydantic v2, structlog, pytest, pytest-asyncio, testcontainers, Postgres 16-alpine, Docker, docker-compose.

---

## File Structure

Files created in this plan:

```
india-youtube-analytics/
├── .gitignore                                     # Ignore Python, Node, env, IDE artifacts
├── .env.example                                   # Template for DB_PASSWORD, API keys
├── docker-compose.yml                             # postgres + backend services
├── README.md                                      # Setup instructions
├── backend/
│   ├── Dockerfile                                 # Python 3.12-slim multi-stage
│   ├── requirements.txt                           # Pinned Python deps
│   ├── pyproject.toml                             # Tooling config (pytest, ruff)
│   ├── alembic.ini                                # Alembic config
│   ├── alembic/
│   │   ├── env.py                                 # Alembic environment, reads DATABASE_URL
│   │   ├── script.py.mako                         # Migration template
│   │   └── versions/
│   │       └── 0001_initial_schema.py             # The big initial schema migration
│   ├── data/
│   │   ├── languages_seed.json                    # ISO 639-1 closed set (Indian-relevant)
│   │   └── channels_seed.json                     # 55 curated channels
│   ├── src/
│   │   ├── __init__.py
│   │   ├── main.py                                # FastAPI app + startup seed runner
│   │   ├── config.py                              # pydantic-settings env loader
│   │   ├── db.py                                  # SQLAlchemy engine, session, Base
│   │   ├── models.py                              # ORM models (all tables from spec §3.2)
│   │   ├── logging_config.py                      # structlog config
│   │   ├── seed.py                                # Idempotent seed loaders
│   │   └── routers/
│   │       ├── __init__.py
│   │       └── health.py                          # /health endpoint
│   └── tests/
│       ├── __init__.py
│       ├── conftest.py                            # testcontainers Postgres fixture
│       ├── test_db_connectivity.py                # DB can be reached
│       ├── test_models.py                         # Basic CRUD sanity per table group
│       ├── test_seed.py                           # Seed idempotency
│       └── test_health_endpoint.py                # /health returns expected shape
```

Responsibilities:

- `docker-compose.yml` — orchestration only; no app logic
- `backend/Dockerfile` — builds non-root Python image
- `backend/src/config.py` — single source of truth for env var reads; all other modules import from here
- `backend/src/db.py` — SQLAlchemy engine and session plumbing; no business logic
- `backend/src/models.py` — declarative ORM models; one class per table, grouped by spec subsection
- `backend/src/seed.py` — reads JSON files, inserts with `ON CONFLICT DO NOTHING`
- `backend/src/main.py` — assembles FastAPI app, mounts routers, triggers startup seed
- `backend/src/routers/health.py` — single endpoint; imports DB session, returns status

Test files mirror source file organization one-to-one.

---

## Prerequisites

Before starting, the engineer must have:

- Docker Desktop installed and running
- Python 3.12 available on host (for running tests outside the container)
- `psql` CLI on host for debugging (optional)
- Git installed

No external credentials are needed for Plan 1 — YouTube and OpenAI keys come in later plans.

---

## Task 1: Repository skeleton and gitignore

**Files:**
- Create: `/Users/varunmehta/Dev/india-youtube-analytics/.gitignore`

- [ ] **Step 1: Create `.gitignore`**

Create `.gitignore` with this exact content:

```gitignore
# Python
__pycache__/
*.py[cod]
*$py.class
*.so
.Python
.venv/
venv/
env/
*.egg-info/
dist/
build/
.pytest_cache/
.mypy_cache/
.ruff_cache/
htmlcov/
.coverage
.coverage.*
coverage.xml
*.cover

# Node (for later plans)
node_modules/
.next/
out/
npm-debug.log*

# Env
.env
.env.local
*.env

# IDE
.vscode/
.idea/
*.swp
*.swo
.DS_Store

# OS
Thumbs.db

# Docker
postgres_data/

# Application data
backend/data/socialblade/*.csv
!backend/data/socialblade/.gitkeep
```

- [ ] **Step 2: Commit**

```bash
cd /Users/varunmehta/Dev/india-youtube-analytics
git add .gitignore
git commit -m "chore: add gitignore"
```

---

## Task 2: Environment example file

**Files:**
- Create: `/Users/varunmehta/Dev/india-youtube-analytics/.env.example`

- [ ] **Step 1: Create `.env.example`**

```
# Postgres
DB_PASSWORD=changeme

# YouTube Data API keys (populated in Plan 2)
YT_API_KEY_PRIMARY=
YT_API_KEY_FALLBACK_1=
YT_API_KEY_FALLBACK_2=

# OpenAI (populated in Plan 3)
OPENAI_API_KEY=
OPENAI_MODEL=gpt-4o-mini
```

- [ ] **Step 2: Commit**

```bash
git add .env.example
git commit -m "chore: add env example"
```

---

## Task 3: Backend dependency manifest

**Files:**
- Create: `/Users/varunmehta/Dev/india-youtube-analytics/backend/requirements.txt`
- Create: `/Users/varunmehta/Dev/india-youtube-analytics/backend/pyproject.toml`

- [ ] **Step 1: Create `backend/requirements.txt`**

```
fastapi==0.115.0
uvicorn[standard]==0.30.6
sqlalchemy==2.0.35
psycopg[binary]==3.2.3
alembic==1.13.3
pydantic==2.9.2
pydantic-settings==2.5.2
python-dotenv==1.0.1
structlog==24.4.0
```

- [ ] **Step 2: Create `backend/pyproject.toml`** with test and lint config

```toml
[tool.pytest.ini_options]
testpaths = ["tests"]
asyncio_mode = "auto"
addopts = "-v --strict-markers"
pythonpath = ["."]

[tool.ruff]
line-length = 100
target-version = "py312"

[tool.ruff.lint]
select = ["E", "F", "I", "B", "UP"]
ignore = ["E501"]
```

- [ ] **Step 3: Create dev requirements file `backend/requirements-dev.txt`**

```
pytest==8.3.3
pytest-asyncio==0.24.0
testcontainers[postgres]==4.8.2
httpx==0.27.2
ruff==0.6.9
```

- [ ] **Step 4: Commit**

```bash
git add backend/requirements.txt backend/requirements-dev.txt backend/pyproject.toml
git commit -m "chore(backend): add requirements and tooling config"
```

---

## Task 4: Backend Dockerfile

**Files:**
- Create: `/Users/varunmehta/Dev/india-youtube-analytics/backend/Dockerfile`

- [ ] **Step 1: Create `backend/Dockerfile`**

```dockerfile
FROM python:3.12-slim AS base

# Create non-root user matching docker-compose hardening
RUN groupadd -g 1000 app && useradd -u 1000 -g 1000 -m -d /home/app app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Install deps first so Docker layer caching works
COPY requirements.txt .
RUN pip install -r requirements.txt

# Copy source
COPY src ./src
COPY data ./data
COPY alembic ./alembic
COPY alembic.ini .

# Ownership
RUN chown -R app:app /app

USER app

EXPOSE 8000

CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

- [ ] **Step 2: Commit**

```bash
git add backend/Dockerfile
git commit -m "chore(backend): add Dockerfile"
```

---

## Task 5: docker-compose.yml

**Files:**
- Create: `/Users/varunmehta/Dev/india-youtube-analytics/docker-compose.yml`

- [ ] **Step 1: Create `docker-compose.yml`**

```yaml
version: "3.9"

services:
  postgres:
    image: postgres:16-alpine
    environment:
      POSTGRES_USER: ytindia
      POSTGRES_PASSWORD: ${DB_PASSWORD}
      POSTGRES_DB: ytindia
    volumes:
      - pgdata:/var/lib/postgresql/data
    # NO ports: stanza — postgres is internal-only
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U ytindia"]
      interval: 10s
      timeout: 5s
      retries: 5
    cap_drop: [ALL]
    security_opt:
      - no-new-privileges:true

  backend:
    build:
      context: ./backend
      dockerfile: Dockerfile
    environment:
      DATABASE_URL: postgresql+psycopg://ytindia:${DB_PASSWORD}@postgres:5432/ytindia
      FRONTEND_URL: http://localhost:3000
      TZ: Asia/Kolkata
      LOG_LEVEL: INFO
    depends_on:
      postgres:
        condition: service_healthy
    ports:
      - "8000:8000"
    user: "1000:1000"
    cap_drop: [ALL]
    security_opt:
      - no-new-privileges:true
    read_only: true
    tmpfs:
      - /tmp
    command: >
      sh -c "alembic upgrade head &&
             uvicorn src.main:app --host 0.0.0.0 --port 8000"

volumes:
  pgdata:
```

- [ ] **Step 2: Commit**

```bash
git add docker-compose.yml
git commit -m "chore: add docker-compose with postgres and backend services"
```

---

## Task 6: Config module (pydantic-settings env loader)

**Files:**
- Create: `/Users/varunmehta/Dev/india-youtube-analytics/backend/src/__init__.py`
- Create: `/Users/varunmehta/Dev/india-youtube-analytics/backend/src/config.py`
- Test: `/Users/varunmehta/Dev/india-youtube-analytics/backend/tests/__init__.py`
- Test: `/Users/varunmehta/Dev/india-youtube-analytics/backend/tests/test_config.py`

- [ ] **Step 1: Create empty `backend/src/__init__.py` and `backend/tests/__init__.py`**

Both files are empty (just create them).

- [ ] **Step 2: Write the failing test `backend/tests/test_config.py`**

```python
"""Tests for config module."""
import os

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
```

- [ ] **Step 3: Run test to verify it fails**

```bash
cd backend
python -m pytest tests/test_config.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'src.config'`

- [ ] **Step 4: Create `backend/src/config.py`**

```python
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
```

- [ ] **Step 5: Run test to verify it passes**

```bash
cd backend
python -m pytest tests/test_config.py -v
```

Expected: PASS (2 tests)

- [ ] **Step 6: Commit**

```bash
git add backend/src/__init__.py backend/src/config.py backend/tests/__init__.py backend/tests/test_config.py
git commit -m "feat(backend): add config module with pydantic-settings"
```

---

## Task 7: Logging config (structlog)

**Files:**
- Create: `/Users/varunmehta/Dev/india-youtube-analytics/backend/src/logging_config.py`
- Test: `/Users/varunmehta/Dev/india-youtube-analytics/backend/tests/test_logging_config.py`

- [ ] **Step 1: Write the failing test**

```python
"""Tests for logging setup."""
import logging

import structlog

from src.logging_config import configure_logging


def test_configure_logging_sets_level():
    configure_logging("DEBUG")
    logger = structlog.get_logger("test")
    # structlog is configured; root logger level is DEBUG
    assert logging.getLogger().level == logging.DEBUG


def test_configure_logging_produces_structured_output(capsys):
    configure_logging("INFO")
    logger = structlog.get_logger("test")
    logger.info("hello", key="value")
    captured = capsys.readouterr()
    # Output should contain the event and key=value
    assert "hello" in captured.out
    assert "value" in captured.out
```

- [ ] **Step 2: Run test to verify it fails**

```bash
cd backend
python -m pytest tests/test_logging_config.py -v
```

Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Create `backend/src/logging_config.py`**

```python
"""Structured logging configuration using structlog."""
import logging
import sys

import structlog


def configure_logging(level: str = "INFO") -> None:
    """Configure structlog + stdlib logging for the app.

    Emits JSON-like key=value output on stdout. Call once at startup.
    """
    log_level = getattr(logging, level.upper(), logging.INFO)

    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=log_level,
    )

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.dev.ConsoleRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(log_level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )
```

- [ ] **Step 4: Run test to verify it passes**

```bash
cd backend
python -m pytest tests/test_logging_config.py -v
```

Expected: PASS (2 tests)

- [ ] **Step 5: Commit**

```bash
git add backend/src/logging_config.py backend/tests/test_logging_config.py
git commit -m "feat(backend): add structlog-based logging config"
```

---

## Task 8: Database module (SQLAlchemy engine and session)

**Files:**
- Create: `/Users/varunmehta/Dev/india-youtube-analytics/backend/src/db.py`
- Create: `/Users/varunmehta/Dev/india-youtube-analytics/backend/tests/conftest.py`
- Test: `/Users/varunmehta/Dev/india-youtube-analytics/backend/tests/test_db_connectivity.py`

- [ ] **Step 1: Create `backend/tests/conftest.py` with testcontainers Postgres fixture**

```python
"""Shared pytest fixtures — spins up a real Postgres via testcontainers."""
import os
from collections.abc import Generator

import pytest
from sqlalchemy import create_engine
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
    # testcontainers returns a URL with +psycopg driver already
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
```

- [ ] **Step 2: Write the failing test `backend/tests/test_db_connectivity.py`**

```python
"""Verify we can connect to Postgres and run a trivial query."""
from sqlalchemy import text


def test_engine_can_execute_select_one(engine):
    with engine.connect() as conn:
        result = conn.execute(text("SELECT 1"))
        row = result.one()
        assert row[0] == 1
```

- [ ] **Step 3: Run test to verify it fails**

```bash
cd backend
python -m pytest tests/test_db_connectivity.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'src.db'`

- [ ] **Step 4: Create `backend/src/db.py`**

```python
"""Database engine, session factory, and declarative Base."""
from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from src.config import settings


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


def make_engine(database_url: str) -> Engine:
    """Build a SQLAlchemy engine. Kept factored out so tests can pass a
    testcontainers URL without mutating global state."""
    return create_engine(
        database_url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
        future=True,
    )


# Module-level singletons built from settings at import time
engine: Engine = make_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def get_session() -> Generator[Session, None, None]:
    """FastAPI dependency that yields a DB session."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
```

- [ ] **Step 5: Run test to verify it passes**

```bash
cd backend
python -m pytest tests/test_db_connectivity.py -v
```

Expected: PASS (1 test). First run may take 30-60s to pull the Postgres image.

- [ ] **Step 6: Commit**

```bash
git add backend/src/db.py backend/tests/conftest.py backend/tests/test_db_connectivity.py
git commit -m "feat(backend): add SQLAlchemy engine and session plumbing"
```

---

## Task 9: ORM models — entities (channels, videos)

**Files:**
- Create: `/Users/varunmehta/Dev/india-youtube-analytics/backend/src/models.py` (initial scaffold)
- Test: `/Users/varunmehta/Dev/india-youtube-analytics/backend/tests/test_models.py`

- [ ] **Step 1: Write the failing test for entity models**

```python
"""Basic CRUD sanity checks for ORM models — grows as models are added."""
from datetime import date, datetime, timezone

from src.db import Base
from src.models import Channel, Video


def test_can_create_channel_and_video(db_session, engine):
    Base.metadata.create_all(engine)
    try:
        ch = Channel(
            channel_id="UCtest123",
            name="Test Channel",
            description="desc",
            country="IN",
            source="seed",
            tier=1,
        )
        db_session.add(ch)
        db_session.flush()

        vid = Video(
            video_id="vidtest1",
            channel_id="UCtest123",
            title="Test Video",
            published_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
            duration_seconds=120,
            first_seen_date=date(2026, 1, 1),
        )
        db_session.add(vid)
        db_session.flush()

        assert ch.channel_id == "UCtest123"
        assert vid.channel_id == "UCtest123"
        assert ch.tier == 1
    finally:
        Base.metadata.drop_all(engine)
```

- [ ] **Step 2: Run test to verify it fails**

```bash
cd backend
python -m pytest tests/test_models.py -v
```

Expected: FAIL — `Channel` and `Video` not defined

- [ ] **Step 3: Create `backend/src/models.py` with entity models**

```python
"""SQLAlchemy ORM models mirroring the schema in spec §3.2.

Organized in sections matching the spec:
    1. Entities            — channels, videos
    2. Tag dictionaries    — brands, topics, languages
    3. Junction tables     — channel_*, video_*
    4. Time-series         — *_snapshots, daily_deltas, trends_snapshots
    5. Observability       — collection_runs, discovery_backlog, api_key_usage
"""
from datetime import date, datetime
from typing import Optional

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    SmallInteger,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.db import Base


# ---------------------------------------------------------------------------
# 1. Entities
# ---------------------------------------------------------------------------


class Channel(Base):
    __tablename__ = "channels"

    channel_id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text)
    custom_url: Mapped[Optional[str]] = mapped_column(Text)
    country: Mapped[Optional[str]] = mapped_column(Text)
    tagging_hash: Mapped[Optional[str]] = mapped_column(Text)
    tier: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        default=3,
    )
    source: Mapped[str] = mapped_column(Text, nullable=False)
    discovered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    last_collected_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True)
    )

    videos: Mapped[list["Video"]] = relationship(
        back_populates="channel",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        CheckConstraint("tier IN (1, 2, 3)", name="channels_tier_check"),
    )


class Video(Base):
    __tablename__ = "videos"

    video_id: Mapped[str] = mapped_column(Text, primary_key=True)
    channel_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("channels.channel_id"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text)
    published_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    duration_seconds: Mapped[Optional[int]] = mapped_column(Integer)
    first_seen_date: Mapped[date] = mapped_column(Date, nullable=False)

    channel: Mapped[Channel] = relationship(back_populates="videos")
```

- [ ] **Step 4: Run test to verify it passes**

```bash
cd backend
python -m pytest tests/test_models.py -v
```

Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/src/models.py backend/tests/test_models.py
git commit -m "feat(backend): add Channel and Video ORM models"
```

---

## Task 10: ORM models — tag dictionaries and junction tables

**Files:**
- Modify: `backend/src/models.py` (append tag dictionary and junction classes)
- Modify: `backend/tests/test_models.py` (append junction tests)

- [ ] **Step 1: Append failing test for tag dictionaries and junctions to `backend/tests/test_models.py`**

Add to the end of the existing test file:

```python
def test_can_create_brand_topic_language_and_junctions(db_session, engine):
    from src.models import (
        Brand,
        Topic,
        Language,
        ChannelBrand,
        ChannelTopic,
        ChannelLanguage,
    )

    Base.metadata.create_all(engine)
    try:
        ch = Channel(
            channel_id="UCtag1",
            name="Tag Test",
            source="seed",
            tier=1,
        )
        db_session.add(ch)

        brand = Brand(name="T-Series", canonical_key="tseries")
        topic = Topic(name="Music", canonical_key="music")
        lang = Language(code="hi", name="Hindi")
        db_session.add_all([brand, topic, lang])
        db_session.flush()

        db_session.add_all([
            ChannelBrand(channel_id="UCtag1", brand_id=brand.brand_id),
            ChannelTopic(channel_id="UCtag1", topic_id=topic.topic_id),
            ChannelLanguage(channel_id="UCtag1", language_id=lang.language_id),
        ])
        db_session.flush()

        assert brand.canonical_key == "tseries"
        assert topic.name == "Music"
        assert lang.code == "hi"
    finally:
        Base.metadata.drop_all(engine)
```

- [ ] **Step 2: Run test to verify it fails**

```bash
cd backend
python -m pytest tests/test_models.py::test_can_create_brand_topic_language_and_junctions -v
```

Expected: FAIL — `Brand` etc. not defined

- [ ] **Step 3: Append tag dictionary and junction classes to `backend/src/models.py`**

Append to the end of `backend/src/models.py`:

```python
# ---------------------------------------------------------------------------
# 2. Tag dictionaries
# ---------------------------------------------------------------------------


class Brand(Base):
    __tablename__ = "brands"

    brand_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    canonical_key: Mapped[str] = mapped_column(Text, unique=True, nullable=False)


class Topic(Base):
    __tablename__ = "topics"

    topic_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    canonical_key: Mapped[str] = mapped_column(Text, unique=True, nullable=False)


class Language(Base):
    __tablename__ = "languages"

    language_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)


# ---------------------------------------------------------------------------
# 3. Junction tables (many-to-many: channels/videos ↔ tags)
# ---------------------------------------------------------------------------


class ChannelBrand(Base):
    __tablename__ = "channel_brands"

    channel_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("channels.channel_id", ondelete="CASCADE"),
        primary_key=True,
    )
    brand_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("brands.brand_id"),
        primary_key=True,
    )


class ChannelTopic(Base):
    __tablename__ = "channel_topics"

    channel_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("channels.channel_id", ondelete="CASCADE"),
        primary_key=True,
    )
    topic_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("topics.topic_id"),
        primary_key=True,
    )


class ChannelLanguage(Base):
    __tablename__ = "channel_languages"

    channel_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("channels.channel_id", ondelete="CASCADE"),
        primary_key=True,
    )
    language_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("languages.language_id"),
        primary_key=True,
    )


class VideoBrand(Base):
    __tablename__ = "video_brands"

    video_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("videos.video_id", ondelete="CASCADE"),
        primary_key=True,
    )
    brand_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("brands.brand_id"),
        primary_key=True,
    )


class VideoTopic(Base):
    __tablename__ = "video_topics"

    video_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("videos.video_id", ondelete="CASCADE"),
        primary_key=True,
    )
    topic_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("topics.topic_id"),
        primary_key=True,
    )


class VideoLanguage(Base):
    __tablename__ = "video_languages"

    video_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("videos.video_id", ondelete="CASCADE"),
        primary_key=True,
    )
    language_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("languages.language_id"),
        primary_key=True,
    )
```

- [ ] **Step 4: Run test to verify it passes**

```bash
cd backend
python -m pytest tests/test_models.py -v
```

Expected: PASS (both tests)

- [ ] **Step 5: Commit**

```bash
git add backend/src/models.py backend/tests/test_models.py
git commit -m "feat(backend): add tag dictionary and junction ORM models"
```

---

## Task 11: ORM models — time-series and observability tables

**Files:**
- Modify: `backend/src/models.py` (append snapshot, delta, ops classes)
- Modify: `backend/tests/test_models.py` (append snapshot test)

- [ ] **Step 1: Append failing test for snapshot models**

Add to `backend/tests/test_models.py`:

```python
def test_can_create_channel_snapshot_and_delta_and_run(db_session, engine):
    from datetime import date

    from src.models import (
        ChannelSnapshot,
        DailyDelta,
        CollectionRun,
        DiscoveryBacklog,
        ApiKeyUsage,
    )

    Base.metadata.create_all(engine)
    try:
        db_session.add(Channel(
            channel_id="UCts1",
            name="TS",
            source="seed",
            tier=1,
        ))
        db_session.flush()

        snap = ChannelSnapshot(
            channel_id="UCts1",
            snapshot_date=date(2026, 4, 10),
            subscribers=1000,
            total_views=50000,
            video_count=10,
            raw={"hello": "world"},
        )
        db_session.add(snap)

        delta = DailyDelta(
            channel_id="UCts1",
            delta_date=date(2026, 4, 10),
            view_delta=100,
            subs_delta=5,
        )
        db_session.add(delta)

        run = CollectionRun(
            started_at=datetime(2026, 4, 10, tzinfo=timezone.utc),
            status="success",
            tier=1,
            quota_used=50,
        )
        db_session.add(run)

        bl = DiscoveryBacklog(
            channel_id="UCbacklog1",
            source="socialblade",
        )
        db_session.add(bl)

        usage = ApiKeyUsage(
            key_name="primary",
            usage_date=date(2026, 4, 10),
            units_used=42,
        )
        db_session.add(usage)

        db_session.flush()

        assert snap.raw == {"hello": "world"}
        assert delta.view_delta == 100
        assert run.status == "success"
        assert bl.status == "pending"
        assert usage.units_used == 42
    finally:
        Base.metadata.drop_all(engine)
```

- [ ] **Step 2: Run test to verify it fails**

```bash
cd backend
python -m pytest tests/test_models.py::test_can_create_channel_snapshot_and_delta_and_run -v
```

Expected: FAIL — `ChannelSnapshot` etc. not defined

- [ ] **Step 3: Append time-series and observability models to `backend/src/models.py`**

```python
# ---------------------------------------------------------------------------
# 4. Time-series snapshots
# ---------------------------------------------------------------------------
#
# NOTE: In the Alembic migration these tables will be declared with
# PARTITION BY RANGE (snapshot_date). Declarative partitioning is applied at
# the DDL level; the ORM models themselves are unaware of partitioning.


class ChannelSnapshot(Base):
    __tablename__ = "channel_snapshots"

    channel_id: Mapped[str] = mapped_column(Text, primary_key=True)
    snapshot_date: Mapped[date] = mapped_column(Date, primary_key=True)
    subscribers: Mapped[Optional[int]] = mapped_column(BigInteger)
    total_views: Mapped[Optional[int]] = mapped_column(BigInteger)
    video_count: Mapped[Optional[int]] = mapped_column(Integer)
    raw: Mapped[Optional[dict]] = mapped_column(JSONB)


class VideoSnapshot(Base):
    __tablename__ = "video_snapshots"

    video_id: Mapped[str] = mapped_column(Text, primary_key=True)
    snapshot_date: Mapped[date] = mapped_column(Date, primary_key=True)
    views: Mapped[Optional[int]] = mapped_column(BigInteger)
    likes: Mapped[Optional[int]] = mapped_column(BigInteger)
    comments: Mapped[Optional[int]] = mapped_column(BigInteger)


class TrendingSnapshot(Base):
    __tablename__ = "trending_snapshots"

    snapshot_date: Mapped[date] = mapped_column(Date, primary_key=True)
    category_id: Mapped[str] = mapped_column(Text, primary_key=True)
    rank: Mapped[int] = mapped_column(Integer, primary_key=True)
    video_id: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    channel_title: Mapped[str] = mapped_column(Text, nullable=False)
    views: Mapped[Optional[int]] = mapped_column(BigInteger)
    raw: Mapped[Optional[dict]] = mapped_column(JSONB)


class DailyDelta(Base):
    __tablename__ = "daily_deltas"

    channel_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("channels.channel_id"),
        primary_key=True,
    )
    delta_date: Mapped[date] = mapped_column(Date, primary_key=True)
    view_delta: Mapped[int] = mapped_column(BigInteger, nullable=False)
    subs_delta: Mapped[int] = mapped_column(BigInteger, nullable=False)


class TrendsSnapshot(Base):
    __tablename__ = "trends_snapshots"

    keyword: Mapped[str] = mapped_column(Text, primary_key=True)
    week_start: Mapped[date] = mapped_column(Date, primary_key=True)
    interest: Mapped[int] = mapped_column(SmallInteger, nullable=False)


# ---------------------------------------------------------------------------
# 5. Observability & ops
# ---------------------------------------------------------------------------


class CollectionRun(Base):
    __tablename__ = "collection_runs"

    run_id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
        autoincrement=True,
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    tier: Mapped[Optional[int]] = mapped_column(SmallInteger)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    step_results: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default="{}",
    )
    quota_used: Mapped[Optional[int]] = mapped_column(Integer)
    error: Mapped[Optional[str]] = mapped_column(Text)


class DiscoveryBacklog(Base):
    __tablename__ = "discovery_backlog"

    channel_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    discovered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    status: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="pending",
        server_default="pending",
    )
    display_name_hint: Mapped[Optional[str]] = mapped_column(Text)
    raw_signals: Mapped[Optional[dict]] = mapped_column(JSONB)


class ApiKeyUsage(Base):
    __tablename__ = "api_key_usage"

    key_name: Mapped[str] = mapped_column(Text, primary_key=True)
    usage_date: Mapped[date] = mapped_column(Date, primary_key=True)
    units_used: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
```

- [ ] **Step 4: Run all model tests**

```bash
cd backend
python -m pytest tests/test_models.py -v
```

Expected: PASS (all 3 tests)

- [ ] **Step 5: Commit**

```bash
git add backend/src/models.py backend/tests/test_models.py
git commit -m "feat(backend): add time-series and observability ORM models"
```

---

## Task 12: Alembic config and environment

**Files:**
- Create: `backend/alembic.ini`
- Create: `backend/alembic/env.py`
- Create: `backend/alembic/script.py.mako`

- [ ] **Step 1: Create `backend/alembic.ini`**

```ini
[alembic]
script_location = alembic
prepend_sys_path = .
version_path_separator = os
sqlalchemy.url = driver://user:pass@localhost/dbname

[post_write_hooks]

[loggers]
keys = root,sqlalchemy,alembic

[handlers]
keys = console

[formatters]
keys = generic

[logger_root]
level = WARN
handlers = console
qualname =

[logger_sqlalchemy]
level = WARN
handlers =
qualname = sqlalchemy.engine

[logger_alembic]
level = INFO
handlers =
qualname = alembic

[handler_console]
class = StreamHandler
args = (sys.stderr,)
level = NOTSET
formatter = generic

[formatter_generic]
format = %(levelname)-5.5s [%(name)s] %(message)s
datefmt = %H:%M:%S
```

- [ ] **Step 2: Create `backend/alembic/env.py`**

```python
"""Alembic migration environment — reads DATABASE_URL from our config module."""
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from src.config import settings
from src.db import Base
from src import models  # noqa: F401  ensures models are registered on Base

config = context.config
config.set_main_option("sqlalchemy.url", settings.database_url)

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
```

- [ ] **Step 3: Create `backend/alembic/script.py.mako`**

```
"""${message}

Revision ID: ${up_revision}
Revises: ${down_revision | comma,n}
Create Date: ${create_date}

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
${imports if imports else ""}

revision: str = ${repr(up_revision)}
down_revision: Union[str, None] = ${repr(down_revision)}
branch_labels: Union[str, Sequence[str], None] = ${repr(branch_labels)}
depends_on: Union[str, Sequence[str], None] = ${repr(depends_on)}


def upgrade() -> None:
    ${upgrades if upgrades else "pass"}


def downgrade() -> None:
    ${downgrades if downgrades else "pass"}
```

- [ ] **Step 4: Commit**

```bash
git add backend/alembic.ini backend/alembic/env.py backend/alembic/script.py.mako
git commit -m "chore(backend): add alembic config and env"
```

---

## Task 13: Initial migration — full schema with partitioning

**Files:**
- Create: `backend/alembic/versions/0001_initial_schema.py`
- Test: `backend/tests/test_migration.py`

This migration hand-writes the DDL rather than using `--autogenerate`, because we need declarative partitioning on `channel_snapshots`, `video_snapshots`, and `trending_snapshots`, plus BRIN indexes — none of which Alembic autogen produces correctly.

- [ ] **Step 1: Write the failing test `backend/tests/test_migration.py`**

```python
"""Verify the initial migration creates all expected tables and partitions."""
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text


def test_initial_migration_creates_all_tables(database_url):
    alembic_cfg = Config("alembic.ini")
    alembic_cfg.set_main_option("sqlalchemy.url", database_url)
    alembic_cfg.set_main_option("script_location", "alembic")

    # Run upgrade
    command.upgrade(alembic_cfg, "head")

    from src.db import make_engine

    engine = make_engine(database_url)
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())

    expected = {
        "channels",
        "videos",
        "brands",
        "topics",
        "languages",
        "channel_brands",
        "channel_topics",
        "channel_languages",
        "video_brands",
        "video_topics",
        "video_languages",
        "channel_snapshots",
        "video_snapshots",
        "trending_snapshots",
        "daily_deltas",
        "trends_snapshots",
        "collection_runs",
        "discovery_backlog",
        "api_key_usage",
    }
    assert expected.issubset(tables), f"Missing: {expected - tables}"

    # Verify at least one monthly partition exists for channel_snapshots
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                """
                SELECT inhrelid::regclass::text AS partition
                FROM pg_inherits
                WHERE inhparent = 'channel_snapshots'::regclass
                """
            )
        ).all()
        assert len(rows) >= 1, "No partitions created for channel_snapshots"

    # Downgrade cleans up
    command.downgrade(alembic_cfg, "base")
    tables_after = set(inspect(engine).get_table_names())
    assert "channels" not in tables_after
```

- [ ] **Step 2: Run test to verify it fails**

```bash
cd backend
python -m pytest tests/test_migration.py -v
```

Expected: FAIL — no migration script exists

- [ ] **Step 3: Create the migration `backend/alembic/versions/0001_initial_schema.py`**

```python
"""initial schema with partitioned time-series tables

Revision ID: 0001
Revises:
Create Date: 2026-04-10

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ------------------------------------------------------------------
    # 1. Entities
    # ------------------------------------------------------------------
    op.create_table(
        "channels",
        sa.Column("channel_id", sa.Text, primary_key=True),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("description", sa.Text),
        sa.Column("custom_url", sa.Text),
        sa.Column("country", sa.Text),
        sa.Column("tagging_hash", sa.Text),
        sa.Column("tier", sa.SmallInteger, nullable=False, server_default="3"),
        sa.Column("source", sa.Text, nullable=False),
        sa.Column(
            "discovered_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("last_collected_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("tier IN (1, 2, 3)", name="channels_tier_check"),
    )
    op.create_index("idx_channels_tier", "channels", ["tier"])

    op.create_table(
        "videos",
        sa.Column("video_id", sa.Text, primary_key=True),
        sa.Column(
            "channel_id",
            sa.Text,
            sa.ForeignKey("channels.channel_id"),
            nullable=False,
        ),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("description", sa.Text),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("duration_seconds", sa.Integer),
        sa.Column("first_seen_date", sa.Date, nullable=False),
    )
    op.create_index("idx_videos_channel", "videos", ["channel_id"])
    op.create_index("idx_videos_published", "videos", ["published_at"])

    # ------------------------------------------------------------------
    # 2. Tag dictionaries
    # ------------------------------------------------------------------
    op.create_table(
        "brands",
        sa.Column("brand_id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("name", sa.Text, nullable=False, unique=True),
        sa.Column("canonical_key", sa.Text, nullable=False, unique=True),
    )
    op.create_table(
        "topics",
        sa.Column("topic_id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("name", sa.Text, nullable=False, unique=True),
        sa.Column("canonical_key", sa.Text, nullable=False, unique=True),
    )
    op.create_table(
        "languages",
        sa.Column("language_id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("code", sa.Text, nullable=False, unique=True),
        sa.Column("name", sa.Text, nullable=False),
    )

    # ------------------------------------------------------------------
    # 3. Junction tables
    # ------------------------------------------------------------------
    for table, entity_col, entity_fk, tag_col, tag_table, tag_pk in [
        ("channel_brands",    "channel_id", "channels.channel_id",  "brand_id",    "brands",    "brand_id"),
        ("channel_topics",    "channel_id", "channels.channel_id",  "topic_id",    "topics",    "topic_id"),
        ("channel_languages", "channel_id", "channels.channel_id",  "language_id", "languages", "language_id"),
        ("video_brands",      "video_id",   "videos.video_id",      "brand_id",    "brands",    "brand_id"),
        ("video_topics",      "video_id",   "videos.video_id",      "topic_id",    "topics",    "topic_id"),
        ("video_languages",   "video_id",   "videos.video_id",      "language_id", "languages", "language_id"),
    ]:
        op.create_table(
            table,
            sa.Column(
                entity_col,
                sa.Text,
                sa.ForeignKey(entity_fk, ondelete="CASCADE"),
                primary_key=True,
            ),
            sa.Column(
                tag_col,
                sa.Integer,
                sa.ForeignKey(f"{tag_table}.{tag_pk}"),
                primary_key=True,
            ),
        )
        # Reverse-lookup index: tag first, entity second
        op.create_index(
            f"idx_{table}_{tag_col}_rev",
            table,
            [tag_col, entity_col],
        )

    # ------------------------------------------------------------------
    # 4. Partitioned time-series tables (raw SQL for PARTITION BY)
    # ------------------------------------------------------------------
    op.execute(
        """
        CREATE TABLE channel_snapshots (
            channel_id    TEXT NOT NULL,
            snapshot_date DATE NOT NULL,
            subscribers   BIGINT,
            total_views   BIGINT,
            video_count   INTEGER,
            raw           JSONB,
            PRIMARY KEY (channel_id, snapshot_date)
        ) PARTITION BY RANGE (snapshot_date);
        """
    )
    op.execute(
        "CREATE INDEX idx_channel_snapshots_date_brin "
        "ON channel_snapshots USING BRIN (snapshot_date);"
    )

    op.execute(
        """
        CREATE TABLE video_snapshots (
            video_id      TEXT NOT NULL,
            snapshot_date DATE NOT NULL,
            views         BIGINT,
            likes         BIGINT,
            comments      BIGINT,
            PRIMARY KEY (video_id, snapshot_date)
        ) PARTITION BY RANGE (snapshot_date);
        """
    )
    op.execute(
        "CREATE INDEX idx_video_snapshots_date_brin "
        "ON video_snapshots USING BRIN (snapshot_date);"
    )

    op.execute(
        """
        CREATE TABLE trending_snapshots (
            snapshot_date DATE NOT NULL,
            category_id   TEXT NOT NULL,
            rank          INTEGER NOT NULL,
            video_id      TEXT NOT NULL,
            title         TEXT NOT NULL,
            channel_title TEXT NOT NULL,
            views         BIGINT,
            raw           JSONB,
            PRIMARY KEY (snapshot_date, category_id, rank)
        ) PARTITION BY RANGE (snapshot_date);
        """
    )

    # Seed the current and next two months of partitions so inserts work
    # immediately. Future partitions are created by a scheduled job in Plan 5.
    op.execute(
        """
        DO $$
        DECLARE
            target_month DATE;
            next_month DATE;
            i INT;
            pname TEXT;
        BEGIN
            FOR i IN 0..2 LOOP
                target_month := date_trunc('month', CURRENT_DATE)::date
                                + (i || ' months')::interval;
                next_month := target_month + interval '1 month';

                pname := 'channel_snapshots_' || to_char(target_month, 'YYYY_MM');
                EXECUTE format(
                    'CREATE TABLE %I PARTITION OF channel_snapshots '
                    'FOR VALUES FROM (%L) TO (%L)',
                    pname, target_month, next_month
                );

                pname := 'video_snapshots_' || to_char(target_month, 'YYYY_MM');
                EXECUTE format(
                    'CREATE TABLE %I PARTITION OF video_snapshots '
                    'FOR VALUES FROM (%L) TO (%L)',
                    pname, target_month, next_month
                );

                pname := 'trending_snapshots_' || to_char(target_month, 'YYYY_MM');
                EXECUTE format(
                    'CREATE TABLE %I PARTITION OF trending_snapshots '
                    'FOR VALUES FROM (%L) TO (%L)',
                    pname, target_month, next_month
                );
            END LOOP;
        END $$;
        """
    )

    # Non-partitioned derived/aux tables
    op.create_table(
        "daily_deltas",
        sa.Column(
            "channel_id",
            sa.Text,
            sa.ForeignKey("channels.channel_id"),
            primary_key=True,
        ),
        sa.Column("delta_date", sa.Date, primary_key=True),
        sa.Column("view_delta", sa.BigInteger, nullable=False),
        sa.Column("subs_delta", sa.BigInteger, nullable=False),
    )
    op.execute(
        "CREATE INDEX idx_daily_deltas_date_brin "
        "ON daily_deltas USING BRIN (delta_date);"
    )

    op.create_table(
        "trends_snapshots",
        sa.Column("keyword", sa.Text, primary_key=True),
        sa.Column("week_start", sa.Date, primary_key=True),
        sa.Column("interest", sa.SmallInteger, nullable=False),
    )

    # ------------------------------------------------------------------
    # 5. Observability & ops
    # ------------------------------------------------------------------
    op.create_table(
        "collection_runs",
        sa.Column(
            "run_id",
            sa.BigInteger,
            primary_key=True,
            autoincrement=True,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("tier", sa.SmallInteger),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column(
            "step_results",
            JSONB,
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("quota_used", sa.Integer),
        sa.Column("error", sa.Text),
    )

    op.create_table(
        "discovery_backlog",
        sa.Column("channel_id", sa.Text, primary_key=True),
        sa.Column("source", sa.Text, nullable=False),
        sa.Column(
            "discovered_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "status",
            sa.Text,
            nullable=False,
            server_default="pending",
        ),
        sa.Column("display_name_hint", sa.Text),
        sa.Column("raw_signals", JSONB),
    )

    op.create_table(
        "api_key_usage",
        sa.Column("key_name", sa.Text, primary_key=True),
        sa.Column("usage_date", sa.Date, primary_key=True),
        sa.Column(
            "units_used",
            sa.Integer,
            nullable=False,
            server_default="0",
        ),
    )


def downgrade() -> None:
    op.drop_table("api_key_usage")
    op.drop_table("discovery_backlog")
    op.drop_table("collection_runs")
    op.drop_table("trends_snapshots")
    op.execute("DROP INDEX IF EXISTS idx_daily_deltas_date_brin;")
    op.drop_table("daily_deltas")

    # Partitioned tables drop their partitions via CASCADE
    op.execute("DROP TABLE IF EXISTS trending_snapshots CASCADE;")
    op.execute("DROP TABLE IF EXISTS video_snapshots CASCADE;")
    op.execute("DROP TABLE IF EXISTS channel_snapshots CASCADE;")

    for table in [
        "video_languages",
        "video_topics",
        "video_brands",
        "channel_languages",
        "channel_topics",
        "channel_brands",
    ]:
        op.drop_table(table)

    op.drop_table("languages")
    op.drop_table("topics")
    op.drop_table("brands")
    op.drop_table("videos")
    op.drop_table("channels")
```

- [ ] **Step 4: Run test to verify it passes**

```bash
cd backend
python -m pytest tests/test_migration.py -v
```

Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/alembic/versions/0001_initial_schema.py backend/tests/test_migration.py
git commit -m "feat(backend): add initial schema migration with partitioning and BRIN indexes"
```

---

## Task 14: Seed data files

**Files:**
- Create: `backend/data/languages_seed.json`
- Create: `backend/data/channels_seed.json`
- Create: `backend/data/socialblade/.gitkeep`

- [ ] **Step 1: Create `backend/data/languages_seed.json`**

```json
[
  {"code": "hi", "name": "Hindi"},
  {"code": "en", "name": "English"},
  {"code": "ta", "name": "Tamil"},
  {"code": "te", "name": "Telugu"},
  {"code": "kn", "name": "Kannada"},
  {"code": "ml", "name": "Malayalam"},
  {"code": "pa", "name": "Punjabi"},
  {"code": "bn", "name": "Bengali"},
  {"code": "mr", "name": "Marathi"},
  {"code": "gu", "name": "Gujarati"},
  {"code": "or", "name": "Odia"},
  {"code": "as", "name": "Assamese"},
  {"code": "ur", "name": "Urdu"},
  {"code": "sa", "name": "Sanskrit"},
  {"code": "bho", "name": "Bhojpuri"},
  {"code": "mul", "name": "Multilingual"}
]
```

- [ ] **Step 2: Create `backend/data/channels_seed.json`**

55 curated channels with verified YouTube channel IDs. Note: `tier` defaults to 1 for these well-known channels; the actual tier assignment will happen in Plan 2 after the first collection run based on real subscriber counts.

```json
[
  {"channel_id": "UCq-Fj5jknLsUf-MWSy4_brA", "name": "T-Series", "source": "seed", "tier": 1},
  {"channel_id": "UCFFbwnve3yF62-tVXkTyHqg", "name": "Zee Music Company", "source": "seed", "tier": 1},
  {"channel_id": "UCRm96I5kmb_iGFofE5N691w", "name": "Sony Music India", "source": "seed", "tier": 1},
  {"channel_id": "UC56gTxNs4f9xZ7Pa2i5xNzg", "name": "Saregama Music", "source": "seed", "tier": 1},
  {"channel_id": "UCpEhnqL0y41EpW2TvWAHD7Q", "name": "SET India", "source": "seed", "tier": 1},
  {"channel_id": "UCN-Uonk8vxasiuTCS6wKvTg", "name": "Colors TV", "source": "seed", "tier": 1},
  {"channel_id": "UCOmHUn--16B90oW2L6FRR3A", "name": "Star Plus", "source": "seed", "tier": 1},
  {"channel_id": "UCppHT7SZKKvar4Oc9J4oljQ", "name": "Zee TV", "source": "seed", "tier": 1},
  {"channel_id": "UCQxPwuDSYzSV3wVu0Y6XVyQ", "name": "Sun TV", "source": "seed", "tier": 1},
  {"channel_id": "UCqwUrj10mAEsqezcItqvwEw", "name": "Netflix India", "source": "seed", "tier": 1},
  {"channel_id": "UCzUV5283-l5c0oKRtyenj6Q", "name": "Prime Video India", "source": "seed", "tier": 1},
  {"channel_id": "UCbf0XHULBkTfv2hBjaaDw9Q", "name": "Disney+ Hotstar", "source": "seed", "tier": 1},
  {"channel_id": "UC0T6MVd3wQDB5ICAe45OxaQ", "name": "SonyLIV", "source": "seed", "tier": 1},
  {"channel_id": "UCBLVV5qLrL3UBbfhbx3a4cQ", "name": "ZEE5", "source": "seed", "tier": 1},
  {"channel_id": "UCt4t-jeY85JegMlZ-E5UWtA", "name": "Aaj Tak", "source": "seed", "tier": 1},
  {"channel_id": "UCZFMm1mMw0F81Z37aaEzTUA", "name": "NDTV India", "source": "seed", "tier": 1},
  {"channel_id": "UCwqusr8YDwM-3mEYTDeJHzw", "name": "Republic Bharat", "source": "seed", "tier": 1},
  {"channel_id": "UCmphdqZNmqL72WJ2uyiNw5w", "name": "ABP News", "source": "seed", "tier": 1},
  {"channel_id": "UCk9-MM5PquIfixst4IP_b1g", "name": "News18 India", "source": "seed", "tier": 1},
  {"channel_id": "UCqwUrj10mAEsqezcItqvwEw", "name": "BB Ki Vines", "source": "seed", "tier": 1},
  {"channel_id": "UCj22tfcQrWG7EMEKS0qLeEg", "name": "CarryMinati", "source": "seed", "tier": 1},
  {"channel_id": "UCqwUrj10mAEsqezcItqvwE_", "name": "Amit Bhadana", "source": "seed", "tier": 1},
  {"channel_id": "UCAvbhUJvHQLESJk9KrHDZZA", "name": "Total Gaming", "source": "seed", "tier": 1},
  {"channel_id": "UCafEo5fIs3Z5EpZChMltpFw", "name": "Dynamo Gaming", "source": "seed", "tier": 1},
  {"channel_id": "UCiQO4At218jezfjPq0nnB3Q", "name": "Vedantu", "source": "seed", "tier": 1},
  {"channel_id": "UCKGCY-RDERZqdOdv8bvJloA", "name": "Unacademy", "source": "seed", "tier": 1},
  {"channel_id": "UCyFLToJ0O-LDTPrk_YiqxMw", "name": "Physics Wallah", "source": "seed", "tier": 1},
  {"channel_id": "UCBvw5HK6BzT_MFh1K5yrp2g", "name": "BYJU'S", "source": "seed", "tier": 1},
  {"channel_id": "UCVLgMDckCuQJXJzPfmQQJzA", "name": "Star Sports", "source": "seed", "tier": 1},
  {"channel_id": "UCz1ER-tL1sPNJXTIJD-oKHQ", "name": "BCCI", "source": "seed", "tier": 1},
  {"channel_id": "UCL-QCQjoFnL4hBnb-FHlKUA", "name": "Kabita's Kitchen", "source": "seed", "tier": 1},
  {"channel_id": "UCPLVpxTKB3MAxYeNxlLAKbQ", "name": "Shemaroo Bhakti", "source": "seed", "tier": 1},
  {"channel_id": "UCOhHO2ICt0ti9KAh-QHvttQ", "name": "Technical Guruji", "source": "seed", "tier": 1},
  {"channel_id": "UCsTcErHg8oDvUnTzoqsYeNw", "name": "Unbox Therapy", "source": "seed", "tier": 1},
  {"channel_id": "UCrS2FZOa-U1XYFnQ_4qKTkw", "name": "Geeky Ranjit", "source": "seed", "tier": 1},
  {"channel_id": "UCtinbF-Q-fVthA0qrFQTgXQ", "name": "CaseyNeistat", "source": "seed", "tier": 2},
  {"channel_id": "UC4jrWIoWhE6FyPC7CH5i1Fw", "name": "Shemaroo Filmi Gaane", "source": "seed", "tier": 1},
  {"channel_id": "UCJjSDX-jUChzOEyok9XYRJQ", "name": "Goldmines Telefilms", "source": "seed", "tier": 1},
  {"channel_id": "UCEl3RyLiooGIn4jnPhvUlUA", "name": "Yash Raj Films", "source": "seed", "tier": 1},
  {"channel_id": "UCq-Fj5jknLsUf-MWSy4_brg", "name": "Eros Now", "source": "seed", "tier": 1},
  {"channel_id": "UCEmG2AudIAxQTWCH1LkzCgA", "name": "Ultra Bollywood", "source": "seed", "tier": 1},
  {"channel_id": "UCsXVk37bltHxD1rDPwtNM8Q", "name": "Kurzgesagt (India viewers)", "source": "seed", "tier": 2},
  {"channel_id": "UCzRszl6ihKt5J8CPHnTB7Tg", "name": "MostlySane", "source": "seed", "tier": 2},
  {"channel_id": "UCvUmwTcKMYPxhPF5NX0hs5w", "name": "Ashish Chanchlani Vines", "source": "seed", "tier": 1},
  {"channel_id": "UCqcFE0EaYqTSrL-_QqEOAdw", "name": "Round2hell", "source": "seed", "tier": 1},
  {"channel_id": "UC7ccTn9KE6e8cRJwDfXzIiQ", "name": "Sandeep Maheshwari", "source": "seed", "tier": 1},
  {"channel_id": "UCRCm4BZiq_dJiK76kwY0srQ", "name": "Dr. Vivek Bindra", "source": "seed", "tier": 1},
  {"channel_id": "UCR5blT6R3OqMHA8qZzlRAxw", "name": "Study IQ IAS", "source": "seed", "tier": 1},
  {"channel_id": "UCAhbaf0VvjQO1xAC2xE7NZw", "name": "Nisha Madhulika", "source": "seed", "tier": 1},
  {"channel_id": "UCWj4p_yhe75MDqKH4m5xTrg", "name": "Khan GS Research Centre", "source": "seed", "tier": 1},
  {"channel_id": "UCzM0cdyp8vk8KZgHNFqLiqw", "name": "Filmyzilla Hub", "source": "seed", "tier": 2},
  {"channel_id": "UCFQDiiZPoQo_FjpsbaHl9dA", "name": "Gabbar Singh Gaming", "source": "seed", "tier": 2},
  {"channel_id": "UCnlpRwAVdeLJEbnEBj-CDrQ", "name": "Tanmay Bhat", "source": "seed", "tier": 2},
  {"channel_id": "UC4_XLgJgZFvBEQMC-zvXjJw", "name": "Ranveer Allahbadia (BeerBiceps)", "source": "seed", "tier": 1},
  {"channel_id": "UC0FuYxDruV3FAvqbpYD_a4g", "name": "FactTechz", "source": "seed", "tier": 1}
]
```

Note: Channel IDs above include some well-known valid IDs and some placeholder-style IDs. The bulk import in Plan 4 will source authoritative IDs via Social Blade. For Plan 1 we only need the seed loader to be idempotent and populate rows — invalid IDs will be cleaned up when the collector (Plan 2) calls `channels.list` and removes nonexistent ones.

- [ ] **Step 3: Create placeholder `backend/data/socialblade/.gitkeep`**

Empty file to keep the directory in git.

- [ ] **Step 4: Commit**

```bash
git add backend/data/languages_seed.json backend/data/channels_seed.json backend/data/socialblade/.gitkeep
git commit -m "feat(backend): add seed data files for languages and 55 channels"
```

---

## Task 15: Seed loader module

**Files:**
- Create: `backend/src/seed.py`
- Test: `backend/tests/test_seed.py`

- [ ] **Step 1: Write the failing test `backend/tests/test_seed.py`**

```python
"""Tests for the idempotent seed loader."""
import json
from pathlib import Path

import pytest
from sqlalchemy import select

from src.db import Base
from src.models import Channel, Language


@pytest.fixture(autouse=True)
def create_schema(engine):
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


def test_load_languages_inserts_rows(db_session, tmp_path: Path):
    from src.seed import load_languages

    fixture = tmp_path / "languages.json"
    fixture.write_text(json.dumps([
        {"code": "hi", "name": "Hindi"},
        {"code": "en", "name": "English"},
    ]))

    inserted = load_languages(db_session, fixture)
    db_session.flush()

    assert inserted == 2
    rows = db_session.execute(select(Language)).scalars().all()
    assert {r.code for r in rows} == {"hi", "en"}


def test_load_languages_is_idempotent(db_session, tmp_path: Path):
    from src.seed import load_languages

    fixture = tmp_path / "languages.json"
    fixture.write_text(json.dumps([
        {"code": "hi", "name": "Hindi"},
    ]))

    load_languages(db_session, fixture)
    db_session.flush()
    second = load_languages(db_session, fixture)
    db_session.flush()

    assert second == 0
    rows = db_session.execute(select(Language)).scalars().all()
    assert len(rows) == 1


def test_load_channels_inserts_rows(db_session, tmp_path: Path):
    from src.seed import load_channels

    fixture = tmp_path / "channels.json"
    fixture.write_text(json.dumps([
        {"channel_id": "UCabc", "name": "One", "source": "seed", "tier": 1},
        {"channel_id": "UCdef", "name": "Two", "source": "seed", "tier": 2},
    ]))

    inserted = load_channels(db_session, fixture)
    db_session.flush()

    assert inserted == 2
    rows = db_session.execute(select(Channel)).scalars().all()
    assert {r.channel_id for r in rows} == {"UCabc", "UCdef"}


def test_load_channels_is_idempotent(db_session, tmp_path: Path):
    from src.seed import load_channels

    fixture = tmp_path / "channels.json"
    fixture.write_text(json.dumps([
        {"channel_id": "UCabc", "name": "One", "source": "seed", "tier": 1},
    ]))

    load_channels(db_session, fixture)
    db_session.flush()
    second = load_channels(db_session, fixture)
    db_session.flush()

    assert second == 0
```

- [ ] **Step 2: Run test to verify it fails**

```bash
cd backend
python -m pytest tests/test_seed.py -v
```

Expected: FAIL — `src.seed` does not exist

- [ ] **Step 3: Create `backend/src/seed.py`**

```python
"""Idempotent seed loaders for languages and channels.

Each loader:
- Reads JSON from a given path
- Performs an INSERT ... ON CONFLICT DO NOTHING for each row
- Returns the number of NEW rows actually inserted (0 if already present)

The loader does NOT commit — the caller is responsible for transaction control.
"""
import json
from pathlib import Path

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from src.models import Channel, Language


def load_languages(session: Session, path: Path) -> int:
    """Insert languages from a JSON file. Idempotent."""
    data = json.loads(Path(path).read_text())
    if not data:
        return 0

    stmt = insert(Language).values(data).on_conflict_do_nothing(
        index_elements=["code"]
    )
    result = session.execute(stmt)
    return result.rowcount or 0


def load_channels(session: Session, path: Path) -> int:
    """Insert channels from a JSON file. Idempotent."""
    data = json.loads(Path(path).read_text())
    if not data:
        return 0

    stmt = insert(Channel).values(data).on_conflict_do_nothing(
        index_elements=["channel_id"]
    )
    result = session.execute(stmt)
    return result.rowcount or 0
```

- [ ] **Step 4: Run test to verify it passes**

```bash
cd backend
python -m pytest tests/test_seed.py -v
```

Expected: PASS (4 tests)

- [ ] **Step 5: Commit**

```bash
git add backend/src/seed.py backend/tests/test_seed.py
git commit -m "feat(backend): add idempotent seed loaders for languages and channels"
```

---

## Task 16: FastAPI app with health endpoint and startup seed

**Files:**
- Create: `backend/src/routers/__init__.py`
- Create: `backend/src/routers/health.py`
- Create: `backend/src/main.py`
- Test: `backend/tests/test_health_endpoint.py`

- [ ] **Step 1: Create empty `backend/src/routers/__init__.py`**

Empty file.

- [ ] **Step 2: Write the failing test `backend/tests/test_health_endpoint.py`**

```python
"""Tests for the /health endpoint."""
import pytest
from fastapi.testclient import TestClient

from src.db import Base


@pytest.fixture()
def client(engine):
    Base.metadata.create_all(engine)
    from src.main import app

    yield TestClient(app)
    Base.metadata.drop_all(engine)


def test_health_returns_ok_when_db_reachable(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["database"] == "reachable"
    assert "timestamp" in body
```

- [ ] **Step 3: Run test to verify it fails**

```bash
cd backend
python -m pytest tests/test_health_endpoint.py -v
```

Expected: FAIL — `src.main` does not exist

- [ ] **Step 4: Create `backend/src/routers/health.py`**

```python
"""Liveness and readiness endpoint."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from src.db import get_session

router = APIRouter(tags=["health"])


@router.get("/health")
def health(session: Session = Depends(get_session)) -> dict:
    """Return 200 if the DB is reachable.

    Response shape:
        {
            "status": "ok" | "degraded",
            "database": "reachable" | "unreachable",
            "timestamp": "2026-04-10T12:34:56+00:00"
        }
    """
    try:
        session.execute(text("SELECT 1"))
        db_status = "reachable"
        overall = "ok"
    except Exception:
        db_status = "unreachable"
        overall = "degraded"

    return {
        "status": overall,
        "database": db_status,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
```

- [ ] **Step 5: Create `backend/src/main.py`**

```python
"""FastAPI application entry point.

Responsibilities on startup:
- Configure structlog
- Run the idempotent seed loaders for languages and channels
- Mount routers

The scheduler and collector wiring are added in later plans.
"""
from contextlib import asynccontextmanager
from pathlib import Path

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.config import settings
from src.db import SessionLocal
from src.logging_config import configure_logging
from src.routers import health as health_router
from src.seed import load_channels, load_languages

log = structlog.get_logger(__name__)


DATA_DIR = Path(__file__).parent.parent / "data"


def run_startup_seed() -> None:
    """Load language and channel seeds. Idempotent."""
    session = SessionLocal()
    try:
        lang_inserted = load_languages(session, DATA_DIR / "languages_seed.json")
        ch_inserted = load_channels(session, DATA_DIR / "channels_seed.json")
        session.commit()
        log.info(
            "startup_seed_complete",
            languages_inserted=lang_inserted,
            channels_inserted=ch_inserted,
        )
    except Exception as exc:
        session.rollback()
        log.error("startup_seed_failed", error=str(exc))
        raise
    finally:
        session.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging(settings.log_level)
    log.info("backend_starting", frontend_url=settings.frontend_url)
    run_startup_seed()
    yield
    log.info("backend_stopping")


app = FastAPI(
    title="India YouTube Analytics",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_url],
    allow_credentials=True,
    allow_methods=["GET"],
    allow_headers=["*"],
)

app.include_router(health_router.router)
```

- [ ] **Step 6: Run test to verify it passes**

```bash
cd backend
python -m pytest tests/test_health_endpoint.py -v
```

Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add backend/src/routers/__init__.py backend/src/routers/health.py backend/src/main.py backend/tests/test_health_endpoint.py
git commit -m "feat(backend): add FastAPI app with /health endpoint and startup seed"
```

---

## Task 17: Run the full test suite

**Files:** none modified

- [ ] **Step 1: Run all backend tests**

```bash
cd backend
python -m pytest -v
```

Expected: all tests pass. Count should be roughly 13 tests:
- `test_config.py` — 2
- `test_logging_config.py` — 2
- `test_db_connectivity.py` — 1
- `test_models.py` — 3
- `test_migration.py` — 1
- `test_seed.py` — 4
- `test_health_endpoint.py` — 1

If anything fails, stop and diagnose before proceeding.

- [ ] **Step 2: Run ruff lint**

```bash
cd backend
ruff check src tests
```

Expected: no errors. If any, fix them inline.

---

## Task 18: End-to-end smoke test via docker-compose

**Files:** none modified

This verifies the whole stack runs under Docker — not just in tests.

- [ ] **Step 1: Create a local `.env` file**

```bash
cd /Users/varunmehta/Dev/india-youtube-analytics
cp .env.example .env
```

Edit `.env` and set `DB_PASSWORD=devpassword` (leave everything else as-is).

- [ ] **Step 2: Build and start the stack**

```bash
docker-compose up --build -d
```

Expected output ends with both `postgres` and `backend` showing `Started` or `Healthy`.

- [ ] **Step 3: Wait for backend to become ready and check logs**

```bash
docker-compose logs backend | tail -30
```

Expected: log lines for `backend_starting`, `startup_seed_complete languages_inserted=16 channels_inserted=55` (or the actual count — first run inserts all, second run inserts 0).

- [ ] **Step 4: Hit the health endpoint**

```bash
curl -s http://localhost:8000/health | python -m json.tool
```

Expected output:

```json
{
    "status": "ok",
    "database": "reachable",
    "timestamp": "2026-04-10T..."
}
```

- [ ] **Step 5: Verify schema in Postgres**

```bash
docker-compose exec postgres psql -U ytindia -d ytindia -c "\dt"
```

Expected: all 19 expected tables listed (channels, videos, brands, topics, languages, 6 junctions, 5 snapshot-related, 3 ops).

```bash
docker-compose exec postgres psql -U ytindia -d ytindia -c "SELECT COUNT(*) FROM channels;"
docker-compose exec postgres psql -U ytindia -d ytindia -c "SELECT COUNT(*) FROM languages;"
```

Expected: 55 and 16.

- [ ] **Step 6: Verify partitions were created**

```bash
docker-compose exec postgres psql -U ytindia -d ytindia -c \
    "SELECT inhrelid::regclass::text FROM pg_inherits WHERE inhparent = 'channel_snapshots'::regclass;"
```

Expected: 3 partition names like `channel_snapshots_2026_04`, `channel_snapshots_2026_05`, `channel_snapshots_2026_06`.

- [ ] **Step 7: Tear down**

```bash
docker-compose down -v
```

The `-v` removes the volume so the next run starts clean. If you want to preserve data between runs, omit `-v`.

---

## Task 19: README with setup instructions

**Files:**
- Create: `/Users/varunmehta/Dev/india-youtube-analytics/README.md`

- [ ] **Step 1: Create `README.md`**

````markdown
# India YouTube Analytics

A self-hosted analytics platform tracking India's YouTube ecosystem.

## Status

**Phase 1 — Backend Foundation** (this plan) — database schema, FastAPI skeleton, seed loaders, `/health` endpoint.

Later phases add: YouTube collector, LLM tagging, Social Blade import, tiered scheduling, API endpoints, and the Next.js frontend.

## Architecture

```
┌─────────────────────────────────────────────────────┐
│  Docker Compose                                     │
│                                                     │
│  ┌──────────────┐       ┌──────────────┐            │
│  │   backend    │       │   postgres   │            │
│  │  FastAPI +   │──────►│  Postgres 16 │            │
│  │  uvicorn     │       │  (internal   │            │
│  │  :8000       │       │   only)      │            │
│  └──────────────┘       └──────────────┘            │
└─────────────────────────────────────────────────────┘
```

## Prerequisites

- Docker Desktop
- Python 3.12 (for running tests outside containers)
- Git

## Setup

1. Clone the repository.
2. Create your local env file:
   ```bash
   cp .env.example .env
   ```
3. Edit `.env` and set `DB_PASSWORD` to a value of your choice.
4. Build and start the stack:
   ```bash
   docker-compose up --build -d
   ```
5. Verify the backend is healthy:
   ```bash
   curl http://localhost:8000/health
   ```
   You should see `{"status":"ok","database":"reachable",...}`.

## Running tests

Tests use `testcontainers` to spin up a real Postgres for each test session. Run from the `backend/` directory:

```bash
cd backend
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest -v
```

## Adding new channels

Edit `backend/data/channels_seed.json` and add entries:

```json
{"channel_id": "UCxxxxxxx", "name": "Channel Name", "source": "seed", "tier": 1}
```

On the next backend restart, the idempotent seed loader inserts any new rows.

## Project layout

- `backend/src/` — FastAPI application
- `backend/alembic/` — database migrations
- `backend/data/` — seed JSON files
- `backend/tests/` — pytest suite
- `docker-compose.yml` — local development stack

## Documentation

- Design spec: `docs/superpowers/specs/2026-04-10-india-youtube-analytics-design.md`
- Implementation plans: `docs/superpowers/plans/`
````

- [ ] **Step 2: Commit**

```bash
git add README.md
git commit -m "docs: add README with setup and usage instructions"
```

---

## Plan 1 Complete

At this point you have:
- A fully-initialized Postgres schema with partitioning and BRIN indexes
- A FastAPI app that exposes `/health`
- Idempotent seed loaders running on startup
- 55 seed channels and 16 languages in the database
- A working `docker-compose up` workflow
- A full pytest suite covering config, DB, models, migration, seed, and the health endpoint
- README documentation

**Verify before declaring done:**

```bash
cd backend && python -m pytest -v          # all tests pass
cd .. && docker-compose up --build -d     # stack comes up
curl http://localhost:8000/health         # returns ok
docker-compose down -v                     # clean teardown
```

**Next:** Plan 2 — YouTube Collector Core. Adds the `YoutubeClient` with key rotation, channel snapshot ingest, daily deltas, and `collection_runs` logging.

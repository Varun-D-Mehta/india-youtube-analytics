"""Alembic migration environment — reads DATABASE_URL from our config module."""
import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from src.db import Base
from src import models  # noqa: F401  ensures models are registered on Base

config = context.config

def _resolve_database_url() -> None:
    """Populate config's sqlalchemy.url from DATABASE_URL if the config
    object does not already carry a real URL.

    Priority:
      1. A URL already set on the Alembic Config object (test harness path).
      2. The DATABASE_URL environment variable (production CLI path).

    The placeholder sqlalchemy.url in alembic.ini (driver://user:pass@...)
    is treated as "not set" so the environment fallback applies.
    """
    configured = config.get_main_option("sqlalchemy.url", "")
    if configured and not configured.startswith("driver://"):
        return
    env_url = os.environ.get("DATABASE_URL", "")
    if env_url:
        config.set_main_option("sqlalchemy.url", env_url)


_resolve_database_url()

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

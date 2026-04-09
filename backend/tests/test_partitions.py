"""Tests for partition management."""
from datetime import date, timedelta

import os
import pytest
from sqlalchemy import text

from src.partitions import drop_old_raw, ensure_monthly_partitions


@pytest.fixture
def _migrate_schema(database_url):
    """Run the real Alembic migration so partitioned tables exist."""
    from alembic import command
    from alembic.config import Config

    orig_cwd = os.getcwd()
    os.chdir(os.path.dirname(os.path.abspath(__file__)) + "/..")
    try:
        alembic_cfg = Config("alembic.ini")
        alembic_cfg.set_main_option("sqlalchemy.url", database_url)
        alembic_cfg.set_main_option("script_location", "alembic")

        command.upgrade(alembic_cfg, "head")
        yield
        command.downgrade(alembic_cfg, "base")
    finally:
        os.chdir(orig_cwd)


def test_ensure_monthly_partitions_is_idempotent(db_session, _migrate_schema):
    target = date(2027, 1, 1)
    created1 = ensure_monthly_partitions(db_session, for_month=target)
    db_session.commit()
    created2 = ensure_monthly_partitions(db_session, for_month=target)
    db_session.commit()

    assert created1 == 3
    assert created2 == 0

    row = db_session.execute(text(
        "SELECT COUNT(*) FROM pg_inherits "
        "WHERE inhparent = 'channel_snapshots'::regclass "
        "AND inhrelid::regclass::text = 'channel_snapshots_2027_01'"
    )).scalar()
    assert row == 1


def test_drop_old_raw_nulls_raw_column(db_session, _migrate_schema):
    """Insert a snapshot and verify raw cleanup cutoff works."""
    # Insert a row in the current month partition (created by migration)
    db_session.execute(text("""
        INSERT INTO channels (channel_id, name, source, tier)
        VALUES ('UCxrtest', 'X', 'seed', 1)
    """))
    today_date = date.today()
    db_session.execute(text("""
        INSERT INTO channel_snapshots (channel_id, snapshot_date, subscribers, total_views, video_count, raw)
        VALUES ('UCxrtest', :d, 100, 1000, 10, :raw)
    """), {"d": today_date, "raw": '{"big": "payload"}'})
    db_session.commit()

    # Cutoff 1 day ago — today's row is newer, nothing nulled
    nulled = drop_old_raw(db_session, older_than_days=1)
    db_session.commit()
    assert nulled == 0

    # Cutoff -100 days into the future — drops everything
    nulled = drop_old_raw(db_session, older_than_days=-100)
    db_session.commit()
    assert nulled >= 1

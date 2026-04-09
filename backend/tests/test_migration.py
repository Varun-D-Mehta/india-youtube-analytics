"""Verify the initial migration creates all expected tables and partitions."""
from sqlalchemy import inspect, text

from alembic import command
from alembic.config import Config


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

    # Verify at least one monthly partition exists for each partitioned
    # parent table. The migration's DO block seeds 3 months for each of
    # channel_snapshots, video_snapshots, and trending_snapshots.
    with engine.connect() as conn:
        for parent in (
            "channel_snapshots",
            "video_snapshots",
            "trending_snapshots",
        ):
            rows = conn.execute(
                text(
                    "SELECT inhrelid::regclass::text AS partition "
                    "FROM pg_inherits "
                    "WHERE inhparent = to_regclass(:parent)"
                ),
                {"parent": parent},
            ).all()
            assert len(rows) >= 1, f"No partitions created for {parent}"

    # Downgrade cleans up
    command.downgrade(alembic_cfg, "base")
    tables_after = set(inspect(engine).get_table_names())
    assert "channels" not in tables_after

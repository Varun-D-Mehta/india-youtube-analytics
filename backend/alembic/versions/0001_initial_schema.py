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
    # 3. Junction tables with reverse-lookup indexes
    # ------------------------------------------------------------------
    # Each junction: entity-side FK CASCADE on delete, tag-side FK RESTRICT.
    # Reverse index leads with the tag column so "all entities with this
    # tag" is a direct index seek.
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
                sa.ForeignKey(f"{tag_table}.{tag_pk}", ondelete="RESTRICT"),
                primary_key=True,
            ),
        )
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
    op.execute(
        "CREATE INDEX idx_trending_snapshots_date_brin "
        "ON trending_snapshots USING BRIN (snapshot_date);"
    )

    # Seed the current and next two months of partitions so inserts work
    # immediately. Future partitions are created by a scheduled job in Plan 5.
    #
    # Guarded with pg_class existence checks so re-running this migration
    # against an already-partially-upgraded database does not crash.
    op.execute(
        """
        DO $$
        DECLARE
            target_month DATE;
            next_month DATE;
            i INT;
            pname TEXT;
            parent_table TEXT;
        BEGIN
            FOR i IN 0..2 LOOP
                target_month := (date_trunc('month', CURRENT_DATE)::date
                                + (i || ' months')::interval)::date;
                next_month := (target_month + interval '1 month')::date;

                FOREACH parent_table IN ARRAY ARRAY[
                    'channel_snapshots',
                    'video_snapshots',
                    'trending_snapshots'
                ]
                LOOP
                    pname := parent_table || '_' || to_char(target_month, 'YYYY_MM');

                    IF NOT EXISTS (
                        SELECT 1 FROM pg_class c
                        JOIN pg_namespace n ON n.oid = c.relnamespace
                        WHERE c.relname = pname AND n.nspname = 'public'
                    ) THEN
                        EXECUTE format(
                            'CREATE TABLE %I PARTITION OF %I '
                            'FOR VALUES FROM (%L) TO (%L)',
                            pname, parent_table, target_month, next_month
                        );
                    END IF;
                END LOOP;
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

    # CASCADE drops all child partitions (including any created after migration
    # time by the partition-maintenance job introduced in Plan 5).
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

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
    Text,
    func,
    text,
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
        server_default="3",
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
        ForeignKey("brands.brand_id", ondelete="RESTRICT"),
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
        ForeignKey("topics.topic_id", ondelete="RESTRICT"),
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
        ForeignKey("languages.language_id", ondelete="RESTRICT"),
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
        ForeignKey("brands.brand_id", ondelete="RESTRICT"),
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
        ForeignKey("topics.topic_id", ondelete="RESTRICT"),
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
        ForeignKey("languages.language_id", ondelete="RESTRICT"),
        primary_key=True,
    )


# ---------------------------------------------------------------------------
# 4. Time-series snapshots
# ---------------------------------------------------------------------------
#
# Several schema concerns are intentionally deferred to the Alembic migration
# rather than expressed on these ORM models:
#
# 1. Partitioning. In the migration, channel_snapshots, video_snapshots, and
#    trending_snapshots are declared with PARTITION BY RANGE (snapshot_date).
#    Declarative partitioning is applied at the DDL level; the ORM models are
#    unaware of partitioning, and Base.metadata.create_all creates these as
#    plain (non-partitioned) tables for tests. That's fine — tests exercise
#    behaviour, not DDL.
#
# 2. Indexes. The plan specifies idx_channels_tier, idx_videos_channel,
#    idx_videos_published, reverse-lookup indexes on all six junction tables,
#    and BRIN indexes on snapshot_date columns. These are NOT declared here
#    via Index() in __table_args__ — the Alembic migration creates them with
#    raw DDL so we get fine-grained control over index types (BRIN vs B-tree)
#    that SQLAlchemy's ORM does not expose cleanly.
#
# 3. Snapshot FKs. ChannelSnapshot.channel_id and VideoSnapshot.video_id do
#    NOT declare ForeignKey constraints to their parent entity tables.
#    Postgres 16 supports FK references INTO partitioned tables but the
#    parent-partition FK semantics are awkward for append-only time-series
#    writers. Referential integrity for snapshots is maintained at the
#    application layer — the collector only inserts snapshots for channels
#    that exist. DailyDelta (a non-partitioned derived table) does declare
#    the FK because it's safe to do so there.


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
        server_default=text("'{}'::jsonb"),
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

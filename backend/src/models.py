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

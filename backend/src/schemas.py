"""Pydantic v2 response schemas for the analytics API."""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field


class MonthlyViewsPoint(BaseModel):
    month: date
    views: int
    viewers_est: int


class TopicOut(BaseModel):
    topic_id: int
    topic: str
    total_views: int
    share: float


class BrandOut(BaseModel):
    brand_id: int
    brand: str
    total_views: int


class LanguageOut(BaseModel):
    language_id: int
    code: str
    name: str


class KpiOverview(BaseModel):
    total_views: int
    unique_viewers_est: int
    top_topic: str | None
    top_brand: str | None
    peak_month: date | None


class TrendingVideoOut(BaseModel):
    video_id: str
    title: str
    channel_title: str
    category_id: str
    views: int
    rank: int


class OverviewOut(BaseModel):
    kpis: KpiOverview
    monthly: list[MonthlyViewsPoint]
    topic_share: list[TopicOut]
    top_brands: list[BrandOut]
    trending_today: list[TrendingVideoOut]


class TopicMonthlySeries(BaseModel):
    topic_id: int
    topic: str
    monthly: list[MonthlyViewsPoint]


class TopicListOut(BaseModel):
    topics: list[TopicOut]
    series: list[TopicMonthlySeries]


class BrandMonthlySeries(BaseModel):
    brand_id: int
    brand: str
    monthly: list[MonthlyViewsPoint]


class BrandCardOut(BaseModel):
    brand_id: int
    brand: str
    total_subscribers: int
    total_views: int
    channels_tracked: int


class BrandListOut(BaseModel):
    brands: list[BrandOut]
    series: list[BrandMonthlySeries]
    cards: list[BrandCardOut]


class ChannelOut(BaseModel):
    channel_id: str
    name: str
    tier: int
    source: str
    subscribers: int | None
    total_views: int | None
    video_count: int | None
    brands: list[str] = Field(default_factory=list)
    topics: list[str] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)
    last_collected_at: datetime | None = None


class ChannelListOut(BaseModel):
    channels: list[ChannelOut]
    total: int
    offset: int
    limit: int


class RecentVideoOut(BaseModel):
    video_id: str
    title: str
    published_at: datetime
    duration_seconds: int | None
    latest_views: int | None
    latest_likes: int | None
    latest_comments: int | None


class ChannelDetailOut(BaseModel):
    channel: ChannelOut
    recent_videos: list[RecentVideoOut]


class TrendingListOut(BaseModel):
    snapshot_date: date
    videos: list[TrendingVideoOut]


class TrendsKeywordPoint(BaseModel):
    week_start: date
    interest: int


class TrendsKeywordSeriesOut(BaseModel):
    keyword: str
    points: list[TrendsKeywordPoint]


class TrendsListOut(BaseModel):
    series: list[TrendsKeywordSeriesOut]


class RunOut(BaseModel):
    run_id: int
    started_at: datetime
    finished_at: datetime | None
    tier: int | None
    status: str
    step_results: dict[str, Any]
    quota_used: int | None
    error: str | None


class RunsListOut(BaseModel):
    runs: list[RunOut]


class TagsOut(BaseModel):
    brands: list[BrandOut]
    topics: list[TopicOut]
    languages: list[dict]

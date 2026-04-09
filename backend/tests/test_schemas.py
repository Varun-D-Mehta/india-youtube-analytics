"""Tests for Pydantic response schemas."""
from datetime import date

from src.schemas import (
    BrandCardOut,
    BrandListOut,
    BrandOut,
    ChannelDetailOut,
    ChannelListOut,
    ChannelOut,
    KpiOverview,
    MonthlyViewsPoint,
    OverviewOut,
    RecentVideoOut,
    RunOut,
    RunsListOut,
    TagsOut,
    TopicListOut,
    TopicOut,
    TrendingListOut,
    TrendingVideoOut,
    TrendsListOut,
    TrendsKeywordPoint,
    TrendsKeywordSeriesOut,
)


def test_overview_model_instantiates():
    overview = OverviewOut(
        kpis=KpiOverview(
            total_views=1_000_000_000,
            unique_viewers_est=700_000_000,
            top_topic="Music",
            top_brand="T-Series",
            peak_month=date(2026, 3, 1),
        ),
        monthly=[
            MonthlyViewsPoint(month=date(2026, 3, 1), views=100_000_000, viewers_est=70_000_000),
        ],
        topic_share=[
            TopicOut(topic_id=1, topic="Music", total_views=500_000_000, share=0.5),
        ],
        top_brands=[
            BrandOut(brand_id=1, brand="T-Series", total_views=200_000_000),
        ],
        trending_today=[
            TrendingVideoOut(
                video_id="vid1", title="Top", channel_title="Ch",
                category_id="10", views=1_000_000, rank=1,
            ),
        ],
    )
    assert overview.kpis.total_views == 1_000_000_000
    assert overview.kpis.top_brand == "T-Series"


def test_channel_out_model():
    ch = ChannelOut(
        channel_id="UCx",
        name="Test",
        tier=1,
        source="seed",
        subscribers=1_000_000,
        total_views=100_000_000,
        video_count=500,
        brands=["T-Series"],
        topics=["Music"],
        languages=["hi"],
    )
    assert ch.channel_id == "UCx"
    assert ch.brands == ["T-Series"]


def test_tags_out_model():
    tags = TagsOut(
        brands=[BrandOut(brand_id=1, brand="T-Series", total_views=0)],
        topics=[TopicOut(topic_id=1, topic="Music", total_views=0, share=0.0)],
        languages=[{"language_id": 1, "code": "hi", "name": "Hindi"}],
    )
    assert len(tags.brands) == 1
    assert tags.languages[0]["code"] == "hi"

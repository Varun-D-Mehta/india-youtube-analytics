"""Basic CRUD sanity checks for ORM models — grows as models are added."""
from datetime import date, datetime, timezone

import pytest

from src.db import Base
from src.models import Channel, Video


@pytest.fixture(autouse=True)
def _create_schema(engine):
    """Create all ORM tables before each test, drop after."""
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


def test_can_create_channel_and_video(db_session):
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


def test_can_create_brand_topic_language_and_junctions(db_session):
    from src.models import (
        Brand,
        ChannelBrand,
        ChannelLanguage,
        ChannelTopic,
        Language,
        Topic,
    )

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


def test_can_create_channel_snapshot_and_delta_and_run(db_session):
    from src.models import (
        ApiKeyUsage,
        ChannelSnapshot,
        CollectionRun,
        DailyDelta,
        DiscoveryBacklog,
    )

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

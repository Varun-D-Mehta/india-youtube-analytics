"""Tests for the channel snapshot collector."""
from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select

from src.collector import FakeYoutubeClient, collect_channel_snapshots
from src.db import Base
from src.models import Channel, ChannelSnapshot
from src.youtube import ChannelData


@pytest.fixture(autouse=True)
def _create_schema(engine):
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


@pytest.fixture
def seeded_channels(db_session):
    db_session.add_all([
        Channel(channel_id="UCch1", name="Ch1", source="seed", tier=1),
        Channel(channel_id="UCch2", name="Ch2", source="seed", tier=2),
        Channel(channel_id="UCch3", name="Ch3", source="seed", tier=3),
    ])
    db_session.flush()
    return ["UCch1", "UCch2", "UCch3"]


@pytest.mark.asyncio
async def test_collect_channel_snapshots_writes_rows(db_session, seeded_channels):
    fake = FakeYoutubeClient({
        "UCch1": ChannelData(
            channel_id="UCch1",
            name="Ch1 updated",
            description="desc1",
            custom_url=None,
            country="IN",
            subscribers=50_000_000,
            total_views=1_000_000_000,
            video_count=500,
            topic_categories=["https://en.wikipedia.org/wiki/Music"],
            raw={"id": "UCch1"},
        ),
        "UCch2": ChannelData(
            channel_id="UCch2",
            name="Ch2",
            description=None,
            custom_url=None,
            country=None,
            subscribers=2_500_000,
            total_views=500_000_000,
            video_count=250,
            topic_categories=[],
            raw={"id": "UCch2"},
        ),
        "UCch3": ChannelData(
            channel_id="UCch3",
            name="Ch3",
            description=None,
            custom_url=None,
            country=None,
            subscribers=100_000,
            total_views=10_000_000,
            video_count=50,
            topic_categories=[],
            raw={"id": "UCch3"},
        ),
    })

    snapshot_date = date(2026, 4, 10)
    inserted = await collect_channel_snapshots(
        channel_ids=seeded_channels,
        youtube_client=fake,
        session=db_session,
        snapshot_date=snapshot_date,
    )
    db_session.flush()

    assert inserted == 3

    snaps = db_session.execute(
        select(ChannelSnapshot).order_by(ChannelSnapshot.channel_id)
    ).scalars().all()
    assert len(snaps) == 3
    snap1 = next(s for s in snaps if s.channel_id == "UCch1")
    assert snap1.subscribers == 50_000_000
    assert snap1.total_views == 1_000_000_000
    assert snap1.video_count == 500
    assert snap1.snapshot_date == snapshot_date
    assert snap1.raw["id"] == "UCch1"


@pytest.mark.asyncio
async def test_collect_channel_snapshots_updates_last_collected_at(
    db_session, seeded_channels
):
    fake = FakeYoutubeClient({
        cid: ChannelData(
            channel_id=cid,
            name=cid,
            description=None,
            custom_url=None,
            country=None,
            subscribers=1,
            total_views=1,
            video_count=1,
            topic_categories=[],
            raw={"id": cid},
        )
        for cid in seeded_channels
    })

    before = datetime.now(UTC)
    await collect_channel_snapshots(
        channel_ids=seeded_channels,
        youtube_client=fake,
        session=db_session,
        snapshot_date=date(2026, 4, 10),
    )
    db_session.flush()

    rows = db_session.execute(select(Channel)).scalars().all()
    for ch in rows:
        assert ch.last_collected_at is not None
        assert ch.last_collected_at >= before


@pytest.mark.asyncio
async def test_collect_channel_snapshots_is_idempotent_same_day(
    db_session, seeded_channels
):
    fake = FakeYoutubeClient({
        cid: ChannelData(
            channel_id=cid, name=cid, description=None, custom_url=None,
            country=None, subscribers=1, total_views=1, video_count=1,
            topic_categories=[], raw={"id": cid},
        )
        for cid in seeded_channels
    })

    snap_date = date(2026, 4, 10)
    first = await collect_channel_snapshots(
        channel_ids=seeded_channels,
        youtube_client=fake,
        session=db_session,
        snapshot_date=snap_date,
    )
    db_session.flush()
    second = await collect_channel_snapshots(
        channel_ids=seeded_channels,
        youtube_client=fake,
        session=db_session,
        snapshot_date=snap_date,
    )
    db_session.flush()

    rows = db_session.execute(select(ChannelSnapshot)).scalars().all()
    assert len(rows) == 3
    assert first == 3
    assert second == 3

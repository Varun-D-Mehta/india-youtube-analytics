"""Tests for the channel snapshot collector."""
from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select

from src.collector import FakeYoutubeClient, collect_channel_snapshots, run_collection
from src.db import Base
from src.models import Channel, ChannelSnapshot, CollectionRun, DailyDelta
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


@pytest.mark.asyncio
async def test_run_collection_writes_collection_run_row(db_session, seeded_channels):
    fake = FakeYoutubeClient({
        cid: ChannelData(
            channel_id=cid, name=cid, description=None, custom_url=None,
            country=None, subscribers=1_000_000, total_views=100_000,
            video_count=10, topic_categories=[], raw={"id": cid},
        )
        for cid in seeded_channels
    })

    run = await run_collection(
        youtube_client=fake,
        session=db_session,
        snapshot_date=date(2026, 4, 10),
        tier=None,
    )
    db_session.flush()

    assert run.status == "success"
    assert run.finished_at is not None
    assert run.step_results["channels_processed"] == 3
    assert run.quota_used is not None

    rows = db_session.execute(select(CollectionRun)).scalars().all()
    assert len(rows) == 1
    assert rows[0].run_id == run.run_id


@pytest.mark.asyncio
async def test_run_collection_computes_deltas_from_previous_day(db_session, seeded_channels):
    yesterday = date(2026, 4, 9)
    today = date(2026, 4, 10)

    db_session.add_all([
        ChannelSnapshot(
            channel_id="UCch1",
            snapshot_date=yesterday,
            subscribers=1_000_000,
            total_views=50_000_000,
            video_count=100,
            raw={},
        ),
        ChannelSnapshot(
            channel_id="UCch2",
            snapshot_date=yesterday,
            subscribers=5_000_000,
            total_views=200_000_000,
            video_count=500,
            raw={},
        ),
    ])
    db_session.flush()

    fake = FakeYoutubeClient({
        "UCch1": ChannelData(
            channel_id="UCch1", name="Ch1", description=None, custom_url=None,
            country=None, subscribers=1_100_000, total_views=51_000_000,
            video_count=102, topic_categories=[], raw={"id": "UCch1"},
        ),
        "UCch2": ChannelData(
            channel_id="UCch2", name="Ch2", description=None, custom_url=None,
            country=None, subscribers=5_010_000, total_views=200_500_000,
            video_count=501, topic_categories=[], raw={"id": "UCch2"},
        ),
        "UCch3": ChannelData(
            channel_id="UCch3", name="Ch3", description=None, custom_url=None,
            country=None, subscribers=100, total_views=1000,
            video_count=5, topic_categories=[], raw={"id": "UCch3"},
        ),
    })

    await run_collection(
        youtube_client=fake,
        session=db_session,
        snapshot_date=today,
        tier=None,
    )
    db_session.flush()

    deltas = db_session.execute(
        select(DailyDelta).order_by(DailyDelta.channel_id)
    ).scalars().all()
    assert len(deltas) == 2
    deltas_by_id = {d.channel_id: d for d in deltas}
    assert deltas_by_id["UCch1"].view_delta == 1_000_000
    assert deltas_by_id["UCch1"].subs_delta == 100_000
    assert deltas_by_id["UCch2"].view_delta == 500_000
    assert deltas_by_id["UCch2"].subs_delta == 10_000


@pytest.mark.asyncio
async def test_run_collection_reassigns_channel_tiers(db_session):
    db_session.add(
        Channel(channel_id="UCnew", name="Growing", source="seed", tier=3)
    )
    db_session.flush()

    fake = FakeYoutubeClient({
        "UCnew": ChannelData(
            channel_id="UCnew", name="Growing", description=None,
            custom_url=None, country=None,
            subscribers=15_000_000,
            total_views=1_000_000_000, video_count=500,
            topic_categories=[], raw={"id": "UCnew"},
        )
    })

    await run_collection(
        youtube_client=fake,
        session=db_session,
        snapshot_date=date(2026, 4, 10),
        tier=None,
    )
    db_session.flush()

    ch = db_session.get(Channel, "UCnew")
    assert ch.tier == 1


@pytest.mark.asyncio
async def test_run_collection_filters_by_tier(db_session):
    db_session.add_all([
        Channel(channel_id="UCt1", name="T1", source="seed", tier=1),
        Channel(channel_id="UCt2", name="T2", source="seed", tier=2),
        Channel(channel_id="UCt3", name="T3", source="seed", tier=3),
    ])
    db_session.flush()

    fake = FakeYoutubeClient({
        "UCt1": ChannelData(
            channel_id="UCt1", name="T1", description=None, custom_url=None,
            country=None, subscribers=15_000_000, total_views=1, video_count=1,
            topic_categories=[], raw={"id": "UCt1"},
        ),
        "UCt2": ChannelData(
            channel_id="UCt2", name="T2", description=None, custom_url=None,
            country=None, subscribers=2_000_000, total_views=1, video_count=1,
            topic_categories=[], raw={"id": "UCt2"},
        ),
        "UCt3": ChannelData(
            channel_id="UCt3", name="T3", description=None, custom_url=None,
            country=None, subscribers=100, total_views=1, video_count=1,
            topic_categories=[], raw={"id": "UCt3"},
        ),
    })

    run = await run_collection(
        youtube_client=fake,
        session=db_session,
        snapshot_date=date(2026, 4, 10),
        tier=1,
    )
    db_session.flush()

    snaps = db_session.execute(select(ChannelSnapshot)).scalars().all()
    assert {s.channel_id for s in snaps} == {"UCt1"}
    assert run.step_results["channels_processed"] == 1
    assert run.tier == 1


@pytest.mark.asyncio
async def test_run_collection_marks_failed_on_exception(db_session, seeded_channels):
    class ExplodingClient:
        async def channels_list(self, channel_ids, *, today):
            raise RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        await run_collection(
            youtube_client=ExplodingClient(),
            session=db_session,
            snapshot_date=date(2026, 4, 10),
            tier=None,
        )
    db_session.flush()

    rows = db_session.execute(select(CollectionRun)).scalars().all()
    assert len(rows) == 1
    assert rows[0].status == "failed"
    assert "boom" in (rows[0].error or "")

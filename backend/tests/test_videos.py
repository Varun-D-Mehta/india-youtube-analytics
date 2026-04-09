"""Tests for the video ingest pipeline."""
from datetime import date

import pytest
from sqlalchemy import select

from src.db import Base
from src.models import Channel, Video, VideoSnapshot
from src.videos import FakeVideoClient, ingest_videos_for_channels
from src.youtube import VideoData


@pytest.fixture(autouse=True)
def _create_schema(engine):
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


@pytest.fixture
def seeded_channel(db_session):
    db_session.add(Channel(
        channel_id="UCtestchannel", name="Test", source="seed", tier=1,
    ))
    db_session.flush()
    return "UCtestchannel"


@pytest.mark.asyncio
async def test_ingest_videos_for_channels_writes_rows(db_session, seeded_channel):
    fake = FakeVideoClient(
        uploads_items={
            "UUtestchannel": ["vid1", "vid2"],
        },
        video_details={
            "vid1": VideoData(
                video_id="vid1",
                channel_id=seeded_channel,
                title="First Video",
                description="desc",
                published_at="2026-04-01T12:00:00Z",
                duration_seconds=120,
                tags=["music"],
                views=10000,
                likes=500,
                comments=50,
                raw={"id": "vid1"},
            ),
            "vid2": VideoData(
                video_id="vid2",
                channel_id=seeded_channel,
                title="Second Video",
                description=None,
                published_at="2026-04-02T12:00:00Z",
                duration_seconds=240,
                tags=[],
                views=5000,
                likes=100,
                comments=10,
                raw={"id": "vid2"},
            ),
        },
    )

    summary = await ingest_videos_for_channels(
        session=db_session,
        video_client=fake,
        channel_ids=[seeded_channel],
        snapshot_date=date(2026, 4, 10),
    )
    db_session.flush()

    assert summary["videos_ingested"] == 2
    assert summary["channels_processed"] == 1

    videos = db_session.execute(select(Video).order_by(Video.video_id)).scalars().all()
    assert len(videos) == 2
    assert videos[0].video_id == "vid1"
    assert videos[0].title == "First Video"
    assert videos[0].channel_id == seeded_channel

    snaps = db_session.execute(select(VideoSnapshot).order_by(VideoSnapshot.video_id)).scalars().all()
    assert len(snaps) == 2
    assert snaps[0].views == 10000
    assert snaps[0].likes == 500


@pytest.mark.asyncio
async def test_ingest_videos_is_idempotent_same_day(db_session, seeded_channel):
    fake = FakeVideoClient(
        uploads_items={"UUtestchannel": ["vid1"]},
        video_details={
            "vid1": VideoData(
                video_id="vid1", channel_id=seeded_channel, title="V1",
                description=None, published_at="2026-04-01T12:00:00Z",
                duration_seconds=60, tags=[], views=100, likes=10, comments=1,
                raw={"id": "vid1"},
            )
        },
    )
    snap_date = date(2026, 4, 10)
    await ingest_videos_for_channels(
        session=db_session, video_client=fake,
        channel_ids=[seeded_channel], snapshot_date=snap_date,
    )
    db_session.flush()

    fake.video_details["vid1"].views = 150
    await ingest_videos_for_channels(
        session=db_session, video_client=fake,
        channel_ids=[seeded_channel], snapshot_date=snap_date,
    )
    db_session.flush()

    videos = db_session.execute(select(Video)).scalars().all()
    snaps = db_session.execute(select(VideoSnapshot)).scalars().all()
    assert len(videos) == 1
    assert len(snaps) == 1
    assert snaps[0].views == 150


@pytest.mark.asyncio
async def test_ingest_videos_skips_channels_with_no_uploads(db_session, seeded_channel):
    fake = FakeVideoClient(
        uploads_items={"UUtestchannel": []},
        video_details={},
    )
    summary = await ingest_videos_for_channels(
        session=db_session, video_client=fake,
        channel_ids=[seeded_channel], snapshot_date=date(2026, 4, 10),
    )
    assert summary["videos_ingested"] == 0
    assert summary["channels_processed"] == 1


@pytest.mark.asyncio
async def test_ingest_videos_isolates_channel_errors(db_session):
    db_session.add_all([
        Channel(channel_id="UCok", name="OK", source="seed", tier=1),
        Channel(channel_id="UCbad", name="Bad", source="seed", tier=1),
    ])
    db_session.flush()

    class PartialFake:
        async def playlist_items_list(self, *, playlist_id, today, max_results=50):
            if playlist_id == "UUok":
                return ["vid_ok"]
            raise RuntimeError(f"API failed for {playlist_id}")

        async def videos_list(self, *, video_ids, today):
            return [
                VideoData(
                    video_id="vid_ok", channel_id="UCok", title="OK",
                    description=None, published_at="2026-04-01T12:00:00Z",
                    duration_seconds=60, tags=[], views=1, likes=0, comments=0,
                    raw={},
                )
            ]

    summary = await ingest_videos_for_channels(
        session=db_session, video_client=PartialFake(),
        channel_ids=["UCok", "UCbad"], snapshot_date=date(2026, 4, 10),
    )
    assert summary["videos_ingested"] == 1
    assert summary["channels_processed"] == 2
    assert summary["errors"] == 1

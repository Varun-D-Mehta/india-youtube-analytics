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

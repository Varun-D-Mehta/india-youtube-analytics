"""Integration tests for /api/channels and /api/channel/{id}."""
from datetime import UTC, date, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from src.db import Base
from src.models import (
    Brand,
    Channel,
    ChannelBrand,
    ChannelLanguage,
    ChannelSnapshot,
    ChannelTopic,
    Language,
    Topic,
    Video,
    VideoSnapshot,
)


@pytest.fixture()
def client(engine, monkeypatch):
    import src.db as db_module

    Base.metadata.create_all(engine)
    test_session_local = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    monkeypatch.setattr(db_module, "engine", engine)
    monkeypatch.setattr(db_module, "SessionLocal", test_session_local)

    from src.db import get_session
    from src.main import app

    def _test_get_session():
        session = test_session_local()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_session] = _test_get_session

    with TestClient(app) as c:
        yield c

    app.dependency_overrides.clear()
    Base.metadata.drop_all(engine)


@pytest.fixture
def seeded(db_session):
    now = datetime.now(UTC)
    db_session.add_all([
        Channel(channel_id="UC1", name="T-Series Main", source="seed", tier=1,
                last_collected_at=now),
        Channel(channel_id="UC2", name="Zee Music", source="seed", tier=1,
                last_collected_at=now),
        Channel(channel_id="UC3", name="Small Channel", source="seed", tier=3,
                last_collected_at=now),
    ])
    db_session.add_all([
        ChannelSnapshot(channel_id="UC1", snapshot_date=date(2026, 4, 10),
                        subscribers=300_000_000, total_views=300_000_000_000,
                        video_count=25_000),
        ChannelSnapshot(channel_id="UC2", snapshot_date=date(2026, 4, 10),
                        subscribers=120_000_000, total_views=85_000_000_000,
                        video_count=16_000),
        ChannelSnapshot(channel_id="UC3", snapshot_date=date(2026, 4, 10),
                        subscribers=500_000, total_views=50_000_000,
                        video_count=500),
    ])

    ts = Brand(name="T-Series", canonical_key="tseries")
    zee = Brand(name="Zee", canonical_key="zee")
    music = Topic(name="Music", canonical_key="music")
    lang = Language(code="zz", name="TestLang")
    db_session.add_all([ts, zee, music, lang])
    db_session.flush()

    db_session.add_all([
        ChannelBrand(channel_id="UC1", brand_id=ts.brand_id),
        ChannelBrand(channel_id="UC2", brand_id=zee.brand_id),
        ChannelTopic(channel_id="UC1", topic_id=music.topic_id),
        ChannelTopic(channel_id="UC2", topic_id=music.topic_id),
        ChannelLanguage(channel_id="UC1", language_id=lang.language_id),
        ChannelLanguage(channel_id="UC2", language_id=lang.language_id),
    ])

    db_session.add_all([
        Video(video_id="v1", channel_id="UC1", title="Big Song",
              published_at=datetime(2026, 4, 1, tzinfo=UTC),
              duration_seconds=180, first_seen_date=date(2026, 4, 1)),
        Video(video_id="v2", channel_id="UC1", title="Another Song",
              published_at=datetime(2026, 4, 5, tzinfo=UTC),
              duration_seconds=240, first_seen_date=date(2026, 4, 5)),
    ])
    db_session.add_all([
        VideoSnapshot(video_id="v1", snapshot_date=date(2026, 4, 10),
                      views=10_000_000, likes=500_000, comments=10_000),
        VideoSnapshot(video_id="v2", snapshot_date=date(2026, 4, 10),
                      views=5_000_000, likes=200_000, comments=3_000),
    ])
    db_session.commit()


def test_channels_list_returns_seeded(client, seeded):
    resp = client.get("/api/channels?tier=3")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] >= 1
    assert any(c["channel_id"] == "UC3" for c in body["channels"])


def test_channels_list_filters_by_tier(client, seeded):
    resp = client.get("/api/channels?tier=1")
    assert resp.status_code == 200
    body = resp.json()
    tier1_ids = {c["channel_id"] for c in body["channels"]}
    assert "UC1" in tier1_ids
    assert "UC2" in tier1_ids
    assert "UC3" not in tier1_ids


def test_channels_list_filters_by_search(client, seeded):
    resp = client.get("/api/channels?search=T-Series%20Main")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 1
    assert body["channels"][0]["channel_id"] == "UC1"


def test_channels_list_filters_by_brand_id(client, seeded, db_session):
    tseries_id = db_session.execute(
        text("SELECT brand_id FROM brands WHERE name='T-Series'")
    ).scalar_one()
    resp = client.get(f"/api/channels?brand_id={tseries_id}")
    assert resp.status_code == 200
    body = resp.json()
    tseries_channels = [c for c in body["channels"] if c["channel_id"] == "UC1"]
    assert len(tseries_channels) == 1


def test_channels_list_includes_tags(client, seeded):
    resp = client.get("/api/channels?search=T-Series%20Main")
    body = resp.json()
    uc1 = next(c for c in body["channels"] if c["channel_id"] == "UC1")
    assert "T-Series" in uc1["brands"]
    assert "Music" in uc1["topics"]
    assert "zz" in uc1["languages"]
    assert uc1["subscribers"] == 300_000_000


def test_channels_list_pagination(client, seeded):
    resp = client.get("/api/channels?tier=1&limit=1&offset=0")
    body = resp.json()
    assert len(body["channels"]) == 1

    resp2 = client.get("/api/channels?tier=1&limit=1&offset=1")
    body2 = resp2.json()
    assert len(body2["channels"]) == 1
    # Different channel
    assert body["channels"][0]["channel_id"] != body2["channels"][0]["channel_id"]


def test_channel_detail_returns_channel_and_recent_videos(client, seeded):
    resp = client.get("/api/channel/UC1")
    assert resp.status_code == 200
    body = resp.json()
    assert body["channel"]["channel_id"] == "UC1"
    assert body["channel"]["subscribers"] == 300_000_000
    assert len(body["recent_videos"]) == 2
    titles = {v["title"] for v in body["recent_videos"]}
    assert titles == {"Big Song", "Another Song"}


def test_channel_detail_returns_404_for_unknown(client):
    resp = client.get("/api/channel/UCnotexist")
    assert resp.status_code == 404

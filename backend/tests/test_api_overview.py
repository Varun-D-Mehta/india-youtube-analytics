"""Tests for overview/topics/brands aggregation endpoints."""
from datetime import UTC, date, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from src.db import Base
from src.models import (
    Brand,
    Channel,
    ChannelBrand,
    ChannelSnapshot,
    ChannelTopic,
    DailyDelta,
    Topic,
    TrendingSnapshot,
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
def seeded_aggregations(db_session):
    now = datetime.now(UTC)
    db_session.add_all([
        Channel(channel_id="UCagg1", name="T-Series", source="seed", tier=1, last_collected_at=now),
        Channel(channel_id="UCagg2", name="Zee Music", source="seed", tier=1, last_collected_at=now),
    ])
    ts = Brand(name="T-Series", canonical_key="tseries")
    zee = Brand(name="Zee", canonical_key="zee")
    music = Topic(name="Music", canonical_key="music")
    db_session.add_all([ts, zee, music])
    db_session.flush()

    db_session.add_all([
        ChannelBrand(channel_id="UCagg1", brand_id=ts.brand_id),
        ChannelBrand(channel_id="UCagg2", brand_id=zee.brand_id),
        ChannelTopic(channel_id="UCagg1", topic_id=music.topic_id),
        ChannelTopic(channel_id="UCagg2", topic_id=music.topic_id),
    ])

    db_session.add_all([
        ChannelSnapshot(channel_id="UCagg1", snapshot_date=date(2026, 4, 10),
                        subscribers=300_000_000, total_views=300_000_000_000, video_count=25_000),
        ChannelSnapshot(channel_id="UCagg2", snapshot_date=date(2026, 4, 10),
                        subscribers=120_000_000, total_views=85_000_000_000, video_count=16_000),
    ])

    db_session.add_all([
        DailyDelta(channel_id="UCagg1", delta_date=date(2026, 4, 9), view_delta=5_000_000, subs_delta=100_000),
        DailyDelta(channel_id="UCagg1", delta_date=date(2026, 4, 10), view_delta=6_000_000, subs_delta=120_000),
        DailyDelta(channel_id="UCagg2", delta_date=date(2026, 4, 9), view_delta=3_000_000, subs_delta=50_000),
        DailyDelta(channel_id="UCagg2", delta_date=date(2026, 4, 10), view_delta=2_500_000, subs_delta=40_000),
    ])

    db_session.add(TrendingSnapshot(
        snapshot_date=date(2026, 4, 10), category_id="10", rank=1,
        video_id="v_agg1", title="Song", channel_title="Ch", views=1_000_000,
    ))
    db_session.commit()


def test_overview_returns_kpis(client, seeded_aggregations):
    resp = client.get("/api/overview")
    assert resp.status_code == 200
    body = resp.json()
    assert body["kpis"]["total_views"] >= 16_500_000
    assert body["kpis"]["top_topic"] == "Music"
    assert body["kpis"]["top_brand"] == "T-Series"
    assert len(body["monthly"]) >= 1
    assert len(body["topic_share"]) >= 1
    assert len(body["top_brands"]) >= 2


def test_topics_endpoint(client, seeded_aggregations):
    resp = client.get("/api/topics")
    assert resp.status_code == 200
    body = resp.json()
    music_topic = next((t for t in body["topics"] if t["topic"] == "Music"), None)
    assert music_topic is not None
    assert music_topic["total_views"] >= 16_500_000


def test_brands_endpoint(client, seeded_aggregations):
    resp = client.get("/api/brands")
    assert resp.status_code == 200
    body = resp.json()
    brand_names = {b["brand"] for b in body["brands"]}
    assert "T-Series" in brand_names
    assert "Zee" in brand_names
    # T-Series should be first (higher view_delta)
    assert body["brands"][0]["brand"] == "T-Series"
    assert len(body["cards"]) >= 2


def test_overview_trending_today_included(client, seeded_aggregations):
    resp = client.get("/api/overview")
    body = resp.json()
    trending_titles = {t["title"] for t in body["trending_today"]}
    assert "Song" in trending_titles

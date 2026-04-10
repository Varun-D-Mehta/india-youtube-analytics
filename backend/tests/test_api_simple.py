"""Integration tests for tags, runs, trending, trends endpoints."""
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from src.db import Base
from src.models import (
    Brand,
    CollectionRun,
    Language,
    Topic,
    TrendingSnapshot,
    TrendsSnapshot,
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


def test_tags_endpoint_returns_dictionaries(client, db_session):
    db_session.add_all([
        Brand(name="T-Series", canonical_key="tseries"),
        Brand(name="Zee", canonical_key="zee"),
        Topic(name="Music", canonical_key="music"),
        Language(code="xx", name="Test Language"),
    ])
    db_session.commit()

    resp = client.get("/api/tags")
    assert resp.status_code == 200
    body = resp.json()
    assert {b["brand"] for b in body["brands"]} >= {"T-Series", "Zee"}
    assert {t["topic"] for t in body["topics"]} >= {"Music"}
    assert any(lang["code"] == "xx" for lang in body["languages"])


def test_runs_endpoint_returns_recent(client, db_session):
    now = datetime.now(UTC)
    db_session.add_all([
        CollectionRun(
            started_at=now - timedelta(hours=2),
            finished_at=now - timedelta(hours=1, minutes=55),
            tier=1,
            status="success",
            step_results={"channels_processed": 484},
            quota_used=10,
        ),
        CollectionRun(
            started_at=now - timedelta(hours=1),
            finished_at=now - timedelta(minutes=58),
            tier=2,
            status="failed",
            error="boom",
        ),
    ])
    db_session.commit()

    resp = client.get("/api/runs")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["runs"]) == 2
    assert body["runs"][0]["tier"] == 2
    assert body["runs"][0]["status"] == "failed"


def test_trending_endpoint_returns_videos_for_latest_date(client, db_session):
    snap_date = date(2026, 4, 10)
    db_session.add_all([
        TrendingSnapshot(
            snapshot_date=snap_date, category_id="10", rank=1,
            video_id="v1", title="Song 1", channel_title="Ch A", views=5_000_000,
        ),
        TrendingSnapshot(
            snapshot_date=snap_date, category_id="10", rank=2,
            video_id="v2", title="Song 2", channel_title="Ch B", views=3_000_000,
        ),
    ])
    db_session.commit()

    resp = client.get("/api/trending")
    assert resp.status_code == 200
    body = resp.json()
    assert body["snapshot_date"] == "2026-04-10"
    assert len(body["videos"]) == 2
    assert body["videos"][0]["video_id"] == "v1"


def test_trending_endpoint_filters_by_date(client, db_session):
    db_session.add(TrendingSnapshot(
        snapshot_date=date(2026, 4, 10),
        category_id="10", rank=1,
        video_id="v_new", title="new", channel_title="Ch", views=1000,
    ))
    db_session.commit()

    resp = client.get("/api/trending?snapshot_date=2026-04-09")
    assert resp.status_code == 200
    assert resp.json()["videos"] == []


def test_trends_endpoint_returns_series(client, db_session):
    db_session.add_all([
        TrendsSnapshot(keyword="T-Series", week_start=date(2026, 3, 30), interest=75),
        TrendsSnapshot(keyword="T-Series", week_start=date(2026, 4, 6), interest=80),
        TrendsSnapshot(keyword="Zee", week_start=date(2026, 4, 6), interest=60),
    ])
    db_session.commit()

    resp = client.get("/api/trends")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["series"]) == 2
    tseries = next(s for s in body["series"] if s["keyword"] == "T-Series")
    assert len(tseries["points"]) == 2


def test_trends_endpoint_filters_by_keyword(client, db_session):
    db_session.add_all([
        TrendsSnapshot(keyword="T-Series", week_start=date(2026, 4, 6), interest=75),
        TrendsSnapshot(keyword="Zee", week_start=date(2026, 4, 6), interest=60),
    ])
    db_session.commit()

    resp = client.get("/api/trends?keyword=T-Series")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["series"]) == 1
    assert body["series"][0]["keyword"] == "T-Series"

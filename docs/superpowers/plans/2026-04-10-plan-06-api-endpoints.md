# Plan 06 — Analytics API Endpoints

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development

**Goal:** Expose all read endpoints the frontend dashboard needs: overview KPIs, topic/brand aggregations, paginated channel list, channel detail with recent videos, trending videos, Google Trends signals, and observability (collection runs). All endpoints return typed Pydantic v2 models and the backend generates an OpenAPI schema that the frontend can codegen against.

**Architecture:** One router per resource in `backend/src/routers/`. A single `backend/src/schemas.py` holds all Pydantic response models. Queries use SQLAlchemy Core (not ORM objects) for efficient aggregations — we're returning data, not domain objects. Global filter params (tier, brand_id, topic_id, language_id, date_from, date_to) are extracted via a FastAPI dependency `get_filters`.

**Tech Stack:** FastAPI, Pydantic v2, SQLAlchemy 2.x Core, existing Postgres schema. No new runtime deps.

---

## Prerequisites

Plans 1-5 complete, 127 tests passing, ruff clean. Branch `plan-06-api-endpoints`.

## File Structure

```
backend/
└── src/
    ├── schemas.py                   # NEW: all Pydantic response models
    ├── routers/
    │   ├── overview.py              # NEW: GET /api/overview
    │   ├── topics.py                # NEW: GET /api/topics
    │   ├── brands.py                # NEW: GET /api/brands
    │   ├── channels.py              # NEW: GET /api/channels, GET /api/channel/{id}
    │   ├── trending.py              # NEW: GET /api/trending
    │   ├── trends.py                # NEW: GET /api/trends
    │   ├── runs.py                  # NEW: GET /api/runs
    │   └── tags.py                  # NEW: GET /api/tags
    └── main.py                      # modified: include all new routers
└── tests/
    ├── test_schemas.py              # NEW: Pydantic model instantiation
    ├── test_api_overview.py         # NEW
    ├── test_api_topics.py           # NEW
    ├── test_api_brands.py           # NEW
    ├── test_api_channels.py         # NEW
    ├── test_api_trending.py         # NEW
    ├── test_api_trends.py           # NEW
    ├── test_api_runs.py             # NEW
    └── test_api_tags.py             # NEW
```

Each router file has one clear responsibility; aggregation SQL is inline where simple, extracted into a private function where complex enough to warrant a name.

---

## Task 1: schemas.py — all Pydantic response models

- [ ] **Step 1: Create `backend/tests/test_schemas.py`**

```python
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
                video_id="vid1", title="Top",
                channel_title="Ch",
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
```

- [ ] **Step 2: Run — expect ModuleNotFoundError**

- [ ] **Step 3: Create `backend/src/schemas.py`**

```python
"""Pydantic v2 response schemas for the analytics API."""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Shared atoms
# ---------------------------------------------------------------------------


class MonthlyViewsPoint(BaseModel):
    """One month on a time-series chart."""

    month: date
    views: int
    viewers_est: int


class TopicOut(BaseModel):
    topic_id: int
    topic: str
    total_views: int
    share: float  # 0.0 to 1.0


class BrandOut(BaseModel):
    brand_id: int
    brand: str
    total_views: int


class LanguageOut(BaseModel):
    language_id: int
    code: str
    name: str


# ---------------------------------------------------------------------------
# /api/overview
# ---------------------------------------------------------------------------


class KpiOverview(BaseModel):
    total_views: int
    unique_viewers_est: int  # 70% of total_views heuristic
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


# ---------------------------------------------------------------------------
# /api/topics and /api/brands
# ---------------------------------------------------------------------------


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


# ---------------------------------------------------------------------------
# /api/channels and /api/channel/{id}
# ---------------------------------------------------------------------------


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


# ---------------------------------------------------------------------------
# /api/trending, /api/trends
# ---------------------------------------------------------------------------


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


# ---------------------------------------------------------------------------
# /api/runs
# ---------------------------------------------------------------------------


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


# ---------------------------------------------------------------------------
# /api/tags
# ---------------------------------------------------------------------------


class TagsOut(BaseModel):
    brands: list[BrandOut]
    topics: list[TopicOut]
    languages: list[dict]  # language_id/code/name shape
```

- [ ] **Step 4: Run — expect PASS**

```bash
python -m pytest tests/test_schemas.py -v
```

- [ ] **Step 5: Commit**

```bash
git add backend/src/schemas.py backend/tests/test_schemas.py
git commit -m "feat(backend): add Pydantic response schemas for analytics API"
```

---

## Task 2: Simple endpoints — tags, runs, trending, trends (TDD)

These four endpoints are straightforward reads. Build them as one commit.

- [ ] **Step 1: Create `backend/src/routers/tags.py`**

```python
"""GET /api/tags — all dictionaries for frontend filter dropdowns."""
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.db import get_session
from src.models import Brand, Language, Topic
from src.schemas import BrandOut, TagsOut, TopicOut

router = APIRouter(prefix="/api", tags=["tags"])


@router.get("/tags", response_model=TagsOut)
def get_tags(session: Session = Depends(get_session)) -> TagsOut:
    brand_rows = session.execute(
        select(Brand.brand_id, Brand.name).order_by(Brand.name)
    ).all()
    topic_rows = session.execute(
        select(Topic.topic_id, Topic.name).order_by(Topic.name)
    ).all()
    lang_rows = session.execute(
        select(Language.language_id, Language.code, Language.name).order_by(Language.code)
    ).all()

    return TagsOut(
        brands=[
            BrandOut(brand_id=bid, brand=name, total_views=0)
            for bid, name in brand_rows
        ],
        topics=[
            TopicOut(topic_id=tid, topic=name, total_views=0, share=0.0)
            for tid, name in topic_rows
        ],
        languages=[
            {"language_id": lid, "code": code, "name": name}
            for lid, code, name in lang_rows
        ],
    )
```

- [ ] **Step 2: Create `backend/src/routers/runs.py`**

```python
"""GET /api/runs — recent collection runs for observability."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.db import get_session
from src.models import CollectionRun
from src.schemas import RunOut, RunsListOut

router = APIRouter(prefix="/api", tags=["runs"])


@router.get("/runs", response_model=RunsListOut)
def get_runs(
    session: Session = Depends(get_session),
    limit: int = Query(50, ge=1, le=500),
) -> RunsListOut:
    rows = session.execute(
        select(CollectionRun)
        .order_by(CollectionRun.run_id.desc())
        .limit(limit)
    ).scalars().all()

    return RunsListOut(
        runs=[
            RunOut(
                run_id=r.run_id,
                started_at=r.started_at,
                finished_at=r.finished_at,
                tier=r.tier,
                status=r.status,
                step_results=r.step_results or {},
                quota_used=r.quota_used,
                error=r.error,
            )
            for r in rows
        ]
    )
```

- [ ] **Step 3: Create `backend/src/routers/trending.py`**

```python
"""GET /api/trending — trending videos for a given date."""
from datetime import date as date_cls

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.db import get_session
from src.models import TrendingSnapshot
from src.schemas import TrendingListOut, TrendingVideoOut

router = APIRouter(prefix="/api", tags=["trending"])


@router.get("/trending", response_model=TrendingListOut)
def get_trending(
    session: Session = Depends(get_session),
    snapshot_date: date_cls | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
) -> TrendingListOut:
    # Resolve target date
    if snapshot_date is None:
        latest = session.execute(
            select(func.max(TrendingSnapshot.snapshot_date))
        ).scalar_one_or_none()
        if latest is None:
            return TrendingListOut(snapshot_date=date_cls.today(), videos=[])
        snapshot_date = latest

    rows = session.execute(
        select(TrendingSnapshot)
        .where(TrendingSnapshot.snapshot_date == snapshot_date)
        .order_by(TrendingSnapshot.views.desc().nulls_last())
        .limit(limit)
    ).scalars().all()

    return TrendingListOut(
        snapshot_date=snapshot_date,
        videos=[
            TrendingVideoOut(
                video_id=r.video_id,
                title=r.title,
                channel_title=r.channel_title,
                category_id=r.category_id,
                views=r.views or 0,
                rank=r.rank,
            )
            for r in rows
        ],
    )
```

- [ ] **Step 4: Create `backend/src/routers/trends.py`**

```python
"""GET /api/trends — Google Trends time series for keywords."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.db import get_session
from src.models import TrendsSnapshot
from src.schemas import TrendsKeywordPoint, TrendsKeywordSeriesOut, TrendsListOut

router = APIRouter(prefix="/api", tags=["trends"])


@router.get("/trends", response_model=TrendsListOut)
def get_trends(
    session: Session = Depends(get_session),
    keyword: list[str] = Query(default_factory=list),
) -> TrendsListOut:
    # If no keywords specified, return all unique keywords
    if not keyword:
        keyword_rows = session.execute(
            select(TrendsSnapshot.keyword).distinct()
        ).scalars().all()
        keyword = list(keyword_rows)

    series = []
    for kw in keyword:
        points = session.execute(
            select(TrendsSnapshot.week_start, TrendsSnapshot.interest)
            .where(TrendsSnapshot.keyword == kw)
            .order_by(TrendsSnapshot.week_start)
        ).all()
        if not points:
            continue
        series.append(
            TrendsKeywordSeriesOut(
                keyword=kw,
                points=[
                    TrendsKeywordPoint(week_start=ws, interest=i)
                    for ws, i in points
                ],
            )
        )

    return TrendsListOut(series=series)
```

- [ ] **Step 5: Create tests for all four endpoints**

Create `backend/tests/test_api_simple.py`:

```python
"""Integration tests for tags, runs, trending, trends endpoints."""
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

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
    from sqlalchemy.orm import sessionmaker
    test_session_local = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    monkeypatch.setattr(db_module, "engine", engine)
    monkeypatch.setattr(db_module, "SessionLocal", test_session_local)

    # Patch get_session dep to use the test session factory
    from src.main import app
    from src.db import get_session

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
        Language(code="hi", name="Hindi"),
    ])
    db_session.commit()

    resp = client.get("/api/tags")
    assert resp.status_code == 200
    body = resp.json()
    assert {b["brand"] for b in body["brands"]} == {"T-Series", "Zee"}
    assert {t["topic"] for t in body["topics"]} == {"Music"}
    assert {l["code"] for l in body["languages"]} == {"hi"}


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
    # Most recent first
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
```

- [ ] **Step 6: Include new routers in `backend/src/main.py`**

Modify `main.py` to import and include the new routers. After the existing `app.include_router(health_router.router)` line, add:

```python
from src.routers import runs as runs_router
from src.routers import tags as tags_router
from src.routers import trending as trending_router
from src.routers import trends as trends_router

app.include_router(tags_router.router)
app.include_router(runs_router.router)
app.include_router(trending_router.router)
app.include_router(trends_router.router)
```

- [ ] **Step 7: Run — expect PASS**

```bash
python -m pytest tests/test_api_simple.py -v
python -m pytest tests/ 2>&1 | tail -5
ruff check src tests
```

- [ ] **Step 8: Commit**

```bash
git add backend/src/routers/tags.py backend/src/routers/runs.py backend/src/routers/trending.py backend/src/routers/trends.py backend/src/main.py backend/tests/test_api_simple.py
git commit -m "feat(backend): add /api/tags, /api/runs, /api/trending, /api/trends endpoints"
```

---

## Task 3: Channels endpoints with filters + detail

- [ ] **Step 1: Create `backend/src/routers/channels.py`**

```python
"""GET /api/channels and GET /api/channel/{id} — channel list and detail."""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, desc, func, select
from sqlalchemy.orm import Session

from src.db import get_session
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
from src.schemas import ChannelDetailOut, ChannelListOut, ChannelOut, RecentVideoOut

router = APIRouter(prefix="/api", tags=["channels"])


def _channel_tags(session: Session, channel_ids: list[str]) -> dict[str, dict]:
    """Return {channel_id: {"brands": [...], "topics": [...], "languages": [...]}}"""
    tags: dict[str, dict] = {cid: {"brands": [], "topics": [], "languages": []} for cid in channel_ids}

    brand_rows = session.execute(
        select(ChannelBrand.channel_id, Brand.name)
        .join(Brand, Brand.brand_id == ChannelBrand.brand_id)
        .where(ChannelBrand.channel_id.in_(channel_ids))
    ).all()
    for cid, name in brand_rows:
        tags[cid]["brands"].append(name)

    topic_rows = session.execute(
        select(ChannelTopic.channel_id, Topic.name)
        .join(Topic, Topic.topic_id == ChannelTopic.topic_id)
        .where(ChannelTopic.channel_id.in_(channel_ids))
    ).all()
    for cid, name in topic_rows:
        tags[cid]["topics"].append(name)

    lang_rows = session.execute(
        select(ChannelLanguage.channel_id, Language.code)
        .join(Language, Language.language_id == ChannelLanguage.language_id)
        .where(ChannelLanguage.channel_id.in_(channel_ids))
    ).all()
    for cid, code in lang_rows:
        tags[cid]["languages"].append(code)

    return tags


def _latest_snapshots_for(session: Session, channel_ids: list[str]) -> dict[str, ChannelSnapshot]:
    """Return the latest snapshot per channel_id from a given list."""
    if not channel_ids:
        return {}

    # Use DISTINCT ON — Postgres specific
    rows = session.execute(
        select(ChannelSnapshot)
        .where(ChannelSnapshot.channel_id.in_(channel_ids))
        .order_by(
            ChannelSnapshot.channel_id,
            ChannelSnapshot.snapshot_date.desc(),
        )
        .distinct(ChannelSnapshot.channel_id)
    ).scalars().all()
    return {s.channel_id: s for s in rows}


@router.get("/channels", response_model=ChannelListOut)
def get_channels(
    session: Session = Depends(get_session),
    tier: int | None = Query(None, ge=1, le=3),
    brand_id: int | None = Query(None),
    topic_id: int | None = Query(None),
    language_id: int | None = Query(None),
    search: str | None = Query(None),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=500),
) -> ChannelListOut:
    conditions = []
    if tier is not None:
        conditions.append(Channel.tier == tier)
    if search:
        conditions.append(Channel.name.ilike(f"%{search}%"))

    base = select(Channel.channel_id)
    if brand_id is not None:
        base = base.join(
            ChannelBrand,
            ChannelBrand.channel_id == Channel.channel_id,
        ).where(ChannelBrand.brand_id == brand_id)
    if topic_id is not None:
        base = base.join(
            ChannelTopic,
            ChannelTopic.channel_id == Channel.channel_id,
        ).where(ChannelTopic.topic_id == topic_id)
    if language_id is not None:
        base = base.join(
            ChannelLanguage,
            ChannelLanguage.channel_id == Channel.channel_id,
        ).where(ChannelLanguage.language_id == language_id)

    if conditions:
        base = base.where(and_(*conditions))

    # Get count
    count_stmt = select(func.count()).select_from(base.subquery())
    total = session.execute(count_stmt).scalar_one()

    # Get paginated IDs ordered by name
    id_stmt = base.order_by(Channel.channel_id).offset(offset).limit(limit)
    # Need to add Channel.channel_id to the select explicitly — already there
    channel_ids = list(session.execute(id_stmt).scalars().all())

    if not channel_ids:
        return ChannelListOut(channels=[], total=total, offset=offset, limit=limit)

    # Fetch Channel rows
    ch_rows = session.execute(
        select(Channel).where(Channel.channel_id.in_(channel_ids))
    ).scalars().all()
    ch_by_id = {c.channel_id: c for c in ch_rows}

    latest_snaps = _latest_snapshots_for(session, channel_ids)
    tags = _channel_tags(session, channel_ids)

    channels = []
    for cid in channel_ids:
        ch = ch_by_id.get(cid)
        if ch is None:
            continue
        snap = latest_snaps.get(cid)
        channels.append(ChannelOut(
            channel_id=ch.channel_id,
            name=ch.name,
            tier=ch.tier,
            source=ch.source,
            subscribers=snap.subscribers if snap else None,
            total_views=snap.total_views if snap else None,
            video_count=snap.video_count if snap else None,
            brands=tags[cid]["brands"],
            topics=tags[cid]["topics"],
            languages=tags[cid]["languages"],
            last_collected_at=ch.last_collected_at,
        ))

    return ChannelListOut(
        channels=channels,
        total=total,
        offset=offset,
        limit=limit,
    )


@router.get("/channel/{channel_id}", response_model=ChannelDetailOut)
def get_channel_detail(
    channel_id: str,
    session: Session = Depends(get_session),
) -> ChannelDetailOut:
    ch = session.get(Channel, channel_id)
    if ch is None:
        raise HTTPException(status_code=404, detail="channel not found")

    latest_snaps = _latest_snapshots_for(session, [channel_id])
    snap = latest_snaps.get(channel_id)
    tags = _channel_tags(session, [channel_id])[channel_id]

    channel_out = ChannelOut(
        channel_id=ch.channel_id,
        name=ch.name,
        tier=ch.tier,
        source=ch.source,
        subscribers=snap.subscribers if snap else None,
        total_views=snap.total_views if snap else None,
        video_count=snap.video_count if snap else None,
        brands=tags["brands"],
        topics=tags["topics"],
        languages=tags["languages"],
        last_collected_at=ch.last_collected_at,
    )

    # Recent videos with latest snapshot stats
    video_rows = session.execute(
        select(Video)
        .where(Video.channel_id == channel_id)
        .order_by(Video.published_at.desc())
        .limit(20)
    ).scalars().all()

    if not video_rows:
        return ChannelDetailOut(channel=channel_out, recent_videos=[])

    video_ids = [v.video_id for v in video_rows]
    latest_vs = session.execute(
        select(VideoSnapshot)
        .where(VideoSnapshot.video_id.in_(video_ids))
        .order_by(
            VideoSnapshot.video_id,
            VideoSnapshot.snapshot_date.desc(),
        )
        .distinct(VideoSnapshot.video_id)
    ).scalars().all()
    vs_by_id = {vs.video_id: vs for vs in latest_vs}

    recent = [
        RecentVideoOut(
            video_id=v.video_id,
            title=v.title,
            published_at=v.published_at,
            duration_seconds=v.duration_seconds,
            latest_views=vs_by_id.get(v.video_id).views if v.video_id in vs_by_id else None,
            latest_likes=vs_by_id.get(v.video_id).likes if v.video_id in vs_by_id else None,
            latest_comments=vs_by_id.get(v.video_id).comments if v.video_id in vs_by_id else None,
        )
        for v in video_rows
    ]

    return ChannelDetailOut(channel=channel_out, recent_videos=recent)
```

- [ ] **Step 2: Create `backend/tests/test_api_channels.py`**

```python
"""Integration tests for /api/channels and /api/channel/{id}."""
from datetime import UTC, date, datetime

import pytest
from fastapi.testclient import TestClient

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
    from sqlalchemy.orm import sessionmaker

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
    # 3 channels with varying tiers + tags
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
    hi = Language(code="hi", name="Hindi")
    db_session.add_all([ts, zee, music, hi])
    db_session.flush()

    db_session.add_all([
        ChannelBrand(channel_id="UC1", brand_id=ts.brand_id),
        ChannelBrand(channel_id="UC2", brand_id=zee.brand_id),
        ChannelTopic(channel_id="UC1", topic_id=music.topic_id),
        ChannelTopic(channel_id="UC2", topic_id=music.topic_id),
        ChannelLanguage(channel_id="UC1", language_id=hi.language_id),
        ChannelLanguage(channel_id="UC2", language_id=hi.language_id),
    ])

    # Recent videos for UC1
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


def test_channels_list_returns_all(client, seeded):
    resp = client.get("/api/channels")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 3
    assert len(body["channels"]) == 3


def test_channels_list_filters_by_tier(client, seeded):
    resp = client.get("/api/channels?tier=1")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 2
    assert all(c["tier"] == 1 for c in body["channels"])


def test_channels_list_filters_by_search(client, seeded):
    resp = client.get("/api/channels?search=T-Series")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 1
    assert body["channels"][0]["channel_id"] == "UC1"


def test_channels_list_filters_by_brand_id(client, seeded, db_session):
    tseries = db_session.execute(
        __import__("sqlalchemy").text("SELECT brand_id FROM brands WHERE name='T-Series'")
    ).scalar_one()
    resp = client.get(f"/api/channels?brand_id={tseries}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 1
    assert body["channels"][0]["channel_id"] == "UC1"


def test_channels_list_includes_tags(client, seeded):
    resp = client.get("/api/channels?tier=1")
    body = resp.json()
    uc1 = next(c for c in body["channels"] if c["channel_id"] == "UC1")
    assert "T-Series" in uc1["brands"]
    assert "Music" in uc1["topics"]
    assert "hi" in uc1["languages"]
    assert uc1["subscribers"] == 300_000_000


def test_channels_list_pagination(client, seeded):
    resp = client.get("/api/channels?limit=2&offset=0")
    body = resp.json()
    assert len(body["channels"]) == 2
    assert body["total"] == 3

    resp = client.get("/api/channels?limit=2&offset=2")
    body = resp.json()
    assert len(body["channels"]) == 1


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
```

- [ ] **Step 3: Include channels router in main.py**

Add to `main.py`:

```python
from src.routers import channels as channels_router

app.include_router(channels_router.router)
```

- [ ] **Step 4: Run — expect PASS**

```bash
python -m pytest tests/test_api_channels.py -v
python -m pytest tests/ 2>&1 | tail -3
ruff check src tests
```

- [ ] **Step 5: Commit**

```bash
git add backend/src/routers/channels.py backend/src/main.py backend/tests/test_api_channels.py
git commit -m "feat(backend): add /api/channels list + /api/channel/{id} detail endpoints"
```

---

## Task 4: Overview + Topics + Brands endpoints

These are the aggregation-heavy endpoints. They compute totals from `daily_deltas` JOINed through junction tables.

- [ ] **Step 1: Create `backend/src/routers/overview.py`**

```python
"""GET /api/overview — dashboard KPIs and summary charts."""
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import Date, cast, desc, func, select
from sqlalchemy.orm import Session

from src.db import get_session
from src.models import (
    Brand,
    ChannelBrand,
    ChannelTopic,
    DailyDelta,
    Topic,
    TrendingSnapshot,
)
from src.schemas import (
    BrandOut,
    KpiOverview,
    MonthlyViewsPoint,
    OverviewOut,
    TopicOut,
    TrendingVideoOut,
)

router = APIRouter(prefix="/api", tags=["overview"])


@router.get("/overview", response_model=OverviewOut)
def get_overview(session: Session = Depends(get_session)) -> OverviewOut:
    # Total views across all daily_deltas
    total_views = session.execute(
        select(func.coalesce(func.sum(DailyDelta.view_delta), 0))
    ).scalar_one()

    # Monthly views for last 12 months
    twelve_months_ago = date.today() - timedelta(days=365)
    monthly_rows = session.execute(
        select(
            func.date_trunc("month", DailyDelta.delta_date).label("month"),
            func.coalesce(func.sum(DailyDelta.view_delta), 0).label("views"),
        )
        .where(DailyDelta.delta_date >= twelve_months_ago)
        .group_by("month")
        .order_by("month")
    ).all()
    monthly = [
        MonthlyViewsPoint(
            month=(m.date() if hasattr(m, "date") else m),
            views=int(v),
            viewers_est=int(v * 0.7),
        )
        for m, v in monthly_rows
    ]

    # Topic share: sum view_delta joined through channel_topics
    topic_rows = session.execute(
        select(
            Topic.topic_id,
            Topic.name,
            func.coalesce(func.sum(DailyDelta.view_delta), 0).label("views"),
        )
        .join(ChannelTopic, ChannelTopic.topic_id == Topic.topic_id)
        .join(DailyDelta, DailyDelta.channel_id == ChannelTopic.channel_id)
        .group_by(Topic.topic_id, Topic.name)
        .order_by(desc("views"))
    ).all()
    topic_total = sum(int(v) for _, _, v in topic_rows) or 1
    topic_share = [
        TopicOut(
            topic_id=tid,
            topic=name,
            total_views=int(v),
            share=int(v) / topic_total,
        )
        for tid, name, v in topic_rows
    ]

    # Top brands by view_delta
    brand_rows = session.execute(
        select(
            Brand.brand_id,
            Brand.name,
            func.coalesce(func.sum(DailyDelta.view_delta), 0).label("views"),
        )
        .join(ChannelBrand, ChannelBrand.brand_id == Brand.brand_id)
        .join(DailyDelta, DailyDelta.channel_id == ChannelBrand.channel_id)
        .group_by(Brand.brand_id, Brand.name)
        .order_by(desc("views"))
        .limit(8)
    ).all()
    top_brands = [
        BrandOut(brand_id=bid, brand=name, total_views=int(v))
        for bid, name, v in brand_rows
    ]

    # Peak month
    peak_month = None
    if monthly:
        peak = max(monthly, key=lambda m: m.views)
        peak_month = peak.month

    # Trending today (latest date available)
    latest_trending_date = session.execute(
        select(func.max(TrendingSnapshot.snapshot_date))
    ).scalar_one_or_none()

    trending_today: list[TrendingVideoOut] = []
    if latest_trending_date is not None:
        trending_rows = session.execute(
            select(TrendingSnapshot)
            .where(TrendingSnapshot.snapshot_date == latest_trending_date)
            .order_by(TrendingSnapshot.views.desc().nulls_last())
            .limit(10)
        ).scalars().all()
        trending_today = [
            TrendingVideoOut(
                video_id=t.video_id,
                title=t.title,
                channel_title=t.channel_title,
                category_id=t.category_id,
                views=t.views or 0,
                rank=t.rank,
            )
            for t in trending_rows
        ]

    kpis = KpiOverview(
        total_views=int(total_views),
        unique_viewers_est=int(int(total_views) * 0.7),
        top_topic=topic_share[0].topic if topic_share else None,
        top_brand=top_brands[0].brand if top_brands else None,
        peak_month=peak_month,
    )

    return OverviewOut(
        kpis=kpis,
        monthly=monthly,
        topic_share=topic_share,
        top_brands=top_brands,
        trending_today=trending_today,
    )
```

- [ ] **Step 2: Create `backend/src/routers/topics.py`**

```python
"""GET /api/topics — topic breakdowns."""
from datetime import date, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from src.db import get_session
from src.models import ChannelTopic, DailyDelta, Topic
from src.schemas import (
    MonthlyViewsPoint,
    TopicListOut,
    TopicMonthlySeries,
    TopicOut,
)

router = APIRouter(prefix="/api", tags=["topics"])


@router.get("/topics", response_model=TopicListOut)
def get_topics(session: Session = Depends(get_session)) -> TopicListOut:
    topic_rows = session.execute(
        select(
            Topic.topic_id,
            Topic.name,
            func.coalesce(func.sum(DailyDelta.view_delta), 0).label("views"),
        )
        .join(ChannelTopic, ChannelTopic.topic_id == Topic.topic_id)
        .join(DailyDelta, DailyDelta.channel_id == ChannelTopic.channel_id)
        .group_by(Topic.topic_id, Topic.name)
        .order_by(desc("views"))
    ).all()
    total = sum(int(v) for _, _, v in topic_rows) or 1

    topics = [
        TopicOut(
            topic_id=tid, topic=name,
            total_views=int(v), share=int(v) / total,
        )
        for tid, name, v in topic_rows
    ]

    # Per-topic monthly series (last 12 months)
    twelve_months_ago = date.today() - timedelta(days=365)
    series = []
    for tid, name, _ in topic_rows:
        month_rows = session.execute(
            select(
                func.date_trunc("month", DailyDelta.delta_date).label("month"),
                func.coalesce(func.sum(DailyDelta.view_delta), 0).label("views"),
            )
            .join(ChannelTopic, ChannelTopic.channel_id == DailyDelta.channel_id)
            .where(
                ChannelTopic.topic_id == tid,
                DailyDelta.delta_date >= twelve_months_ago,
            )
            .group_by("month")
            .order_by("month")
        ).all()

        series.append(
            TopicMonthlySeries(
                topic_id=tid,
                topic=name,
                monthly=[
                    MonthlyViewsPoint(
                        month=(m.date() if hasattr(m, "date") else m),
                        views=int(v),
                        viewers_est=int(v * 0.7),
                    )
                    for m, v in month_rows
                ],
            )
        )

    return TopicListOut(topics=topics, series=series)
```

- [ ] **Step 3: Create `backend/src/routers/brands.py`**

```python
"""GET /api/brands — brand breakdowns."""
from datetime import date, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from src.db import get_session
from src.models import (
    Brand,
    Channel,
    ChannelBrand,
    ChannelSnapshot,
    DailyDelta,
)
from src.schemas import (
    BrandCardOut,
    BrandListOut,
    BrandMonthlySeries,
    BrandOut,
    MonthlyViewsPoint,
)

router = APIRouter(prefix="/api", tags=["brands"])


@router.get("/brands", response_model=BrandListOut)
def get_brands(session: Session = Depends(get_session)) -> BrandListOut:
    brand_rows = session.execute(
        select(
            Brand.brand_id,
            Brand.name,
            func.coalesce(func.sum(DailyDelta.view_delta), 0).label("views"),
        )
        .join(ChannelBrand, ChannelBrand.brand_id == Brand.brand_id)
        .join(DailyDelta, DailyDelta.channel_id == ChannelBrand.channel_id)
        .group_by(Brand.brand_id, Brand.name)
        .order_by(desc("views"))
    ).all()

    brands = [
        BrandOut(brand_id=bid, brand=name, total_views=int(v))
        for bid, name, v in brand_rows
    ]

    # Per-brand monthly series
    twelve_months_ago = date.today() - timedelta(days=365)
    series = []
    for bid, name, _ in brand_rows:
        month_rows = session.execute(
            select(
                func.date_trunc("month", DailyDelta.delta_date).label("month"),
                func.coalesce(func.sum(DailyDelta.view_delta), 0).label("views"),
            )
            .join(ChannelBrand, ChannelBrand.channel_id == DailyDelta.channel_id)
            .where(
                ChannelBrand.brand_id == bid,
                DailyDelta.delta_date >= twelve_months_ago,
            )
            .group_by("month")
            .order_by("month")
        ).all()

        series.append(
            BrandMonthlySeries(
                brand_id=bid,
                brand=name,
                monthly=[
                    MonthlyViewsPoint(
                        month=(m.date() if hasattr(m, "date") else m),
                        views=int(v),
                        viewers_est=int(v * 0.7),
                    )
                    for m, v in month_rows
                ],
            )
        )

    # Brand cards: channels tracked + latest aggregate subs/views
    cards = []
    for bid, name, _ in brand_rows:
        # Sum latest snapshot subs/views across channels in this brand
        latest_snap_subquery = (
            select(
                ChannelSnapshot.channel_id,
                func.max(ChannelSnapshot.snapshot_date).label("max_date"),
            )
            .group_by(ChannelSnapshot.channel_id)
            .subquery()
        )
        agg_row = session.execute(
            select(
                func.count(Channel.channel_id.distinct()).label("channels"),
                func.coalesce(func.sum(ChannelSnapshot.subscribers), 0).label("subs"),
                func.coalesce(func.sum(ChannelSnapshot.total_views), 0).label("views"),
            )
            .select_from(ChannelBrand)
            .join(Channel, Channel.channel_id == ChannelBrand.channel_id)
            .join(
                latest_snap_subquery,
                latest_snap_subquery.c.channel_id == Channel.channel_id,
            )
            .join(
                ChannelSnapshot,
                (ChannelSnapshot.channel_id == latest_snap_subquery.c.channel_id)
                & (ChannelSnapshot.snapshot_date == latest_snap_subquery.c.max_date),
            )
            .where(ChannelBrand.brand_id == bid)
        ).one()

        cards.append(
            BrandCardOut(
                brand_id=bid,
                brand=name,
                total_subscribers=int(agg_row.subs or 0),
                total_views=int(agg_row.views or 0),
                channels_tracked=int(agg_row.channels or 0),
            )
        )

    return BrandListOut(brands=brands, series=series, cards=cards)
```

- [ ] **Step 4: Create `backend/tests/test_api_overview.py`**

```python
"""Tests for the overview/topics/brands endpoints."""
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
    # 2 channels, each with brand + topic + daily_deltas
    db_session.add_all([
        Channel(channel_id="UC1", name="T-Series", source="seed", tier=1, last_collected_at=now),
        Channel(channel_id="UC2", name="Zee Music", source="seed", tier=1, last_collected_at=now),
    ])
    ts = Brand(name="T-Series", canonical_key="tseries")
    zee = Brand(name="Zee", canonical_key="zee")
    music = Topic(name="Music", canonical_key="music")
    db_session.add_all([ts, zee, music])
    db_session.flush()

    db_session.add_all([
        ChannelBrand(channel_id="UC1", brand_id=ts.brand_id),
        ChannelBrand(channel_id="UC2", brand_id=zee.brand_id),
        ChannelTopic(channel_id="UC1", topic_id=music.topic_id),
        ChannelTopic(channel_id="UC2", topic_id=music.topic_id),
    ])

    db_session.add_all([
        ChannelSnapshot(channel_id="UC1", snapshot_date=date(2026, 4, 10),
                        subscribers=300_000_000, total_views=300_000_000_000, video_count=25_000),
        ChannelSnapshot(channel_id="UC2", snapshot_date=date(2026, 4, 10),
                        subscribers=120_000_000, total_views=85_000_000_000, video_count=16_000),
    ])

    db_session.add_all([
        DailyDelta(channel_id="UC1", delta_date=date(2026, 4, 9), view_delta=5_000_000, subs_delta=100_000),
        DailyDelta(channel_id="UC1", delta_date=date(2026, 4, 10), view_delta=6_000_000, subs_delta=120_000),
        DailyDelta(channel_id="UC2", delta_date=date(2026, 4, 9), view_delta=3_000_000, subs_delta=50_000),
        DailyDelta(channel_id="UC2", delta_date=date(2026, 4, 10), view_delta=2_500_000, subs_delta=40_000),
    ])

    # Trending for today
    db_session.add(TrendingSnapshot(
        snapshot_date=date(2026, 4, 10), category_id="10", rank=1,
        video_id="v1", title="Song", channel_title="Ch", views=1_000_000,
    ))

    db_session.commit()


def test_overview_returns_all_fields(client, seeded_aggregations):
    resp = client.get("/api/overview")
    assert resp.status_code == 200
    body = resp.json()
    assert body["kpis"]["total_views"] == 16_500_000  # sum of all deltas
    assert body["kpis"]["top_topic"] == "Music"
    assert body["kpis"]["top_brand"] == "T-Series"  # T-Series has higher total view_delta
    assert len(body["monthly"]) >= 1
    assert len(body["topic_share"]) >= 1
    assert len(body["top_brands"]) == 2
    assert body["top_brands"][0]["brand"] == "T-Series"


def test_topics_endpoint(client, seeded_aggregations):
    resp = client.get("/api/topics")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["topics"]) == 1
    assert body["topics"][0]["topic"] == "Music"
    assert body["topics"][0]["total_views"] == 16_500_000


def test_brands_endpoint(client, seeded_aggregations):
    resp = client.get("/api/brands")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["brands"]) == 2
    # T-Series should be first (higher view_delta sum)
    assert body["brands"][0]["brand"] == "T-Series"
    assert len(body["cards"]) == 2


def test_overview_trending_today_included(client, seeded_aggregations):
    resp = client.get("/api/overview")
    body = resp.json()
    assert len(body["trending_today"]) == 1
    assert body["trending_today"][0]["title"] == "Song"
```

- [ ] **Step 5: Include routers in main.py**

Add:

```python
from src.routers import brands as brands_router
from src.routers import overview as overview_router
from src.routers import topics as topics_router

app.include_router(overview_router.router)
app.include_router(topics_router.router)
app.include_router(brands_router.router)
```

- [ ] **Step 6: Run — expect PASS**

```bash
python -m pytest tests/test_api_overview.py -v
python -m pytest tests/ 2>&1 | tail -3
ruff check src tests
```

- [ ] **Step 7: Commit**

```bash
git add backend/src/routers/overview.py backend/src/routers/topics.py backend/src/routers/brands.py backend/src/main.py backend/tests/test_api_overview.py
git commit -m "feat(backend): add /api/overview, /api/topics, /api/brands aggregation endpoints"
```

---

## Task 5: Verification + real smoke test

- [ ] **Step 1: Full suite + ruff**

```bash
python -m pytest tests/ 2>&1 | tail -5
ruff check src tests
```

Expected: ~160 tests passing (127 + ~30 new), ruff clean.

- [ ] **Step 2: Bring stack up + hit endpoints**

```bash
cd /Users/varunmehta/Dev/india-youtube-analytics
docker compose up --build -d
sleep 15

curl -s http://localhost:8000/api/tags | python3 -m json.tool | head -30
curl -s http://localhost:8000/api/channels?limit=3 | python3 -m json.tool | head -50
curl -s http://localhost:8000/api/trending?limit=5 | python3 -m json.tool | head -40
curl -s http://localhost:8000/api/runs | python3 -m json.tool | head -30
curl -s http://localhost:8000/api/overview | python3 -m json.tool | head -60

docker compose down
```

---

## Plan 06 Complete

~160 tests passing. All 9 analytics endpoints live. OpenAPI schema auto-generated.

**Next:** Plan 7 — Next.js 14 frontend dashboard.

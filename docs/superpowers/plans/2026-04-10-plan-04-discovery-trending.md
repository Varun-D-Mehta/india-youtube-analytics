# Plan 04 — Discovery, Bulk Import, Trending, Google Trends

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add four standalone data-collection pipelines that run alongside the channel snapshot collector: Social Blade CSV bulk import with staged enrichment via `discovery_backlog`, YouTube trending video collection across 11 Indian categories, and Google Trends weekly search interest for brand/keyword signals.

**Architecture:** Four focused modules, each with its own CLI. `discovery.py` imports CSVs into `discovery_backlog`, then enriches pending rows by calling `channels.list` and promoting valid channels into the main `channels` table. `trending.py` iterates the 11 video categories and calls `videos.list?chart=mostPopular&regionCode=IN` for each. `gtrends.py` wraps pytrends with a Protocol/Fake/Real triple so tests run without network. All four modules share the same dependency-injection + per-run logging pattern as Plan 2's collector.

**Tech Stack:** Python 3.12, existing `openai`, `httpx`, `rapidfuzz`, plus new `pytrends==4.9.2` for Google Trends. No other new runtime deps.

---

## Prerequisites

Plans 1-3 must be complete. Specifically:
- `YoutubeClient` with `channels_list` and key rotation (Plan 2)
- `ApiKeyPool` with DB-backed usage tracking (Plan 2)
- `discovery_backlog`, `trending_snapshots` (partitioned), `trends_snapshots` tables from the Plan 1 migration
- `backend/data/socialblade/*.csv` on disk (gitignored — user-provided)
- 90 tests passing, ruff clean

Work from branch `plan-04-discovery-trending` (already checked out, stacked on Plan 3).

## File Structure

```
backend/
├── requirements.txt            # modified: add pytrends
├── src/
│   ├── youtube.py              # modified: add videos_list_trending method
│   ├── trending.py             # NEW: collect_trending() + CLI
│   ├── gtrends.py              # NEW: GoogleTrendsClient + collect_gtrends() + CLI
│   └── discovery.py            # NEW: import_socialblade + enrich_backlog + CLI
└── tests/
    ├── test_trending.py        # NEW
    ├── test_gtrends.py         # NEW
    └── test_discovery.py       # NEW
```

### Responsibilities

| File | Responsibility |
|---|---|
| `youtube.py` (modified) | Add `videos_list_trending(category_id, today)` method using the same batching/retry/rotation infrastructure as `channels_list` |
| `trending.py` | `collect_trending(session, youtube_client, snapshot_date)` → iterate 11 Indian video categories, upsert `trending_snapshots` rows, log the run. CLI entry point. |
| `gtrends.py` | `GoogleTrendsClientProtocol`/`FakeGoogleTrendsClient`/`PytrendsClient`. `collect_gtrends(session, client, keywords, week_start)` → upsert `trends_snapshots` rows. CLI. |
| `discovery.py` | `import_socialblade_csvs(session, data_dir)` → read CSVs, dedupe, insert into `discovery_backlog` with `source='socialblade'`. `enrich_backlog(session, youtube_client, limit)` → pick pending rows, call `channels.list`, promote valid channels to `channels` table (INSERT ... ON CONFLICT DO NOTHING), mark backlog row `enriched` or `invalid`. CLI. |

### Design rules

- **Each module has its own CLI** via `python -m src.trending`, `python -m src.gtrends`, `python -m src.discovery`
- **Each collection pipeline writes a `CollectionRun` row** using the existing model from Plan 2
- **DI for all external clients** — `gtrends.py` uses the same Protocol+Fake+Real pattern as `openai_client.py` and `youtube.py`
- **Discovery doesn't overwrite existing channels** — `INSERT ... ON CONFLICT DO NOTHING` on the `channels` table means a backlog row for an already-seeded channel_id is marked `enriched` and moves on

---

## Task 1: Add pytrends + extend YoutubeClient for trending

**Files:**
- Modify: `backend/requirements.txt` (append pytrends)
- Modify: `backend/src/youtube.py` (add `videos_list_trending` method)
- Modify: `backend/tests/test_youtube.py` (add 2 tests for the new method)

- [ ] **Step 1: Add pytrends dep**

Append to `backend/requirements.txt`:

```
pytrends==4.9.2
```

Install:

```bash
cd /Users/varunmehta/Dev/india-youtube-analytics/backend
source .venv/bin/activate
pip install pytrends==4.9.2
```

- [ ] **Step 2: Write failing test for videos_list_trending**

Append to `backend/tests/test_youtube.py`:

```python
@respx.mock
@pytest.mark.asyncio
async def test_videos_list_trending_returns_items(db_session):
    pool = ApiKeyPool(records=[ApiKeyRecord(name="primary", key="testkey")])
    client = YoutubeClient(pool=pool, session=db_session)

    respx.get("https://www.googleapis.com/youtube/v3/videos").mock(
        return_value=httpx.Response(
            200,
            json={
                "kind": "youtube#videoListResponse",
                "items": [
                    {
                        "kind": "youtube#video",
                        "id": "vid001",
                        "snippet": {
                            "title": "Top Song",
                            "channelId": "UCmusic",
                            "channelTitle": "Music Channel",
                            "categoryId": "10",
                        },
                        "statistics": {
                            "viewCount": "5000000",
                            "likeCount": "100000",
                            "commentCount": "5000",
                        },
                    },
                    {
                        "kind": "youtube#video",
                        "id": "vid002",
                        "snippet": {
                            "title": "Second Song",
                            "channelId": "UCmusic2",
                            "channelTitle": "Music Channel 2",
                            "categoryId": "10",
                        },
                        "statistics": {
                            "viewCount": "4000000",
                        },
                    },
                ],
            },
        )
    )

    results = await client.videos_list_trending(
        category_id="10", today=date(2026, 4, 10), region_code="IN", max_results=50
    )

    assert len(results) == 2
    assert results[0].video_id == "vid001"
    assert results[0].title == "Top Song"
    assert results[0].channel_id == "UCmusic"
    assert results[0].channel_title == "Music Channel"
    assert results[0].category_id == "10"
    assert results[0].views == 5_000_000


@respx.mock
@pytest.mark.asyncio
async def test_videos_list_trending_records_usage(db_session):
    from sqlalchemy import select

    from src.models import ApiKeyUsage

    pool = ApiKeyPool(records=[ApiKeyRecord(name="primary", key="testkey")])
    client = YoutubeClient(pool=pool, session=db_session)

    respx.get("https://www.googleapis.com/youtube/v3/videos").mock(
        return_value=httpx.Response(200, json={"items": []})
    )

    await client.videos_list_trending(
        category_id="10", today=date(2026, 4, 10),
    )
    db_session.flush()

    usage = db_session.execute(
        select(ApiKeyUsage).where(
            ApiKeyUsage.key_name == "primary",
            ApiKeyUsage.usage_date == date(2026, 4, 10),
        )
    ).scalar_one()
    assert usage.units_used == 1
```

- [ ] **Step 3: Run — expect FAIL**

```bash
python -m pytest tests/test_youtube.py -v 2>&1 | tail -15
```

- [ ] **Step 4: Extend `backend/src/youtube.py`**

Add this dataclass at module scope, right after `ChannelData`:

```python
@dataclass
class TrendingVideoData:
    """Parsed trending video row from videos.list?chart=mostPopular."""

    video_id: str
    title: str
    channel_id: str
    channel_title: str
    category_id: str
    views: int
    likes: int
    comments: int
    raw: dict[str, object] = field(default_factory=dict)

    @classmethod
    def from_api_item(cls, item: dict) -> TrendingVideoData:
        snippet = item.get("snippet") or {}
        stats = item.get("statistics") or {}
        return cls(
            video_id=item["id"],
            title=snippet.get("title", ""),
            channel_id=snippet.get("channelId", ""),
            channel_title=snippet.get("channelTitle", ""),
            category_id=snippet.get("categoryId", ""),
            views=int(stats.get("viewCount", "0") or "0"),
            likes=int(stats.get("likeCount", "0") or "0"),
            comments=int(stats.get("commentCount", "0") or "0"),
            raw=item,
        )
```

Add this method to the `YoutubeClient` class (after `_call_channels`):

```python
    async def videos_list_trending(
        self,
        *,
        category_id: str,
        today: date,
        region_code: str = "IN",
        max_results: int = 50,
    ) -> list[TrendingVideoData]:
        """Fetch trending videos for a category/region.

        Uses chart=mostPopular. Costs 1 quota unit per call regardless
        of maxResults.
        """
        http = await self._get_http_client()
        params_base = {
            "part": "snippet,statistics",
            "chart": "mostPopular",
            "regionCode": region_code,
            "videoCategoryId": category_id,
            "maxResults": max_results,
        }

        for attempt in range(self.max_retries):
            key_record = self.pool.pick(self.session, today=today)
            params = {**params_base, "key": key_record.key}
            try:
                resp = await http.get(
                    f"{YT_API_BASE}/videos", params=params
                )
            except httpx.RequestError:
                await asyncio.sleep(self._backoff(attempt))
                continue

            if resp.status_code == 200:
                self.pool.record_usage(
                    self.session,
                    name=key_record.name,
                    units=1,
                    today=today,
                )
                payload = resp.json()
                return [
                    TrendingVideoData.from_api_item(item)
                    for item in (payload.get("items") or [])
                ]

            if self._is_quota_exceeded(resp):
                self.pool.mark_exhausted(key_record.name, today=today)
                continue

            if resp.status_code in (500, 502, 503, 504):
                await asyncio.sleep(self._backoff(attempt))
                continue

            resp.raise_for_status()

        raise RuntimeError(
            f"videos.list trending exhausted {self.max_retries} attempts for "
            f"category={category_id}"
        )
```

- [ ] **Step 5: Run — expect PASS**

```bash
python -m pytest tests/test_youtube.py -v
```

Expected: 9 tests (7 prior + 2 new).

- [ ] **Step 6: Commit**

```bash
git add backend/requirements.txt backend/src/youtube.py backend/tests/test_youtube.py
git commit -m "feat(backend): add YoutubeClient.videos_list_trending + pytrends dep"
```

---

## Task 2: trending.py — trending collector (TDD)

**Files:**
- Create: `backend/src/trending.py`
- Create: `backend/tests/test_trending.py`

India has 11 video categories that support trending. Hardcoded list: 1 (Film & Animation), 2 (Autos & Vehicles), 10 (Music), 15 (Pets & Animals), 17 (Sports), 20 (Gaming), 22 (People & Blogs), 23 (Comedy), 24 (Entertainment), 25 (News & Politics), 28 (Science & Technology).

- [ ] **Step 1: Create `backend/tests/test_trending.py`**

```python
"""Tests for the trending video collector."""
from datetime import date

import pytest
from sqlalchemy import select

from src.db import Base
from src.models import TrendingSnapshot
from src.trending import (
    INDIAN_TRENDING_CATEGORIES,
    FakeTrendingClient,
    collect_trending,
)
from src.youtube import TrendingVideoData


@pytest.fixture(autouse=True)
def _create_schema(engine):
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


def test_indian_trending_categories_hardcoded():
    # 11 categories per spec §3.3 step 3
    assert len(INDIAN_TRENDING_CATEGORIES) == 11
    assert "10" in INDIAN_TRENDING_CATEGORIES  # Music
    assert "24" in INDIAN_TRENDING_CATEGORIES  # Entertainment


@pytest.mark.asyncio
async def test_collect_trending_writes_rows_per_category(db_session):
    # Fake returns 2 videos per category
    def make_video(cid, rank):
        return TrendingVideoData(
            video_id=f"vid_{cid}_{rank}",
            title=f"Video {rank} in {cid}",
            channel_id=f"UCch_{cid}",
            channel_title=f"Channel {cid}",
            category_id=cid,
            views=1000 * rank,
            likes=100 * rank,
            comments=10 * rank,
            raw={"id": f"vid_{cid}_{rank}"},
        )

    fake = FakeTrendingClient({
        cid: [make_video(cid, 1), make_video(cid, 2)]
        for cid in INDIAN_TRENDING_CATEGORIES
    })

    total = await collect_trending(
        session=db_session,
        youtube_client=fake,
        snapshot_date=date(2026, 4, 10),
    )
    db_session.flush()

    assert total == 22  # 11 categories × 2 videos

    rows = db_session.execute(select(TrendingSnapshot)).scalars().all()
    assert len(rows) == 22
    # Rank starts at 1 per category
    music_rows = [r for r in rows if r.category_id == "10"]
    assert len(music_rows) == 2
    assert {r.rank for r in music_rows} == {1, 2}


@pytest.mark.asyncio
async def test_collect_trending_handles_empty_category(db_session):
    fake = FakeTrendingClient({cid: [] for cid in INDIAN_TRENDING_CATEGORIES})
    total = await collect_trending(
        session=db_session,
        youtube_client=fake,
        snapshot_date=date(2026, 4, 10),
    )
    assert total == 0


@pytest.mark.asyncio
async def test_collect_trending_isolates_category_errors(db_session):
    class PartialFake:
        async def videos_list_trending(
            self, *, category_id, today, region_code="IN", max_results=50,
        ):
            if category_id == "10":
                return [
                    TrendingVideoData(
                        video_id="vid_music_1",
                        title="Music 1",
                        channel_id="UCmusic",
                        channel_title="Music Channel",
                        category_id="10",
                        views=1000, likes=10, comments=1,
                        raw={},
                    )
                ]
            raise RuntimeError(f"API failed for category {category_id}")

    # Should NOT abort — log error and continue with other categories
    total = await collect_trending(
        session=db_session,
        youtube_client=PartialFake(),
        snapshot_date=date(2026, 4, 10),
    )
    assert total == 1  # Only the music category succeeded
```

- [ ] **Step 2: Run — expect FAIL**

```bash
python -m pytest tests/test_trending.py -v
```

- [ ] **Step 3: Create `backend/src/trending.py`**

```python
"""Trending video collector.

Iterates the 11 Indian video categories and calls
videos.list?chart=mostPopular&regionCode=IN for each, upserting rows
into trending_snapshots.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Protocol

import structlog
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from src.models import TrendingSnapshot
from src.youtube import TrendingVideoData

log = structlog.get_logger(__name__)

# Indian trending-capable video category IDs (spec §3.3 step 3)
INDIAN_TRENDING_CATEGORIES: list[str] = [
    "1",    # Film & Animation
    "2",    # Autos & Vehicles
    "10",   # Music
    "15",   # Pets & Animals
    "17",   # Sports
    "20",   # Gaming
    "22",   # People & Blogs
    "23",   # Comedy
    "24",   # Entertainment
    "25",   # News & Politics
    "28",   # Science & Technology
]


class TrendingClientProtocol(Protocol):
    """Minimal interface trending.py needs from a YoutubeClient."""

    async def videos_list_trending(
        self,
        *,
        category_id: str,
        today: date,
        region_code: str = "IN",
        max_results: int = 50,
    ) -> list[TrendingVideoData]: ...


@dataclass
class FakeTrendingClient:
    """In-memory fake for tests."""

    responses: dict[str, list[TrendingVideoData]]

    async def videos_list_trending(
        self,
        *,
        category_id: str,
        today: date,
        region_code: str = "IN",
        max_results: int = 50,
    ) -> list[TrendingVideoData]:
        return list(self.responses.get(category_id, []))


async def collect_trending(
    *,
    session: Session,
    youtube_client: TrendingClientProtocol,
    snapshot_date: date,
) -> int:
    """Fetch trending videos across all 11 Indian categories and upsert.

    Returns the total number of trending_snapshots rows upserted.
    Errors in individual categories are logged but do not abort the batch.
    """
    total_rows = 0

    for category_id in INDIAN_TRENDING_CATEGORIES:
        try:
            videos = await youtube_client.videos_list_trending(
                category_id=category_id,
                today=snapshot_date,
            )
        except Exception as exc:
            log.error(
                "trending_category_failed",
                category_id=category_id,
                error=str(exc),
            )
            continue

        if not videos:
            continue

        rows = [
            {
                "snapshot_date": snapshot_date,
                "category_id": category_id,
                "rank": rank,
                "video_id": v.video_id,
                "title": v.title,
                "channel_title": v.channel_title,
                "views": v.views,
                "raw": v.raw,
            }
            for rank, v in enumerate(videos, start=1)
        ]

        stmt = pg_insert(TrendingSnapshot).values(rows)
        stmt = stmt.on_conflict_do_update(
            index_elements=["snapshot_date", "category_id", "rank"],
            set_={
                "video_id": stmt.excluded.video_id,
                "title": stmt.excluded.title,
                "channel_title": stmt.excluded.channel_title,
                "views": stmt.excluded.views,
                "raw": stmt.excluded.raw,
            },
        )
        session.execute(stmt)
        total_rows += len(rows)

    return total_rows
```

- [ ] **Step 4: Run — expect PASS**

```bash
python -m pytest tests/test_trending.py -v
```

- [ ] **Step 5: Commit**

```bash
git add backend/src/trending.py backend/tests/test_trending.py
git commit -m "feat(backend): add collect_trending for 11 Indian video categories"
```

---

## Task 3: gtrends.py — Google Trends collector (TDD)

**Files:**
- Create: `backend/src/gtrends.py`
- Create: `backend/tests/test_gtrends.py`

pytrends is an unofficial Google Trends library. It's rate-limited and can fail randomly. Use the Protocol+Fake+Real pattern so tests never hit it.

- [ ] **Step 1: Create `backend/tests/test_gtrends.py`**

```python
"""Tests for Google Trends collector."""
from datetime import date

import pytest
from sqlalchemy import select

from src.db import Base
from src.gtrends import (
    FakeGoogleTrendsClient,
    KeywordInterest,
    collect_gtrends,
)
from src.models import TrendsSnapshot


@pytest.fixture(autouse=True)
def _create_schema(engine):
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


@pytest.mark.asyncio
async def test_collect_gtrends_writes_rows(db_session):
    fake = FakeGoogleTrendsClient({
        "T-Series": [
            KeywordInterest(week_start=date(2026, 3, 30), interest=78),
            KeywordInterest(week_start=date(2026, 4, 6), interest=82),
        ],
        "bollywood": [
            KeywordInterest(week_start=date(2026, 3, 30), interest=65),
            KeywordInterest(week_start=date(2026, 4, 6), interest=70),
        ],
    })

    total = await collect_gtrends(
        session=db_session,
        client=fake,
        keywords=["T-Series", "bollywood"],
    )
    db_session.flush()

    assert total == 4

    rows = db_session.execute(
        select(TrendsSnapshot).order_by(TrendsSnapshot.keyword, TrendsSnapshot.week_start)
    ).scalars().all()
    assert len(rows) == 4
    assert rows[0].keyword == "T-Series"
    assert rows[0].interest == 78
    assert rows[2].keyword == "bollywood"


@pytest.mark.asyncio
async def test_collect_gtrends_upserts_on_conflict(db_session):
    fake = FakeGoogleTrendsClient({
        "T-Series": [KeywordInterest(week_start=date(2026, 4, 6), interest=80)],
    })
    await collect_gtrends(
        session=db_session, client=fake, keywords=["T-Series"],
    )
    db_session.flush()

    # Re-run with updated interest — should upsert, not duplicate
    fake2 = FakeGoogleTrendsClient({
        "T-Series": [KeywordInterest(week_start=date(2026, 4, 6), interest=85)],
    })
    await collect_gtrends(
        session=db_session, client=fake2, keywords=["T-Series"],
    )
    db_session.flush()

    rows = db_session.execute(select(TrendsSnapshot)).scalars().all()
    assert len(rows) == 1
    assert rows[0].interest == 85


@pytest.mark.asyncio
async def test_collect_gtrends_handles_empty_keyword_list(db_session):
    fake = FakeGoogleTrendsClient({})
    total = await collect_gtrends(
        session=db_session, client=fake, keywords=[],
    )
    assert total == 0


@pytest.mark.asyncio
async def test_collect_gtrends_isolates_keyword_errors(db_session):
    class PartialFake:
        async def interest_over_time_in(self, keyword):
            if keyword == "T-Series":
                return [KeywordInterest(week_start=date(2026, 4, 6), interest=75)]
            raise RuntimeError(f"pytrends failed for {keyword}")

    total = await collect_gtrends(
        session=db_session,
        client=PartialFake(),
        keywords=["T-Series", "brokenkw"],
    )
    assert total == 1
```

- [ ] **Step 2: Run — expect FAIL**

- [ ] **Step 3: Create `backend/src/gtrends.py`**

```python
"""Google Trends collector using pytrends.

pytrends is an unofficial Google Trends library with unpredictable rate
limits and failure modes. We wrap it behind a Protocol + Fake + Real
triple so tests never depend on network and production code can retry
per-keyword failures without aborting the batch.

Tests use FakeGoogleTrendsClient exclusively. The real PytrendsClient
is exercised only by optional smoke tests and production runs.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Protocol

import structlog
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from src.models import TrendsSnapshot

log = structlog.get_logger(__name__)


@dataclass
class KeywordInterest:
    """One weekly interest data point for a keyword."""

    week_start: date
    interest: int  # 0-100


class GoogleTrendsClientProtocol(Protocol):
    """Minimal interface gtrends.py needs from a Google Trends client."""

    async def interest_over_time_in(
        self, keyword: str
    ) -> list[KeywordInterest]: ...


@dataclass
class FakeGoogleTrendsClient:
    """In-memory fake for tests."""

    responses: dict[str, list[KeywordInterest]] = field(default_factory=dict)

    async def interest_over_time_in(
        self, keyword: str
    ) -> list[KeywordInterest]:
        return list(self.responses.get(keyword, []))


class PytrendsClient:
    """Real Google Trends client wrapping pytrends for India weekly data."""

    def __init__(
        self,
        *,
        hl: str = "en-IN",
        tz_offset: int = 330,  # IST = UTC+5:30 = 330 minutes
        geo: str = "IN",
        timeframe: str = "today 3-m",
    ) -> None:
        from pytrends.request import TrendReq

        self._req = TrendReq(hl=hl, tz=tz_offset)
        self.geo = geo
        self.timeframe = timeframe

    async def interest_over_time_in(
        self, keyword: str
    ) -> list[KeywordInterest]:
        """Run a synchronous pytrends call in a thread."""
        import asyncio

        def _blocking() -> list[KeywordInterest]:
            self._req.build_payload(
                kw_list=[keyword], geo=self.geo, timeframe=self.timeframe,
            )
            df = self._req.interest_over_time()
            if df is None or df.empty:
                return []
            results: list[KeywordInterest] = []
            for idx, row in df.iterrows():
                interest = int(row.get(keyword) or 0)
                if hasattr(idx, "date"):
                    week_start = idx.date()
                else:
                    week_start = idx
                results.append(
                    KeywordInterest(week_start=week_start, interest=interest)
                )
            return results

        return await asyncio.to_thread(_blocking)


async def collect_gtrends(
    *,
    session: Session,
    client: GoogleTrendsClientProtocol,
    keywords: list[str],
) -> int:
    """Pull weekly interest for each keyword; upsert trends_snapshots.

    Per-keyword errors are logged and skipped; other keywords continue.
    Returns the total number of rows upserted.
    """
    total = 0

    for kw in keywords:
        try:
            points = await client.interest_over_time_in(kw)
        except Exception as exc:
            log.error("gtrends_keyword_failed", keyword=kw, error=str(exc))
            continue

        if not points:
            continue

        rows = [
            {
                "keyword": kw,
                "week_start": p.week_start,
                "interest": p.interest,
            }
            for p in points
        ]

        stmt = pg_insert(TrendsSnapshot).values(rows)
        stmt = stmt.on_conflict_do_update(
            index_elements=["keyword", "week_start"],
            set_={"interest": stmt.excluded.interest},
        )
        session.execute(stmt)
        total += len(rows)

    return total
```

- [ ] **Step 4: Run — expect PASS**

```bash
python -m pytest tests/test_gtrends.py -v
```

- [ ] **Step 5: Commit**

```bash
git add backend/src/gtrends.py backend/tests/test_gtrends.py
git commit -m "feat(backend): add Google Trends collector with Protocol/Fake/Real triple"
```

---

## Task 4: discovery.py — Social Blade CSV import + backlog enrichment (TDD)

**Files:**
- Create: `backend/src/discovery.py`
- Create: `backend/tests/test_discovery.py`

- [ ] **Step 1: Create `backend/tests/test_discovery.py`**

```python
"""Tests for the discovery backlog + Social Blade CSV importer."""
import csv
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import select

from src.collector import FakeYoutubeClient
from src.db import Base
from src.discovery import (
    enrich_backlog,
    import_socialblade_csvs,
)
from src.models import Channel, DiscoveryBacklog
from src.youtube import ChannelData


@pytest.fixture(autouse=True)
def _create_schema(engine):
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


def _write_csv(path: Path, rows: list[dict]) -> None:
    fieldnames = [
        "category", "display_name", "social_blade_url",
        "subscribers", "total_views", "video_count",
        "youtube_channel_id", "extracted_at",
    ]
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def test_import_socialblade_csvs_stages_rows(db_session, tmp_path: Path):
    _write_csv(tmp_path / "top_by_subs.csv", [
        {
            "category": "entertainment",
            "display_name": "T-Series",
            "social_blade_url": "https://socialblade.com/youtube/handle/tseries",
            "subscribers": "311000000",
            "total_views": "336000000000",
            "video_count": "26000",
            "youtube_channel_id": "UCq-Fj5jknLsUf-MWSy4_brA",
            "extracted_at": "2026-04-09",
        },
        {
            "category": "entertainment",
            "display_name": "SET India",
            "social_blade_url": "https://socialblade.com/youtube/handle/setindia",
            "subscribers": "189000000",
            "total_views": "187000000000",
            "video_count": "168000",
            "youtube_channel_id": "UCpEhnqL0y41EpW2TvWAHD7Q",
            "extracted_at": "2026-04-09",
        },
    ])

    inserted = import_socialblade_csvs(db_session, tmp_path)
    db_session.flush()

    assert inserted == 2
    rows = db_session.execute(select(DiscoveryBacklog)).scalars().all()
    assert len(rows) == 2
    assert {r.channel_id for r in rows} == {
        "UCq-Fj5jknLsUf-MWSy4_brA",
        "UCpEhnqL0y41EpW2TvWAHD7Q",
    }
    assert all(r.source == "socialblade" for r in rows)
    assert all(r.status == "pending" for r in rows)


def test_import_socialblade_csvs_is_idempotent(db_session, tmp_path: Path):
    _write_csv(tmp_path / "top.csv", [
        {
            "category": "entertainment",
            "display_name": "T-Series",
            "social_blade_url": "https://x",
            "subscribers": "1",
            "total_views": "1",
            "video_count": "1",
            "youtube_channel_id": "UCq-Fj5jknLsUf-MWSy4_brA",
            "extracted_at": "2026-04-09",
        },
    ])

    import_socialblade_csvs(db_session, tmp_path)
    db_session.flush()
    second = import_socialblade_csvs(db_session, tmp_path)
    db_session.flush()

    assert second == 0
    rows = db_session.execute(select(DiscoveryBacklog)).scalars().all()
    assert len(rows) == 1


def test_import_socialblade_csvs_skips_empty_or_invalid_ids(
    db_session, tmp_path: Path
):
    _write_csv(tmp_path / "mixed.csv", [
        {
            "category": "entertainment",
            "display_name": "Valid",
            "social_blade_url": "https://x",
            "subscribers": "1",
            "total_views": "1",
            "video_count": "1",
            "youtube_channel_id": "UCvalidxxxxxxxxxxxxxxxx",
            "extracted_at": "2026-04-09",
        },
        {
            "category": "entertainment",
            "display_name": "Invalid empty",
            "social_blade_url": "https://x",
            "subscribers": "1",
            "total_views": "1",
            "video_count": "1",
            "youtube_channel_id": "",
            "extracted_at": "2026-04-09",
        },
        {
            "category": "entertainment",
            "display_name": "Invalid prefix",
            "social_blade_url": "https://x",
            "subscribers": "1",
            "total_views": "1",
            "video_count": "1",
            "youtube_channel_id": "NOTUCprefixed",
            "extracted_at": "2026-04-09",
        },
    ])

    inserted = import_socialblade_csvs(db_session, tmp_path)
    db_session.flush()

    assert inserted == 1
    rows = db_session.execute(select(DiscoveryBacklog)).scalars().all()
    assert len(rows) == 1
    assert rows[0].channel_id == "UCvalidxxxxxxxxxxxxxxxx"


@pytest.mark.asyncio
async def test_enrich_backlog_promotes_pending_to_channels(db_session):
    db_session.add(DiscoveryBacklog(
        channel_id="UCnew1", source="socialblade",
        display_name_hint="New Channel 1",
    ))
    db_session.add(DiscoveryBacklog(
        channel_id="UCnew2", source="socialblade",
        display_name_hint="New Channel 2",
    ))
    db_session.flush()

    fake = FakeYoutubeClient({
        "UCnew1": ChannelData(
            channel_id="UCnew1", name="New Channel 1 Real Name",
            description="desc", custom_url=None, country="IN",
            subscribers=500_000, total_views=10_000_000, video_count=100,
            topic_categories=[], raw={"id": "UCnew1"},
        ),
        "UCnew2": ChannelData(
            channel_id="UCnew2", name="New Channel 2 Real Name",
            description=None, custom_url=None, country="IN",
            subscribers=100_000, total_views=1_000_000, video_count=50,
            topic_categories=[], raw={"id": "UCnew2"},
        ),
    })

    summary = await enrich_backlog(
        session=db_session,
        youtube_client=fake,
        snapshot_date=date(2026, 4, 10),
        limit=10,
    )
    db_session.flush()

    assert summary["enriched"] == 2
    assert summary["invalid"] == 0

    channels = db_session.execute(select(Channel)).scalars().all()
    assert {c.channel_id for c in channels} == {"UCnew1", "UCnew2"}
    backlog = db_session.execute(select(DiscoveryBacklog)).scalars().all()
    assert all(b.status == "enriched" for b in backlog)


@pytest.mark.asyncio
async def test_enrich_backlog_marks_missing_as_invalid(db_session):
    db_session.add(DiscoveryBacklog(
        channel_id="UCghost", source="socialblade",
    ))
    db_session.flush()

    # API returns no data for this channel_id — it's been deleted/private
    fake = FakeYoutubeClient({})

    summary = await enrich_backlog(
        session=db_session,
        youtube_client=fake,
        snapshot_date=date(2026, 4, 10),
        limit=10,
    )
    db_session.flush()

    assert summary["enriched"] == 0
    assert summary["invalid"] == 1

    row = db_session.get(DiscoveryBacklog, "UCghost")
    assert row.status == "invalid"

    # Nothing added to channels
    assert db_session.execute(select(Channel)).scalars().first() is None


@pytest.mark.asyncio
async def test_enrich_backlog_skips_already_enriched(db_session):
    db_session.add(DiscoveryBacklog(
        channel_id="UCdone", source="socialblade", status="enriched",
    ))
    db_session.flush()

    fake = FakeYoutubeClient({})
    summary = await enrich_backlog(
        session=db_session, youtube_client=fake,
        snapshot_date=date(2026, 4, 10), limit=10,
    )

    assert summary["enriched"] == 0
    assert summary["invalid"] == 0


@pytest.mark.asyncio
async def test_enrich_backlog_respects_limit(db_session):
    for i in range(5):
        db_session.add(DiscoveryBacklog(
            channel_id=f"UCpending{i}", source="socialblade",
        ))
    db_session.flush()

    fake = FakeYoutubeClient({
        f"UCpending{i}": ChannelData(
            channel_id=f"UCpending{i}", name=f"P{i}",
            description=None, custom_url=None, country="IN",
            subscribers=1, total_views=1, video_count=1,
            topic_categories=[], raw={"id": f"UCpending{i}"},
        )
        for i in range(5)
    })

    summary = await enrich_backlog(
        session=db_session, youtube_client=fake,
        snapshot_date=date(2026, 4, 10), limit=2,
    )
    db_session.flush()

    assert summary["enriched"] == 2
    # 3 still pending
    pending = db_session.execute(
        select(DiscoveryBacklog).where(DiscoveryBacklog.status == "pending")
    ).scalars().all()
    assert len(pending) == 3
```

- [ ] **Step 2: Run — expect FAIL**

- [ ] **Step 3: Create `backend/src/discovery.py`**

```python
"""Channel discovery and bulk import.

Two pipelines:

  1. import_socialblade_csvs: reads backend/data/socialblade/*.csv, dedupes
     by youtube_channel_id, and inserts pending rows into discovery_backlog
     with source='socialblade'. Idempotent.

  2. enrich_backlog: picks pending rows from discovery_backlog, calls
     YoutubeClient.channels_list to validate each ID and hydrate channel
     metadata, then inserts valid channels into the channels table (skipping
     duplicates via ON CONFLICT DO NOTHING) and marks the backlog row as
     'enriched' or 'invalid'.

The two pipelines are separate so the import step is fast (no network) and
enrichment can be rate-limited to match quota budget.
"""
from __future__ import annotations

import csv
from datetime import date, datetime, timezone
from pathlib import Path

import structlog
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from src.collector import YoutubeClientProtocol
from src.models import Channel, ChannelSnapshot, DiscoveryBacklog

log = structlog.get_logger(__name__)


def import_socialblade_csvs(session: Session, data_dir: Path) -> int:
    """Import all *.csv files under data_dir into discovery_backlog.

    Returns the number of NEW rows inserted (0 if all already present).
    Rows with missing or non-UC-prefixed youtube_channel_id are skipped.
    """
    data_dir = Path(data_dir)
    if not data_dir.exists():
        return 0

    seen: set[str] = set()
    rows_to_insert: list[dict] = []

    for csv_path in sorted(data_dir.glob("*.csv")):
        with csv_path.open("r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                cid = (row.get("youtube_channel_id") or "").strip()
                if not cid or not cid.startswith("UC"):
                    continue
                if cid in seen:
                    continue
                seen.add(cid)
                rows_to_insert.append({
                    "channel_id": cid,
                    "source": "socialblade",
                    "display_name_hint": row.get("display_name"),
                    "raw_signals": {
                        "category": row.get("category"),
                        "subscribers": row.get("subscribers"),
                        "total_views": row.get("total_views"),
                        "video_count": row.get("video_count"),
                        "social_blade_url": row.get("social_blade_url"),
                        "extracted_at": row.get("extracted_at"),
                    },
                })

    if not rows_to_insert:
        return 0

    stmt = (
        pg_insert(DiscoveryBacklog)
        .values(rows_to_insert)
        .on_conflict_do_nothing(index_elements=["channel_id"])
        .returning(DiscoveryBacklog.channel_id)
    )
    inserted = session.execute(stmt).scalars().all()
    return len(inserted)


async def enrich_backlog(
    *,
    session: Session,
    youtube_client: YoutubeClientProtocol,
    snapshot_date: date,
    limit: int = 50,
) -> dict:
    """Enrich pending discovery_backlog rows via channels.list.

    For each pending row:
      - Call channels.list to validate + hydrate
      - If API returns data: upsert channels row, insert an initial
        channel_snapshot row, mark backlog 'enriched'
      - If API returns nothing: mark backlog 'invalid'

    Returns {"enriched": N, "invalid": N, "processed": N}.
    """
    pending_ids = list(session.execute(
        select(DiscoveryBacklog.channel_id)
        .where(DiscoveryBacklog.status == "pending")
        .order_by(DiscoveryBacklog.discovered_at)
        .limit(limit)
    ).scalars().all())

    if not pending_ids:
        return {"enriched": 0, "invalid": 0, "processed": 0}

    data = await youtube_client.channels_list(
        pending_ids, today=snapshot_date
    )
    data_by_id = {d.channel_id: d for d in data}

    enriched = 0
    invalid = 0
    now = datetime.now(timezone.utc)

    for cid in pending_ids:
        d = data_by_id.get(cid)
        if d is None:
            # Invalid/deleted/private channel
            session.execute(
                DiscoveryBacklog.__table__.update()
                .where(DiscoveryBacklog.channel_id == cid)
                .values(status="invalid")
            )
            invalid += 1
            continue

        # Upsert into channels (preserve existing row if already present)
        channel_row = {
            "channel_id": d.channel_id,
            "name": d.name,
            "description": d.description,
            "custom_url": d.custom_url,
            "country": d.country,
            "source": "socialblade",
            "discovered_at": now,
            "last_collected_at": now,
        }
        stmt = (
            pg_insert(Channel)
            .values(channel_row)
            .on_conflict_do_nothing(index_elements=["channel_id"])
        )
        session.execute(stmt)

        # Insert initial snapshot so the tagger has signals to work with
        snap_row = {
            "channel_id": d.channel_id,
            "snapshot_date": snapshot_date,
            "subscribers": d.subscribers,
            "total_views": d.total_views,
            "video_count": d.video_count,
            "raw": d.raw,
        }
        snap_stmt = (
            pg_insert(ChannelSnapshot)
            .values(snap_row)
            .on_conflict_do_update(
                index_elements=["channel_id", "snapshot_date"],
                set_={
                    "subscribers": pg_insert(ChannelSnapshot).excluded.subscribers,
                    "total_views": pg_insert(ChannelSnapshot).excluded.total_views,
                    "video_count": pg_insert(ChannelSnapshot).excluded.video_count,
                    "raw": pg_insert(ChannelSnapshot).excluded.raw,
                },
            )
        )
        session.execute(snap_stmt)

        session.execute(
            DiscoveryBacklog.__table__.update()
            .where(DiscoveryBacklog.channel_id == cid)
            .values(status="enriched")
        )
        enriched += 1

    return {
        "enriched": enriched,
        "invalid": invalid,
        "processed": len(pending_ids),
    }
```

NOTE: the snapshot upsert block references `pg_insert(ChannelSnapshot).excluded` inside `set_=`. This recreates the insert expression which isn't valid. Fix: capture the stmt first and use `stmt.excluded`:

```python
        snap_stmt = pg_insert(ChannelSnapshot).values(snap_row)
        snap_stmt = snap_stmt.on_conflict_do_update(
            index_elements=["channel_id", "snapshot_date"],
            set_={
                "subscribers": snap_stmt.excluded.subscribers,
                "total_views": snap_stmt.excluded.total_views,
                "video_count": snap_stmt.excluded.video_count,
                "raw": snap_stmt.excluded.raw,
            },
        )
        session.execute(snap_stmt)
```

Use THIS version.

- [ ] **Step 4: Run — expect PASS (8 tests)**

```bash
python -m pytest tests/test_discovery.py -v
```

- [ ] **Step 5: Commit**

```bash
git add backend/src/discovery.py backend/tests/test_discovery.py
git commit -m "feat(backend): add Social Blade CSV importer and backlog enrichment"
```

---

## Task 5: CLI entry points for all three new collectors

**Files:**
- Modify: `backend/src/trending.py` (append CLI)
- Modify: `backend/src/gtrends.py` (append CLI)
- Modify: `backend/src/discovery.py` (append CLI)
- Create: `backend/tests/test_cli_plan4.py` (consolidated CLI arg tests)

- [ ] **Step 1: Create `backend/tests/test_cli_plan4.py`**

```python
"""Tests for the Plan 4 CLI arg parsers."""
import pytest

from src.discovery import _parse_args as discovery_parse
from src.gtrends import _parse_args as gtrends_parse
from src.trending import _parse_args as trending_parse


def test_trending_parse_defaults():
    args = trending_parse([])
    assert args.snapshot_date is None


def test_trending_parse_snapshot_date():
    from datetime import date
    args = trending_parse(["--snapshot-date", "2026-04-10"])
    assert args.snapshot_date == date(2026, 4, 10)


def test_gtrends_parse_defaults():
    args = gtrends_parse([])
    assert args.keywords == []


def test_gtrends_parse_keywords():
    args = gtrends_parse(["--keyword", "T-Series", "--keyword", "Zee"])
    assert args.keywords == ["T-Series", "Zee"]


def test_discovery_parse_import_mode():
    args = discovery_parse(["import"])
    assert args.command == "import"


def test_discovery_parse_enrich_mode():
    args = discovery_parse(["enrich", "--limit", "100"])
    assert args.command == "enrich"
    assert args.limit == 100


def test_discovery_parse_rejects_bad_command():
    with pytest.raises(SystemExit):
        discovery_parse(["invalidmode"])
```

- [ ] **Step 2: Run — expect FAIL**

- [ ] **Step 3: Append CLI to `backend/src/trending.py`**

```python


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


import argparse
import asyncio
import sys
from datetime import datetime, UTC


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m src.trending",
        description="Collect YouTube trending videos for India across categories.",
    )
    parser.add_argument(
        "--snapshot-date",
        type=lambda s: date.fromisoformat(s),
        default=None,
    )
    return parser.parse_args(argv)


async def _main_async(argv: list[str] | None = None) -> int:
    from src.api_keys import ApiKeyPool
    from src.db import SessionLocal
    from src.logging_config import configure_logging
    from src.youtube import YoutubeClient

    configure_logging("INFO")
    args = _parse_args(argv if argv is not None else sys.argv[1:])
    snapshot_date = args.snapshot_date or datetime.now(UTC).date()

    pool = ApiKeyPool.from_env()
    session = SessionLocal()
    try:
        async with YoutubeClient(pool=pool, session=session) as client:
            total = await collect_trending(
                session=session,
                youtube_client=client,
                snapshot_date=snapshot_date,
            )
        session.commit()
        log.info("trending_collection_complete", rows=total)
        return 0
    except Exception as exc:
        session.rollback()
        log.error("trending_collection_failed", error=str(exc))
        return 1
    finally:
        session.close()


def main() -> int:
    return asyncio.run(_main_async())


if __name__ == "__main__":
    sys.exit(main())
```

Consolidate the argparse/asyncio/sys/datetime imports to the top of trending.py.

- [ ] **Step 4: Append CLI to `backend/src/gtrends.py`**

```python


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


import argparse
import asyncio
import sys


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m src.gtrends",
        description="Collect Google Trends weekly India interest for keywords.",
    )
    parser.add_argument(
        "--keyword",
        action="append",
        dest="keywords",
        default=[],
        help="Keyword to track. Repeatable: --keyword T-Series --keyword Zee",
    )
    return parser.parse_args(argv)


async def _main_async(argv: list[str] | None = None) -> int:
    from src.db import SessionLocal
    from src.logging_config import configure_logging

    configure_logging("INFO")
    args = _parse_args(argv if argv is not None else sys.argv[1:])

    if not args.keywords:
        log.error("no_keywords_provided")
        return 2

    session = SessionLocal()
    try:
        client = PytrendsClient()
        total = await collect_gtrends(
            session=session, client=client, keywords=args.keywords,
        )
        session.commit()
        log.info("gtrends_collection_complete", rows=total, keywords=args.keywords)
        return 0
    except Exception as exc:
        session.rollback()
        log.error("gtrends_collection_failed", error=str(exc))
        return 1
    finally:
        session.close()


def main() -> int:
    return asyncio.run(_main_async())


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 5: Append CLI to `backend/src/discovery.py`**

```python


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


import argparse
import asyncio
import sys


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m src.discovery",
        description="Discover channels from Social Blade CSVs and enrich via YouTube API.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("import", help="Import CSVs into discovery_backlog")

    enrich = sub.add_parser("enrich", help="Enrich pending backlog rows via channels.list")
    enrich.add_argument(
        "--limit",
        type=int,
        default=50,
        help="Max backlog rows to enrich in one run (default: 50)",
    )
    enrich.add_argument(
        "--snapshot-date",
        type=lambda s: date.fromisoformat(s),
        default=None,
    )
    return parser.parse_args(argv)


async def _main_async(argv: list[str] | None = None) -> int:
    from datetime import datetime, UTC

    from src.api_keys import ApiKeyPool
    from src.db import SessionLocal
    from src.logging_config import configure_logging
    from src.youtube import YoutubeClient

    configure_logging("INFO")
    args = _parse_args(argv if argv is not None else sys.argv[1:])

    session = SessionLocal()
    try:
        if args.command == "import":
            from pathlib import Path
            data_dir = Path(__file__).resolve().parent.parent / "data" / "socialblade"
            inserted = import_socialblade_csvs(session, data_dir)
            session.commit()
            log.info("socialblade_import_complete", inserted=inserted)
            return 0

        # enrich subcommand
        snapshot_date = args.snapshot_date or datetime.now(UTC).date()
        pool = ApiKeyPool.from_env()
        async with YoutubeClient(pool=pool, session=session) as client:
            summary = await enrich_backlog(
                session=session,
                youtube_client=client,
                snapshot_date=snapshot_date,
                limit=args.limit,
            )
        session.commit()
        log.info("discovery_enrich_complete", **summary)
        return 0
    except Exception as exc:
        session.rollback()
        log.error("discovery_failed", error=str(exc))
        return 1
    finally:
        session.close()


def main() -> int:
    return asyncio.run(_main_async())


if __name__ == "__main__":
    sys.exit(main())
```

Consolidate all imports to the top of each file.

- [ ] **Step 6: Run — expect PASS**

```bash
python -m pytest tests/test_cli_plan4.py -v
python -m pytest tests/ 2>&1 | tail -3
ruff check src tests
```

Expected: ~110 tests passing, ruff clean.

If ruff flags E402 issues, consolidate imports at file tops and re-run.

- [ ] **Step 7: Commit**

```bash
git add backend/src/trending.py backend/src/gtrends.py backend/src/discovery.py backend/tests/test_cli_plan4.py
git commit -m "feat(backend): add CLI entry points for trending, gtrends, and discovery"
```

---

## Task 6: Verification + optional real smoke tests

- [ ] **Step 1: Full suite + ruff**

```bash
python -m pytest tests/ 2>&1 | tail -5
ruff check src tests
```

Expected: all tests pass, ruff clean.

- [ ] **Step 2: CLI --help dry-runs**

```bash
python -m src.trending --help
python -m src.gtrends --help
python -m src.discovery --help
python -m src.discovery import --help
python -m src.discovery enrich --help
```

- [ ] **Step 3: Real trending smoke test (Docker)**

```bash
cd /Users/varunmehta/Dev/india-youtube-analytics
docker compose up --build -d
sleep 15

docker compose exec -T backend python -m src.trending --snapshot-date 2026-04-10 2>&1 | tail -10

docker compose exec -T postgres psql -U ytindia -d ytindia -c "SELECT category_id, COUNT(*) FROM trending_snapshots WHERE snapshot_date = '2026-04-10' GROUP BY category_id ORDER BY category_id;"

docker compose exec -T postgres psql -U ytindia -d ytindia -c "SELECT category_id, rank, title, channel_title, views FROM trending_snapshots WHERE snapshot_date = '2026-04-10' AND rank <= 3 ORDER BY category_id, rank;"
```

Expected: 11 categories × ~50 videos each ≈ 550 rows. Uses ~11 quota units.

- [ ] **Step 4: Real discovery smoke test**

```bash
docker compose exec -T backend python -m src.discovery import 2>&1 | tail -5
docker compose exec -T postgres psql -U ytindia -d ytindia -c "SELECT COUNT(*) FROM discovery_backlog;"
```

Expected: ~1250 rows imported (all already in `channels` via the Plan 1 seed, so enrichment would be effectively a no-op for those, but import is still valid).

- [ ] **Step 5: Stop docker, no commit**

```bash
docker compose down
```

---

## Plan 04 Complete

90 baseline + ~20 new tests = ~110 passing.

**Next:** Plan 5 — Video Ingest + Scheduling + Partition Management.

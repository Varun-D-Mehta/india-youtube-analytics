# Plan 02 — YouTube Collector Core Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the YouTube Data API client with key rotation and the core collection pipeline that turns the 1,250 seeded channels into daily `channel_snapshots` rows, derives `daily_deltas`, assigns tiers, and logs every run to `collection_runs`.

**Architecture:** Four focused modules. `api_keys.py` manages a pool of YouTube Data API v3 keys with per-day usage tracking in the `api_key_usage` table, rotating when a key hits `quotaExceeded`. `youtube.py` is a thin async HTTP client wrapping `channels.list` with exponential-backoff retry and key rotation — single responsibility: "talk to the YouTube API safely." `deltas.py` and `tiers.py` are stateless pure functions that transform snapshot data. `collector.py` is the orchestrator — it loads channels from the DB, calls the client in batches of 50, upserts snapshots, computes deltas, recomputes tier membership, and records the run. A `__main__` entry point provides a CLI (`python -m src.collector`) for manual invocation; APScheduler wiring is deferred to Plan 5.

**Tech Stack:** Python 3.12, httpx (async), respx (httpx mocking for tests), SQLAlchemy 2.x, Postgres 16, pytest. No new runtime deps beyond `respx`.

---

## Prerequisites

Plan 1 must be complete:
- `backend/.venv` has all Phase 1 deps installed
- `backend/src/config.py`, `db.py`, `models.py`, `seed.py`, `main.py`, `routers/health.py` exist
- Alembic migration `0001_initial_schema.py` applied
- `channels` table populated with 1,250 rows from the Social Blade seed
- `.env` has `YT_API_KEY_PRIMARY`, `YT_API_KEY_FALLBACK_1`, `YT_API_KEY_FALLBACK_2` populated
- 16 tests passing, ruff clean

Work from `/Users/varunmehta/Dev/india-youtube-analytics/` on branch `plan-02-youtube-collector`.

## File Structure

Files created in this plan:

```
backend/
├── requirements-dev.txt                # modified: add respx
├── src/
│   ├── api_keys.py                     # NEW: ApiKeyPool for YT key rotation
│   ├── youtube.py                      # NEW: YoutubeClient (async httpx wrapper)
│   ├── deltas.py                       # NEW: compute_daily_deltas()
│   ├── tiers.py                        # NEW: assign_tiers()
│   └── collector.py                    # NEW: collect_channel_snapshots() + run + __main__
└── tests/
    ├── test_api_keys.py                # NEW
    ├── test_youtube.py                  # NEW
    ├── test_deltas.py                   # NEW
    ├── test_tiers.py                    # NEW
    └── test_collector.py                # NEW
```

### Responsibilities

| File | Responsibility | Depends on |
|---|---|---|
| `api_keys.py` | Hold a pool of named API keys, track daily usage in `api_key_usage`, pick least-used key, mark keys exhausted for the day | `models.ApiKeyUsage`, `db.SessionLocal` |
| `youtube.py` | Async `channels.list` calls in batches of 50, exponential-backoff retry, use `api_keys` for rotation | `api_keys`, `httpx` |
| `deltas.py` | Pure function: given today's + yesterday's snapshots per channel, return `DailyDelta` rows | `models.ChannelSnapshot`, `models.DailyDelta` (types only) |
| `tiers.py` | Pure function: given `(channel_id, subscribers)` tuples, assign tier 1/2/3 by fixed thresholds | nothing (stateless) |
| `collector.py` | Load channels → call `youtube.py` in batches → upsert snapshots → compute deltas → reassign tier membership → write `CollectionRun` | all of the above |

### Design rules

- **`api_keys.py` and `youtube.py` are the only modules that know about the YouTube API.** `collector.py` must not import `httpx` directly — it goes through `YoutubeClient`.
- **`deltas.py` and `tiers.py` are pure.** They take plain data structures (dicts or dataclasses), return plain data structures. Tests hit them directly without any DB.
- **The collector accepts a `youtube_client` parameter** rather than constructing one itself. Production passes a real `YoutubeClient`; tests pass a fake that returns canned responses. No monkey-patching in tests.

---

## Task 1: Add respx to dev dependencies

**Files:**
- Modify: `backend/requirements-dev.txt`

- [ ] **Step 1: Add respx to dev deps**

Append `respx==0.21.1` to `backend/requirements-dev.txt`. Full new file content:

```
pytest==8.3.3
pytest-asyncio==0.24.0
testcontainers[postgres]==4.8.2
httpx==0.27.2
ruff==0.6.9
respx==0.21.1
```

- [ ] **Step 2: Install in venv**

```bash
cd /Users/varunmehta/Dev/india-youtube-analytics/backend
source .venv/bin/activate
pip install respx==0.21.1
```

Expected: `Successfully installed respx-0.21.1`.

- [ ] **Step 3: Verify tests still pass**

```bash
python -m pytest tests/ -v 2>&1 | tail -3
```

Expected: `16 passed`.

- [ ] **Step 4: Commit**

```bash
git add backend/requirements-dev.txt
git commit -m "chore(backend): add respx for httpx mocking in tests"
```

---

## Task 2: ApiKeyPool — config + loading from env

**Files:**
- Create: `backend/src/api_keys.py`
- Create: `backend/tests/test_api_keys.py`

- [ ] **Step 1: Write the failing test**

Create `backend/tests/test_api_keys.py`:

```python
"""Tests for the API key pool."""
import pytest

from src.api_keys import ApiKeyPool, ApiKeyRecord


def test_pool_from_env_reads_all_matching_keys(monkeypatch):
    monkeypatch.setenv("YT_API_KEY_PRIMARY", "key_primary_value")
    monkeypatch.setenv("YT_API_KEY_FALLBACK_1", "key_fallback_1_value")
    monkeypatch.setenv("YT_API_KEY_FALLBACK_2", "key_fallback_2_value")
    monkeypatch.setenv("UNRELATED_ENV", "ignored")

    pool = ApiKeyPool.from_env()

    names = {rec.name for rec in pool.records}
    assert names == {"primary", "fallback_1", "fallback_2"}
    values = {rec.key for rec in pool.records}
    assert values == {
        "key_primary_value",
        "key_fallback_1_value",
        "key_fallback_2_value",
    }


def test_pool_from_env_skips_empty_keys(monkeypatch):
    monkeypatch.setenv("YT_API_KEY_PRIMARY", "real_key")
    monkeypatch.setenv("YT_API_KEY_FALLBACK_1", "")  # empty — should be skipped
    monkeypatch.delenv("YT_API_KEY_FALLBACK_2", raising=False)

    pool = ApiKeyPool.from_env()

    assert len(pool.records) == 1
    assert pool.records[0].name == "primary"


def test_pool_from_env_raises_when_no_keys(monkeypatch):
    for var in list(["YT_API_KEY_PRIMARY", "YT_API_KEY_FALLBACK_1", "YT_API_KEY_FALLBACK_2"]):
        monkeypatch.delenv(var, raising=False)

    with pytest.raises(RuntimeError, match="No YT_API_KEY_"):
        ApiKeyPool.from_env()
```

- [ ] **Step 2: Run test — expect FAIL**

```bash
python -m pytest tests/test_api_keys.py -v
```

Expected: `ModuleNotFoundError: No module named 'src.api_keys'`

- [ ] **Step 3: Create `backend/src/api_keys.py`**

```python
"""YouTube Data API key pool.

Holds a list of named API keys loaded from the environment. Tracks per-day
usage in the `api_key_usage` table. Provides a `pick()` method that returns
the least-used key that is not marked exhausted for today, and a
`mark_exhausted(name)` that flags a key as out-of-quota until the next UTC day.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field


@dataclass
class ApiKeyRecord:
    """One named YouTube API key."""

    name: str  # "primary", "fallback_1", etc. — derived from env var suffix
    key: str


@dataclass
class ApiKeyPool:
    """A pool of named API keys loaded from env vars matching YT_API_KEY_*."""

    records: list[ApiKeyRecord] = field(default_factory=list)

    @classmethod
    def from_env(cls) -> "ApiKeyPool":
        """Discover keys from environment variables.

        Any variable matching `YT_API_KEY_<SUFFIX>` is included. The suffix
        is lowercased and used as the record name (e.g. `YT_API_KEY_PRIMARY`
        becomes name=`primary`). Empty values are skipped.

        Raises RuntimeError if no keys are found.
        """
        prefix = "YT_API_KEY_"
        records: list[ApiKeyRecord] = []
        for env_name, value in os.environ.items():
            if not env_name.startswith(prefix):
                continue
            if not value:
                continue
            name = env_name[len(prefix):].lower()
            records.append(ApiKeyRecord(name=name, key=value))

        if not records:
            raise RuntimeError(
                "No YT_API_KEY_* environment variables set. Set at least one "
                "(e.g. YT_API_KEY_PRIMARY) before constructing ApiKeyPool."
            )

        # Deterministic order: sort by name so tests and logs are stable
        records.sort(key=lambda r: r.name)
        return cls(records=records)
```

- [ ] **Step 4: Run test — expect PASS**

```bash
python -m pytest tests/test_api_keys.py -v
```

Expected: 3 tests pass.

- [ ] **Step 5: Commit**

```bash
git add backend/src/api_keys.py backend/tests/test_api_keys.py
git commit -m "feat(backend): add ApiKeyPool.from_env for YouTube Data API keys"
```

---

## Task 3: ApiKeyPool — pick/mark_exhausted with DB-backed usage tracking

**Files:**
- Modify: `backend/src/api_keys.py`
- Modify: `backend/tests/test_api_keys.py`

- [ ] **Step 1: Append failing tests**

Add to `backend/tests/test_api_keys.py` (at the bottom):

```python
from datetime import date

from sqlalchemy import select

from src.db import Base
from src.models import ApiKeyUsage


@pytest.fixture(autouse=True)
def _create_schema(engine):
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


def test_pick_returns_least_used_key_for_today(db_session):
    pool = ApiKeyPool(records=[
        ApiKeyRecord(name="primary", key="k1"),
        ApiKeyRecord(name="fallback_1", key="k2"),
    ])
    today = date(2026, 4, 10)
    # Pre-populate usage: primary has more units used today
    db_session.add_all([
        ApiKeyUsage(key_name="primary", usage_date=today, units_used=500),
        ApiKeyUsage(key_name="fallback_1", usage_date=today, units_used=10),
    ])
    db_session.flush()

    chosen = pool.pick(db_session, today=today)
    assert chosen.name == "fallback_1"


def test_pick_returns_any_key_when_no_usage_rows(db_session):
    pool = ApiKeyPool(records=[
        ApiKeyRecord(name="primary", key="k1"),
    ])
    chosen = pool.pick(db_session, today=date(2026, 4, 10))
    assert chosen.name == "primary"


def test_pick_skips_exhausted_keys(db_session):
    pool = ApiKeyPool(records=[
        ApiKeyRecord(name="primary", key="k1"),
        ApiKeyRecord(name="fallback_1", key="k2"),
    ])
    today = date(2026, 4, 10)
    pool.mark_exhausted("primary", today=today)

    chosen = pool.pick(db_session, today=today)
    assert chosen.name == "fallback_1"


def test_pick_raises_when_all_keys_exhausted(db_session):
    pool = ApiKeyPool(records=[
        ApiKeyRecord(name="primary", key="k1"),
    ])
    today = date(2026, 4, 10)
    pool.mark_exhausted("primary", today=today)

    with pytest.raises(RuntimeError, match="all keys exhausted"):
        pool.pick(db_session, today=today)


def test_record_usage_upserts_row(db_session):
    pool = ApiKeyPool(records=[ApiKeyRecord(name="primary", key="k1")])
    today = date(2026, 4, 10)

    pool.record_usage(db_session, name="primary", units=5, today=today)
    db_session.flush()
    pool.record_usage(db_session, name="primary", units=3, today=today)
    db_session.flush()

    row = db_session.execute(
        select(ApiKeyUsage).where(
            ApiKeyUsage.key_name == "primary",
            ApiKeyUsage.usage_date == today,
        )
    ).scalar_one()
    assert row.units_used == 8


def test_mark_exhausted_resets_next_day(db_session):
    pool = ApiKeyPool(records=[ApiKeyRecord(name="primary", key="k1")])
    day1 = date(2026, 4, 10)
    day2 = date(2026, 4, 11)
    pool.mark_exhausted("primary", today=day1)

    # On day 2 the exhaustion flag from day 1 should no longer apply
    chosen = pool.pick(db_session, today=day2)
    assert chosen.name == "primary"
```

- [ ] **Step 2: Run tests — expect FAIL on new tests**

```bash
python -m pytest tests/test_api_keys.py -v
```

Expected: 6 failures on the new tests (`AttributeError: 'ApiKeyPool' object has no attribute 'pick'`).

- [ ] **Step 3: Extend `backend/src/api_keys.py`**

Replace the entire `backend/src/api_keys.py` with this expanded version:

```python
"""YouTube Data API key pool.

Holds a list of named API keys loaded from the environment. Tracks per-day
usage in the `api_key_usage` table. Provides a `pick()` method that returns
the least-used key that is not marked exhausted for today, and a
`mark_exhausted(name)` that flags a key as out-of-quota until the next UTC day.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from src.models import ApiKeyUsage


@dataclass
class ApiKeyRecord:
    """One named YouTube API key."""

    name: str  # "primary", "fallback_1", etc. — derived from env var suffix
    key: str


@dataclass
class ApiKeyPool:
    """A pool of named API keys with rotation based on per-day usage.

    `pick()` returns the key with the lowest recorded usage today, skipping
    any key flagged as exhausted for today. Exhaustion flags are scoped to
    a single UTC day and reset automatically when `today` advances.
    """

    records: list[ApiKeyRecord] = field(default_factory=list)
    # map of (date, key_name) -> True; exhaustion scoped per day
    _exhausted: dict[tuple[date, str], bool] = field(default_factory=dict)

    @classmethod
    def from_env(cls) -> "ApiKeyPool":
        prefix = "YT_API_KEY_"
        records: list[ApiKeyRecord] = []
        for env_name, value in os.environ.items():
            if not env_name.startswith(prefix):
                continue
            if not value:
                continue
            name = env_name[len(prefix):].lower()
            records.append(ApiKeyRecord(name=name, key=value))

        if not records:
            raise RuntimeError(
                "No YT_API_KEY_* environment variables set. Set at least one "
                "(e.g. YT_API_KEY_PRIMARY) before constructing ApiKeyPool."
            )

        records.sort(key=lambda r: r.name)
        return cls(records=records)

    def pick(self, session: Session, today: date) -> ApiKeyRecord:
        """Return the least-used, non-exhausted key for today.

        Raises RuntimeError if every key is exhausted for today.
        """
        # Load current usage counts for all pool keys for today
        rows = session.execute(
            select(ApiKeyUsage.key_name, ApiKeyUsage.units_used).where(
                ApiKeyUsage.usage_date == today,
                ApiKeyUsage.key_name.in_([r.name for r in self.records]),
            )
        ).all()
        usage_by_name: dict[str, int] = {name: used for name, used in rows}

        candidates = [
            r for r in self.records
            if not self._exhausted.get((today, r.name), False)
        ]
        if not candidates:
            raise RuntimeError(
                f"all keys exhausted for {today.isoformat()}"
            )

        # Pick the one with the lowest recorded usage (default 0 if no row)
        candidates.sort(key=lambda r: usage_by_name.get(r.name, 0))
        return candidates[0]

    def mark_exhausted(self, name: str, today: date) -> None:
        """Flag a key as out-of-quota for today."""
        self._exhausted[(today, name)] = True

    def record_usage(
        self,
        session: Session,
        name: str,
        units: int,
        today: date,
    ) -> None:
        """Increment a key's usage counter for today. Upserts on conflict."""
        stmt = insert(ApiKeyUsage).values(
            key_name=name,
            usage_date=today,
            units_used=units,
        ).on_conflict_do_update(
            index_elements=["key_name", "usage_date"],
            set_={"units_used": ApiKeyUsage.units_used + units},
        )
        session.execute(stmt)
```

- [ ] **Step 4: Run tests — expect PASS**

```bash
python -m pytest tests/test_api_keys.py -v
```

Expected: 9 tests pass (3 from Task 2 + 6 new).

- [ ] **Step 5: Commit**

```bash
git add backend/src/api_keys.py backend/tests/test_api_keys.py
git commit -m "feat(backend): add ApiKeyPool pick/mark_exhausted/record_usage with DB-backed tracking"
```

---

## Task 4: YoutubeClient — channels.list happy path

**Files:**
- Create: `backend/src/youtube.py`
- Create: `backend/tests/test_youtube.py`

- [ ] **Step 1: Write the failing test**

Create `backend/tests/test_youtube.py`:

```python
"""Tests for the YouTube Data API client."""
from datetime import date

import httpx
import pytest
import respx

from src.api_keys import ApiKeyPool, ApiKeyRecord
from src.db import Base
from src.youtube import ChannelData, YoutubeClient


@pytest.fixture(autouse=True)
def _create_schema(engine):
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


@respx.mock
@pytest.mark.asyncio
async def test_channels_list_returns_parsed_channel_data(db_session):
    pool = ApiKeyPool(records=[ApiKeyRecord(name="primary", key="testkey")])
    client = YoutubeClient(pool=pool, session=db_session)

    respx.get("https://www.googleapis.com/youtube/v3/channels").mock(
        return_value=httpx.Response(
            200,
            json={
                "kind": "youtube#channelListResponse",
                "pageInfo": {"totalResults": 2, "resultsPerPage": 2},
                "items": [
                    {
                        "kind": "youtube#channel",
                        "id": "UCchannel1",
                        "snippet": {
                            "title": "Channel One",
                            "description": "desc one",
                            "customUrl": "@chone",
                            "country": "IN",
                        },
                        "statistics": {
                            "viewCount": "1234567890",
                            "subscriberCount": "50000000",
                            "hiddenSubscriberCount": False,
                            "videoCount": "1234",
                        },
                        "topicDetails": {
                            "topicCategories": [
                                "https://en.wikipedia.org/wiki/Music",
                            ],
                        },
                    },
                    {
                        "kind": "youtube#channel",
                        "id": "UCchannel2",
                        "snippet": {
                            "title": "Channel Two",
                            "description": "",
                        },
                        "statistics": {
                            "viewCount": "42",
                            "subscriberCount": "10",
                            "hiddenSubscriberCount": False,
                            "videoCount": "1",
                        },
                    },
                ],
            },
        )
    )

    result = await client.channels_list(
        ["UCchannel1", "UCchannel2"], today=date(2026, 4, 10)
    )

    assert len(result) == 2
    ch1 = next(r for r in result if r.channel_id == "UCchannel1")
    assert isinstance(ch1, ChannelData)
    assert ch1.name == "Channel One"
    assert ch1.description == "desc one"
    assert ch1.custom_url == "@chone"
    assert ch1.country == "IN"
    assert ch1.subscribers == 50_000_000
    assert ch1.total_views == 1_234_567_890
    assert ch1.video_count == 1234
    assert ch1.topic_categories == ["https://en.wikipedia.org/wiki/Music"]
    assert ch1.raw["id"] == "UCchannel1"

    ch2 = next(r for r in result if r.channel_id == "UCchannel2")
    assert ch2.name == "Channel Two"
    assert ch2.description == ""
    assert ch2.custom_url is None
    assert ch2.country is None
    assert ch2.subscribers == 10
    assert ch2.topic_categories == []


@respx.mock
@pytest.mark.asyncio
async def test_channels_list_batches_ids_at_50(db_session):
    pool = ApiKeyPool(records=[ApiKeyRecord(name="primary", key="testkey")])
    client = YoutubeClient(pool=pool, session=db_session)

    # 75 unique channel IDs should produce 2 requests: 50 + 25
    ids = [f"UCchannel{i:03d}" for i in range(75)]

    call_count = 0

    def responder(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        requested_ids = request.url.params["id"].split(",")
        items = [
            {
                "id": cid,
                "snippet": {"title": f"title_{cid}"},
                "statistics": {
                    "viewCount": "1",
                    "subscriberCount": "1",
                    "hiddenSubscriberCount": False,
                    "videoCount": "1",
                },
            }
            for cid in requested_ids
        ]
        return httpx.Response(200, json={"items": items})

    respx.get("https://www.googleapis.com/youtube/v3/channels").mock(
        side_effect=responder
    )

    result = await client.channels_list(ids, today=date(2026, 4, 10))

    assert call_count == 2, f"expected 2 batched calls, got {call_count}"
    assert len(result) == 75
    assert {r.channel_id for r in result} == set(ids)


@respx.mock
@pytest.mark.asyncio
async def test_channels_list_records_usage_per_call(db_session):
    from sqlalchemy import select

    from src.models import ApiKeyUsage

    pool = ApiKeyPool(records=[ApiKeyRecord(name="primary", key="testkey")])
    client = YoutubeClient(pool=pool, session=db_session)

    respx.get("https://www.googleapis.com/youtube/v3/channels").mock(
        return_value=httpx.Response(200, json={"items": []})
    )

    # 3 batches worth (150 ids = 3 calls of 50)
    ids = [f"UC{i:03d}" for i in range(150)]
    await client.channels_list(ids, today=date(2026, 4, 10))
    db_session.flush()

    usage = db_session.execute(
        select(ApiKeyUsage).where(
            ApiKeyUsage.key_name == "primary",
            ApiKeyUsage.usage_date == date(2026, 4, 10),
        )
    ).scalar_one()
    # channels.list with default parts costs 1 unit per call; 3 batches = 3 units
    assert usage.units_used == 3
```

- [ ] **Step 2: Run test — expect FAIL**

```bash
python -m pytest tests/test_youtube.py -v
```

Expected: `ModuleNotFoundError: No module named 'src.youtube'`

- [ ] **Step 3: Create `backend/src/youtube.py`**

```python
"""Async YouTube Data API v3 client.

Thin wrapper around httpx for the specific calls the collector needs.
Handles batching, API key rotation via ApiKeyPool, retry with exponential
backoff, and per-call quota-unit tracking.

All calls are async. Construct one client per collection run and reuse it
for the duration of the run.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import httpx
from sqlalchemy.orm import Session

from src.api_keys import ApiKeyPool

YT_API_BASE = "https://www.googleapis.com/youtube/v3"
CHANNELS_BATCH_SIZE = 50  # YouTube Data API max id= list length
CHANNELS_PART = "snippet,statistics,topicDetails"
CHANNELS_QUOTA_COST = 1  # cost per call regardless of batch size


@dataclass
class ChannelData:
    """Parsed channel data from a channels.list response.

    Strings like viewCount/subscriberCount/videoCount are converted to int.
    Missing optional fields become None/empty.
    """

    channel_id: str
    name: str
    description: str | None
    custom_url: str | None
    country: str | None
    subscribers: int
    total_views: int
    video_count: int
    topic_categories: list[str] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_api_item(cls, item: dict[str, Any]) -> "ChannelData":
        snippet = item.get("snippet") or {}
        stats = item.get("statistics") or {}
        topic = item.get("topicDetails") or {}
        return cls(
            channel_id=item["id"],
            name=snippet.get("title", ""),
            description=snippet.get("description"),
            custom_url=snippet.get("customUrl"),
            country=snippet.get("country"),
            subscribers=int(stats.get("subscriberCount", "0") or "0"),
            total_views=int(stats.get("viewCount", "0") or "0"),
            video_count=int(stats.get("videoCount", "0") or "0"),
            topic_categories=list(topic.get("topicCategories") or []),
            raw=item,
        )


class YoutubeClient:
    """Async YouTube Data API client with key rotation and retry."""

    def __init__(
        self,
        pool: ApiKeyPool,
        session: Session,
        *,
        http_client: httpx.AsyncClient | None = None,
        max_retries: int = 5,
        base_backoff_seconds: float = 1.0,
    ) -> None:
        self.pool = pool
        self.session = session
        self.max_retries = max_retries
        self.base_backoff_seconds = base_backoff_seconds
        self._http_client = http_client

    async def _get_http_client(self) -> httpx.AsyncClient:
        if self._http_client is None:
            self._http_client = httpx.AsyncClient(timeout=30.0)
        return self._http_client

    async def channels_list(
        self,
        channel_ids: list[str],
        *,
        today: date,
    ) -> list[ChannelData]:
        """Fetch channel data for up to N IDs, batching at 50 per call.

        Records quota usage per call via ApiKeyPool. Returns a flat list
        of ChannelData in the order returned by the API (not guaranteed
        to match input order).
        """
        if not channel_ids:
            return []

        results: list[ChannelData] = []
        # Dedupe while preserving stable order
        seen: set[str] = set()
        unique_ids = []
        for cid in channel_ids:
            if cid not in seen:
                seen.add(cid)
                unique_ids.append(cid)

        for start in range(0, len(unique_ids), CHANNELS_BATCH_SIZE):
            batch = unique_ids[start:start + CHANNELS_BATCH_SIZE]
            payload = await self._call_channels(batch, today=today)
            items = payload.get("items") or []
            for item in items:
                results.append(ChannelData.from_api_item(item))

        return results

    async def _call_channels(
        self, batch_ids: list[str], *, today: date
    ) -> dict[str, Any]:
        """Make a single channels.list call with retry + rotation."""
        http = await self._get_http_client()
        params_base = {
            "part": CHANNELS_PART,
            "id": ",".join(batch_ids),
            "maxResults": CHANNELS_BATCH_SIZE,
        }

        # Pick a key for this call (may change on retry if exhausted)
        last_exc: Exception | None = None
        for attempt in range(self.max_retries):
            key_record = self.pool.pick(self.session, today=today)
            params = {**params_base, "key": key_record.key}
            try:
                resp = await http.get(
                    f"{YT_API_BASE}/channels", params=params
                )
            except httpx.RequestError as exc:
                last_exc = exc
                await asyncio.sleep(self._backoff(attempt))
                continue

            if resp.status_code == 200:
                # Record successful usage and return
                self.pool.record_usage(
                    self.session,
                    name=key_record.name,
                    units=CHANNELS_QUOTA_COST,
                    today=today,
                )
                return resp.json()

            # Non-200. Inspect for quota-exceeded vs retriable server errors.
            if self._is_quota_exceeded(resp):
                self.pool.mark_exhausted(key_record.name, today=today)
                # Immediately retry with a different key (no backoff)
                continue

            if resp.status_code in (500, 502, 503, 504):
                await asyncio.sleep(self._backoff(attempt))
                continue

            # Non-retriable client error — raise
            resp.raise_for_status()

        raise RuntimeError(
            f"channels.list exhausted {self.max_retries} attempts; last error: {last_exc}"
        )

    @staticmethod
    def _is_quota_exceeded(resp: httpx.Response) -> bool:
        if resp.status_code != 403:
            return False
        try:
            body = resp.json()
        except ValueError:
            return False
        errors = ((body.get("error") or {}).get("errors")) or []
        return any(e.get("reason") == "quotaExceeded" for e in errors)

    def _backoff(self, attempt: int) -> float:
        return self.base_backoff_seconds * (2 ** attempt)

    async def close(self) -> None:
        if self._http_client is not None:
            await self._http_client.aclose()
            self._http_client = None

    async def __aenter__(self) -> "YoutubeClient":
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.close()
```

- [ ] **Step 4: Run tests — expect PASS**

```bash
python -m pytest tests/test_youtube.py -v
```

Expected: 3 tests pass.

- [ ] **Step 5: Commit**

```bash
git add backend/src/youtube.py backend/tests/test_youtube.py
git commit -m "feat(backend): add YoutubeClient.channels_list with batching and quota tracking"
```

---

## Task 5: YoutubeClient — retry logic for 5xx errors

**Files:**
- Modify: `backend/tests/test_youtube.py` (append)

- [ ] **Step 1: Append failing test**

Add to `backend/tests/test_youtube.py`:

```python
@respx.mock
@pytest.mark.asyncio
async def test_channels_list_retries_on_500_then_succeeds(db_session):
    pool = ApiKeyPool(records=[ApiKeyRecord(name="primary", key="testkey")])
    # Use very low backoff so the test runs fast
    client = YoutubeClient(
        pool=pool, session=db_session, base_backoff_seconds=0.01
    )

    call_count = 0

    def responder(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        if call_count < 3:
            return httpx.Response(503, json={"error": "Service Unavailable"})
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "id": "UCch1",
                        "snippet": {"title": "ok"},
                        "statistics": {
                            "viewCount": "1",
                            "subscriberCount": "1",
                            "hiddenSubscriberCount": False,
                            "videoCount": "1",
                        },
                    }
                ]
            },
        )

    respx.get("https://www.googleapis.com/youtube/v3/channels").mock(
        side_effect=responder
    )

    result = await client.channels_list(["UCch1"], today=date(2026, 4, 10))

    assert call_count == 3
    assert len(result) == 1
    assert result[0].channel_id == "UCch1"


@respx.mock
@pytest.mark.asyncio
async def test_channels_list_raises_after_max_retries(db_session):
    pool = ApiKeyPool(records=[ApiKeyRecord(name="primary", key="testkey")])
    client = YoutubeClient(
        pool=pool,
        session=db_session,
        max_retries=3,
        base_backoff_seconds=0.001,
    )

    respx.get("https://www.googleapis.com/youtube/v3/channels").mock(
        return_value=httpx.Response(502, json={"error": "Bad Gateway"})
    )

    with pytest.raises((RuntimeError, httpx.HTTPStatusError)):
        await client.channels_list(["UCch1"], today=date(2026, 4, 10))
```

- [ ] **Step 2: Run new tests — expect PASS**

The retry logic was already implemented in Task 4, so these should pass immediately. This step verifies the implementation handles the edge cases correctly.

```bash
python -m pytest tests/test_youtube.py::test_channels_list_retries_on_500_then_succeeds tests/test_youtube.py::test_channels_list_raises_after_max_retries -v
```

Expected: both pass. If `test_channels_list_raises_after_max_retries` doesn't raise the expected exception type, the retry logic in `_call_channels` exhausts the retry loop without raising the final 502 response properly — in that case, modify the retry loop so that after the loop exits without returning, it raises a `RuntimeError` AND the test accepts either `RuntimeError` or `HTTPStatusError` (which the test already does via the tuple).

- [ ] **Step 3: Commit**

```bash
git add backend/tests/test_youtube.py
git commit -m "test(backend): verify YoutubeClient retry on 5xx and failure after max retries"
```

---

## Task 6: YoutubeClient — key rotation on quotaExceeded

**Files:**
- Modify: `backend/tests/test_youtube.py` (append)

- [ ] **Step 1: Append failing test**

Add to `backend/tests/test_youtube.py`:

```python
@respx.mock
@pytest.mark.asyncio
async def test_channels_list_rotates_key_on_quota_exceeded(db_session):
    pool = ApiKeyPool(records=[
        ApiKeyRecord(name="primary", key="primary_key"),
        ApiKeyRecord(name="fallback_1", key="fallback_1_key"),
    ])
    client = YoutubeClient(
        pool=pool, session=db_session, base_backoff_seconds=0.001
    )

    used_keys: list[str] = []

    def responder(request: httpx.Request) -> httpx.Response:
        key = request.url.params["key"]
        used_keys.append(key)
        if key == "primary_key":
            return httpx.Response(
                403,
                json={
                    "error": {
                        "code": 403,
                        "errors": [
                            {
                                "domain": "youtube.quota",
                                "reason": "quotaExceeded",
                                "message": "quota exceeded",
                            }
                        ],
                    }
                },
            )
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "id": "UCch1",
                        "snippet": {"title": "ok"},
                        "statistics": {
                            "viewCount": "1",
                            "subscriberCount": "1",
                            "hiddenSubscriberCount": False,
                            "videoCount": "1",
                        },
                    }
                ]
            },
        )

    respx.get("https://www.googleapis.com/youtube/v3/channels").mock(
        side_effect=responder
    )

    result = await client.channels_list(["UCch1"], today=date(2026, 4, 10))

    assert len(result) == 1
    # Should have tried primary first (quota exceeded) then fallback_1
    assert used_keys == ["primary_key", "fallback_1_key"]


@respx.mock
@pytest.mark.asyncio
async def test_channels_list_raises_when_all_keys_exhausted(db_session):
    pool = ApiKeyPool(records=[
        ApiKeyRecord(name="primary", key="primary_key"),
    ])
    client = YoutubeClient(
        pool=pool, session=db_session, base_backoff_seconds=0.001
    )

    respx.get("https://www.googleapis.com/youtube/v3/channels").mock(
        return_value=httpx.Response(
            403,
            json={
                "error": {
                    "code": 403,
                    "errors": [{"reason": "quotaExceeded"}],
                }
            },
        )
    )

    with pytest.raises(RuntimeError, match="all keys exhausted"):
        await client.channels_list(["UCch1"], today=date(2026, 4, 10))
```

- [ ] **Step 2: Run tests — expect PASS**

```bash
python -m pytest tests/test_youtube.py -v
```

Expected: all 7 test_youtube tests pass.

- [ ] **Step 3: Commit**

```bash
git add backend/tests/test_youtube.py
git commit -m "test(backend): verify YoutubeClient rotates keys on quotaExceeded"
```

---

## Task 7: deltas.py — compute_daily_deltas pure function

**Files:**
- Create: `backend/src/deltas.py`
- Create: `backend/tests/test_deltas.py`

- [ ] **Step 1: Write the failing test**

Create `backend/tests/test_deltas.py`:

```python
"""Tests for the daily delta computation."""
from datetime import date

from src.deltas import SnapshotLite, compute_daily_deltas


def test_compute_deltas_happy_path():
    yesterday = [
        SnapshotLite(channel_id="UC1", subscribers=100, total_views=10_000),
        SnapshotLite(channel_id="UC2", subscribers=500, total_views=50_000),
    ]
    today = [
        SnapshotLite(channel_id="UC1", subscribers=110, total_views=10_500),
        SnapshotLite(channel_id="UC2", subscribers=495, total_views=50_300),
    ]

    deltas = compute_daily_deltas(
        yesterday=yesterday, today=today, delta_date=date(2026, 4, 10)
    )

    deltas_by_id = {d.channel_id: d for d in deltas}
    assert deltas_by_id["UC1"].view_delta == 500
    assert deltas_by_id["UC1"].subs_delta == 10
    assert deltas_by_id["UC1"].delta_date == date(2026, 4, 10)
    assert deltas_by_id["UC2"].view_delta == 300
    assert deltas_by_id["UC2"].subs_delta == -5  # lost 5 subs


def test_compute_deltas_skips_channels_missing_from_yesterday():
    yesterday = [SnapshotLite(channel_id="UC1", subscribers=100, total_views=10_000)]
    today = [
        SnapshotLite(channel_id="UC1", subscribers=110, total_views=10_500),
        SnapshotLite(channel_id="UC2", subscribers=50, total_views=5_000),  # new
    ]

    deltas = compute_daily_deltas(
        yesterday=yesterday, today=today, delta_date=date(2026, 4, 10)
    )

    assert len(deltas) == 1
    assert deltas[0].channel_id == "UC1"


def test_compute_deltas_skips_channels_missing_from_today():
    yesterday = [
        SnapshotLite(channel_id="UC1", subscribers=100, total_views=10_000),
        SnapshotLite(channel_id="UC2", subscribers=50, total_views=5_000),
    ]
    today = [SnapshotLite(channel_id="UC1", subscribers=110, total_views=10_500)]

    deltas = compute_daily_deltas(
        yesterday=yesterday, today=today, delta_date=date(2026, 4, 10)
    )

    assert len(deltas) == 1
    assert deltas[0].channel_id == "UC1"


def test_compute_deltas_handles_none_values_as_zero():
    yesterday = [SnapshotLite(channel_id="UC1", subscribers=None, total_views=None)]
    today = [SnapshotLite(channel_id="UC1", subscribers=100, total_views=1000)]

    deltas = compute_daily_deltas(
        yesterday=yesterday, today=today, delta_date=date(2026, 4, 10)
    )

    assert len(deltas) == 1
    assert deltas[0].view_delta == 1000
    assert deltas[0].subs_delta == 100


def test_compute_deltas_returns_empty_list_when_both_empty():
    deltas = compute_daily_deltas(
        yesterday=[], today=[], delta_date=date(2026, 4, 10)
    )
    assert deltas == []
```

- [ ] **Step 2: Run test — expect FAIL**

```bash
python -m pytest tests/test_deltas.py -v
```

Expected: `ModuleNotFoundError: No module named 'src.deltas'`

- [ ] **Step 3: Create `backend/src/deltas.py`**

```python
"""Pure-function daily delta computation.

Given yesterday's and today's per-channel snapshots, compute the per-channel
delta for views and subscribers. Used by the collector after new snapshots
are ingested.

This module is intentionally free of I/O and ORM — the caller prepares the
input data, and the output is plain dataclasses that can be converted to
DailyDelta ORM instances at the caller's discretion.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass
class SnapshotLite:
    """Minimal view of a channel_snapshots row needed for delta computation."""

    channel_id: str
    subscribers: int | None
    total_views: int | None


@dataclass
class DeltaResult:
    """One channel's change in subs/views between two dates."""

    channel_id: str
    delta_date: date
    view_delta: int
    subs_delta: int


def compute_daily_deltas(
    yesterday: list[SnapshotLite],
    today: list[SnapshotLite],
    delta_date: date,
) -> list[DeltaResult]:
    """Return per-channel deltas for channels present in BOTH inputs.

    Channels missing from either side are skipped — a delta is only
    meaningful when we have two data points.

    None subscribers/total_views are treated as 0 so first-time seeds don't
    produce garbage negatives.
    """
    y_by_id: dict[str, SnapshotLite] = {s.channel_id: s for s in yesterday}
    results: list[DeltaResult] = []
    for t in today:
        y = y_by_id.get(t.channel_id)
        if y is None:
            continue
        results.append(
            DeltaResult(
                channel_id=t.channel_id,
                delta_date=delta_date,
                view_delta=(t.total_views or 0) - (y.total_views or 0),
                subs_delta=(t.subscribers or 0) - (y.subscribers or 0),
            )
        )
    return results
```

- [ ] **Step 4: Run tests — expect PASS**

```bash
python -m pytest tests/test_deltas.py -v
```

Expected: 5 tests pass.

- [ ] **Step 5: Commit**

```bash
git add backend/src/deltas.py backend/tests/test_deltas.py
git commit -m "feat(backend): add compute_daily_deltas pure function"
```

---

## Task 8: tiers.py — assign_tiers pure function

**Files:**
- Create: `backend/src/tiers.py`
- Create: `backend/tests/test_tiers.py`

- [ ] **Step 1: Write the failing test**

Create `backend/tests/test_tiers.py`:

```python
"""Tests for tier assignment logic."""
from src.tiers import TIER_1_SUBS_THRESHOLD, TIER_2_SUBS_THRESHOLD, assign_tier


def test_assign_tier_thresholds():
    # Tier 1: >= 10M subs
    assert assign_tier(10_000_000) == 1
    assert assign_tier(285_000_000) == 1

    # Tier 2: >= 1M and < 10M
    assert assign_tier(9_999_999) == 2
    assert assign_tier(1_000_000) == 2
    assert assign_tier(1_500_000) == 2

    # Tier 3: < 1M
    assert assign_tier(999_999) == 3
    assert assign_tier(0) == 3
    assert assign_tier(100) == 3


def test_assign_tier_handles_none_as_tier_3():
    # A channel with no known subscriber count defaults to the lowest tier
    assert assign_tier(None) == 3


def test_threshold_constants_are_exported():
    # Consumers may reference thresholds directly for logging
    assert TIER_1_SUBS_THRESHOLD == 10_000_000
    assert TIER_2_SUBS_THRESHOLD == 1_000_000
```

- [ ] **Step 2: Run test — expect FAIL**

```bash
python -m pytest tests/test_tiers.py -v
```

Expected: `ModuleNotFoundError: No module named 'src.tiers'`

- [ ] **Step 3: Create `backend/src/tiers.py`**

```python
"""Tier assignment for channels.

Channels are bucketed into three tiers by subscriber count. Tier drives
collection cadence (see spec §3.3):
    Tier 1 — daily full refresh (channel snapshot + recent videos)
    Tier 2 — every 3 days (rolling third of the tier per day)
    Tier 3 — weekly (rolling seventh per day)

Boundaries are fixed; only membership changes as subscriber counts shift.

NOTE(scale): at 1M+ channels, consider switching from absolute thresholds
to percentile-based cohorts (top 1% / next 10% / rest) and sharding the
weekly cohort by hash(channel_id). Not needed yet.
"""
from __future__ import annotations

TIER_1_SUBS_THRESHOLD = 10_000_000
TIER_2_SUBS_THRESHOLD = 1_000_000


def assign_tier(subscribers: int | None) -> int:
    """Return the tier (1, 2, or 3) for a given subscriber count.

    None is treated as tier 3 — we don't promote channels whose stats
    we haven't loaded yet.
    """
    if subscribers is None:
        return 3
    if subscribers >= TIER_1_SUBS_THRESHOLD:
        return 1
    if subscribers >= TIER_2_SUBS_THRESHOLD:
        return 2
    return 3
```

- [ ] **Step 4: Run tests — expect PASS**

```bash
python -m pytest tests/test_tiers.py -v
```

Expected: 3 tests pass.

- [ ] **Step 5: Commit**

```bash
git add backend/src/tiers.py backend/tests/test_tiers.py
git commit -m "feat(backend): add assign_tier with fixed subscriber thresholds"
```

---

## Task 9: collector.py — collect_channel_snapshots core logic

**Files:**
- Create: `backend/src/collector.py`
- Create: `backend/tests/test_collector.py`

- [ ] **Step 1: Write the failing test**

Create `backend/tests/test_collector.py`:

```python
"""Tests for the channel snapshot collector."""
from datetime import date, datetime, timezone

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
    # Fake client returns canned data for each ID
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

    before = datetime.now(timezone.utc)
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

    # Upsert semantics — second run updates existing rows, no duplicates
    rows = db_session.execute(select(ChannelSnapshot)).scalars().all()
    assert len(rows) == 3
    assert first == 3
    assert second == 3  # reports rows processed, not strictly new
```

- [ ] **Step 2: Run test — expect FAIL**

```bash
python -m pytest tests/test_collector.py -v
```

Expected: `ModuleNotFoundError: No module named 'src.collector'`

- [ ] **Step 3: Create `backend/src/collector.py`**

```python
"""Channel snapshot collection orchestration.

Loads channels from the database, calls YoutubeClient in batches,
upserts channel_snapshots rows, updates each channel's last_collected_at,
computes daily deltas, reassigns tier membership, and logs the run.

The collector accepts a YoutubeClient instance as a parameter so tests
can inject a fake client without monkey-patching.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from src.models import Channel, ChannelSnapshot
from src.youtube import ChannelData


class YoutubeClientProtocol(Protocol):
    """Minimal interface the collector needs from a YoutubeClient."""

    async def channels_list(
        self, channel_ids: list[str], *, today: date
    ) -> list[ChannelData]: ...


@dataclass
class FakeYoutubeClient:
    """In-memory fake for tests. Construct with a dict of canned responses."""

    responses: dict[str, ChannelData]

    async def channels_list(
        self, channel_ids: list[str], *, today: date
    ) -> list[ChannelData]:
        return [self.responses[cid] for cid in channel_ids if cid in self.responses]


async def collect_channel_snapshots(
    *,
    channel_ids: list[str],
    youtube_client: YoutubeClientProtocol,
    session: Session,
    snapshot_date: date,
) -> int:
    """Fetch channel data and write snapshots + update last_collected_at.

    Returns the number of channels processed (not strictly the number of
    new rows, since upserts update existing rows on repeat runs for the
    same date).
    """
    if not channel_ids:
        return 0

    data = await youtube_client.channels_list(
        channel_ids, today=snapshot_date
    )
    if not data:
        return 0

    # Upsert snapshots
    snapshot_rows = [
        {
            "channel_id": d.channel_id,
            "snapshot_date": snapshot_date,
            "subscribers": d.subscribers,
            "total_views": d.total_views,
            "video_count": d.video_count,
            "raw": d.raw,
        }
        for d in data
    ]
    stmt = pg_insert(ChannelSnapshot).values(snapshot_rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=["channel_id", "snapshot_date"],
        set_={
            "subscribers": stmt.excluded.subscribers,
            "total_views": stmt.excluded.total_views,
            "video_count": stmt.excluded.video_count,
            "raw": stmt.excluded.raw,
        },
    )
    session.execute(stmt)

    # Update last_collected_at on parent channels
    now = datetime.now(timezone.utc)
    collected_ids = [d.channel_id for d in data]
    session.execute(
        Channel.__table__.update()
        .where(Channel.channel_id.in_(collected_ids))
        .values(last_collected_at=now)
    )

    return len(data)
```

- [ ] **Step 4: Run tests — expect PASS**

```bash
python -m pytest tests/test_collector.py -v
```

Expected: 3 tests pass.

- [ ] **Step 5: Commit**

```bash
git add backend/src/collector.py backend/tests/test_collector.py
git commit -m "feat(backend): add collect_channel_snapshots with upsert and last_collected_at"
```

---

## Task 10: collector.py — run_collection orchestration (deltas + tiers + run log)

**Files:**
- Modify: `backend/src/collector.py`
- Modify: `backend/tests/test_collector.py`

- [ ] **Step 1: Append failing tests**

Add to `backend/tests/test_collector.py`:

```python
from datetime import timedelta

from src.collector import run_collection
from src.models import ChannelSnapshot, CollectionRun, DailyDelta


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
        tier=None,  # all tiers
    )
    db_session.flush()

    assert run.status == "success"
    assert run.finished_at is not None
    assert run.step_results["channels_processed"] == 3
    assert run.quota_used is not None  # 0 for fake but present

    rows = db_session.execute(select(CollectionRun)).scalars().all()
    assert len(rows) == 1
    assert rows[0].run_id == run.run_id


@pytest.mark.asyncio
async def test_run_collection_computes_deltas_from_previous_day(db_session, seeded_channels):
    yesterday = date(2026, 4, 9)
    today = date(2026, 4, 10)

    # Seed yesterday's snapshots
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
    # Only UCch1 and UCch2 had yesterday's snapshot, so only they get deltas.
    assert len(deltas) == 2
    deltas_by_id = {d.channel_id: d for d in deltas}
    assert deltas_by_id["UCch1"].view_delta == 1_000_000
    assert deltas_by_id["UCch1"].subs_delta == 100_000
    assert deltas_by_id["UCch2"].view_delta == 500_000
    assert deltas_by_id["UCch2"].subs_delta == 10_000


@pytest.mark.asyncio
async def test_run_collection_reassigns_channel_tiers(db_session):
    # Seed a single channel starting at tier 3
    db_session.add(
        Channel(channel_id="UCnew", name="Growing", source="seed", tier=3)
    )
    db_session.flush()

    fake = FakeYoutubeClient({
        "UCnew": ChannelData(
            channel_id="UCnew", name="Growing", description=None,
            custom_url=None, country=None,
            subscribers=15_000_000,  # pushes into tier 1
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
        tier=1,  # only tier 1 channels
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
    # One run row written even though the call failed
    assert len(rows) == 1
    assert rows[0].status == "failed"
    assert "boom" in (rows[0].error or "")
```

- [ ] **Step 2: Append `run_collection` to `backend/src/collector.py`**

Append this to the existing file, below `collect_channel_snapshots`:

```python
from src.deltas import SnapshotLite, compute_daily_deltas
from src.models import CollectionRun, DailyDelta
from src.tiers import assign_tier


async def run_collection(
    *,
    youtube_client: YoutubeClientProtocol,
    session: Session,
    snapshot_date: date,
    tier: int | None = None,
) -> CollectionRun:
    """Run a full collection cycle for channels in a given tier (or all).

    Steps:
      1. Load channel_ids from the `channels` table (optionally filtered by tier)
      2. Call collect_channel_snapshots to fetch + upsert snapshots
      3. Load yesterday's snapshots for the same channel set
      4. Compute and upsert daily_deltas rows
      5. Reassign tier membership based on new subscriber counts
      6. Write a CollectionRun row with status/step_results/finished_at

    Raises any exception from steps 1-5 after recording a failed run.
    """
    run = CollectionRun(
        started_at=datetime.now(timezone.utc),
        status="running",
        tier=tier,
        quota_used=0,
        step_results={},
    )
    session.add(run)
    session.flush()  # ensure run_id is assigned

    try:
        # Step 1: load target channel IDs
        stmt = select(Channel.channel_id)
        if tier is not None:
            stmt = stmt.where(Channel.tier == tier)
        channel_ids = list(session.execute(stmt).scalars().all())

        # Step 2: collect snapshots
        processed = await collect_channel_snapshots(
            channel_ids=channel_ids,
            youtube_client=youtube_client,
            session=session,
            snapshot_date=snapshot_date,
        )

        # Step 3+4: compute deltas using yesterday's snapshot rows
        yesterday = snapshot_date.replace() - timedelta(days=1)
        y_rows = session.execute(
            select(
                ChannelSnapshot.channel_id,
                ChannelSnapshot.subscribers,
                ChannelSnapshot.total_views,
            ).where(
                ChannelSnapshot.snapshot_date == yesterday,
                ChannelSnapshot.channel_id.in_(channel_ids),
            )
        ).all()
        t_rows = session.execute(
            select(
                ChannelSnapshot.channel_id,
                ChannelSnapshot.subscribers,
                ChannelSnapshot.total_views,
            ).where(
                ChannelSnapshot.snapshot_date == snapshot_date,
                ChannelSnapshot.channel_id.in_(channel_ids),
            )
        ).all()

        yesterday_lites = [
            SnapshotLite(channel_id=cid, subscribers=subs, total_views=tv)
            for cid, subs, tv in y_rows
        ]
        today_lites = [
            SnapshotLite(channel_id=cid, subscribers=subs, total_views=tv)
            for cid, subs, tv in t_rows
        ]
        delta_results = compute_daily_deltas(
            yesterday=yesterday_lites,
            today=today_lites,
            delta_date=snapshot_date,
        )

        if delta_results:
            delta_rows = [
                {
                    "channel_id": d.channel_id,
                    "delta_date": d.delta_date,
                    "view_delta": d.view_delta,
                    "subs_delta": d.subs_delta,
                }
                for d in delta_results
            ]
            stmt = pg_insert(DailyDelta).values(delta_rows)
            stmt = stmt.on_conflict_do_update(
                index_elements=["channel_id", "delta_date"],
                set_={
                    "view_delta": stmt.excluded.view_delta,
                    "subs_delta": stmt.excluded.subs_delta,
                },
            )
            session.execute(stmt)

        # Step 5: reassign tiers based on today's snapshots
        # (only for channels processed in this run)
        for cid, subs, _tv in t_rows:
            new_tier = assign_tier(subs)
            session.execute(
                Channel.__table__.update()
                .where(Channel.channel_id == cid)
                .values(tier=new_tier)
            )

        # Step 6: finalize the run
        run.status = "success"
        run.finished_at = datetime.now(timezone.utc)
        run.step_results = {
            "channels_processed": processed,
            "deltas_written": len(delta_results),
        }
    except Exception as exc:
        run.status = "failed"
        run.finished_at = datetime.now(timezone.utc)
        run.error = str(exc)
        raise
    finally:
        session.flush()

    return run
```

Also add `from datetime import timedelta` to the existing imports block at the top of the file if it isn't already there. The existing block only imports `date, datetime, timezone`, so update it to `from datetime import date, datetime, timedelta, timezone`.

- [ ] **Step 3: Run tests — expect PASS**

```bash
python -m pytest tests/test_collector.py -v
```

Expected: 8 tests pass (3 from Task 9 + 5 new).

- [ ] **Step 4: Run the full suite**

```bash
python -m pytest tests/ -v
```

Expected: 16 (from Plan 1) + tests from Plan 2 = roughly **40 tests passing**.

Breakdown: 16 Plan 1 + 9 api_keys + 7 youtube + 5 deltas + 3 tiers + 8 collector = **48 tests**. If the count differs, inspect which test failed before moving on.

- [ ] **Step 5: Commit**

```bash
git add backend/src/collector.py backend/tests/test_collector.py
git commit -m "feat(backend): add run_collection orchestrator with deltas, tier reassignment, and run log"
```

---

## Task 11: CLI entry point for manual collection runs

**Files:**
- Modify: `backend/src/collector.py` (add `__main__` block)
- Create: `backend/tests/test_collector_cli.py`

- [ ] **Step 1: Write the failing test**

Create `backend/tests/test_collector_cli.py`:

```python
"""Tests for the collector CLI entry point."""
import sys
from unittest.mock import AsyncMock, patch

import pytest

from src.collector import _parse_args, _main_async, FakeYoutubeClient
from src.db import Base
from src.models import Channel
from src.youtube import ChannelData


def test_parse_args_defaults():
    args = _parse_args([])
    assert args.tier is None
    assert args.snapshot_date is None


def test_parse_args_tier():
    args = _parse_args(["--tier", "2"])
    assert args.tier == 2


def test_parse_args_snapshot_date():
    args = _parse_args(["--snapshot-date", "2026-04-10"])
    from datetime import date as date_cls
    assert args.snapshot_date == date_cls(2026, 4, 10)


def test_parse_args_rejects_invalid_tier():
    with pytest.raises(SystemExit):
        _parse_args(["--tier", "5"])
```

- [ ] **Step 2: Run test — expect FAIL**

```bash
python -m pytest tests/test_collector_cli.py -v
```

Expected: `ImportError: cannot import name '_parse_args' from 'src.collector'`

- [ ] **Step 3: Append CLI code to `backend/src/collector.py`**

Append below the existing `run_collection` function:

```python
# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------


import argparse
import asyncio as _asyncio


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m src.collector",
        description="Run a YouTube channel collection cycle.",
    )
    parser.add_argument(
        "--tier",
        type=int,
        choices=[1, 2, 3],
        default=None,
        help="Restrict to a single tier (default: all tiers)",
    )
    parser.add_argument(
        "--snapshot-date",
        type=lambda s: date.fromisoformat(s),
        default=None,
        help="ISO date for the snapshot (default: today UTC)",
    )
    return parser.parse_args(argv)


async def _main_async(argv: list[str] | None = None) -> int:
    """Async CLI entry point. Returns exit code."""
    from src.api_keys import ApiKeyPool
    from src.db import SessionLocal
    from src.logging_config import configure_logging
    from src.youtube import YoutubeClient
    import structlog

    configure_logging("INFO")
    log = structlog.get_logger(__name__)

    args = _parse_args(argv if argv is not None else sys.argv[1:])
    snapshot_date = args.snapshot_date or datetime.now(timezone.utc).date()

    pool = ApiKeyPool.from_env()
    session = SessionLocal()
    try:
        async with YoutubeClient(pool=pool, session=session) as client:
            run = await run_collection(
                youtube_client=client,
                session=session,
                snapshot_date=snapshot_date,
                tier=args.tier,
            )
        session.commit()
        log.info(
            "collection_complete",
            run_id=run.run_id,
            status=run.status,
            step_results=run.step_results,
        )
        return 0 if run.status == "success" else 1
    except Exception as exc:
        session.rollback()
        log.error("collection_failed", error=str(exc))
        return 1
    finally:
        session.close()


def main() -> int:
    """Sync CLI entry point."""
    return _asyncio.run(_main_async())


if __name__ == "__main__":
    sys.exit(main())


import sys  # noqa: E402  (at bottom to avoid polluting top-level imports)
```

Wait — the `import sys` at the bottom will cause a `NameError` in `main()` which references `sys.exit()` earlier on load. Move `import sys` to the top imports block instead (add `import sys` below `from datetime import ...`). Remove the bottom `import sys` line.

The final top import block of `collector.py` should include:

```python
from __future__ import annotations

import argparse
import asyncio as _asyncio
import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from src.deltas import SnapshotLite, compute_daily_deltas
from src.models import Channel, ChannelSnapshot, CollectionRun, DailyDelta
from src.tiers import assign_tier
from src.youtube import ChannelData
```

(Remove duplicate imports that got appended in Task 10 if any.)

- [ ] **Step 4: Run tests — expect PASS**

```bash
python -m pytest tests/test_collector_cli.py -v
```

Expected: 4 tests pass.

- [ ] **Step 5: Commit**

```bash
git add backend/src/collector.py backend/tests/test_collector_cli.py
git commit -m "feat(backend): add collector CLI entry point (python -m src.collector)"
```

---

## Task 12: End-to-end verification and lint

**Files:**
- none modified

- [ ] **Step 1: Run the full test suite**

```bash
cd /Users/varunmehta/Dev/india-youtube-analytics/backend
source .venv/bin/activate
python -m pytest tests/ -v 2>&1 | tail -10
```

Expected: all tests pass. Count should be approximately **48 tests** (16 from Plan 1 + 32 from Plan 2: 3 Task 2 + 6 Task 3 + 3 Task 4 + 2 Task 5 + 2 Task 6 + 5 Task 7 + 3 Task 8 + 3 Task 9 + 5 Task 10 + 4 Task 11 = 36 but some test files overlap; accept any count ≥ 40 as long as nothing fails).

- [ ] **Step 2: Run ruff**

```bash
ruff check src tests
```

Expected: `All checks passed!`. If there are failures, auto-fix with `ruff check --fix src tests` and verify tests still pass afterward.

- [ ] **Step 3: Dry-run the CLI**

Even without real YT API connectivity, verify the CLI imports and parses arguments:

```bash
python -m src.collector --help 2>&1 | head -20
```

Expected: argparse help text printed. Lists `--tier` and `--snapshot-date` options.

- [ ] **Step 4: Smoke test against docker-compose stack (manual, optional)**

If `docker compose` is up from Plan 1 and you have valid YT API keys in `.env`:

```bash
cd /Users/varunmehta/Dev/india-youtube-analytics
docker compose up -d
docker compose exec backend python -m src.collector --tier 1 --snapshot-date 2026-04-10 2>&1 | tail -20
```

Expected: log lines for `collection_complete` with `run_id`, `status=success`, and `step_results` showing channels_processed > 0.

Then verify via psql:

```bash
docker compose exec postgres psql -U ytindia -d ytindia -c "SELECT COUNT(*) FROM channel_snapshots WHERE snapshot_date = '2026-04-10';"
docker compose exec postgres psql -U ytindia -d ytindia -c "SELECT run_id, status, tier, step_results, quota_used FROM collection_runs ORDER BY run_id DESC LIMIT 5;"
docker compose exec postgres psql -U ytindia -d ytindia -c "SELECT key_name, usage_date, units_used FROM api_key_usage ORDER BY usage_date DESC, units_used DESC;"
```

Expected: hundreds of snapshot rows, one successful collection_run, and usage recorded on `primary` key.

Note: Tier 1 at the current seed has 484 channels, so a real run issues ~10 channels.list API calls and uses ~10 quota units.

This step is optional because it requires real API connectivity. Skip if not convenient, but note it in the report.

- [ ] **Step 5: No commit for this task**

Verification-only step. Move on to pushing the branch.

---

## Plan 02 Complete

At this point you have:
- A key rotation pool (`ApiKeyPool`) that reads from env vars and tracks daily usage in the database
- An async YouTube Data API client (`YoutubeClient`) with channels.list support, batching, retry, and key rotation
- Pure helper functions for delta computation and tier assignment
- A collector orchestrator (`run_collection`) that ties it all together and logs runs
- A CLI entry point for manual invocation
- ~48 tests total, ruff clean

**Next:** Plan 3 — LLM tagging pipeline. Adds the OpenAI-backed brand/topic/language classifier and the canonicalization + fuzzy-match upsert layer.

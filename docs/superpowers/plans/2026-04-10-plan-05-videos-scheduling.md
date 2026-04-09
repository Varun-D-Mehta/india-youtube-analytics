# Plan 05 — Video Ingest + Scheduling + Partition Management

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add per-channel video ingest for Tier 1 (the 50 most recent uploads per channel, with view/like/comment stats), monthly partition management for the time-series tables, and APScheduler wiring that runs all collection jobs on cron schedules from inside the FastAPI process.

**Architecture:** Three new modules. `videos.py` ingests video data per channel by listing the channel's uploads playlist (derived from channel ID: `UC...` → `UU...`) then batch-calling `videos.list` for stats. `partitions.py` creates next-month partitions for `channel_snapshots`/`video_snapshots`/`trending_snapshots` and drops raw JSONB blobs older than 90 days to reclaim disk. `scheduler.py` defines all the cron jobs and is wired into the FastAPI lifespan in `main.py`.

**Tech Stack:** Python 3.12, `apscheduler==3.10.4` (already in requirements.txt), existing `httpx`, SQLAlchemy 2.x, Postgres 16 declarative partitioning.

---

## Prerequisites

Plans 1-4 complete, 114 tests passing, ruff clean. Branch `plan-05-videos-scheduling`.

## File Structure

```
backend/
├── src/
│   ├── youtube.py         # modified: add playlist_items_list, videos_list methods
│   ├── videos.py          # NEW: video ingest pipeline
│   ├── partitions.py      # NEW: monthly partition create + raw cleanup
│   ├── scheduler.py       # NEW: APScheduler job definitions
│   └── main.py            # modified: wire scheduler into lifespan
└── tests/
    ├── test_videos.py     # NEW
    ├── test_partitions.py # NEW
    └── test_scheduler.py  # NEW
```

---

## Task 1: YoutubeClient.playlist_items_list + videos_list

**Files:** `backend/src/youtube.py`, `backend/tests/test_youtube.py`

- [ ] **Step 1: Append failing tests to `test_youtube.py`**

```python
@respx.mock
@pytest.mark.asyncio
async def test_playlist_items_list_returns_video_ids(db_session):
    pool = ApiKeyPool(records=[ApiKeyRecord(name="primary", key="testkey")])
    client = YoutubeClient(pool=pool, session=db_session)

    respx.get("https://www.googleapis.com/youtube/v3/playlistItems").mock(
        return_value=httpx.Response(
            200,
            json={
                "items": [
                    {
                        "snippet": {
                            "resourceId": {"videoId": "vid1"},
                            "publishedAt": "2026-04-01T12:00:00Z",
                            "title": "Video 1",
                            "position": 0,
                        },
                    },
                    {
                        "snippet": {
                            "resourceId": {"videoId": "vid2"},
                            "publishedAt": "2026-04-02T12:00:00Z",
                            "title": "Video 2",
                            "position": 1,
                        },
                    },
                ],
            },
        )
    )

    result = await client.playlist_items_list(
        playlist_id="UUxxx", today=date(2026, 4, 10), max_results=50
    )

    assert len(result) == 2
    assert result[0] == "vid1"
    assert result[1] == "vid2"


@respx.mock
@pytest.mark.asyncio
async def test_videos_list_returns_parsed_video_data(db_session):
    from src.youtube import VideoData

    pool = ApiKeyPool(records=[ApiKeyRecord(name="primary", key="testkey")])
    client = YoutubeClient(pool=pool, session=db_session)

    respx.get("https://www.googleapis.com/youtube/v3/videos").mock(
        return_value=httpx.Response(
            200,
            json={
                "items": [
                    {
                        "id": "vid1",
                        "snippet": {
                            "channelId": "UCchan",
                            "title": "Video One",
                            "description": "desc",
                            "publishedAt": "2026-04-01T12:00:00Z",
                            "tags": ["music", "bollywood"],
                        },
                        "contentDetails": {
                            "duration": "PT3M45S",
                        },
                        "statistics": {
                            "viewCount": "100000",
                            "likeCount": "5000",
                            "commentCount": "200",
                        },
                    },
                ],
            },
        )
    )

    result = await client.videos_list(
        video_ids=["vid1"], today=date(2026, 4, 10)
    )

    assert len(result) == 1
    v = result[0]
    assert isinstance(v, VideoData)
    assert v.video_id == "vid1"
    assert v.channel_id == "UCchan"
    assert v.title == "Video One"
    assert v.description == "desc"
    assert v.tags == ["music", "bollywood"]
    assert v.duration_seconds == 225  # 3m45s = 225s
    assert v.views == 100_000
    assert v.likes == 5_000
    assert v.comments == 200


@respx.mock
@pytest.mark.asyncio
async def test_videos_list_batches_at_50(db_session):
    pool = ApiKeyPool(records=[ApiKeyRecord(name="primary", key="testkey")])
    client = YoutubeClient(pool=pool, session=db_session)

    call_count = 0

    def responder(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        requested = request.url.params["id"].split(",")
        items = [
            {
                "id": vid,
                "snippet": {
                    "channelId": "UCx", "title": vid,
                    "description": "", "publishedAt": "2026-04-01T12:00:00Z",
                },
                "contentDetails": {"duration": "PT1M"},
                "statistics": {"viewCount": "1", "likeCount": "1", "commentCount": "1"},
            }
            for vid in requested
        ]
        return httpx.Response(200, json={"items": items})

    respx.get("https://www.googleapis.com/youtube/v3/videos").mock(
        side_effect=responder
    )

    ids = [f"vid{i:03d}" for i in range(75)]
    result = await client.videos_list(video_ids=ids, today=date(2026, 4, 10))

    assert call_count == 2  # 50 + 25
    assert len(result) == 75
```

- [ ] **Step 2: Run — expect FAIL**

- [ ] **Step 3: Extend `backend/src/youtube.py`**

Add import at top:
```python
import re
```

Add this dataclass right after `TrendingVideoData`:

```python
@dataclass
class VideoData:
    """Parsed video row from videos.list."""

    video_id: str
    channel_id: str
    title: str
    description: str | None
    published_at: str  # ISO 8601 string; caller converts to datetime
    duration_seconds: int
    tags: list[str]
    views: int
    likes: int
    comments: int
    raw: dict[str, object] = field(default_factory=dict)

    @classmethod
    def from_api_item(cls, item: dict) -> VideoData:
        snippet = item.get("snippet") or {}
        content = item.get("contentDetails") or {}
        stats = item.get("statistics") or {}
        return cls(
            video_id=item["id"],
            channel_id=snippet.get("channelId", ""),
            title=snippet.get("title", ""),
            description=snippet.get("description") or None,
            published_at=snippet.get("publishedAt", ""),
            duration_seconds=_parse_iso8601_duration(content.get("duration", "PT0S")),
            tags=list(snippet.get("tags") or []),
            views=int(stats.get("viewCount", "0") or "0"),
            likes=int(stats.get("likeCount", "0") or "0"),
            comments=int(stats.get("commentCount", "0") or "0"),
            raw=item,
        )


_DURATION_RE = re.compile(
    r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$"
)


def _parse_iso8601_duration(s: str) -> int:
    """Parse an ISO 8601 duration like 'PT1H23M45S' to total seconds."""
    m = _DURATION_RE.match(s or "PT0S")
    if not m:
        return 0
    hours = int(m.group(1) or 0)
    minutes = int(m.group(2) or 0)
    seconds = int(m.group(3) or 0)
    return hours * 3600 + minutes * 60 + seconds
```

Add these methods to the `YoutubeClient` class:

```python
    async def playlist_items_list(
        self,
        *,
        playlist_id: str,
        today: date,
        max_results: int = 50,
    ) -> list[str]:
        """Return up to max_results video IDs from a playlist.

        Uses playlistItems.list which costs 1 quota unit per call regardless
        of page size. Only returns the first page (no pagination) since we
        typically want just the most recent N uploads.
        """
        http = await self._get_http_client()
        params_base = {
            "part": "snippet",
            "playlistId": playlist_id,
            "maxResults": max_results,
        }

        for attempt in range(self.max_retries):
            key_record = self.pool.pick(self.session, today=today)
            params = {**params_base, "key": key_record.key}
            try:
                resp = await http.get(
                    f"{YT_API_BASE}/playlistItems", params=params
                )
            except httpx.RequestError:
                await asyncio.sleep(self._backoff(attempt))
                continue

            if resp.status_code == 200:
                self.pool.record_usage(
                    self.session, name=key_record.name, units=1, today=today,
                )
                payload = resp.json()
                return [
                    item["snippet"]["resourceId"]["videoId"]
                    for item in (payload.get("items") or [])
                    if item.get("snippet", {}).get("resourceId", {}).get("videoId")
                ]

            if self._is_quota_exceeded(resp):
                self.pool.mark_exhausted(key_record.name, today=today)
                continue

            if resp.status_code in (500, 502, 503, 504):
                await asyncio.sleep(self._backoff(attempt))
                continue

            resp.raise_for_status()

        raise RuntimeError(
            f"playlistItems.list exhausted retries for playlist={playlist_id}"
        )

    async def videos_list(
        self,
        *,
        video_ids: list[str],
        today: date,
    ) -> list[VideoData]:
        """Fetch video details for a list of video IDs, batched at 50."""
        if not video_ids:
            return []

        results: list[VideoData] = []
        for start in range(0, len(video_ids), 50):
            batch = video_ids[start:start + 50]
            payload = await self._call_videos_list(batch, today=today)
            items = payload.get("items") or []
            for item in items:
                results.append(VideoData.from_api_item(item))
        return results

    async def _call_videos_list(
        self, batch_ids: list[str], *, today: date
    ) -> dict:
        http = await self._get_http_client()
        params_base = {
            "part": "snippet,contentDetails,statistics",
            "id": ",".join(batch_ids),
            "maxResults": 50,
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
                    self.session, name=key_record.name, units=1, today=today,
                )
                return resp.json()

            if self._is_quota_exceeded(resp):
                self.pool.mark_exhausted(key_record.name, today=today)
                continue

            if resp.status_code in (500, 502, 503, 504):
                await asyncio.sleep(self._backoff(attempt))
                continue

            resp.raise_for_status()

        raise RuntimeError(
            f"videos.list exhausted retries for batch of {len(batch_ids)} videos"
        )
```

- [ ] **Step 4: Run — expect PASS**

- [ ] **Step 5: Commit**

```bash
git add backend/src/youtube.py backend/tests/test_youtube.py
git commit -m "feat(backend): add playlist_items_list + videos_list to YoutubeClient"
```

---

## Task 2: videos.py — per-channel video ingest

**Files:** `backend/src/videos.py`, `backend/tests/test_videos.py`

- [ ] **Step 1: Create `backend/tests/test_videos.py`**

```python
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

    # Second run with updated view count — should upsert, not duplicate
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
```

- [ ] **Step 2: Run — expect FAIL**

- [ ] **Step 3: Create `backend/src/videos.py`**

```python
"""Video ingest pipeline.

For each channel, derives the uploads playlist ID (replace 'UC' prefix with 'UU'),
fetches the N most recent video IDs from that playlist, then batch-calls
videos.list to hydrate details, and upserts rows into the `videos` and
`video_snapshots` tables.

The uploads-playlist-ID trick avoids needing a separate API call to discover
the playlist — YouTube guarantees that a channel's uploads playlist has the
same ID as the channel with the 'UC' prefix replaced by 'UU'.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Protocol

import structlog
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from src.models import Video, VideoSnapshot
from src.youtube import VideoData

log = structlog.get_logger(__name__)

DEFAULT_UPLOADS_PER_CHANNEL = 50


class VideoClientProtocol(Protocol):
    async def playlist_items_list(
        self, *, playlist_id: str, today: date, max_results: int = 50
    ) -> list[str]: ...

    async def videos_list(
        self, *, video_ids: list[str], today: date
    ) -> list[VideoData]: ...


@dataclass
class FakeVideoClient:
    """In-memory fake for tests."""

    uploads_items: dict[str, list[str]] = field(default_factory=dict)
    video_details: dict[str, VideoData] = field(default_factory=dict)

    async def playlist_items_list(
        self, *, playlist_id: str, today: date, max_results: int = 50
    ) -> list[str]:
        return list(self.uploads_items.get(playlist_id, []))[:max_results]

    async def videos_list(
        self, *, video_ids: list[str], today: date
    ) -> list[VideoData]:
        return [
            self.video_details[vid]
            for vid in video_ids
            if vid in self.video_details
        ]


def _uploads_playlist_id(channel_id: str) -> str:
    """Return the uploads playlist ID for a channel.

    YouTube guarantees that a channel's uploads playlist is its channel ID
    with the 'UC' prefix replaced by 'UU'.
    """
    if channel_id.startswith("UC"):
        return "UU" + channel_id[2:]
    # Fall back to passing as-is (caller's responsibility)
    return channel_id


async def ingest_videos_for_channels(
    *,
    session: Session,
    video_client: VideoClientProtocol,
    channel_ids: list[str],
    snapshot_date: date,
    uploads_per_channel: int = DEFAULT_UPLOADS_PER_CHANNEL,
) -> dict:
    """Fetch recent videos for each channel and upsert rows.

    Returns summary dict with:
      - channels_processed: total input count
      - videos_ingested: new video_snapshots rows written
      - errors: per-channel errors caught
    """
    channels_processed = 0
    videos_ingested = 0
    errors = 0

    for channel_id in channel_ids:
        channels_processed += 1
        playlist_id = _uploads_playlist_id(channel_id)

        try:
            video_ids = await video_client.playlist_items_list(
                playlist_id=playlist_id,
                today=snapshot_date,
                max_results=uploads_per_channel,
            )
        except Exception as exc:
            log.error(
                "playlist_items_failed",
                channel_id=channel_id,
                playlist_id=playlist_id,
                error=str(exc),
            )
            errors += 1
            continue

        if not video_ids:
            continue

        try:
            videos = await video_client.videos_list(
                video_ids=video_ids, today=snapshot_date,
            )
        except Exception as exc:
            log.error(
                "videos_list_failed",
                channel_id=channel_id,
                error=str(exc),
            )
            errors += 1
            continue

        if not videos:
            continue

        # Upsert videos (catalog)
        video_rows = []
        for v in videos:
            # Parse ISO published_at to datetime
            try:
                pub = datetime.fromisoformat(v.published_at.replace("Z", "+00:00"))
            except (ValueError, AttributeError):
                pub = datetime.utcnow()
            video_rows.append({
                "video_id": v.video_id,
                "channel_id": v.channel_id or channel_id,
                "title": v.title,
                "description": v.description,
                "published_at": pub,
                "duration_seconds": v.duration_seconds,
                "first_seen_date": snapshot_date,
            })

        vstmt = pg_insert(Video).values(video_rows)
        vstmt = vstmt.on_conflict_do_update(
            index_elements=["video_id"],
            set_={
                "title": vstmt.excluded.title,
                "description": vstmt.excluded.description,
                "duration_seconds": vstmt.excluded.duration_seconds,
            },
        )
        session.execute(vstmt)

        # Upsert video_snapshots (time-series)
        snap_rows = [
            {
                "video_id": v.video_id,
                "snapshot_date": snapshot_date,
                "views": v.views,
                "likes": v.likes,
                "comments": v.comments,
            }
            for v in videos
        ]
        sstmt = pg_insert(VideoSnapshot).values(snap_rows)
        sstmt = sstmt.on_conflict_do_update(
            index_elements=["video_id", "snapshot_date"],
            set_={
                "views": sstmt.excluded.views,
                "likes": sstmt.excluded.likes,
                "comments": sstmt.excluded.comments,
            },
        )
        session.execute(sstmt)

        videos_ingested += len(videos)

    return {
        "channels_processed": channels_processed,
        "videos_ingested": videos_ingested,
        "errors": errors,
    }
```

- [ ] **Step 4: Run — expect PASS (4 tests)**

- [ ] **Step 5: Commit**

```bash
git add backend/src/videos.py backend/tests/test_videos.py
git commit -m "feat(backend): add per-channel video ingest with upserts"
```

---

## Task 3: partitions.py — monthly partitions + raw cleanup

**Files:** `backend/src/partitions.py`, `backend/tests/test_partitions.py`

- [ ] **Step 1: Create `backend/tests/test_partitions.py`**

```python
"""Tests for partition management."""
from datetime import date

import pytest
from sqlalchemy import text

from src.partitions import drop_old_raw, ensure_monthly_partitions


@pytest.mark.usefixtures("_migrate_schema")
def test_ensure_monthly_partitions_is_idempotent(db_session):
    """Running ensure_monthly_partitions twice should not error."""
    target = date(2027, 1, 1)
    created1 = ensure_monthly_partitions(db_session, for_month=target)
    db_session.commit()
    created2 = ensure_monthly_partitions(db_session, for_month=target)
    db_session.commit()

    # First call creates 3 partitions (one per parent), second is a no-op
    assert created1 == 3
    assert created2 == 0

    # Verify child exists in pg_inherits
    row = db_session.execute(text(
        "SELECT COUNT(*) FROM pg_inherits "
        "WHERE inhparent = 'channel_snapshots'::regclass "
        "AND inhrelid::regclass::text = 'channel_snapshots_2027_01'"
    )).scalar()
    assert row == 1


@pytest.mark.usefixtures("_migrate_schema")
def test_drop_old_raw_nulls_raw_column(db_session):
    """Rows older than cutoff should have raw set to NULL."""
    from src.models import Channel, ChannelSnapshot

    # Seed a channel
    db_session.add(Channel(channel_id="UCx", name="X", source="seed", tier=1))
    db_session.flush()

    # Insert a snapshot in the current month (partition already exists)
    today_date = date.today()
    old_date = date(today_date.year, today_date.month, 1)
    # Insert an OLD snapshot (>90 days ago)
    # Use the January 2026 partition from the initial migration
    # Actually: the initial migration seeded current + next 2 months
    # For this test, insert in the current month and verify cleanup respects cutoff
    db_session.add(ChannelSnapshot(
        channel_id="UCx",
        snapshot_date=today_date,
        subscribers=100,
        total_views=1000,
        video_count=10,
        raw={"big": "payload"},
    ))
    db_session.flush()

    # Cutoff is 1 day ago — nothing should be nulled (row is today)
    nulled = drop_old_raw(db_session, older_than_days=1)
    db_session.commit()
    assert nulled == 0

    # Cutoff is -100 days (future cutoff = drop everything) — row should be nulled
    nulled = drop_old_raw(db_session, older_than_days=-100)
    db_session.commit()
    assert nulled >= 1
```

Note: this test needs a migrated schema (partitioned tables). Add a fixture `_migrate_schema` in `tests/test_partitions.py`:

```python
@pytest.fixture
def _migrate_schema(database_url):
    """Run the real Alembic migration so partitioned tables exist."""
    import os
    from alembic import command
    from alembic.config import Config

    os.chdir(os.path.dirname(os.path.abspath(__file__)) + "/..")
    alembic_cfg = Config("alembic.ini")
    alembic_cfg.set_main_option("sqlalchemy.url", database_url)
    alembic_cfg.set_main_option("script_location", "alembic")

    command.upgrade(alembic_cfg, "head")
    yield
    command.downgrade(alembic_cfg, "base")
```

- [ ] **Step 2: Run — expect FAIL**

- [ ] **Step 3: Create `backend/src/partitions.py`**

```python
"""Monthly partition management + raw JSONB cleanup.

ensure_monthly_partitions(for_month) creates monthly partition children
for channel_snapshots, video_snapshots, and trending_snapshots for the
given month, skipping any that already exist.

drop_old_raw(older_than_days) sets the `raw` JSONB column to NULL for
channel_snapshots and trending_snapshots rows older than the cutoff,
reclaiming disk space while preserving the numeric time series.
"""
from __future__ import annotations

from datetime import date, timedelta

import structlog
from sqlalchemy import text
from sqlalchemy.orm import Session

log = structlog.get_logger(__name__)

PARTITIONED_PARENTS = [
    "channel_snapshots",
    "video_snapshots",
    "trending_snapshots",
]


def ensure_monthly_partitions(
    session: Session,
    for_month: date,
) -> int:
    """Create partitions for the given month (date's year+month) if missing.

    Returns the number of partitions actually created (0-3 per call).
    """
    # Normalize to the first of the month
    month_start = date(for_month.year, for_month.month, 1)
    if month_start.month == 12:
        next_month = date(month_start.year + 1, 1, 1)
    else:
        next_month = date(month_start.year, month_start.month + 1, 1)

    month_suffix = month_start.strftime("%Y_%m")
    created = 0

    for parent in PARTITIONED_PARENTS:
        partition_name = f"{parent}_{month_suffix}"
        # Check if it already exists
        exists = session.execute(text(
            "SELECT 1 FROM pg_class c "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE c.relname = :name AND n.nspname = 'public'"
        ), {"name": partition_name}).first()

        if exists:
            continue

        session.execute(text(
            f"CREATE TABLE {partition_name} PARTITION OF {parent} "
            f"FOR VALUES FROM (:from_date) TO (:to_date)"
        ), {"from_date": month_start, "to_date": next_month})
        log.info("partition_created", parent=parent, child=partition_name)
        created += 1

    return created


def drop_old_raw(session: Session, older_than_days: int = 90) -> int:
    """Null out raw JSONB columns on snapshot rows older than the cutoff.

    Returns the total number of rows affected across channel_snapshots
    and trending_snapshots.
    """
    cutoff = date.today() - timedelta(days=older_than_days)
    total = 0

    result = session.execute(text(
        "UPDATE channel_snapshots SET raw = NULL "
        "WHERE snapshot_date < :cutoff AND raw IS NOT NULL"
    ), {"cutoff": cutoff})
    total += result.rowcount or 0

    result = session.execute(text(
        "UPDATE trending_snapshots SET raw = NULL "
        "WHERE snapshot_date < :cutoff AND raw IS NOT NULL"
    ), {"cutoff": cutoff})
    total += result.rowcount or 0

    return total
```

- [ ] **Step 4: Run — expect PASS**

- [ ] **Step 5: Commit**

```bash
git add backend/src/partitions.py backend/tests/test_partitions.py
git commit -m "feat(backend): add monthly partition management and raw cleanup"
```

---

## Task 4: scheduler.py + main.py wiring

**Files:** `backend/src/scheduler.py`, `backend/src/main.py`, `backend/tests/test_scheduler.py`

- [ ] **Step 1: Create `backend/tests/test_scheduler.py`**

```python
"""Tests for APScheduler wiring."""
from src.scheduler import build_scheduler, JOB_IDS


def test_build_scheduler_creates_all_expected_jobs():
    sched = build_scheduler()
    job_ids = {job.id for job in sched.get_jobs()}
    assert job_ids == JOB_IDS
    # Must be stopped state — caller starts it
    assert not sched.running
    sched.shutdown(wait=False)


def test_job_ids_is_stable():
    # Don't accidentally rename jobs; it breaks misfire tracking
    assert "tier1_daily" in JOB_IDS
    assert "trending_daily" in JOB_IDS
    assert "partitions_monthly" in JOB_IDS
    assert "raw_cleanup_monthly" in JOB_IDS
```

- [ ] **Step 2: Run — expect FAIL**

- [ ] **Step 3: Create `backend/src/scheduler.py`**

```python
"""APScheduler job definitions.

All collection jobs live here. The scheduler is constructed by
`build_scheduler()` and started inside the FastAPI lifespan in main.py.
Jobs are scoped to single functions that create their own SQLAlchemy
session from SessionLocal — they don't share a session with the FastAPI
request layer.
"""
from __future__ import annotations

from datetime import UTC, date, datetime

import structlog
from apscheduler.schedulers.background import BackgroundScheduler

log = structlog.get_logger(__name__)

JOB_IDS = {
    "tier1_daily",
    "tier2_rolling",
    "tier3_rolling",
    "trending_daily",
    "videos_tier1_daily",
    "deltas_daily",
    "tiers_weekly",
    "partitions_monthly",
    "raw_cleanup_monthly",
}


def _run_tier_collection(tier: int) -> None:
    """Run the collector for a given tier. Called by scheduled jobs."""
    import asyncio

    from src.api_keys import ApiKeyPool
    from src.collector import run_collection
    from src.db import SessionLocal
    from src.youtube import YoutubeClient

    async def _go():
        pool = ApiKeyPool.from_env()
        session = SessionLocal()
        try:
            async with YoutubeClient(pool=pool, session=session) as client:
                await run_collection(
                    youtube_client=client,
                    session=session,
                    snapshot_date=datetime.now(UTC).date(),
                    tier=tier,
                )
            session.commit()
        except Exception as exc:
            session.rollback()
            log.error("scheduled_tier_collection_failed", tier=tier, error=str(exc))
        finally:
            session.close()

    try:
        asyncio.run(_go())
    except Exception as exc:
        log.error("scheduled_tier_collection_runner_failed", tier=tier, error=str(exc))


def _run_trending() -> None:
    import asyncio

    from src.api_keys import ApiKeyPool
    from src.db import SessionLocal
    from src.trending import collect_trending
    from src.youtube import YoutubeClient

    async def _go():
        pool = ApiKeyPool.from_env()
        session = SessionLocal()
        try:
            async with YoutubeClient(pool=pool, session=session) as client:
                await collect_trending(
                    session=session,
                    youtube_client=client,
                    snapshot_date=datetime.now(UTC).date(),
                )
            session.commit()
        except Exception as exc:
            session.rollback()
            log.error("scheduled_trending_failed", error=str(exc))
        finally:
            session.close()

    try:
        asyncio.run(_go())
    except Exception as exc:
        log.error("scheduled_trending_runner_failed", error=str(exc))


def _run_videos_tier1() -> None:
    import asyncio

    from sqlalchemy import select

    from src.api_keys import ApiKeyPool
    from src.db import SessionLocal
    from src.models import Channel
    from src.videos import ingest_videos_for_channels
    from src.youtube import YoutubeClient

    async def _go():
        pool = ApiKeyPool.from_env()
        session = SessionLocal()
        try:
            channel_ids = list(session.execute(
                select(Channel.channel_id).where(Channel.tier == 1)
            ).scalars().all())
            async with YoutubeClient(pool=pool, session=session) as client:
                await ingest_videos_for_channels(
                    session=session,
                    video_client=client,
                    channel_ids=channel_ids,
                    snapshot_date=datetime.now(UTC).date(),
                )
            session.commit()
        except Exception as exc:
            session.rollback()
            log.error("scheduled_videos_tier1_failed", error=str(exc))
        finally:
            session.close()

    try:
        asyncio.run(_go())
    except Exception as exc:
        log.error("scheduled_videos_tier1_runner_failed", error=str(exc))


def _run_partitions() -> None:
    from dateutil.relativedelta import relativedelta  # type: ignore

    from src.db import SessionLocal
    from src.partitions import ensure_monthly_partitions

    session = SessionLocal()
    try:
        today = date.today()
        # Create partitions for current, next, and next-next month
        for offset in range(0, 3):
            target = today + relativedelta(months=offset)
            ensure_monthly_partitions(session, for_month=target)
        session.commit()
    except Exception as exc:
        session.rollback()
        log.error("scheduled_partitions_failed", error=str(exc))
    finally:
        session.close()


def _run_raw_cleanup() -> None:
    from src.db import SessionLocal
    from src.partitions import drop_old_raw

    session = SessionLocal()
    try:
        nulled = drop_old_raw(session, older_than_days=90)
        session.commit()
        log.info("scheduled_raw_cleanup_complete", rows_nulled=nulled)
    except Exception as exc:
        session.rollback()
        log.error("scheduled_raw_cleanup_failed", error=str(exc))
    finally:
        session.close()


def build_scheduler() -> BackgroundScheduler:
    """Construct the APScheduler BackgroundScheduler with all jobs.

    The caller is responsible for calling .start() and .shutdown().
    Jobs are defined but the scheduler is returned in a stopped state.
    """
    sched = BackgroundScheduler(timezone="Asia/Kolkata")

    # Tier 1: daily at 08:00 IST
    sched.add_job(
        _run_tier_collection, "cron", args=[1],
        hour=8, minute=0, id="tier1_daily",
        misfire_grace_time=3600,
    )

    # Tier 2: daily at 09:00 IST — process all tier 2 channels (rolling strategy
    # can be refined later; for now daily is simplest)
    sched.add_job(
        _run_tier_collection, "cron", args=[2],
        hour=9, minute=0, id="tier2_rolling",
        misfire_grace_time=3600,
    )

    # Tier 3: daily at 10:00 IST
    sched.add_job(
        _run_tier_collection, "cron", args=[3],
        hour=10, minute=0, id="tier3_rolling",
        misfire_grace_time=3600,
    )

    # Videos for tier 1: daily at 08:30 IST (after tier 1 channel snapshots)
    sched.add_job(
        _run_videos_tier1, "cron",
        hour=8, minute=30, id="videos_tier1_daily",
        misfire_grace_time=3600,
    )

    # Trending: daily at 11:00 IST
    sched.add_job(
        _run_trending, "cron",
        hour=11, minute=0, id="trending_daily",
        misfire_grace_time=3600,
    )

    # Deltas: computed as part of run_collection — placeholder noop job here
    # kept so the job_id exists for monitoring consistency
    sched.add_job(
        lambda: log.info("deltas_daily_noop"), "cron",
        hour=12, minute=30, id="deltas_daily",
    )

    # Weekly tier recompute (Sundays at 13:00 IST) — also already done per
    # collection run in run_collection; this is a backstop
    sched.add_job(
        lambda: log.info("tiers_weekly_noop"), "cron",
        day_of_week="sun", hour=13, id="tiers_weekly",
    )

    # Partitions: monthly on the 1st at 01:00 IST
    sched.add_job(
        _run_partitions, "cron",
        day=1, hour=1, id="partitions_monthly",
    )

    # Raw cleanup: monthly on the 2nd at 01:00 IST
    sched.add_job(
        _run_raw_cleanup, "cron",
        day=2, hour=1, id="raw_cleanup_monthly",
    )

    return sched
```

- [ ] **Step 4: Add `python-dateutil` to requirements.txt**

Append to `backend/requirements.txt`:
```
python-dateutil==2.9.0
```

Install:
```bash
pip install python-dateutil==2.9.0
```

- [ ] **Step 5: Wire scheduler into main.py lifespan**

Edit `backend/src/main.py`. Find the existing `lifespan` async function. Update it:

```python
@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging(settings.log_level)
    log.info("backend_starting", frontend_url=settings.frontend_url)
    run_startup_seed()

    # Start the scheduler
    from src.scheduler import build_scheduler
    scheduler = build_scheduler()
    scheduler.start()
    app.state.scheduler = scheduler
    log.info("scheduler_started", jobs=[j.id for j in scheduler.get_jobs()])

    yield

    log.info("backend_stopping")
    if hasattr(app.state, "scheduler"):
        app.state.scheduler.shutdown(wait=False)
```

- [ ] **Step 6: Run tests**

```bash
python -m pytest tests/test_scheduler.py -v
python -m pytest tests/ 2>&1 | tail -3
ruff check src tests
```

Expected: ~125 passing, ruff clean. If the `test_scheduler` fixture fails because of the lifespan trying to connect to a real DB, it may need to be adjusted.

- [ ] **Step 7: Commit**

```bash
git add backend/requirements.txt backend/src/scheduler.py backend/src/main.py backend/tests/test_scheduler.py
git commit -m "feat(backend): add APScheduler wiring with all collection jobs"
```

---

## Task 5: Videos CLI

**Files:** `backend/src/videos.py` (append CLI)

- [ ] **Step 1: Append CLI to `backend/src/videos.py`**

```python


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


import argparse
import asyncio
import sys
from datetime import UTC


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m src.videos",
        description="Ingest recent videos for channels.",
    )
    parser.add_argument(
        "--tier", type=int, choices=[1, 2, 3], default=1,
        help="Only ingest videos for channels in this tier (default: 1)",
    )
    parser.add_argument(
        "--limit", type=int, default=None,
        help="Max channels to process",
    )
    parser.add_argument(
        "--snapshot-date",
        type=lambda s: date.fromisoformat(s),
        default=None,
    )
    return parser.parse_args(argv)


async def _main_async(argv: list[str] | None = None) -> int:
    from sqlalchemy import select

    from src.api_keys import ApiKeyPool
    from src.db import SessionLocal
    from src.logging_config import configure_logging
    from src.models import Channel
    from src.youtube import YoutubeClient

    configure_logging("INFO")
    args = _parse_args(argv if argv is not None else sys.argv[1:])
    snapshot_date = args.snapshot_date or datetime.now(UTC).date()

    session = SessionLocal()
    try:
        stmt = select(Channel.channel_id).where(Channel.tier == args.tier)
        if args.limit is not None:
            stmt = stmt.limit(args.limit)
        channel_ids = list(session.execute(stmt).scalars().all())

        pool = ApiKeyPool.from_env()
        async with YoutubeClient(pool=pool, session=session) as client:
            summary = await ingest_videos_for_channels(
                session=session,
                video_client=client,
                channel_ids=channel_ids,
                snapshot_date=snapshot_date,
            )
        session.commit()
        log.info("video_ingest_complete", **summary)
        return 0
    except Exception as exc:
        session.rollback()
        log.error("video_ingest_failed", error=str(exc))
        return 1
    finally:
        session.close()


def main() -> int:
    return asyncio.run(_main_async())


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 2: Add arg-parse test to test_cli_plan4.py OR create test_videos_cli.py**

```python
# Append to test_cli_plan4.py:

from src.videos import _parse_args as videos_parse


def test_videos_parse_defaults():
    args = videos_parse([])
    assert args.tier == 1
    assert args.limit is None


def test_videos_parse_tier_limit():
    args = videos_parse(["--tier", "2", "--limit", "5"])
    assert args.tier == 2
    assert args.limit == 5
```

- [ ] **Step 3: Run + commit**

```bash
python -m pytest tests/ 2>&1 | tail -3
ruff check src tests
git add backend/src/videos.py backend/tests/test_cli_plan4.py
git commit -m "feat(backend): add videos CLI entry point"
```

---

## Task 6: Verification + real video smoke test

- [ ] **Step 1: Full suite**

```bash
python -m pytest tests/ 2>&1 | tail -5
ruff check src tests
```

- [ ] **Step 2: Dry-run CLIs**

```bash
python -m src.videos --help
```

- [ ] **Step 3: Real smoke test — ingest videos for 5 tier-1 channels**

```bash
cd /Users/varunmehta/Dev/india-youtube-analytics
docker compose up --build -d
sleep 15

docker compose exec -T backend python -m src.videos --tier 1 --limit 5 --snapshot-date 2026-04-10 2>&1 | tail -15

docker compose exec -T postgres psql -U ytindia -d ytindia -c "SELECT COUNT(*) FROM videos;"
docker compose exec -T postgres psql -U ytindia -d ytindia -c "SELECT v.title, vs.views, vs.likes FROM videos v JOIN video_snapshots vs USING (video_id) ORDER BY vs.views DESC LIMIT 10;"

docker compose down
```

Expected: ~250 videos (5 channels × 50 uploads), ranked by views.

---

## Plan 05 Complete

~125 tests passing. Scheduler running inside FastAPI. Videos ingested for Tier 1. Monthly partition management + raw cleanup both wired.

**Next:** Plan 6 — API Endpoints (`/api/overview`, `/api/topics`, `/api/brands`, `/api/channels`, `/api/trending`, `/api/trends`, `/api/runs`, `/api/tags`).

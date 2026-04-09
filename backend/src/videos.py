"""Video ingest pipeline.

For each channel, derives the uploads playlist ID (UC -> UU prefix),
fetches recent video IDs, batch-calls videos.list for details, upserts
videos + video_snapshots.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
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
    """Return the uploads playlist ID for a channel (UC -> UU prefix)."""
    if channel_id.startswith("UC"):
        return "UU" + channel_id[2:]
    return channel_id


async def ingest_videos_for_channels(
    *,
    session: Session,
    video_client: VideoClientProtocol,
    channel_ids: list[str],
    snapshot_date: date,
    uploads_per_channel: int = DEFAULT_UPLOADS_PER_CHANNEL,
) -> dict:
    """Fetch recent videos for each channel and upsert rows."""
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

        video_rows = []
        for v in videos:
            try:
                pub = datetime.fromisoformat(v.published_at.replace("Z", "+00:00"))
            except (ValueError, AttributeError):
                pub = datetime.now(UTC)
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


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m src.videos",
        description="Ingest recent videos for channels.",
    )
    parser.add_argument(
        "--tier", type=int, choices=[1, 2, 3], default=1,
    )
    parser.add_argument("--limit", type=int, default=None)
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

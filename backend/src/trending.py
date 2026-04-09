"""Trending video collector.

Iterates the 11 Indian video categories and calls
videos.list?chart=mostPopular&regionCode=IN for each, upserting rows
into trending_snapshots.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Protocol

import structlog
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from src.models import TrendingSnapshot
from src.youtube import TrendingVideoData

log = structlog.get_logger(__name__)

INDIAN_TRENDING_CATEGORIES: list[str] = [
    "1", "2", "10", "15", "17", "20", "22", "23", "24", "25", "28",
]


class TrendingClientProtocol(Protocol):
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
    """Fetch trending videos across all 11 Indian categories and upsert."""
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


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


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

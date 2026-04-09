"""Channel snapshot collection orchestration.

Loads channels from the database, calls YoutubeClient in batches,
upserts channel_snapshots rows, updates each channel's last_collected_at,
computes daily deltas, reassigns tier membership, and logs the run.

The collector accepts a YoutubeClient instance as a parameter so tests
can inject a fake client without monkey-patching.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from src.deltas import SnapshotLite, compute_daily_deltas
from src.models import Channel, ChannelSnapshot, CollectionRun, DailyDelta
from src.tiers import assign_tier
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

    Returns the number of channels processed.
    """
    if not channel_ids:
        return 0

    data = await youtube_client.channels_list(
        channel_ids, today=snapshot_date
    )
    if not data:
        return 0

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

    now = datetime.now(UTC)
    collected_ids = [d.channel_id for d in data]
    session.execute(
        Channel.__table__.update()
        .where(Channel.channel_id.in_(collected_ids))
        .values(last_collected_at=now)
    )

    return len(data)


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
        started_at=datetime.now(UTC),
        status="running",
        tier=tier,
        quota_used=0,
        step_results={},
    )
    session.add(run)
    session.flush()

    try:
        stmt = select(Channel.channel_id)
        if tier is not None:
            stmt = stmt.where(Channel.tier == tier)
        channel_ids = list(session.execute(stmt).scalars().all())

        processed = await collect_channel_snapshots(
            channel_ids=channel_ids,
            youtube_client=youtube_client,
            session=session,
            snapshot_date=snapshot_date,
        )

        yesterday = snapshot_date - timedelta(days=1)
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
            dstmt = pg_insert(DailyDelta).values(delta_rows)
            dstmt = dstmt.on_conflict_do_update(
                index_elements=["channel_id", "delta_date"],
                set_={
                    "view_delta": dstmt.excluded.view_delta,
                    "subs_delta": dstmt.excluded.subs_delta,
                },
            )
            session.execute(dstmt)

        for cid, subs, _tv in t_rows:
            new_tier = assign_tier(subs)
            session.execute(
                Channel.__table__.update()
                .where(Channel.channel_id == cid)
                .values(tier=new_tier)
            )

        run.status = "success"
        run.finished_at = datetime.now(UTC)
        run.step_results = {
            "channels_processed": processed,
            "deltas_written": len(delta_results),
        }
    except Exception as exc:
        run.status = "failed"
        run.finished_at = datetime.now(UTC)
        run.error = str(exc)
        raise
    finally:
        try:
            session.flush()
        except Exception:
            pass

    return run


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------


def _parse_args(argv: list[str]) -> argparse.Namespace:
    """Parse CLI args for `python -m src.collector`."""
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
    import structlog

    from src.api_keys import ApiKeyPool
    from src.db import SessionLocal
    from src.logging_config import configure_logging
    from src.youtube import YoutubeClient

    configure_logging("INFO")
    log = structlog.get_logger(__name__)

    args = _parse_args(argv if argv is not None else sys.argv[1:])
    snapshot_date = args.snapshot_date or datetime.now(UTC).date()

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
    return asyncio.run(_main_async())


if __name__ == "__main__":
    sys.exit(main())

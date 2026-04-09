"""APScheduler job definitions."""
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
    from dateutil.relativedelta import relativedelta

    from src.db import SessionLocal
    from src.partitions import ensure_monthly_partitions

    session = SessionLocal()
    try:
        today = date.today()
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

    Returned in stopped state. Caller must call .start() and .shutdown().
    """
    sched = BackgroundScheduler(timezone="Asia/Kolkata")

    sched.add_job(
        _run_tier_collection, "cron", args=[1],
        hour=8, minute=0, id="tier1_daily",
        misfire_grace_time=3600,
    )
    sched.add_job(
        _run_tier_collection, "cron", args=[2],
        hour=9, minute=0, id="tier2_rolling",
        misfire_grace_time=3600,
    )
    sched.add_job(
        _run_tier_collection, "cron", args=[3],
        hour=10, minute=0, id="tier3_rolling",
        misfire_grace_time=3600,
    )
    sched.add_job(
        _run_videos_tier1, "cron",
        hour=8, minute=30, id="videos_tier1_daily",
        misfire_grace_time=3600,
    )
    sched.add_job(
        _run_trending, "cron",
        hour=11, minute=0, id="trending_daily",
        misfire_grace_time=3600,
    )
    sched.add_job(
        lambda: log.info("deltas_daily_noop"), "cron",
        hour=12, minute=30, id="deltas_daily",
    )
    sched.add_job(
        lambda: log.info("tiers_weekly_noop"), "cron",
        day_of_week="sun", hour=13, id="tiers_weekly",
    )
    sched.add_job(
        _run_partitions, "cron",
        day=1, hour=1, id="partitions_monthly",
    )
    sched.add_job(
        _run_raw_cleanup, "cron",
        day=2, hour=1, id="raw_cleanup_monthly",
    )

    return sched

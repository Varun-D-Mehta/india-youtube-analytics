"""Channel discovery and bulk import.

Two pipelines:

  1. import_socialblade_csvs: reads backend/data/socialblade/*.csv, dedupes
     by youtube_channel_id, and inserts pending rows into discovery_backlog.

  2. enrich_backlog: picks pending rows, calls YoutubeClient.channels_list,
     promotes valid channels into `channels`, marks backlog row enriched/invalid.
"""
from __future__ import annotations

import csv
from datetime import UTC, date, datetime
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
    now = datetime.now(UTC)

    for cid in pending_ids:
        d = data_by_id.get(cid)
        if d is None:
            session.execute(
                DiscoveryBacklog.__table__.update()
                .where(DiscoveryBacklog.channel_id == cid)
                .values(status="invalid")
            )
            invalid += 1
            continue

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
        chan_stmt = (
            pg_insert(Channel)
            .values(channel_row)
            .on_conflict_do_nothing(index_elements=["channel_id"])
        )
        session.execute(chan_stmt)

        snap_row = {
            "channel_id": d.channel_id,
            "snapshot_date": snapshot_date,
            "subscribers": d.subscribers,
            "total_views": d.total_views,
            "video_count": d.video_count,
            "raw": d.raw,
        }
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

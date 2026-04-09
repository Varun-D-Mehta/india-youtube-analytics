"""Monthly partition management + raw JSONB cleanup."""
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
    """Create partitions for the given month if missing. Returns count created."""
    month_start = date(for_month.year, for_month.month, 1)
    if month_start.month == 12:
        next_month = date(month_start.year + 1, 1, 1)
    else:
        next_month = date(month_start.year, month_start.month + 1, 1)

    month_suffix = month_start.strftime("%Y_%m")
    created = 0

    for parent in PARTITIONED_PARENTS:
        partition_name = f"{parent}_{month_suffix}"
        exists = session.execute(text(
            "SELECT 1 FROM pg_class c "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE c.relname = :name AND n.nspname = 'public'"
        ), {"name": partition_name}).first()

        if exists:
            continue

        session.execute(text(
            f"CREATE TABLE {partition_name} PARTITION OF {parent} "
            f"FOR VALUES FROM ('{month_start}') TO ('{next_month}')"
        ))
        log.info("partition_created", parent=parent, child=partition_name)
        created += 1

    return created


def drop_old_raw(session: Session, older_than_days: int = 90) -> int:
    """Null out raw JSONB on snapshot rows older than cutoff."""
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

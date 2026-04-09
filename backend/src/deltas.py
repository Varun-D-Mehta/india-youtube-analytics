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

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

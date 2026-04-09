"""Channel snapshot collection orchestration.

Loads channels from the database, calls YoutubeClient in batches,
upserts channel_snapshots rows, updates each channel's last_collected_at,
computes daily deltas, reassigns tier membership, and logs the run.

The collector accepts a YoutubeClient instance as a parameter so tests
can inject a fake client without monkey-patching.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Protocol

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

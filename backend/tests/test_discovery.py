"""Tests for the discovery backlog + Social Blade CSV importer."""
import csv
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import select

from src.collector import FakeYoutubeClient
from src.db import Base
from src.discovery import (
    enrich_backlog,
    import_socialblade_csvs,
)
from src.models import Channel, DiscoveryBacklog
from src.youtube import ChannelData


@pytest.fixture(autouse=True)
def _create_schema(engine):
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


def _write_csv(path: Path, rows: list[dict]) -> None:
    fieldnames = [
        "category", "display_name", "social_blade_url",
        "subscribers", "total_views", "video_count",
        "youtube_channel_id", "extracted_at",
    ]
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def test_import_socialblade_csvs_stages_rows(db_session, tmp_path: Path):
    _write_csv(tmp_path / "top_by_subs.csv", [
        {
            "category": "entertainment",
            "display_name": "T-Series",
            "social_blade_url": "https://socialblade.com/youtube/handle/tseries",
            "subscribers": "311000000",
            "total_views": "336000000000",
            "video_count": "26000",
            "youtube_channel_id": "UCq-Fj5jknLsUf-MWSy4_brA",
            "extracted_at": "2026-04-09",
        },
        {
            "category": "entertainment",
            "display_name": "SET India",
            "social_blade_url": "https://socialblade.com/youtube/handle/setindia",
            "subscribers": "189000000",
            "total_views": "187000000000",
            "video_count": "168000",
            "youtube_channel_id": "UCpEhnqL0y41EpW2TvWAHD7Q",
            "extracted_at": "2026-04-09",
        },
    ])

    inserted = import_socialblade_csvs(db_session, tmp_path)
    db_session.flush()

    assert inserted == 2
    rows = db_session.execute(select(DiscoveryBacklog)).scalars().all()
    assert len(rows) == 2
    assert {r.channel_id for r in rows} == {
        "UCq-Fj5jknLsUf-MWSy4_brA",
        "UCpEhnqL0y41EpW2TvWAHD7Q",
    }
    assert all(r.source == "socialblade" for r in rows)
    assert all(r.status == "pending" for r in rows)


def test_import_socialblade_csvs_is_idempotent(db_session, tmp_path: Path):
    _write_csv(tmp_path / "top.csv", [
        {
            "category": "entertainment",
            "display_name": "T-Series",
            "social_blade_url": "https://x",
            "subscribers": "1",
            "total_views": "1",
            "video_count": "1",
            "youtube_channel_id": "UCq-Fj5jknLsUf-MWSy4_brA",
            "extracted_at": "2026-04-09",
        },
    ])

    import_socialblade_csvs(db_session, tmp_path)
    db_session.flush()
    second = import_socialblade_csvs(db_session, tmp_path)
    db_session.flush()

    assert second == 0
    rows = db_session.execute(select(DiscoveryBacklog)).scalars().all()
    assert len(rows) == 1


def test_import_socialblade_csvs_skips_empty_or_invalid_ids(
    db_session, tmp_path: Path
):
    _write_csv(tmp_path / "mixed.csv", [
        {
            "category": "entertainment",
            "display_name": "Valid",
            "social_blade_url": "https://x",
            "subscribers": "1",
            "total_views": "1",
            "video_count": "1",
            "youtube_channel_id": "UCvalidxxxxxxxxxxxxxxxx",
            "extracted_at": "2026-04-09",
        },
        {
            "category": "entertainment",
            "display_name": "Invalid empty",
            "social_blade_url": "https://x",
            "subscribers": "1",
            "total_views": "1",
            "video_count": "1",
            "youtube_channel_id": "",
            "extracted_at": "2026-04-09",
        },
        {
            "category": "entertainment",
            "display_name": "Invalid prefix",
            "social_blade_url": "https://x",
            "subscribers": "1",
            "total_views": "1",
            "video_count": "1",
            "youtube_channel_id": "NOTUCprefixed",
            "extracted_at": "2026-04-09",
        },
    ])

    inserted = import_socialblade_csvs(db_session, tmp_path)
    db_session.flush()

    assert inserted == 1
    rows = db_session.execute(select(DiscoveryBacklog)).scalars().all()
    assert len(rows) == 1
    assert rows[0].channel_id == "UCvalidxxxxxxxxxxxxxxxx"


@pytest.mark.asyncio
async def test_enrich_backlog_promotes_pending_to_channels(db_session):
    db_session.add(DiscoveryBacklog(
        channel_id="UCnew1", source="socialblade",
        display_name_hint="New Channel 1",
    ))
    db_session.add(DiscoveryBacklog(
        channel_id="UCnew2", source="socialblade",
        display_name_hint="New Channel 2",
    ))
    db_session.flush()

    fake = FakeYoutubeClient({
        "UCnew1": ChannelData(
            channel_id="UCnew1", name="New Channel 1 Real Name",
            description="desc", custom_url=None, country="IN",
            subscribers=500_000, total_views=10_000_000, video_count=100,
            topic_categories=[], raw={"id": "UCnew1"},
        ),
        "UCnew2": ChannelData(
            channel_id="UCnew2", name="New Channel 2 Real Name",
            description=None, custom_url=None, country="IN",
            subscribers=100_000, total_views=1_000_000, video_count=50,
            topic_categories=[], raw={"id": "UCnew2"},
        ),
    })

    summary = await enrich_backlog(
        session=db_session,
        youtube_client=fake,
        snapshot_date=date(2026, 4, 10),
        limit=10,
    )
    db_session.flush()

    assert summary["enriched"] == 2
    assert summary["invalid"] == 0

    channels = db_session.execute(select(Channel)).scalars().all()
    assert {c.channel_id for c in channels} == {"UCnew1", "UCnew2"}
    backlog = db_session.execute(select(DiscoveryBacklog)).scalars().all()
    assert all(b.status == "enriched" for b in backlog)


@pytest.mark.asyncio
async def test_enrich_backlog_marks_missing_as_invalid(db_session):
    db_session.add(DiscoveryBacklog(
        channel_id="UCghost", source="socialblade",
    ))
    db_session.flush()

    fake = FakeYoutubeClient({})

    summary = await enrich_backlog(
        session=db_session,
        youtube_client=fake,
        snapshot_date=date(2026, 4, 10),
        limit=10,
    )
    db_session.flush()

    assert summary["enriched"] == 0
    assert summary["invalid"] == 1

    row = db_session.get(DiscoveryBacklog, "UCghost")
    assert row.status == "invalid"

    assert db_session.execute(select(Channel)).scalars().first() is None


@pytest.mark.asyncio
async def test_enrich_backlog_skips_already_enriched(db_session):
    db_session.add(DiscoveryBacklog(
        channel_id="UCdone", source="socialblade", status="enriched",
    ))
    db_session.flush()

    fake = FakeYoutubeClient({})
    summary = await enrich_backlog(
        session=db_session, youtube_client=fake,
        snapshot_date=date(2026, 4, 10), limit=10,
    )

    assert summary["enriched"] == 0
    assert summary["invalid"] == 0


@pytest.mark.asyncio
async def test_enrich_backlog_respects_limit(db_session):
    for i in range(5):
        db_session.add(DiscoveryBacklog(
            channel_id=f"UCpending{i}", source="socialblade",
        ))
    db_session.flush()

    fake = FakeYoutubeClient({
        f"UCpending{i}": ChannelData(
            channel_id=f"UCpending{i}", name=f"P{i}",
            description=None, custom_url=None, country="IN",
            subscribers=1, total_views=1, video_count=1,
            topic_categories=[], raw={"id": f"UCpending{i}"},
        )
        for i in range(5)
    })

    summary = await enrich_backlog(
        session=db_session, youtube_client=fake,
        snapshot_date=date(2026, 4, 10), limit=2,
    )
    db_session.flush()

    assert summary["enriched"] == 2
    pending = db_session.execute(
        select(DiscoveryBacklog).where(DiscoveryBacklog.status == "pending")
    ).scalars().all()
    assert len(pending) == 3

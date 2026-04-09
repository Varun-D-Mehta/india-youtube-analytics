"""Tests for the trending video collector."""
from datetime import date

import pytest
from sqlalchemy import select

from src.db import Base
from src.models import TrendingSnapshot
from src.trending import (
    INDIAN_TRENDING_CATEGORIES,
    FakeTrendingClient,
    collect_trending,
)
from src.youtube import TrendingVideoData


@pytest.fixture(autouse=True)
def _create_schema(engine):
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


def test_indian_trending_categories_hardcoded():
    assert len(INDIAN_TRENDING_CATEGORIES) == 11
    assert "10" in INDIAN_TRENDING_CATEGORIES
    assert "24" in INDIAN_TRENDING_CATEGORIES


@pytest.mark.asyncio
async def test_collect_trending_writes_rows_per_category(db_session):
    def make_video(cid, rank):
        return TrendingVideoData(
            video_id=f"vid_{cid}_{rank}",
            title=f"Video {rank} in {cid}",
            channel_id=f"UCch_{cid}",
            channel_title=f"Channel {cid}",
            category_id=cid,
            views=1000 * rank,
            likes=100 * rank,
            comments=10 * rank,
            raw={"id": f"vid_{cid}_{rank}"},
        )

    fake = FakeTrendingClient({
        cid: [make_video(cid, 1), make_video(cid, 2)]
        for cid in INDIAN_TRENDING_CATEGORIES
    })

    total = await collect_trending(
        session=db_session,
        youtube_client=fake,
        snapshot_date=date(2026, 4, 10),
    )
    db_session.flush()

    assert total == 22

    rows = db_session.execute(select(TrendingSnapshot)).scalars().all()
    assert len(rows) == 22
    music_rows = [r for r in rows if r.category_id == "10"]
    assert len(music_rows) == 2
    assert {r.rank for r in music_rows} == {1, 2}


@pytest.mark.asyncio
async def test_collect_trending_handles_empty_category(db_session):
    fake = FakeTrendingClient({cid: [] for cid in INDIAN_TRENDING_CATEGORIES})
    total = await collect_trending(
        session=db_session,
        youtube_client=fake,
        snapshot_date=date(2026, 4, 10),
    )
    assert total == 0


@pytest.mark.asyncio
async def test_collect_trending_isolates_category_errors(db_session):
    class PartialFake:
        async def videos_list_trending(
            self, *, category_id, today, region_code="IN", max_results=50,
        ):
            if category_id == "10":
                return [
                    TrendingVideoData(
                        video_id="vid_music_1",
                        title="Music 1",
                        channel_id="UCmusic",
                        channel_title="Music Channel",
                        category_id="10",
                        views=1000, likes=10, comments=1,
                        raw={},
                    )
                ]
            raise RuntimeError(f"API failed for category {category_id}")

    total = await collect_trending(
        session=db_session,
        youtube_client=PartialFake(),
        snapshot_date=date(2026, 4, 10),
    )
    assert total == 1

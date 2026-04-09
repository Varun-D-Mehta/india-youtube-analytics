"""Tests for Google Trends collector."""
from datetime import date

import pytest
from sqlalchemy import select

from src.db import Base
from src.gtrends import (
    FakeGoogleTrendsClient,
    KeywordInterest,
    collect_gtrends,
)
from src.models import TrendsSnapshot


@pytest.fixture(autouse=True)
def _create_schema(engine):
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


@pytest.mark.asyncio
async def test_collect_gtrends_writes_rows(db_session):
    fake = FakeGoogleTrendsClient({
        "T-Series": [
            KeywordInterest(week_start=date(2026, 3, 30), interest=78),
            KeywordInterest(week_start=date(2026, 4, 6), interest=82),
        ],
        "bollywood": [
            KeywordInterest(week_start=date(2026, 3, 30), interest=65),
            KeywordInterest(week_start=date(2026, 4, 6), interest=70),
        ],
    })

    total = await collect_gtrends(
        session=db_session,
        client=fake,
        keywords=["T-Series", "bollywood"],
    )
    db_session.flush()

    assert total == 4

    rows = db_session.execute(
        select(TrendsSnapshot).order_by(TrendsSnapshot.keyword, TrendsSnapshot.week_start)
    ).scalars().all()
    assert len(rows) == 4
    # Rows sorted by (keyword, week_start) alphabetically — "T-Series" > "bollywood" lexicographically
    # Actually: T-Series starts with uppercase T, bollywood starts with lowercase b
    # Python string order: 'T' (0x54) < 'b' (0x62), so T-Series comes first
    assert rows[0].keyword == "T-Series"
    assert rows[0].interest == 78
    assert rows[2].keyword == "bollywood"


@pytest.mark.asyncio
async def test_collect_gtrends_upserts_on_conflict(db_session):
    fake = FakeGoogleTrendsClient({
        "T-Series": [KeywordInterest(week_start=date(2026, 4, 6), interest=80)],
    })
    await collect_gtrends(
        session=db_session, client=fake, keywords=["T-Series"],
    )
    db_session.flush()

    fake2 = FakeGoogleTrendsClient({
        "T-Series": [KeywordInterest(week_start=date(2026, 4, 6), interest=85)],
    })
    await collect_gtrends(
        session=db_session, client=fake2, keywords=["T-Series"],
    )
    db_session.flush()

    rows = db_session.execute(select(TrendsSnapshot)).scalars().all()
    assert len(rows) == 1
    assert rows[0].interest == 85


@pytest.mark.asyncio
async def test_collect_gtrends_handles_empty_keyword_list(db_session):
    fake = FakeGoogleTrendsClient({})
    total = await collect_gtrends(
        session=db_session, client=fake, keywords=[],
    )
    assert total == 0


@pytest.mark.asyncio
async def test_collect_gtrends_isolates_keyword_errors(db_session):
    class PartialFake:
        async def interest_over_time_in(self, keyword):
            if keyword == "T-Series":
                return [KeywordInterest(week_start=date(2026, 4, 6), interest=75)]
            raise RuntimeError(f"pytrends failed for {keyword}")

    total = await collect_gtrends(
        session=db_session,
        client=PartialFake(),
        keywords=["T-Series", "brokenkw"],
    )
    assert total == 1

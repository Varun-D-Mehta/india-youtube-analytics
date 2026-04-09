"""Google Trends collector using pytrends.

pytrends is an unofficial Google Trends library with unpredictable rate
limits and failure modes. We wrap it behind a Protocol + Fake + Real
triple so tests never depend on network.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import date
from typing import Protocol

import structlog
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from src.models import TrendsSnapshot

log = structlog.get_logger(__name__)


@dataclass
class KeywordInterest:
    """One weekly interest data point for a keyword."""

    week_start: date
    interest: int  # 0-100


class GoogleTrendsClientProtocol(Protocol):
    async def interest_over_time_in(
        self, keyword: str
    ) -> list[KeywordInterest]: ...


@dataclass
class FakeGoogleTrendsClient:
    """In-memory fake for tests."""

    responses: dict[str, list[KeywordInterest]] = field(default_factory=dict)

    async def interest_over_time_in(
        self, keyword: str
    ) -> list[KeywordInterest]:
        return list(self.responses.get(keyword, []))


class PytrendsClient:
    """Real Google Trends client wrapping pytrends for India weekly data."""

    def __init__(
        self,
        *,
        hl: str = "en-IN",
        tz_offset: int = 330,
        geo: str = "IN",
        timeframe: str = "today 3-m",
    ) -> None:
        from pytrends.request import TrendReq

        self._req = TrendReq(hl=hl, tz=tz_offset)
        self.geo = geo
        self.timeframe = timeframe

    async def interest_over_time_in(
        self, keyword: str
    ) -> list[KeywordInterest]:
        """Run a synchronous pytrends call in a thread."""

        def _blocking() -> list[KeywordInterest]:
            self._req.build_payload(
                kw_list=[keyword], geo=self.geo, timeframe=self.timeframe,
            )
            df = self._req.interest_over_time()
            if df is None or df.empty:
                return []
            results: list[KeywordInterest] = []
            for idx, row in df.iterrows():
                interest = int(row.get(keyword) or 0)
                if hasattr(idx, "date"):
                    week_start = idx.date()
                else:
                    week_start = idx
                results.append(
                    KeywordInterest(week_start=week_start, interest=interest)
                )
            return results

        return await asyncio.to_thread(_blocking)


async def collect_gtrends(
    *,
    session: Session,
    client: GoogleTrendsClientProtocol,
    keywords: list[str],
) -> int:
    """Pull weekly interest for each keyword; upsert trends_snapshots.

    Per-keyword errors are logged and skipped; other keywords continue.
    Returns the total number of rows upserted.
    """
    total = 0

    for kw in keywords:
        try:
            points = await client.interest_over_time_in(kw)
        except Exception as exc:
            log.error("gtrends_keyword_failed", keyword=kw, error=str(exc))
            continue

        if not points:
            continue

        rows = [
            {
                "keyword": kw,
                "week_start": p.week_start,
                "interest": p.interest,
            }
            for p in points
        ]

        stmt = pg_insert(TrendsSnapshot).values(rows)
        stmt = stmt.on_conflict_do_update(
            index_elements=["keyword", "week_start"],
            set_={"interest": stmt.excluded.interest},
        )
        session.execute(stmt)
        total += len(rows)

    return total

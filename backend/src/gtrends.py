"""Google Trends collector using pytrends.

pytrends is an unofficial Google Trends library with unpredictable rate
limits and failure modes. We wrap it behind a Protocol + Fake + Real
triple so tests never depend on network.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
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


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m src.gtrends",
        description="Collect Google Trends weekly India interest for keywords.",
    )
    parser.add_argument(
        "--keyword",
        action="append",
        dest="keywords",
        default=[],
        help="Keyword to track. Repeatable: --keyword T-Series --keyword Zee",
    )
    return parser.parse_args(argv)


async def _main_async(argv: list[str] | None = None) -> int:
    from src.db import SessionLocal
    from src.logging_config import configure_logging

    configure_logging("INFO")
    args = _parse_args(argv if argv is not None else sys.argv[1:])

    if not args.keywords:
        log.error("no_keywords_provided")
        return 2

    session = SessionLocal()
    try:
        client = PytrendsClient()
        total = await collect_gtrends(
            session=session, client=client, keywords=args.keywords,
        )
        session.commit()
        log.info("gtrends_collection_complete", rows=total, keywords=args.keywords)
        return 0
    except Exception as exc:
        session.rollback()
        log.error("gtrends_collection_failed", error=str(exc))
        return 1
    finally:
        session.close()


def main() -> int:
    return asyncio.run(_main_async())


if __name__ == "__main__":
    sys.exit(main())

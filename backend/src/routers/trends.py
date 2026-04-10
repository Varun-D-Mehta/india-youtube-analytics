"""GET /api/trends — Google Trends time series for keywords."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.db import get_session
from src.models import TrendsSnapshot
from src.schemas import TrendsKeywordPoint, TrendsKeywordSeriesOut, TrendsListOut

router = APIRouter(prefix="/api", tags=["trends"])


@router.get("/trends", response_model=TrendsListOut)
def get_trends(
    session: Session = Depends(get_session),
    keyword: list[str] = Query(default_factory=list),
) -> TrendsListOut:
    if not keyword:
        keyword_rows = session.execute(
            select(TrendsSnapshot.keyword).distinct()
        ).scalars().all()
        keyword = list(keyword_rows)

    series = []
    for kw in keyword:
        points = session.execute(
            select(TrendsSnapshot.week_start, TrendsSnapshot.interest)
            .where(TrendsSnapshot.keyword == kw)
            .order_by(TrendsSnapshot.week_start)
        ).all()
        if not points:
            continue
        series.append(
            TrendsKeywordSeriesOut(
                keyword=kw,
                points=[
                    TrendsKeywordPoint(week_start=ws, interest=i)
                    for ws, i in points
                ],
            )
        )

    return TrendsListOut(series=series)

"""GET /api/trending — trending videos for a given date."""
from datetime import date as date_cls

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.db import get_session
from src.models import TrendingSnapshot
from src.schemas import TrendingListOut, TrendingVideoOut

router = APIRouter(prefix="/api", tags=["trending"])


@router.get("/trending", response_model=TrendingListOut)
def get_trending(
    session: Session = Depends(get_session),
    snapshot_date: date_cls | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
) -> TrendingListOut:
    if snapshot_date is None:
        latest = session.execute(
            select(func.max(TrendingSnapshot.snapshot_date))
        ).scalar_one_or_none()
        if latest is None:
            return TrendingListOut(snapshot_date=date_cls.today(), videos=[])
        snapshot_date = latest

    rows = session.execute(
        select(TrendingSnapshot)
        .where(TrendingSnapshot.snapshot_date == snapshot_date)
        .order_by(TrendingSnapshot.views.desc().nulls_last())
        .limit(limit)
    ).scalars().all()

    return TrendingListOut(
        snapshot_date=snapshot_date,
        videos=[
            TrendingVideoOut(
                video_id=r.video_id,
                title=r.title,
                channel_title=r.channel_title,
                category_id=r.category_id,
                views=r.views or 0,
                rank=r.rank,
            )
            for r in rows
        ],
    )

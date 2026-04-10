"""GET /api/brands — brand breakdowns."""
from datetime import date, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from src.db import get_session
from src.models import (
    Brand,
    Channel,
    ChannelBrand,
    ChannelSnapshot,
    DailyDelta,
)
from src.schemas import (
    BrandCardOut,
    BrandListOut,
    BrandMonthlySeries,
    BrandOut,
    MonthlyViewsPoint,
)

router = APIRouter(prefix="/api", tags=["brands"])


@router.get("/brands", response_model=BrandListOut)
def get_brands(session: Session = Depends(get_session)) -> BrandListOut:
    brand_rows = session.execute(
        select(
            Brand.brand_id,
            Brand.name,
            func.coalesce(func.sum(DailyDelta.view_delta), 0).label("views"),
        )
        .join(ChannelBrand, ChannelBrand.brand_id == Brand.brand_id)
        .join(DailyDelta, DailyDelta.channel_id == ChannelBrand.channel_id)
        .group_by(Brand.brand_id, Brand.name)
        .order_by(desc("views"))
    ).all()

    brands = [
        BrandOut(brand_id=bid, brand=name, total_views=int(v))
        for bid, name, v in brand_rows
    ]

    twelve_months_ago = date.today() - timedelta(days=365)
    series = []
    for bid, name, _ in brand_rows:
        month_rows = session.execute(
            select(
                func.date_trunc("month", DailyDelta.delta_date).label("month"),
                func.coalesce(func.sum(DailyDelta.view_delta), 0).label("views"),
            )
            .join(ChannelBrand, ChannelBrand.channel_id == DailyDelta.channel_id)
            .where(
                ChannelBrand.brand_id == bid,
                DailyDelta.delta_date >= twelve_months_ago,
            )
            .group_by("month")
            .order_by("month")
        ).all()

        series.append(
            BrandMonthlySeries(
                brand_id=bid,
                brand=name,
                monthly=[
                    MonthlyViewsPoint(
                        month=(m.date() if hasattr(m, "date") else m),
                        views=int(v),
                        viewers_est=int(int(v) * 0.7),
                    )
                    for m, v in month_rows
                ],
            )
        )

    cards = []
    for bid, name, _ in brand_rows:
        latest_snap_subquery = (
            select(
                ChannelSnapshot.channel_id,
                func.max(ChannelSnapshot.snapshot_date).label("max_date"),
            )
            .group_by(ChannelSnapshot.channel_id)
            .subquery()
        )
        agg_row = session.execute(
            select(
                func.count(Channel.channel_id.distinct()).label("channels"),
                func.coalesce(func.sum(ChannelSnapshot.subscribers), 0).label("subs"),
                func.coalesce(func.sum(ChannelSnapshot.total_views), 0).label("views"),
            )
            .select_from(ChannelBrand)
            .join(Channel, Channel.channel_id == ChannelBrand.channel_id)
            .join(
                latest_snap_subquery,
                latest_snap_subquery.c.channel_id == Channel.channel_id,
            )
            .join(
                ChannelSnapshot,
                (ChannelSnapshot.channel_id == latest_snap_subquery.c.channel_id)
                & (ChannelSnapshot.snapshot_date == latest_snap_subquery.c.max_date),
            )
            .where(ChannelBrand.brand_id == bid)
        ).one()

        cards.append(
            BrandCardOut(
                brand_id=bid,
                brand=name,
                total_subscribers=int(agg_row.subs or 0),
                total_views=int(agg_row.views or 0),
                channels_tracked=int(agg_row.channels or 0),
            )
        )

    return BrandListOut(brands=brands, series=series, cards=cards)

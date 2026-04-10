"""GET /api/overview — dashboard KPIs and summary charts."""
from datetime import date, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from src.db import get_session
from src.models import (
    Brand,
    ChannelBrand,
    ChannelTopic,
    DailyDelta,
    Topic,
    TrendingSnapshot,
)
from src.schemas import (
    BrandOut,
    KpiOverview,
    MonthlyViewsPoint,
    OverviewOut,
    TopicOut,
    TrendingVideoOut,
)

router = APIRouter(prefix="/api", tags=["overview"])


@router.get("/overview", response_model=OverviewOut)
def get_overview(session: Session = Depends(get_session)) -> OverviewOut:
    total_views = session.execute(
        select(func.coalesce(func.sum(DailyDelta.view_delta), 0))
    ).scalar_one()

    twelve_months_ago = date.today() - timedelta(days=365)
    monthly_rows = session.execute(
        select(
            func.date_trunc("month", DailyDelta.delta_date).label("month"),
            func.coalesce(func.sum(DailyDelta.view_delta), 0).label("views"),
        )
        .where(DailyDelta.delta_date >= twelve_months_ago)
        .group_by("month")
        .order_by("month")
    ).all()
    monthly = [
        MonthlyViewsPoint(
            month=(m.date() if hasattr(m, "date") else m),
            views=int(v),
            viewers_est=int(int(v) * 0.7),
        )
        for m, v in monthly_rows
    ]

    topic_rows = session.execute(
        select(
            Topic.topic_id,
            Topic.name,
            func.coalesce(func.sum(DailyDelta.view_delta), 0).label("views"),
        )
        .join(ChannelTopic, ChannelTopic.topic_id == Topic.topic_id)
        .join(DailyDelta, DailyDelta.channel_id == ChannelTopic.channel_id)
        .group_by(Topic.topic_id, Topic.name)
        .order_by(desc("views"))
    ).all()
    topic_total = sum(int(v) for _, _, v in topic_rows) or 1
    topic_share = [
        TopicOut(
            topic_id=tid,
            topic=name,
            total_views=int(v),
            share=int(v) / topic_total,
        )
        for tid, name, v in topic_rows
    ]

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
        .limit(8)
    ).all()
    top_brands = [
        BrandOut(brand_id=bid, brand=name, total_views=int(v))
        for bid, name, v in brand_rows
    ]

    peak_month = None
    if monthly:
        peak = max(monthly, key=lambda m: m.views)
        peak_month = peak.month

    latest_trending_date = session.execute(
        select(func.max(TrendingSnapshot.snapshot_date))
    ).scalar_one_or_none()

    trending_today: list[TrendingVideoOut] = []
    if latest_trending_date is not None:
        trending_rows = (
            session.execute(
                select(TrendingSnapshot)
                .where(TrendingSnapshot.snapshot_date == latest_trending_date)
                .order_by(TrendingSnapshot.views.desc().nulls_last())
                .limit(10)
            )
            .scalars()
            .all()
        )
        trending_today = [
            TrendingVideoOut(
                video_id=t.video_id,
                title=t.title,
                channel_title=t.channel_title,
                category_id=t.category_id,
                views=t.views or 0,
                rank=t.rank,
            )
            for t in trending_rows
        ]

    kpis = KpiOverview(
        total_views=int(total_views),
        unique_viewers_est=int(int(total_views) * 0.7),
        top_topic=topic_share[0].topic if topic_share else None,
        top_brand=top_brands[0].brand if top_brands else None,
        peak_month=peak_month,
    )

    return OverviewOut(
        kpis=kpis,
        monthly=monthly,
        topic_share=topic_share,
        top_brands=top_brands,
        trending_today=trending_today,
    )

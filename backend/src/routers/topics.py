"""GET /api/topics — topic breakdowns."""
from datetime import date, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from src.db import get_session
from src.models import ChannelTopic, DailyDelta, Topic
from src.schemas import (
    MonthlyViewsPoint,
    TopicListOut,
    TopicMonthlySeries,
    TopicOut,
)

router = APIRouter(prefix="/api", tags=["topics"])


@router.get("/topics", response_model=TopicListOut)
def get_topics(session: Session = Depends(get_session)) -> TopicListOut:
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
    total = sum(int(v) for _, _, v in topic_rows) or 1

    topics = [
        TopicOut(
            topic_id=tid,
            topic=name,
            total_views=int(v),
            share=int(v) / total,
        )
        for tid, name, v in topic_rows
    ]

    twelve_months_ago = date.today() - timedelta(days=365)
    series = []
    for tid, name, _ in topic_rows:
        month_rows = session.execute(
            select(
                func.date_trunc("month", DailyDelta.delta_date).label("month"),
                func.coalesce(func.sum(DailyDelta.view_delta), 0).label("views"),
            )
            .join(ChannelTopic, ChannelTopic.channel_id == DailyDelta.channel_id)
            .where(
                ChannelTopic.topic_id == tid,
                DailyDelta.delta_date >= twelve_months_ago,
            )
            .group_by("month")
            .order_by("month")
        ).all()

        series.append(
            TopicMonthlySeries(
                topic_id=tid,
                topic=name,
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

    return TopicListOut(topics=topics, series=series)

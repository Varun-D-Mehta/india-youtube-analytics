"""GET /api/channels and GET /api/channel/{id} — channel list and detail."""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from src.db import get_session
from src.models import (
    Brand,
    Channel,
    ChannelBrand,
    ChannelLanguage,
    ChannelSnapshot,
    ChannelTopic,
    Language,
    Topic,
    Video,
    VideoSnapshot,
)
from src.schemas import ChannelDetailOut, ChannelListOut, ChannelOut, RecentVideoOut

router = APIRouter(prefix="/api", tags=["channels"])


def _channel_tags(session: Session, channel_ids: list[str]) -> dict[str, dict]:
    """Return {channel_id: {"brands": [...], "topics": [...], "languages": [...]}}"""
    if not channel_ids:
        return {}

    tags: dict[str, dict] = {
        cid: {"brands": [], "topics": [], "languages": []} for cid in channel_ids
    }

    brand_rows = session.execute(
        select(ChannelBrand.channel_id, Brand.name)
        .join(Brand, Brand.brand_id == ChannelBrand.brand_id)
        .where(ChannelBrand.channel_id.in_(channel_ids))
    ).all()
    for cid, name in brand_rows:
        tags[cid]["brands"].append(name)

    topic_rows = session.execute(
        select(ChannelTopic.channel_id, Topic.name)
        .join(Topic, Topic.topic_id == ChannelTopic.topic_id)
        .where(ChannelTopic.channel_id.in_(channel_ids))
    ).all()
    for cid, name in topic_rows:
        tags[cid]["topics"].append(name)

    lang_rows = session.execute(
        select(ChannelLanguage.channel_id, Language.code)
        .join(Language, Language.language_id == ChannelLanguage.language_id)
        .where(ChannelLanguage.channel_id.in_(channel_ids))
    ).all()
    for cid, code in lang_rows:
        tags[cid]["languages"].append(code)

    return tags


def _latest_snapshots_for(
    session: Session, channel_ids: list[str]
) -> dict[str, ChannelSnapshot]:
    if not channel_ids:
        return {}

    rows = (
        session.execute(
            select(ChannelSnapshot)
            .where(ChannelSnapshot.channel_id.in_(channel_ids))
            .order_by(
                ChannelSnapshot.channel_id,
                ChannelSnapshot.snapshot_date.desc(),
            )
            .distinct(ChannelSnapshot.channel_id)
        )
        .scalars()
        .all()
    )
    return {s.channel_id: s for s in rows}


@router.get("/channels", response_model=ChannelListOut)
def get_channels(
    session: Session = Depends(get_session),
    tier: int | None = Query(None, ge=1, le=3),
    brand_id: int | None = Query(None),
    topic_id: int | None = Query(None),
    language_id: int | None = Query(None),
    search: str | None = Query(None),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=500),
) -> ChannelListOut:
    conditions = []
    if tier is not None:
        conditions.append(Channel.tier == tier)
    if search:
        conditions.append(Channel.name.ilike(f"%{search}%"))

    base = select(Channel.channel_id)
    if brand_id is not None:
        base = base.join(
            ChannelBrand,
            ChannelBrand.channel_id == Channel.channel_id,
        ).where(ChannelBrand.brand_id == brand_id)
    if topic_id is not None:
        base = base.join(
            ChannelTopic,
            ChannelTopic.channel_id == Channel.channel_id,
        ).where(ChannelTopic.topic_id == topic_id)
    if language_id is not None:
        base = base.join(
            ChannelLanguage,
            ChannelLanguage.channel_id == Channel.channel_id,
        ).where(ChannelLanguage.language_id == language_id)

    if conditions:
        base = base.where(and_(*conditions))

    count_stmt = select(func.count()).select_from(base.subquery())
    total = session.execute(count_stmt).scalar_one()

    id_stmt = base.order_by(Channel.channel_id).offset(offset).limit(limit)
    channel_ids = list(session.execute(id_stmt).scalars().all())

    if not channel_ids:
        return ChannelListOut(channels=[], total=total, offset=offset, limit=limit)

    ch_rows = (
        session.execute(select(Channel).where(Channel.channel_id.in_(channel_ids)))
        .scalars()
        .all()
    )
    ch_by_id = {c.channel_id: c for c in ch_rows}

    latest_snaps = _latest_snapshots_for(session, channel_ids)
    tags = _channel_tags(session, channel_ids)

    channels = []
    for cid in channel_ids:
        ch = ch_by_id.get(cid)
        if ch is None:
            continue
        snap = latest_snaps.get(cid)
        channels.append(
            ChannelOut(
                channel_id=ch.channel_id,
                name=ch.name,
                tier=ch.tier,
                source=ch.source,
                subscribers=snap.subscribers if snap else None,
                total_views=snap.total_views if snap else None,
                video_count=snap.video_count if snap else None,
                brands=tags[cid]["brands"],
                topics=tags[cid]["topics"],
                languages=tags[cid]["languages"],
                last_collected_at=ch.last_collected_at,
            )
        )

    return ChannelListOut(
        channels=channels,
        total=total,
        offset=offset,
        limit=limit,
    )


@router.get("/channel/{channel_id}", response_model=ChannelDetailOut)
def get_channel_detail(
    channel_id: str,
    session: Session = Depends(get_session),
) -> ChannelDetailOut:
    ch = session.get(Channel, channel_id)
    if ch is None:
        raise HTTPException(status_code=404, detail="channel not found")

    latest_snaps = _latest_snapshots_for(session, [channel_id])
    snap = latest_snaps.get(channel_id)
    tags_map = _channel_tags(session, [channel_id])
    tags = tags_map.get(channel_id, {"brands": [], "topics": [], "languages": []})

    channel_out = ChannelOut(
        channel_id=ch.channel_id,
        name=ch.name,
        tier=ch.tier,
        source=ch.source,
        subscribers=snap.subscribers if snap else None,
        total_views=snap.total_views if snap else None,
        video_count=snap.video_count if snap else None,
        brands=tags["brands"],
        topics=tags["topics"],
        languages=tags["languages"],
        last_collected_at=ch.last_collected_at,
    )

    video_rows = (
        session.execute(
            select(Video)
            .where(Video.channel_id == channel_id)
            .order_by(Video.published_at.desc())
            .limit(20)
        )
        .scalars()
        .all()
    )

    if not video_rows:
        return ChannelDetailOut(channel=channel_out, recent_videos=[])

    video_ids = [v.video_id for v in video_rows]
    latest_vs = (
        session.execute(
            select(VideoSnapshot)
            .where(VideoSnapshot.video_id.in_(video_ids))
            .order_by(
                VideoSnapshot.video_id,
                VideoSnapshot.snapshot_date.desc(),
            )
            .distinct(VideoSnapshot.video_id)
        )
        .scalars()
        .all()
    )
    vs_by_id = {vs.video_id: vs for vs in latest_vs}

    recent = [
        RecentVideoOut(
            video_id=v.video_id,
            title=v.title,
            published_at=v.published_at,
            duration_seconds=v.duration_seconds,
            latest_views=vs_by_id[v.video_id].views if v.video_id in vs_by_id else None,
            latest_likes=vs_by_id[v.video_id].likes if v.video_id in vs_by_id else None,
            latest_comments=vs_by_id[v.video_id].comments
            if v.video_id in vs_by_id
            else None,
        )
        for v in video_rows
    ]

    return ChannelDetailOut(channel=channel_out, recent_videos=recent)

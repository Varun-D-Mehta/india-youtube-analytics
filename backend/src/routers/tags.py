"""GET /api/tags — all dictionaries for frontend filter dropdowns."""
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.db import get_session
from src.models import Brand, Language, Topic
from src.schemas import BrandOut, TagsOut, TopicOut

router = APIRouter(prefix="/api", tags=["tags"])


@router.get("/tags", response_model=TagsOut)
def get_tags(session: Session = Depends(get_session)) -> TagsOut:
    brand_rows = session.execute(
        select(Brand.brand_id, Brand.name).order_by(Brand.name)
    ).all()
    topic_rows = session.execute(
        select(Topic.topic_id, Topic.name).order_by(Topic.name)
    ).all()
    lang_rows = session.execute(
        select(Language.language_id, Language.code, Language.name).order_by(Language.code)
    ).all()

    return TagsOut(
        brands=[
            BrandOut(brand_id=bid, brand=name, total_views=0)
            for bid, name in brand_rows
        ],
        topics=[
            TopicOut(topic_id=tid, topic=name, total_views=0, share=0.0)
            for tid, name in topic_rows
        ],
        languages=[
            {"language_id": lid, "code": code, "name": name}
            for lid, code, name in lang_rows
        ],
    )

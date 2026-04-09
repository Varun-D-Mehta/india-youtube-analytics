"""Tests for brand/topic/language upsert with fuzzy dedup."""
import pytest
from sqlalchemy import select

from src.db import Base
from src.models import Brand, Language, Topic
from src.tags_upsert import (
    FUZZY_MATCH_THRESHOLD,
    upsert_brand,
    upsert_language,
    upsert_topic,
)


@pytest.fixture(autouse=True)
def _create_schema(engine):
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


def test_upsert_brand_inserts_new(db_session):
    brand_id = upsert_brand(db_session, "T-Series")
    db_session.flush()

    assert brand_id is not None
    row = db_session.execute(
        select(Brand).where(Brand.brand_id == brand_id)
    ).scalar_one()
    assert row.name == "T-Series"
    assert row.canonical_key == "tseries"


def test_upsert_brand_exact_canonical_match_reuses(db_session):
    first_id = upsert_brand(db_session, "T-Series")
    db_session.flush()
    second_id = upsert_brand(db_session, "T Series")
    db_session.flush()

    assert first_id == second_id
    rows = db_session.execute(select(Brand)).scalars().all()
    assert len(rows) == 1


def test_upsert_brand_fuzzy_match_reuses(db_session):
    first_id = upsert_brand(db_session, "T-Series")
    db_session.flush()
    typo_id = upsert_brand(db_session, "T-Sereis")
    db_session.flush()

    assert typo_id == first_id
    rows = db_session.execute(select(Brand)).scalars().all()
    assert len(rows) == 1


def test_upsert_brand_dissimilar_inserts_new(db_session):
    first_id = upsert_brand(db_session, "T-Series")
    db_session.flush()
    second_id = upsert_brand(db_session, "Netflix India")
    db_session.flush()

    assert second_id != first_id
    rows = db_session.execute(select(Brand).order_by(Brand.brand_id)).scalars().all()
    assert len(rows) == 2
    assert {r.name for r in rows} == {"T-Series", "Netflix India"}


def test_upsert_brand_empty_string_returns_none(db_session):
    brand_id = upsert_brand(db_session, "")
    assert brand_id is None
    brand_id = upsert_brand(db_session, "   ")
    assert brand_id is None


def test_upsert_topic_reuses_on_canonical_match(db_session):
    first_id = upsert_topic(db_session, "Music")
    db_session.flush()
    second_id = upsert_topic(db_session, "music")
    db_session.flush()

    assert first_id == second_id
    rows = db_session.execute(select(Topic)).scalars().all()
    assert len(rows) == 1


def test_upsert_language_strict_code_match(db_session):
    db_session.add_all([
        Language(code="hi", name="Hindi"),
        Language(code="en", name="English"),
    ])
    db_session.flush()

    lang_id = upsert_language(db_session, "hi")
    assert lang_id is not None
    row = db_session.execute(
        select(Language).where(Language.language_id == lang_id)
    ).scalar_one()
    assert row.code == "hi"


def test_upsert_language_unknown_code_returns_none(db_session):
    db_session.add(Language(code="hi", name="Hindi"))
    db_session.flush()

    lang_id = upsert_language(db_session, "hin")
    assert lang_id is None
    rows = db_session.execute(select(Language)).scalars().all()
    assert len(rows) == 1


def test_upsert_language_empty_returns_none(db_session):
    lang_id = upsert_language(db_session, "")
    assert lang_id is None


def test_fuzzy_threshold_is_exported():
    assert FUZZY_MATCH_THRESHOLD == 85

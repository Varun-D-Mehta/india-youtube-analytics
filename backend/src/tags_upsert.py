"""Upsert helpers for the brand/topic/language dictionaries.

Brand and topic dictionaries grow over time as the LLM tagger discovers new
values. To keep them clean:

  1. Compute a canonical_key via `canonicalize.canonical_key`.
  2. Exact-match against the existing canonical_key column (unique).
  3. Fuzzy-match via rapidfuzz against existing canonical_keys; if any
     scores >= FUZZY_MATCH_THRESHOLD, reuse that row.
  4. Otherwise, insert a new row and return its ID.

Languages are different: they are a closed ISO 639-1 (and project-relevant)
set seeded at startup. `upsert_language` does a strict code lookup and
returns None for unknown codes — it never inserts. This protects the
language set from LLM hallucination on a well-defined domain.

All functions take an existing Session and leave commit/rollback to the caller.
"""
from __future__ import annotations

import structlog
from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.canonicalize import canonical_key
from src.models import Brand, Language, Topic

log = structlog.get_logger(__name__)

FUZZY_MATCH_THRESHOLD = 85


def upsert_brand(session: Session, name: str) -> int | None:
    """Upsert a brand; return brand_id or None for empty input."""
    return _upsert_tag(session, name, Brand, "brand_id", "brands")


def upsert_topic(session: Session, name: str) -> int | None:
    """Upsert a topic; return topic_id or None for empty input."""
    return _upsert_tag(session, name, Topic, "topic_id", "topics")


def upsert_language(session: Session, code: str) -> int | None:
    """Strict lookup of a language code. Returns language_id or None.

    Does NOT insert new languages — the language set is closed and seeded
    at startup. Unknown codes are logged as warnings and dropped.
    """
    code = (code or "").strip().lower()
    if not code:
        return None

    row = session.execute(
        select(Language).where(Language.code == code)
    ).scalar_one_or_none()
    if row is None:
        log.warning(
            "unknown_language_code_dropped",
            code=code,
            reason="language set is closed; extend languages_seed.json to add",
        )
        return None
    return row.language_id


def _upsert_tag(
    session: Session,
    raw_name: str,
    model: type,
    pk_attr: str,
    kind: str,
) -> int | None:
    """Shared upsert logic for brand and topic."""
    if not raw_name or not raw_name.strip():
        return None

    key = canonical_key(raw_name)
    if not key:
        return None

    exact = session.execute(
        select(model).where(model.canonical_key == key)
    ).scalar_one_or_none()
    if exact is not None:
        return getattr(exact, pk_attr)

    existing_rows = session.execute(
        select(model.canonical_key, getattr(model, pk_attr))
    ).all()
    best_score = 0
    best_id: int | None = None
    for existing_key, existing_id in existing_rows:
        score = fuzz.ratio(key, existing_key)
        if score > best_score:
            best_score = score
            best_id = existing_id

    if best_id is not None and best_score >= FUZZY_MATCH_THRESHOLD:
        log.info(
            "fuzzy_tag_match_reused",
            kind=kind,
            new_input=raw_name,
            canonical_key=key,
            score=best_score,
            reused_id=best_id,
        )
        return best_id

    new_row = model(name=raw_name.strip(), canonical_key=key)
    session.add(new_row)
    session.flush()
    return getattr(new_row, pk_attr)

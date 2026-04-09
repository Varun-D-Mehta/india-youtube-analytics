"""Idempotent seed loaders for languages and channels.

Each loader:
- Reads JSON from a given path
- Performs an INSERT ... ON CONFLICT DO NOTHING for each row
- Returns the number of NEW rows actually inserted (0 if already present)

The loader does NOT commit — the caller is responsible for transaction control.
"""
import json
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from src.models import Channel, Language


def load_languages(session: Session, path: Path) -> int:
    """Insert languages from a JSON file. Idempotent."""
    data = json.loads(Path(path).read_text())
    if not data:
        return 0

    before = session.execute(select(func.count()).select_from(Language)).scalar_one()
    stmt = insert(Language).values(data).on_conflict_do_nothing(
        index_elements=["code"]
    )
    session.execute(stmt)
    session.flush()
    after = session.execute(select(func.count()).select_from(Language)).scalar_one()
    return after - before


def load_channels(session: Session, path: Path) -> int:
    """Insert channels from a JSON file. Idempotent."""
    data = json.loads(Path(path).read_text())
    if not data:
        return 0

    before = session.execute(select(func.count()).select_from(Channel)).scalar_one()
    stmt = insert(Channel).values(data).on_conflict_do_nothing(
        index_elements=["channel_id"]
    )
    session.execute(stmt)
    session.flush()
    after = session.execute(select(func.count()).select_from(Channel)).scalar_one()
    return after - before

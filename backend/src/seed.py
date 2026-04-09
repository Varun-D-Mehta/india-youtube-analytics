"""Idempotent seed loaders for languages and channels.

Each loader:
- Reads a JSON file
- Performs INSERT ... ON CONFLICT DO NOTHING RETURNING <pk>
- Returns the count of rows actually inserted (0 if all already present)

The loader does NOT flush or commit — the caller owns transaction control.
Using RETURNING means a single round-trip regardless of payload size, and
is immune to psycopg3's quirk of returning -1 from rowcount for bulk
INSERT ON CONFLICT DO NOTHING statements.

Note on language codes: languages_seed.json uses ISO 639-1 where possible,
but also includes 'bho' (Bhojpuri, 639-3) and 'mul' (multilingual, 639-2)
because these are operationally important for India-focused content
classification and no 639-1 equivalent exists. Treat the set as
"Indian-relevant language identifiers" rather than strict 639-1.
"""
import json
from pathlib import Path

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from src.models import Channel, Language


def load_languages(session: Session, path: Path) -> int:
    """Insert languages from a JSON file. Idempotent.

    Returns the number of NEW rows inserted (0 if all already present).
    """
    data = json.loads(Path(path).read_text())
    if not data:
        return 0

    stmt = (
        insert(Language)
        .values(data)
        .on_conflict_do_nothing(index_elements=["code"])
        .returning(Language.language_id)
    )
    inserted_ids = session.execute(stmt).scalars().all()
    return len(inserted_ids)


def load_channels(session: Session, path: Path) -> int:
    """Insert channels from a JSON file. Idempotent.

    Returns the number of NEW rows inserted (0 if all already present).
    """
    data = json.loads(Path(path).read_text())
    if not data:
        return 0

    stmt = (
        insert(Channel)
        .values(data)
        .on_conflict_do_nothing(index_elements=["channel_id"])
        .returning(Channel.channel_id)
    )
    inserted_ids = session.execute(stmt).scalars().all()
    return len(inserted_ids)

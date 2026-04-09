"""Tests for the idempotent seed loader."""
import json
from pathlib import Path

import pytest
from sqlalchemy import select

from src.db import Base
from src.models import Channel, Language


@pytest.fixture(autouse=True)
def _create_schema(engine):
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


def test_load_languages_inserts_rows(db_session, tmp_path: Path):
    from src.seed import load_languages

    fixture = tmp_path / "languages.json"
    fixture.write_text(json.dumps([
        {"code": "hi", "name": "Hindi"},
        {"code": "en", "name": "English"},
    ]))

    inserted = load_languages(db_session, fixture)
    db_session.flush()

    assert inserted == 2
    rows = db_session.execute(select(Language)).scalars().all()
    assert {r.code for r in rows} == {"hi", "en"}


def test_load_languages_is_idempotent(db_session, tmp_path: Path):
    from src.seed import load_languages

    fixture = tmp_path / "languages.json"
    fixture.write_text(json.dumps([
        {"code": "hi", "name": "Hindi"},
    ]))

    load_languages(db_session, fixture)
    db_session.flush()
    second = load_languages(db_session, fixture)
    db_session.flush()

    assert second == 0
    rows = db_session.execute(select(Language)).scalars().all()
    assert len(rows) == 1


def test_load_channels_inserts_rows(db_session, tmp_path: Path):
    from src.seed import load_channels

    fixture = tmp_path / "channels.json"
    fixture.write_text(json.dumps([
        {"channel_id": "UCabc", "name": "One", "source": "seed", "tier": 1},
        {"channel_id": "UCdef", "name": "Two", "source": "seed", "tier": 2},
    ]))

    inserted = load_channels(db_session, fixture)
    db_session.flush()

    assert inserted == 2
    rows = db_session.execute(select(Channel)).scalars().all()
    assert {r.channel_id for r in rows} == {"UCabc", "UCdef"}


def test_load_channels_is_idempotent(db_session, tmp_path: Path):
    from src.seed import load_channels

    fixture = tmp_path / "channels.json"
    fixture.write_text(json.dumps([
        {"channel_id": "UCabc", "name": "One", "source": "seed", "tier": 1},
    ]))

    load_channels(db_session, fixture)
    db_session.flush()
    second = load_channels(db_session, fixture)
    db_session.flush()

    assert second == 0

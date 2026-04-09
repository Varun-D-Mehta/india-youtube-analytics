"""Tests for the API key pool."""
import pytest

from src.api_keys import ApiKeyPool, ApiKeyRecord


def test_pool_from_env_reads_all_matching_keys(monkeypatch):
    monkeypatch.setenv("YT_API_KEY_PRIMARY", "key_primary_value")
    monkeypatch.setenv("YT_API_KEY_FALLBACK_1", "key_fallback_1_value")
    monkeypatch.setenv("YT_API_KEY_FALLBACK_2", "key_fallback_2_value")
    monkeypatch.setenv("UNRELATED_ENV", "ignored")

    pool = ApiKeyPool.from_env()

    names = {rec.name for rec in pool.records}
    assert names == {"primary", "fallback_1", "fallback_2"}
    values = {rec.key for rec in pool.records}
    assert values == {
        "key_primary_value",
        "key_fallback_1_value",
        "key_fallback_2_value",
    }


def test_pool_from_env_skips_empty_keys(monkeypatch):
    monkeypatch.setenv("YT_API_KEY_PRIMARY", "real_key")
    monkeypatch.setenv("YT_API_KEY_FALLBACK_1", "")
    monkeypatch.delenv("YT_API_KEY_FALLBACK_2", raising=False)

    pool = ApiKeyPool.from_env()

    assert len(pool.records) == 1
    assert pool.records[0].name == "primary"


def test_pool_from_env_raises_when_no_keys(monkeypatch):
    for var in ["YT_API_KEY_PRIMARY", "YT_API_KEY_FALLBACK_1", "YT_API_KEY_FALLBACK_2"]:
        monkeypatch.delenv(var, raising=False)

    with pytest.raises(RuntimeError, match="No YT_API_KEY_"):
        ApiKeyPool.from_env()


from datetime import date

from sqlalchemy import select

from src.db import Base
from src.models import ApiKeyUsage


@pytest.fixture(autouse=True)
def _create_schema(engine):
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


def test_pick_returns_least_used_key_for_today(db_session):
    pool = ApiKeyPool(records=[
        ApiKeyRecord(name="primary", key="k1"),
        ApiKeyRecord(name="fallback_1", key="k2"),
    ])
    today = date(2026, 4, 10)
    db_session.add_all([
        ApiKeyUsage(key_name="primary", usage_date=today, units_used=500),
        ApiKeyUsage(key_name="fallback_1", usage_date=today, units_used=10),
    ])
    db_session.flush()

    chosen = pool.pick(db_session, today=today)
    assert chosen.name == "fallback_1"


def test_pick_returns_any_key_when_no_usage_rows(db_session):
    pool = ApiKeyPool(records=[
        ApiKeyRecord(name="primary", key="k1"),
    ])
    chosen = pool.pick(db_session, today=date(2026, 4, 10))
    assert chosen.name == "primary"


def test_pick_skips_exhausted_keys(db_session):
    pool = ApiKeyPool(records=[
        ApiKeyRecord(name="primary", key="k1"),
        ApiKeyRecord(name="fallback_1", key="k2"),
    ])
    today = date(2026, 4, 10)
    pool.mark_exhausted("primary", today=today)

    chosen = pool.pick(db_session, today=today)
    assert chosen.name == "fallback_1"


def test_pick_raises_when_all_keys_exhausted(db_session):
    pool = ApiKeyPool(records=[
        ApiKeyRecord(name="primary", key="k1"),
    ])
    today = date(2026, 4, 10)
    pool.mark_exhausted("primary", today=today)

    with pytest.raises(RuntimeError, match="all keys exhausted"):
        pool.pick(db_session, today=today)


def test_record_usage_upserts_row(db_session):
    pool = ApiKeyPool(records=[ApiKeyRecord(name="primary", key="k1")])
    today = date(2026, 4, 10)

    pool.record_usage(db_session, name="primary", units=5, today=today)
    db_session.flush()
    pool.record_usage(db_session, name="primary", units=3, today=today)
    db_session.flush()

    row = db_session.execute(
        select(ApiKeyUsage).where(
            ApiKeyUsage.key_name == "primary",
            ApiKeyUsage.usage_date == today,
        )
    ).scalar_one()
    assert row.units_used == 8


def test_mark_exhausted_resets_next_day(db_session):
    pool = ApiKeyPool(records=[ApiKeyRecord(name="primary", key="k1")])
    day1 = date(2026, 4, 10)
    day2 = date(2026, 4, 11)
    pool.mark_exhausted("primary", today=day1)

    chosen = pool.pick(db_session, today=day2)
    assert chosen.name == "primary"

"""Verify we can connect to Postgres and run a trivial query."""
from sqlalchemy import text


def test_engine_can_execute_select_one(engine):
    with engine.connect() as conn:
        result = conn.execute(text("SELECT 1"))
        row = result.one()
        assert row[0] == 1

"""Verify we can connect to Postgres and run a trivial query."""
from sqlalchemy import text


def test_engine_can_execute_select_one(engine):
    with engine.connect() as conn:
        result = conn.execute(text("SELECT 1"))
        row = result.one()
        assert row[0] == 1


def test_get_session_yields_usable_session(engine, monkeypatch):
    """get_session should yield a working Session tied to the engine."""
    from sqlalchemy.orm import Session, sessionmaker

    import src.db as db_module

    # Point the module-level SessionLocal at the testcontainers engine
    test_session_local = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    monkeypatch.setattr(db_module, "SessionLocal", test_session_local)

    gen = db_module.get_session()
    session = next(gen)
    try:
        assert isinstance(session, Session)
        result = session.execute(text("SELECT 1"))
        assert result.one()[0] == 1
    finally:
        # Simulate normal generator cleanup
        gen.close()


def test_get_session_rolls_back_on_exception(engine, monkeypatch):
    """If the caller raises inside the with-block, rollback should fire."""
    from sqlalchemy.orm import sessionmaker

    import src.db as db_module

    test_session_local = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    monkeypatch.setattr(db_module, "SessionLocal", test_session_local)

    rolled_back = {"value": False}
    real_rollback = None

    gen = db_module.get_session()
    session = next(gen)

    # Wrap rollback to observe it being called
    real_rollback = session.rollback

    def spy_rollback():
        rolled_back["value"] = True
        real_rollback()

    session.rollback = spy_rollback

    try:
        gen.throw(RuntimeError("boom"))
    except RuntimeError:
        pass

    assert rolled_back["value"] is True

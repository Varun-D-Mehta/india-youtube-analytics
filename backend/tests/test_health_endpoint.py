"""Tests for the /health endpoint."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

import src.models  # noqa: F401 — registers all ORM classes with Base.metadata
from src.db import Base


@pytest.fixture()
def client(engine):
    """TestClient for the FastAPI app with a clean schema.

    Patches src.db.engine and src.db.SessionLocal to use the testcontainers
    engine so that both the lifespan seed runner and the get_session()
    dependency hit the same real Postgres instance.
    """
    import src.db as db_module

    Base.metadata.create_all(engine)

    # Patch the module-level singletons so the lifespan and get_session()
    # use the test engine, not the placeholder one.
    original_engine = db_module.engine
    original_session_local = db_module.SessionLocal

    db_module.engine = engine
    db_module.SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    # Import the app AFTER the schema is created and db singletons are patched
    # so that the lifespan's startup seed loader has tables to insert into.
    from src.main import app

    # Override the get_session dependency so request handlers also use the
    # test engine (belt-and-suspenders alongside the SessionLocal patch).
    def override_get_session():
        Session = db_module.SessionLocal
        session = Session()
        try:
            yield session
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    from src.db import get_session
    app.dependency_overrides[get_session] = override_get_session

    # Use TestClient as a context manager so the lifespan hooks run.
    with TestClient(app) as c:
        yield c

    app.dependency_overrides.clear()
    db_module.engine = original_engine
    db_module.SessionLocal = original_session_local
    Base.metadata.drop_all(engine)


def test_health_returns_ok_when_db_reachable(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["database"] == "reachable"
    assert "timestamp" in body

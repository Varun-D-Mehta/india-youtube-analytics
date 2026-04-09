"""Liveness and readiness endpoint."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from src.db import get_session

router = APIRouter(tags=["health"])


@router.get("/health")
def health(session: Session = Depends(get_session)) -> dict:
    """Return 200 if the DB is reachable.

    Response shape:
        {
            "status": "ok" | "degraded",
            "database": "reachable" | "unreachable",
            "timestamp": "2026-04-10T12:34:56+00:00"
        }
    """
    try:
        session.execute(text("SELECT 1"))
        db_status = "reachable"
        overall = "ok"
    except Exception:
        db_status = "unreachable"
        overall = "degraded"

    return {
        "status": overall,
        "database": db_status,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

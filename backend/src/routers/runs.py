"""GET /api/runs — recent collection runs for observability."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.db import get_session
from src.models import CollectionRun
from src.schemas import RunOut, RunsListOut

router = APIRouter(prefix="/api", tags=["runs"])


@router.get("/runs", response_model=RunsListOut)
def get_runs(
    session: Session = Depends(get_session),
    limit: int = Query(50, ge=1, le=500),
) -> RunsListOut:
    rows = session.execute(
        select(CollectionRun)
        .order_by(CollectionRun.run_id.desc())
        .limit(limit)
    ).scalars().all()

    return RunsListOut(
        runs=[
            RunOut(
                run_id=r.run_id,
                started_at=r.started_at,
                finished_at=r.finished_at,
                tier=r.tier,
                status=r.status,
                step_results=r.step_results or {},
                quota_used=r.quota_used,
                error=r.error,
            )
            for r in rows
        ]
    )

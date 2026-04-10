"""FastAPI application entry point.

Responsibilities on startup:
- Configure structlog
- Run the idempotent seed loaders for languages and channels
- Mount routers

The scheduler (APScheduler) and collector wiring are added in later plans.
The auth seam is a placeholder in src.auth (to be created when Plan 3+
introduces protected routes).
"""
from contextlib import asynccontextmanager
from pathlib import Path

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.config import settings
from src.db import SessionLocal
from src.logging_config import configure_logging
from src.routers import brands as brands_router
from src.routers import channels as channels_router
from src.routers import health as health_router
from src.routers import overview as overview_router
from src.routers import runs as runs_router
from src.routers import tags as tags_router
from src.routers import topics as topics_router
from src.routers import trending as trending_router
from src.routers import trends as trends_router
from src.seed import load_channels, load_languages

log = structlog.get_logger(__name__)


# backend/src/main.py → backend/data
DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def run_startup_seed() -> None:
    """Load language and channel seeds on startup. Idempotent.

    Committed here because this is a one-shot bootstrap, not a request
    path. The loaders themselves do not commit (that's the caller's
    responsibility, which is us).
    """
    session = SessionLocal()
    try:
        lang_inserted = load_languages(session, DATA_DIR / "languages_seed.json")
        ch_inserted = load_channels(session, DATA_DIR / "channels_seed.json")
        session.commit()
        log.info(
            "startup_seed_complete",
            languages_inserted=lang_inserted,
            channels_inserted=ch_inserted,
        )
    except Exception as exc:
        session.rollback()
        log.error("startup_seed_failed", error=str(exc))
        raise
    finally:
        session.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging(settings.log_level)
    log.info("backend_starting", frontend_url=settings.frontend_url)
    run_startup_seed()

    # Start the scheduler
    from src.scheduler import build_scheduler
    scheduler = build_scheduler()
    scheduler.start()
    app.state.scheduler = scheduler
    log.info("scheduler_started", jobs=sorted(j.id for j in scheduler.get_jobs()))

    yield

    log.info("backend_stopping")
    if hasattr(app.state, "scheduler"):
        app.state.scheduler.shutdown(wait=False)


app = FastAPI(
    title="India YouTube Analytics",
    version="0.1.0",
    lifespan=lifespan,
)

# The public API is intentionally read-only (GET only). If a later plan
# introduces write endpoints, expand allow_methods accordingly — browsers
# will silently fail CORS preflight otherwise.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_url],
    allow_credentials=True,
    allow_methods=["GET"],
    allow_headers=["*"],
)

app.include_router(health_router.router)
app.include_router(tags_router.router)
app.include_router(runs_router.router)
app.include_router(trending_router.router)
app.include_router(trends_router.router)
app.include_router(channels_router.router)
app.include_router(overview_router.router)
app.include_router(topics_router.router)
app.include_router(brands_router.router)

# India YouTube Analytics

A self-hosted analytics platform that tracks India's YouTube ecosystem — channel subscriptions, view growth, trending content, and topic/brand/language breakdowns — across the top creators in the India market.

## Status

**Phase 1 — Backend Foundation** (this plan) is complete. The platform currently provides:

- Postgres 16 schema with 19 tables covering entities, tag dictionaries, junction tables, partitioned time-series snapshots, and observability
- Alembic migrations with declarative monthly partitioning on snapshot tables and BRIN indexes on date columns
- FastAPI backend with a `/health` endpoint
- Idempotent startup seed: 16 languages + **1,250 top-India channels** sourced from Social Blade Bronze export
- Full pytest suite (16 tests) against a real Postgres via testcontainers
- Docker Compose stack for local development

Later plans will add:

- **Plan 2:** YouTube Data API client with key rotation + daily channel snapshot collector
- **Plan 3:** OpenAI-backed brand/topic/language tagging
- **Plan 4:** Social Blade CSV importer + discovery backlog + trending/Google Trends collectors
- **Plan 5:** Tiered collection scheduling (APScheduler) + partition management + video snapshots
- **Plan 6:** `/api/*` analytics endpoints
- **Plan 7:** Next.js 14 dashboard frontend

See `docs/superpowers/specs/2026-04-10-india-youtube-analytics-design.md` for the full design.

## Architecture

```
┌───────────────────────────────────────────────────────────────┐
│  Docker Compose                                               │
│                                                               │
│  ┌──────────────┐          ┌─────────────────────────────┐    │
│  │   backend    │◀────────▶│         postgres            │    │
│  │  FastAPI +   │  internal│     Postgres 16-alpine      │    │
│  │  uvicorn     │  network │  (no published ports)       │    │
│  │  Python 3.12 │          │  partitioned snapshots      │    │
│  │   :8000      │          │  BRIN indexes on date cols  │    │
│  └──────┬───────┘          └─────────────────────────────┘    │
│         │                                                     │
└─────────┼─────────────────────────────────────────────────────┘
          │
          │ published :8000
          ▼
     curl /health
```

**Key design decisions:**

- **Postgres, not MongoDB** — analytics queries are SQL-shaped (GROUP BY topic, month; JOIN through junction tables) and benefit from real indexes and aggregations
- **Junction tables for tags** — channels/videos can have multiple brands/topics/languages; reverse-lookup indexes lead with tag_id for fast "all channels with brand X" queries
- **Partitioned time-series tables** — `channel_snapshots`, `video_snapshots`, `trending_snapshots` are declared `PARTITION BY RANGE (snapshot_date)` so old data can be dropped cheaply
- **BRIN indexes on date columns** — ~100× smaller than B-tree for append-only time-series data
- **Container hardening** — all containers run as non-root with `cap_drop: [ALL]` + targeted `cap_add`, `no-new-privileges`, read-only rootfs where possible

## Prerequisites

- Docker Desktop (or equivalent)
- Python 3.12 (only if you want to run the test suite outside Docker)
- Git

## Setup

1. Clone the repository:

   ```bash
   git clone https://github.com/Varun-D-Mehta/india-youtube-analytics.git
   cd india-youtube-analytics
   ```

2. Create your local environment file:

   ```bash
   cp .env.example .env
   ```

   Then edit `.env` and fill in:

   - `DB_PASSWORD` — any password for local Postgres
   - `YT_API_KEY_PRIMARY`, `YT_API_KEY_FALLBACK_1`, `YT_API_KEY_FALLBACK_2` — YouTube Data API v3 keys. The backend will rotate between them when Plan 2 lands. You can leave these blank for Phase 1.
   - `OPENAI_API_KEY`, `OPENAI_MODEL` — for Plan 3's tagging pipeline. Blank is fine in Phase 1.

   **The `.env` file is gitignored.** Never commit secrets.

3. Build and start the stack:

   ```bash
   docker compose up --build -d
   ```

   First run takes a few minutes to pull images and install Python dependencies. Subsequent runs use the Docker layer cache.

4. Verify the backend is healthy:

   ```bash
   curl http://localhost:8000/health
   ```

   You should see:

   ```json
   {
     "status": "ok",
     "database": "reachable",
     "timestamp": "2026-04-10T..."
   }
   ```

5. Check the startup seed populated the database:

   ```bash
   docker compose exec postgres psql -U ytindia -d ytindia -c "SELECT COUNT(*) FROM channels;"
   docker compose exec postgres psql -U ytindia -d ytindia -c "SELECT COUNT(*) FROM languages;"
   ```

   Expected: **1250** channels, **16** languages.

6. Stop the stack when you're done:

   ```bash
   docker compose down          # preserves the Postgres volume
   docker compose down -v       # also wipes the volume
   ```

## Running tests

The test suite uses [`testcontainers`](https://testcontainers-python.readthedocs.io/) to spin up a real Postgres container per session — no mocking of the database layer, ever.

```bash
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest -v
```

Expected: **16 passed**. First run pulls the `postgres:16-alpine` image (~30s). Subsequent runs reuse the cached image.

Lint check:

```bash
ruff check src tests
```

## Adding new channels

Plan 1 seeds 1,250 channels from a Social Blade Bronze export. To add more:

**Option A — edit the seed file directly.** Append entries to `backend/data/channels_seed.json`:

```json
{
  "channel_id": "UCxxxxxxxxxxxxxxxxxx",
  "name": "Channel Name",
  "source": "seed",
  "tier": 1
}
```

- `channel_id` must be the YouTube channel ID (starts with `UC`, 24 characters total)
- `source` is usually `"seed"` for manually added or `"socialblade"` for bulk-imported
- `tier` is `1` (top ~5K by subscribers, daily collection), `2` (next ~20K, every 3 days), or `3` (rest, weekly). Plan 5 re-tiers channels weekly based on the latest snapshot.

The seed loader is idempotent, so restarting the backend picks up new rows without duplicating existing ones.

**Option B — bulk import (coming in Plan 4).** Drop a CSV into `backend/data/socialblade/` and run the importer. The `.gitignore` prevents CSVs from being committed so your Social Blade Bronze exports stay private.

## How the schema models tags

Channels and videos can have multiple brands, topics, and languages — or none. The schema uses junction tables (not array columns) so reverse lookups are cheap:

```
channels ──┐
           ├──▶ channel_brands ──▶ brands
           ├──▶ channel_topics ──▶ topics
           └──▶ channel_languages ─▶ languages

videos ────┐
           ├──▶ video_brands ────▶ brands
           ├──▶ video_topics ────▶ topics
           └──▶ video_languages ──▶ languages
```

Each junction table has a composite primary key on `(entity_id, tag_id)` and a reverse-lookup index leading with the tag column — so "find all channels with brand T-Series" is a direct index seek, not a scan.

Brand and topic dictionaries grow over time: Plan 3 will use an LLM to classify new channels' brand/topic/language signals and upsert into the master list (with fuzzy-matching to prevent "T-Series" vs "T Series" duplicates).

## Project layout

```
india-youtube-analytics/
├── backend/
│   ├── src/                         # FastAPI application
│   │   ├── main.py                  # app entry point, lifespan, startup seed
│   │   ├── config.py                # pydantic-settings
│   │   ├── db.py                    # SQLAlchemy engine, session, Base
│   │   ├── models.py                # 19 ORM classes (see §3.2 of the spec)
│   │   ├── seed.py                  # idempotent seed loaders
│   │   ├── logging_config.py        # structlog setup
│   │   └── routers/
│   │       └── health.py            # GET /health
│   ├── tests/                       # pytest suite, testcontainers-backed
│   ├── alembic/                     # database migrations
│   │   └── versions/
│   │       └── 0001_initial_schema.py
│   ├── data/
│   │   ├── languages_seed.json      # 16 Indian-relevant language codes
│   │   ├── channels_seed.json       # 1,250 top-India channels
│   │   └── socialblade/             # user-provided CSVs (gitignored)
│   ├── Dockerfile                   # python:3.12-slim, non-root user
│   ├── requirements.txt
│   └── requirements-dev.txt
├── docker-compose.yml               # postgres + backend services
├── .env.example                     # template for local .env
├── .env                             # YOUR local secrets (gitignored)
└── docs/
    └── superpowers/
        ├── specs/                   # design specs
        └── plans/                   # implementation plans
```

## Phase 2 deployment (not yet)

Deployment to DigitalOcean is planned for a later phase. The target shape:

- **DigitalOcean CPU-Optimized Droplet**, 8 GB RAM, 4 vCPUs, Bangalore (`blr1`) region — $48/mo
- **250 GB Block Storage Volume** mounted at `/mnt/ytindia-pgdata` — $25/mo
- **Caddy reverse proxy** with automatic Let's Encrypt TLS when a domain is attached
- Same `docker-compose.yml` deploys locally and to the Droplet

See `docs/superpowers/specs/2026-04-10-india-youtube-analytics-design.md` §9 for details.

## Contributing

This project is currently single-developer. If you're reading this as Claude executing a later plan, the workflow is:

1. Read the relevant plan under `docs/superpowers/plans/`
2. Run the existing test suite to establish a baseline
3. Follow the plan task-by-task with TDD
4. Commit each task as its own commit
5. Verify with `docker compose up` at the end

## License

Personal project. No license granted.

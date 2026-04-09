# India YouTube Analytics Platform — Design

**Status:** Approved for planning
**Scale target:** 100,000+ Indian YouTube channels
**Budget:** under $100/month

## 1. Purpose

A self-hosted analytics platform tracking India's YouTube ecosystem. Collects public YouTube data on 100,000+ Indian channels, stores structured snapshots and derived analytics in Postgres, and serves a dashboard covering views, trends, topics, brands, and languages across India's creator economy. Single-user in Phase 1; auth will be bolted on later.

## 2. Architecture Overview

Three long-running processes, managed by `docker-compose`, deployed on a single DigitalOcean Droplet with an attached block storage volume for Postgres data.

```
┌────────────────────────────────────────────────────────────────────┐
│        DigitalOcean CPU-Optimized Droplet (blr1, 8 GB RAM)         │
│                                                                    │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐              │
│  │   frontend   │  │    backend   │  │   postgres   │              │
│  │              │  │              │  │              │              │
│  │   nginx      │  │  FastAPI +   │  │  Postgres 16 │              │
│  │   serves     │  │  APScheduler │  │  (partition- │              │
│  │   Next.js    │  │  (uvicorn)   │  │   by-month)  │              │
│  │   static     │  │  + OpenAI    │  │              │              │
│  │   export     │  │  + pytrends  │  │              │              │
│  │              │  │  + httpx     │  │              │              │
│  │   :3000      │  │    :8000     │  │   :5432      │              │
│  └──────┬───────┘  └──────┬───────┘  └──────┬───────┘              │
│         │                 │                 │                      │
│         │   Docker network "ytindia" (internal)                    │
│         │                 │                 │                      │
│   published :3000    published :8000   internal only               │
│                                           (data on mounted         │
│                                            block storage volume    │
│                                            at /var/lib/postgresql) │
└────────────────────────────────────────────────────────────────────┘
                  │                 │
                  ▼                 ▼
          http://localhost   http://localhost
               :3000              :8000/api/*
                  │                 │
                  └────────┬────────┘
                           │
                      Browser (React app
                      fetches /api/* via
                      NEXT_PUBLIC_API_BASE_URL)
```

**Phase 1 deployment** is HTTP-only on localhost or a naked IP. Caddy reverse proxy + HTTPS is deferred to Phase 2 (when a domain is added). Local development uses `docker-compose up`; production is the same compose file on the Droplet.

Key properties:

- **Postgres port never published** — only the backend container reaches it over the Docker internal network.
- **All containers run as non-root** with dropped capabilities (§10).
- **Block storage volume** (250 GB, $25/mo) mounted at `/var/lib/postgresql/data` — lets Postgres data survive Droplet resize and grow independently of root disk.

## 3. Backend

### 3.1 Tech stack

- Python 3.12
- FastAPI + uvicorn
- APScheduler (`BackgroundScheduler`, in-process, shares the FastAPI process)
- SQLAlchemy 2.x + psycopg 3
- Alembic (migrations)
- httpx (YouTube Data API client with retry)
- pytrends (Google Trends)
- openai>=1.0 (LLM tagging)
- rapidfuzz (string canonicalization for brand/topic deduplication)
- structlog (structured JSON logs)
- pydantic v2 (response models)

### 3.2 Data model

Four conceptual groups: **entities**, **tag dictionaries & junctions**, **time-series snapshots**, **observability**.

#### 3.2.1 Entities

```sql
CREATE TABLE channels (
    channel_id       TEXT PRIMARY KEY,              -- YouTube UC... ID
    name             TEXT NOT NULL,
    description      TEXT,
    custom_url       TEXT,
    country          TEXT,                          -- usually 'IN'
    tagging_hash     TEXT,                          -- hash of signals used
                                                    -- by last LLM tagging call;
                                                    -- re-tag only if hash changed
    tier             SMALLINT NOT NULL DEFAULT 3
                     CHECK (tier IN (1,2,3)),       -- collection cadence tier
    source           TEXT NOT NULL,                 -- 'seed'|'socialblade'|
                                                    -- 'discovery'|'trending'
    discovered_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_collected_at TIMESTAMPTZ
);
CREATE INDEX idx_channels_tier ON channels(tier);

CREATE TABLE videos (
    video_id         TEXT PRIMARY KEY,
    channel_id       TEXT NOT NULL REFERENCES channels(channel_id),
    title            TEXT NOT NULL,
    description      TEXT,
    published_at     TIMESTAMPTZ NOT NULL,
    duration_seconds INT,
    first_seen_date  DATE NOT NULL
);
CREATE INDEX idx_videos_channel    ON videos(channel_id);
CREATE INDEX idx_videos_published  ON videos(published_at);
```

No brand/topic/language columns on these tables — those live in junctions.

#### 3.2.2 Tag dictionaries & junctions (many-to-many, nullable, reverse-lookup-indexed)

```sql
-- Dictionaries grow over time as the LLM discovers new values
CREATE TABLE brands     (brand_id    SERIAL PRIMARY KEY, name TEXT UNIQUE NOT NULL, canonical_key TEXT UNIQUE NOT NULL);
CREATE TABLE topics     (topic_id    SERIAL PRIMARY KEY, name TEXT UNIQUE NOT NULL, canonical_key TEXT UNIQUE NOT NULL);
-- Languages are a closed ISO 639-1 set, pre-seeded, does not grow at runtime
CREATE TABLE languages  (language_id SERIAL PRIMARY KEY, code TEXT UNIQUE NOT NULL, name TEXT NOT NULL);

-- canonical_key is lowercase, punctuation-stripped, whitespace-collapsed
-- form used for dedupe — "T-Series", "T Series", "tseries" all map to "tseries"

-- Channel ↔ tags
CREATE TABLE channel_brands (
    channel_id TEXT NOT NULL REFERENCES channels(channel_id) ON DELETE CASCADE,
    brand_id   INT  NOT NULL REFERENCES brands(brand_id),
    PRIMARY KEY (channel_id, brand_id)
);
CREATE INDEX idx_channel_brands_brand_ch ON channel_brands(brand_id, channel_id);

CREATE TABLE channel_topics (
    channel_id TEXT NOT NULL REFERENCES channels(channel_id) ON DELETE CASCADE,
    topic_id   INT  NOT NULL REFERENCES topics(topic_id),
    PRIMARY KEY (channel_id, topic_id)
);
CREATE INDEX idx_channel_topics_topic_ch ON channel_topics(topic_id, channel_id);

CREATE TABLE channel_languages (
    channel_id  TEXT NOT NULL REFERENCES channels(channel_id) ON DELETE CASCADE,
    language_id INT  NOT NULL REFERENCES languages(language_id),
    PRIMARY KEY (channel_id, language_id)
);
CREATE INDEX idx_channel_languages_lang_ch ON channel_languages(language_id, channel_id);

-- Video ↔ tags (mirror structure)
CREATE TABLE video_brands (
    video_id TEXT NOT NULL REFERENCES videos(video_id) ON DELETE CASCADE,
    brand_id INT  NOT NULL REFERENCES brands(brand_id),
    PRIMARY KEY (video_id, brand_id)
);
CREATE INDEX idx_video_brands_brand_vid ON video_brands(brand_id, video_id);

CREATE TABLE video_topics (
    video_id TEXT NOT NULL REFERENCES videos(video_id) ON DELETE CASCADE,
    topic_id INT  NOT NULL REFERENCES topics(topic_id),
    PRIMARY KEY (video_id, topic_id)
);
CREATE INDEX idx_video_topics_topic_vid ON video_topics(topic_id, video_id);

CREATE TABLE video_languages (
    video_id    TEXT NOT NULL REFERENCES videos(video_id) ON DELETE CASCADE,
    language_id INT  NOT NULL REFERENCES languages(language_id),
    PRIMARY KEY (video_id, language_id)
);
CREATE INDEX idx_video_languages_lang_vid ON video_languages(language_id, video_id);
```

Every reverse-lookup index is `(tag_id, entity_id)` — the tag column leads so "all entities with this tag" is an index scan, not a table scan. Each junction is a pure many-to-many relation: a channel with no known brand simply has zero rows in `channel_brands`.

Unique constraint on `canonical_key` is what prevents LLM-driven dictionary bloat. Before insert, the app normalizes the LLM's output ("T Series" → `"tseries"`) and checks if a row already exists. If so, the existing `brand_id` is reused. Rapidfuzz is used for near-miss matching above the exact-key check — if `canonical_key` doesn't match exactly but something within edit-distance 2 exists, treat it as the same brand.

#### 3.2.3 Time-series snapshots (partitioned)

```sql
-- Partitioned by month. Declarative partitioning from day one so we can drop
-- old partitions cheaply and keep indexes small.
CREATE TABLE channel_snapshots (
    channel_id       TEXT NOT NULL,
    snapshot_date    DATE NOT NULL,
    subscribers      BIGINT,
    total_views      BIGINT,
    video_count      INT,
    raw              JSONB,                         -- dropped after 90 days
    PRIMARY KEY (channel_id, snapshot_date)
) PARTITION BY RANGE (snapshot_date);

-- BRIN (block range) indexes are ~100× smaller than B-tree for append-only
-- time-series data because snapshot_date correlates strongly with physical
-- row order. Perfect fit here.
CREATE INDEX idx_channel_snapshots_date_brin
    ON channel_snapshots USING BRIN (snapshot_date);

CREATE TABLE video_snapshots (
    video_id         TEXT NOT NULL,
    snapshot_date    DATE NOT NULL,
    views            BIGINT,
    likes            BIGINT,
    comments         BIGINT,
    PRIMARY KEY (video_id, snapshot_date)
) PARTITION BY RANGE (snapshot_date);

CREATE INDEX idx_video_snapshots_date_brin
    ON video_snapshots USING BRIN (snapshot_date);

CREATE TABLE trending_snapshots (
    snapshot_date    DATE NOT NULL,
    category_id      TEXT NOT NULL,
    rank             INT NOT NULL,
    video_id         TEXT NOT NULL,
    title            TEXT NOT NULL,
    channel_title    TEXT NOT NULL,
    views            BIGINT,
    raw              JSONB,
    PRIMARY KEY (snapshot_date, category_id, rank)
) PARTITION BY RANGE (snapshot_date);

CREATE TABLE daily_deltas (
    channel_id       TEXT NOT NULL REFERENCES channels(channel_id),
    delta_date       DATE NOT NULL,
    view_delta       BIGINT NOT NULL,
    subs_delta       BIGINT NOT NULL,
    PRIMARY KEY (channel_id, delta_date)
);
CREATE INDEX idx_daily_deltas_date_brin ON daily_deltas USING BRIN (delta_date);

CREATE TABLE trends_snapshots (
    keyword          TEXT NOT NULL,
    week_start       DATE NOT NULL,
    interest         SMALLINT NOT NULL,             -- 0-100
    PRIMARY KEY (keyword, week_start)
);
```

Partition management: an Alembic migration creates partitions monthly in advance via a scheduled job (`pg_partman` is overkill — a 30-line Python function using `CREATE TABLE ... PARTITION OF` is fine). A parallel cleanup job blanks the `raw` JSONB column on snapshots older than 90 days (`UPDATE ... SET raw = NULL`) to reclaim disk without losing the numeric history.

#### 3.2.4 Observability & operations

```sql
CREATE TABLE collection_runs (
    run_id           BIGSERIAL PRIMARY KEY,
    started_at       TIMESTAMPTZ NOT NULL,
    finished_at      TIMESTAMPTZ,
    tier             SMALLINT,                      -- 1/2/3 or NULL for full
    status           TEXT NOT NULL,                 -- running|success|partial|failed
    step_results     JSONB NOT NULL DEFAULT '{}',   -- per-step counts/errors
    quota_used       INT,                           -- estimated YT API units
    error            TEXT
);

CREATE TABLE discovery_backlog (
    channel_id       TEXT PRIMARY KEY,
    source           TEXT NOT NULL,                 -- 'socialblade'|'trending'|'related'
    discovered_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    status           TEXT NOT NULL DEFAULT 'pending',
                                                    -- pending|enriched|invalid
    display_name_hint TEXT,
    raw_signals      JSONB                          -- from import source
);

CREATE TABLE api_key_usage (
    key_name         TEXT NOT NULL,                 -- matches env var suffix
    usage_date       DATE NOT NULL,
    units_used       INT NOT NULL DEFAULT 0,
    PRIMARY KEY (key_name, usage_date)
);
```

`discovery_backlog` is a staging area for channel IDs found by bulk imports (Social Blade CSVs) and discovery crawls (trending feed, related channels). The enrichment job consumes this table, calls `channels.list` to validate/hydrate, and on success moves rows into `channels`.

`api_key_usage` tracks per-key daily unit consumption. The key rotator reads this to pick the least-used key for the next batch of calls.

### 3.3 Collector pipeline (tiered)

Channels are bucketed into three tiers based on subscriber count. **Tier boundaries are fixed** (5K / 20K / rest); only the *membership* of each tier is recomputed weekly as channels' subscriber counts change. Boundary tuning is deferred — we'll revisit only if the data shows it's needed.

| Tier | Cohort | Cadence | Scope |
|---|---|---|---|
| 1 | Top ~5,000 channels by subscribers | Daily at 08:00 IST | Channel snapshot + recent 50 videos + video snapshots |
| 2 | Next ~20,000 | Every 3 days (rolling third of the tier per day) | Channel snapshot only |
| 3 | Everything else (~75,000+) | Weekly (rolling seventh per day) | Channel snapshot only |

Per-day rough work: 5K + 6.6K + 10.7K = **~22K channels touched per day**, plus video detail for Tier 1. Well within a 1M/day quota even with retries and headroom.

`# TODO(scale): At 1M+ channels, revisit: (a) replace absolute-count tier`
`# boundaries with percentile-based cohorts (top 1% / next 10% / rest), and`
`# (b) shard weekly cohorts by hash(channel_id) so daily slices are`
`# deterministic and resumable across restarts.`

Collector runs are orchestrated by APScheduler:

```python
# src/scheduler.py (sketch)
@app.on_event("startup")
def start_scheduler():
    # Daily Tier 1 full refresh
    scheduler.add_job(collect_tier, "cron", hour=8,  minute=0,  args=[1],
                      id="tier1_daily", misfire_grace_time=3600)
    # Tier 2 rolling third
    scheduler.add_job(collect_tier, "cron", hour=9,  minute=0,  args=[2],
                      id="tier2_rolling")
    # Tier 3 rolling seventh
    scheduler.add_job(collect_tier, "cron", hour=10, minute=0, args=[3],
                      id="tier3_rolling")
    # Trending + Google Trends (cheap, daily)
    scheduler.add_job(collect_trending, "cron", hour=11, minute=0,
                      id="trending_daily")
    scheduler.add_job(collect_gtrends,  "cron", day_of_week='sun', hour=12,
                      id="gtrends_weekly")
    # Derived rollups
    scheduler.add_job(compute_deltas,   "cron", hour=12, minute=30,
                      id="deltas_daily")
    # Tier recomputation
    scheduler.add_job(recompute_tiers,  "cron", day_of_week='sun', hour=13,
                      id="tiers_weekly")
    # Partition maintenance
    scheduler.add_job(ensure_partitions, "cron", day=1, hour=1,
                      id="partitions_monthly")
    scheduler.add_job(drop_old_raw,     "cron", day=2, hour=1,
                      id="raw_cleanup_monthly")
    scheduler.start()
```

Each job wraps in try/except, logs a row into `collection_runs`, tracks estimated quota consumption. A failure in one job does not abort others.

### 3.4 YouTube API client with key rotation

```python
# src/youtube.py (sketch)
class YoutubeClient:
    """
    Rotates across a pool of API keys. Picks the key with the lowest
    today's usage in api_key_usage. Exponential backoff retry on HTTP 5xx
    and quotaExceeded errors — on quotaExceeded, rotates to next key and
    marks the current one exhausted for the day.
    """
    def __init__(self, keys: list[tuple[str, str]]):  # (name, key) pairs
        self.keys = keys

    async def call(self, endpoint: str, params: dict) -> dict:
        # - Pick least-used key today
        # - httpx GET with backoff (1s, 2s, 4s, 8s, 16s; max 5 retries)
        # - On 403 quotaExceeded: mark key exhausted, retry with next key
        # - Record units consumed in api_key_usage after successful call
        ...
```

Keys come from env vars: `YT_API_KEY_PRIMARY`, `YT_API_KEY_FALLBACK_1`, `YT_API_KEY_FALLBACK_2`. Key discovery is env-driven: the client reads any env var matching `YT_API_KEY_*`. Adding more keys is a config change, no code edit.

### 3.5 LLM tagging pipeline

After a channel is ingested (either via discovery enrichment or a periodic signal refresh), the tagging pipeline runs:

```
┌──────────────────────────────────────────────────────────────┐
│  Inputs (from channels.list API response and videos tags[])  │
│  • channel title, description, custom URL                    │
│  • YouTube topic_categories (Wikipedia topic URLs)           │
│  • aggregated union of tags from last ~50 videos (deduped)   │
│  • default audio language if present                         │
│  • country                                                   │
└──────────────────────────────────────────────────────────────┘
                            │
                            ▼
          ┌────────────────────────────────┐
          │  Compute SHA-256 over inputs.  │
          │  Compare to channels.tagging_  │
          │  hash. Skip if unchanged.      │
          └────────────────────────────────┘
                            │
                            ▼
          ┌────────────────────────────────┐
          │  OpenAI chat completion        │
          │  Model: env OPENAI_MODEL       │
          │    (default: gpt-4o-mini)      │
          │  Structured output (JSON       │
          │  schema enforced)              │
          │                                │
          │  Returns:                      │
          │    { "brands":    [...],       │
          │      "topics":    [...],       │
          │      "languages": [...] }      │
          └────────────────────────────────┘
                            │
                            ▼
          ┌────────────────────────────────┐
          │  Canonicalize each value:      │
          │  lower, strip punct, collapse  │
          │  whitespace → canonical_key    │
          │                                │
          │  For each brand/topic:         │
          │    exact match canonical_key?  │
          │      → reuse existing ID       │
          │    rapidfuzz score ≥ 85        │
          │    against existing keys?      │
          │      → reuse, log near-miss    │
          │    else:                       │
          │      INSERT new row            │
          │                                │
          │  For each language:            │
          │    strict match against ISO    │
          │    639-1 allowlist             │
          │    (no auto-insert)            │
          └────────────────────────────────┘
                            │
                            ▼
          ┌────────────────────────────────┐
          │  Replace channel's junction    │
          │  rows (delete + reinsert) in   │
          │  a single transaction.         │
          │  Update channels.tagging_hash. │
          └────────────────────────────────┘
```

**Videos are tagged without LLM calls.** The `videos.list` API returns a `tags[]` field — we run each tag through the same canonicalization + fuzzy-match against the `topics` dictionary. No new topics are created from video tags (they are noisier than channel signals); instead unknown video tags are dropped or logged for later curation. Video brand/language inherit from the channel.

Budget estimate: ~$11 one-time for the initial 100K channel backfill, ~$2-3/month steady state. Model ID is env-configurable so we can swap to cheaper/newer models without touching code.

### 3.6 Bulk import pipeline (Social Blade)

`src/import_socialblade.py`:

1. Read all CSVs from `backend/data/socialblade/*.csv` (format defined by the Tampermonkey scraper output)
2. Dedupe by YouTube channel ID
3. For each new row, `INSERT INTO discovery_backlog` with `source='socialblade'`
4. Trigger the discovery enrichment job which:
   - Batches 50 channel IDs at a time
   - Calls `channels.list`
   - Invalid/deleted channels → mark `status='invalid'`, stay in backlog for audit
   - Valid channels → insert into `channels` (with `source='socialblade'`), insert first `channel_snapshots` row, kick off LLM tagging, mark backlog row `enriched`
5. Run an initial tier assignment based on subscriber count

The importer is idempotent — re-running it with the same CSVs is a no-op (dedupe on channel_id + backlog PK).

### 3.7 API endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness + DB connectivity + latest successful run timestamp |
| GET | `/api/overview` | KPI totals + monthly views over last 12 months |
| GET | `/api/topics` | Monthly views broken down by topic |
| GET | `/api/brands` | Monthly views broken down by brand |
| GET | `/api/channels` | Full enriched channel list, server-side paginated, filterable |
| GET | `/api/channel/{id}` | Single channel detail + recent videos |
| GET | `/api/trending` | Trending videos, optional `?date=` |
| GET | `/api/trends` | Google Trends signals |
| GET | `/api/runs` | Recent collection runs (observability) |
| GET | `/api/tags/brands` | Master brand list |
| GET | `/api/tags/topics` | Master topic list |
| GET | `/api/tags/languages` | Master language list |

All responses are typed Pydantic v2 models. OpenAPI schema is generated at build time and consumed by the frontend's codegen step.

Global filter params supported on analytics endpoints (`/overview`, `/topics`, `/brands`, `/channels`): `language_id`, `tier`, `brand_id`, `topic_id`, `date_from`, `date_to`. Multi-value filters use repeated query params.

### 3.8 Auth seam

Phase 1: no auth. A `get_current_user` FastAPI dependency exists in `src/auth.py` and returns `None`. Routes that will later need protection declare this dependency now so adding Firebase Google Sign-In is a one-file change.

## 4. Frontend

### 4.1 Tech stack

- Next.js 14 App Router, **Static Export mode** (`output: 'export'`)
- React 18 + TypeScript strict mode
- Tailwind CSS with custom palette + fonts
- Recharts (SVG charts, animated on mount)
- @tanstack/react-query (data fetching + cache)
- Zustand (global filter state: language, tier, brand, topic, date range)
- openapi-typescript (generates types from backend OpenAPI at build time)

### 4.2 Design direction

Dark editorial aesthetic — not a generic BI dashboard.

- **Background:** near-black `#0A0A0A`, elevated surfaces `#141414`, `#1C1C1C`
- **Primary accent:** warm orange `#FF6B35`
- **Secondary accent:** cool blue `#4FC3F7`
- **Text:** `#F5F5F5` primary, `#A1A1A1` muted
- **Display font:** Syne (bold, distinctive — headlines and big numbers)
- **Body font:** DM Sans (clean readable)
- **Layout:** fixed sidebar nav left, main content right; collapses to top bar on mobile

Compact number formatting: `1.2B`, `4.5M`, `234K` via a shared utility.

### 4.3 Pages

| Route | Content |
|---|---|
| `/` Overview | KPI row, 12-month area chart, topic donut, brand bar chart, trending-today list |
| `/topics` | Topic filter pills, performance table, per-topic monthly bar chart, language breakdown |
| `/brands` | Leaderboard with animated bars, per-brand monthly line chart, brand detail card |
| `/channels` | Searchable/filterable paginated table, click row → drawer with recent videos |
| `/trends` | Multi-line Google Trends chart, selectable keywords |

### 4.4 API client

`src/lib/api.ts` exports typed fetchers. Types generated via `openapi-typescript` from the backend OpenAPI schema during `npm run build`. Base URL from `NEXT_PUBLIC_API_BASE_URL` (defaults to `http://localhost:8000` in dev).

## 5. Channel seeding strategy

Three concurrent sources, all feeding `discovery_backlog`:

1. **Curated seed** — `backend/data/channels_seed.json` with 55 hand-picked well-known channels (T-Series, Zee, Netflix India, etc.). Loaded on first startup, `source='seed'`, tier 1.
2. **Social Blade bulk import** — CSVs produced by the Tampermonkey userscript (see co-work brainstorm artifacts, stored separately). Loaded on demand via `import_socialblade.py`. Expected yield: 3K-6K unique channels from 10-20 category pages.
3. **Discovery crawler** — runs weekly, pulls channels seen in `trending_snapshots` but not yet in `channels`, optionally follows "related channels" from high-tier channels. Inserts into `discovery_backlog` with `source='discovery'` or `'trending'`.

Ultimate target: 100K+ channels. Growth is organic; the system works with any number of channels from day one.

## 6. YouTube API quota strategy

- **Primary:** one Google Cloud project with a quota increase request to 1M units/day (co-work prompt used to file the request)
- **Fallback:** two additional Google Cloud projects at default 10K/day each
- **Rotation:** `YoutubeClient` picks the key with lowest today's usage from `api_key_usage`, on `quotaExceeded` marks current key exhausted and retries with next
- **Budget target:** steady-state < 250K units/day across all keys; 1M primary quota leaves 75% headroom for backfills and re-ingests

Env var discovery: any var matching `YT_API_KEY_*` becomes a pool entry. Name after the `_` is used as the key's identifier in `api_key_usage`.

## 7. Docker setup

### 7.1 `docker-compose.yml`

```yaml
version: "3.9"

services:
  postgres:
    image: postgres:16-alpine
    environment:
      POSTGRES_USER: ytindia
      POSTGRES_PASSWORD: ${DB_PASSWORD}
      POSTGRES_DB: ytindia
    volumes:
      - pgdata:/var/lib/postgresql/data
    # NO ports: stanza — internal only
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U ytindia"]
      interval: 10s
      timeout: 5s
      retries: 5
    cap_drop: [ALL]
    security_opt:
      - no-new-privileges:true

  backend:
    build: ./backend
    environment:
      DATABASE_URL: postgresql+psycopg://ytindia:${DB_PASSWORD}@postgres:5432/ytindia
      YT_API_KEY_PRIMARY: ${YT_API_KEY_PRIMARY}
      YT_API_KEY_FALLBACK_1: ${YT_API_KEY_FALLBACK_1}
      YT_API_KEY_FALLBACK_2: ${YT_API_KEY_FALLBACK_2}
      OPENAI_API_KEY: ${OPENAI_API_KEY}
      OPENAI_MODEL: ${OPENAI_MODEL:-gpt-4o-mini}
      FRONTEND_URL: http://localhost:3000
      TZ: Asia/Kolkata
    depends_on:
      postgres:
        condition: service_healthy
    ports:
      - "8000:8000"
    user: "1000:1000"
    cap_drop: [ALL]
    security_opt:
      - no-new-privileges:true
    read_only: true
    tmpfs:
      - /tmp

  frontend:
    build:
      context: ./frontend
      args:
        NEXT_PUBLIC_API_BASE_URL: http://localhost:8000
    ports:
      - "3000:3000"
    user: "101:101"
    cap_drop: [ALL]
    cap_add: [NET_BIND_SERVICE]
    security_opt:
      - no-new-privileges:true
    read_only: true
    tmpfs:
      - /var/cache/nginx
      - /var/run

volumes:
  pgdata:
    # On the Droplet, this volume is bind-mounted onto the block storage
    # volume at /mnt/ytindia-pgdata. In local dev, it's a named volume.
```

### 7.2 Backend Dockerfile

Python 3.12-slim multi-stage, non-root user, pinned deps from `requirements.txt`. `uvicorn src.main:app --host 0.0.0.0 --port 8000`.

### 7.3 Frontend Dockerfile

Multi-stage: `node:20-alpine` builds the Next.js static export (`npm run build` produces `./out`), then `nginx:alpine` serves the result. `nginx.conf` listens on `:3000` with SPA fallback `try_files $uri $uri.html $uri/ /index.html`.

## 8. Env vars

Root `.env.example`:

```
DB_PASSWORD=changeme

# YouTube Data API keys (primary + fallbacks)
YT_API_KEY_PRIMARY=
YT_API_KEY_FALLBACK_1=
YT_API_KEY_FALLBACK_2=

# OpenAI (for brand/topic/language tagging)
OPENAI_API_KEY=
OPENAI_MODEL=gpt-4o-mini
```

## 9. Deployment target (Phase 2)

- **DigitalOcean CPU-Optimized Droplet**, 8 GB RAM, 4 vCPUs, 160 GB NVMe, Bangalore `blr1` — $48/mo
- **250 GB Block Storage Volume** mounted at `/mnt/ytindia-pgdata`, bind-mounted into the postgres container — $25/mo
- Phase 1 is local `docker-compose up`; same compose file deploys to the Droplet in Phase 2
- HTTP-only initially; Caddy + Let's Encrypt added when a domain is registered

Total steady-state: **~$75/mo**, well under the $100 budget.

## 10. Container hardening summary

| Container | User | Capabilities | Read-only rootfs | Published ports |
|---|---|---|---|---|
| postgres | postgres (default) | drop ALL | No (needs data dir) | None |
| backend | 1000:1000 | drop ALL | Yes (+ tmpfs /tmp) | 8000 |
| frontend | 101:101 (nginx) | drop ALL, add NET_BIND_SERVICE | Yes (+ tmpfs nginx) | 3000 |

All containers: `no-new-privileges: true`.

## 11. Observability

- **Structured JSON logs** via `structlog`
- **Per-run records** in `collection_runs` with tier, status, quota used, step results
- **Per-key quota tracking** in `api_key_usage`
- **`/health` endpoint** reports DB connectivity + latest successful run timestamp
- **`/api/runs` endpoint** surfaces recent collection history to the dashboard

## 12. What is explicitly NOT in Phase 1

- Caddy reverse proxy + HTTPS (Phase 2, when domain exists)
- DigitalOcean Droplet deployment (Phase 2)
- Automated DB backups (deferred; add `pg_dump` cron later)
- Firebase Google Sign-In integration (seam exists, integration deferred)
- Multi-user support
- Alerting/paging on collection failures
- Redis/caching layer
- Per-video tagging via LLM (only channel-level uses LLM; videos use YouTube-provided tags)
- Tamper-resistant rate limiting on public API (single-user for now)

## 13. Deliverables

### Backend

```
backend/
├── src/
│   ├── main.py                 # FastAPI app + scheduler bootstrap
│   ├── db.py                   # SQLAlchemy engine, session factory
│   ├── models.py               # ORM models mirroring §3.2 schema
│   ├── schemas.py              # Pydantic response models
│   ├── youtube.py              # YoutubeClient with key rotation + retry
│   ├── openai_client.py        # LLM tagging wrapper
│   ├── tagging.py              # Canonicalize + rapidfuzz match + upsert
│   ├── collector.py            # Tiered collection pipeline
│   ├── trending.py             # Trending video collection
│   ├── trends.py               # pytrends wrapper
│   ├── deltas.py               # Derived daily deltas job
│   ├── tiers.py                # Weekly tier recomputation
│   ├── partitions.py           # Monthly partition create + raw cleanup
│   ├── import_socialblade.py   # Bulk CSV import into discovery_backlog
│   ├── discovery.py            # Enrichment: backlog → channels
│   ├── backfill.py             # One-time deeper history fetch
│   ├── scheduler.py            # APScheduler job definitions
│   ├── auth.py                 # Auth seam (placeholder)
│   └── routers/
│       ├── health.py
│       ├── overview.py
│       ├── topics.py
│       ├── brands.py
│       ├── channels.py
│       ├── trending.py
│       ├── trends.py
│       ├── runs.py
│       └── tags.py
├── data/
│   ├── channels_seed.json      # 55 curated channels
│   ├── languages_seed.json     # ISO 639-1 closed set
│   └── socialblade/            # bulk-imported CSVs go here
├── alembic/                    # migrations
├── alembic.ini
├── requirements.txt
└── Dockerfile
```

### Frontend

```
frontend/
├── src/
│   ├── app/                    # Next.js App Router
│   │   ├── layout.tsx          # Sidebar shell, global filter bar
│   │   ├── page.tsx            # Overview
│   │   ├── topics/page.tsx
│   │   ├── brands/page.tsx
│   │   ├── channels/page.tsx
│   │   └── trends/page.tsx
│   ├── components/
│   │   ├── KpiCard.tsx
│   │   ├── MonthlyAreaChart.tsx
│   │   ├── TopicDonut.tsx
│   │   ├── BrandBarChart.tsx
│   │   ├── ChannelsTable.tsx
│   │   ├── FilterBar.tsx
│   │   ├── Sidebar.tsx
│   │   └── ...
│   ├── lib/
│   │   ├── api.ts              # Typed client (uses generated types)
│   │   ├── format.ts           # Compact number formatter
│   │   └── store.ts            # Zustand filter state
│   └── types/
│       └── api.generated.ts    # from openapi-typescript
├── next.config.js              # output: 'export'
├── tailwind.config.ts          # palette + fonts
├── nginx.conf                  # SPA fallback
├── package.json
└── Dockerfile
```

### Root

```
india-youtube-analytics/
├── backend/
├── frontend/
├── docker-compose.yml
├── .env.example
├── .gitignore
├── README.md
└── docs/
    └── superpowers/
        └── specs/
            └── 2026-04-10-india-youtube-analytics-design.md  (this file)
```

### README contents

- Architecture diagram (ASCII, from §2)
- Setup: install Docker, create `.env` from `.env.example`, obtain YouTube API keys and OpenAI key, `docker-compose up`
- How to add new channels (edit `channels_seed.json` OR drop CSV into `data/socialblade/` OR POST to the discovery endpoint)
- Running the backfill one-time
- Phase 2 deployment notes (Droplet + block storage + Caddy when ready)

## 14. Open questions (deferred, not blocking)

- Exact Social Blade DOM selectors — resolved by co-work session with Tampermonkey prompt
- YouTube quota increase approval timeline — resolved by Google Cloud response
- Whether to add BRIN vs B-tree depending on Postgres version behavior with partitioned tables
- Brand/topic master list curation UI (Phase 2 — manual merge/rename via admin page)
- Post-quantum TLS (automatic via Caddy in Phase 2)

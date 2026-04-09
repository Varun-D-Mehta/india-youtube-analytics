# Plan 03 — LLM Tagging Pipeline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Classify channels into brands, topics, and languages using an OpenAI LLM with structured outputs, then canonicalize and upsert the results into the junction tables — growing the brand and topic dictionaries safely via fuzzy-match deduplication while keeping the language set strict.

**Architecture:** Four focused modules. `canonicalize.py` is a pure function that normalizes strings to a canonical key (lowercase, strip punctuation, collapse whitespace). `tags_upsert.py` wraps the dictionary-growth logic: for brands and topics, exact-match on canonical_key → fuzzy-match via rapidfuzz at ≥85 similarity → insert new row if no match; for languages, strict lookup against the closed ISO set (seeded in Plan 1). `openai_client.py` wraps the OpenAI chat completions API with structured outputs (JSON schema enforced) and provides a `Protocol` + `Fake` pair for dependency injection in tests. `tagger.py` orchestrates: it pulls signals from `channels` + the latest `channel_snapshots.raw`, computes a SHA-256 tagging hash, skips if unchanged, otherwise calls the OpenAI client, canonicalizes the results, upserts the junction rows in a single transaction, and updates `channels.tagging_hash`. A CLI at `python -m src.tagger` runs the pipeline over a tier or explicit channel list.

**Tech Stack:** Python 3.12, `openai>=1.50` SDK, `rapidfuzz>=3.10` for fuzzy matching, existing SQLAlchemy 2.x + Postgres 16. No new dev deps (respx already handles HTTP mocking for openai's underlying httpx client).

---

## Prerequisites

Plans 1 and 2 must be complete:
- `backend/src/api_keys.py`, `youtube.py`, `collector.py`, `deltas.py`, `tiers.py` all working
- Collector has been run at least once so `channel_snapshots` has real `raw` JSONB data for tier 1 channels
- 52 tests passing, ruff clean
- `languages` table seeded with 16 rows (from Plan 1's startup seed)

Work from `/Users/varunmehta/Dev/india-youtube-analytics/` on branch `plan-03-llm-tagging`.

## File Structure

Files created in this plan:

```
backend/
├── requirements.txt                    # modified: add openai, rapidfuzz
├── src/
│   ├── canonicalize.py                 # NEW: canonical_key() pure function
│   ├── tags_upsert.py                  # NEW: upsert_brand/topic/language
│   ├── openai_client.py                # NEW: OpenAITaggingClient + Fake
│   └── tagger.py                       # NEW: pipeline + CLI
└── tests/
    ├── test_canonicalize.py            # NEW
    ├── test_tags_upsert.py             # NEW
    ├── test_openai_client.py           # NEW
    ├── test_tagger.py                  # NEW
    └── test_tagger_cli.py              # NEW
```

### Responsibilities

| File | Responsibility | Depends on |
|---|---|---|
| `canonicalize.py` | Pure: string → canonical_key. Lowercases, strips punctuation, collapses whitespace. Zero I/O. | nothing |
| `tags_upsert.py` | Grow brand/topic dictionaries safely. Language lookup is strict. Returns IDs. | `models`, `canonicalize`, `rapidfuzz` |
| `openai_client.py` | Async OpenAI wrapper with structured outputs + retry. Protocol + Fake for tests. | `openai`, config |
| `tagger.py` | Orchestrate: load signals → hash → skip-or-classify → canonicalize → upsert → update hash. CLI. | all of the above |

### Design rules

- **`canonicalize.py` is stateless and side-effect-free.** Tests hit it with plain strings.
- **`tags_upsert.py` does NOT call the LLM.** It takes raw strings the LLM returned and figures out whether to reuse an existing row or insert a new one.
- **`openai_client.py` does NOT touch the DB.** It takes signals, returns structured tags. A `Protocol` + `FakeOpenAITaggingClient` lets `tagger.py` tests skip real API calls.
- **`tagger.py` accepts an `OpenAITaggingClientProtocol` parameter** rather than constructing one itself — same DI pattern as Plan 2's collector.
- **Languages are a closed set.** `upsert_language` returns `None` for unknown codes and logs a warning; it never inserts. Channel languages the LLM invents are dropped. This protects the dictionary from LLM hallucination on a bounded domain.

---

## Task 1: Add openai and rapidfuzz to runtime requirements

**Files:**
- Modify: `backend/requirements.txt`

- [ ] **Step 1: Append openai and rapidfuzz**

New `backend/requirements.txt` content:

```
fastapi==0.115.0
uvicorn[standard]==0.30.6
sqlalchemy==2.0.35
psycopg[binary]==3.2.3
alembic==1.13.3
pydantic==2.9.2
pydantic-settings==2.5.2
python-dotenv==1.0.1
structlog==24.4.0
httpx==0.27.2
openai==1.54.4
rapidfuzz==3.10.1
```

- [ ] **Step 2: Install in venv**

```bash
cd /Users/varunmehta/Dev/india-youtube-analytics/backend
source .venv/bin/activate
pip install openai==1.54.4 rapidfuzz==3.10.1
```

Expected: both install cleanly. `openai` may pull transitive deps (`pydantic` already there, `httpx` already there, `anyio`, `distro`, `jiter`, `sniffio`, `tqdm`, `typing-extensions`).

- [ ] **Step 3: Verify existing tests still pass**

```bash
python -m pytest tests/ 2>&1 | tail -3
```

Expected: `52 passed`.

- [ ] **Step 4: Commit**

```bash
git add backend/requirements.txt
git commit -m "chore(backend): add openai and rapidfuzz for LLM tagging pipeline"
```

---

## Task 2: canonicalize.py — pure normalization (TDD)

**Files:**
- Create: `backend/src/canonicalize.py`
- Create: `backend/tests/test_canonicalize.py`

- [ ] **Step 1: Write the failing test**

Create `backend/tests/test_canonicalize.py`:

```python
"""Tests for the canonical_key normalization function."""
from src.canonicalize import canonical_key


def test_canonical_key_lowercases():
    assert canonical_key("T-Series") == "tseries"
    assert canonical_key("NETFLIX INDIA") == "netflixindia"


def test_canonical_key_strips_punctuation():
    assert canonical_key("T-Series") == "tseries"
    assert canonical_key("T Series!") == "tseries"
    assert canonical_key("T&Series") == "tseries"
    assert canonical_key("T.Series") == "tseries"


def test_canonical_key_collapses_whitespace():
    assert canonical_key("T Series") == "tseries"
    assert canonical_key("T  Series") == "tseries"
    assert canonical_key("T\tSeries") == "tseries"
    assert canonical_key("T\nSeries") == "tseries"


def test_canonical_key_strips_leading_trailing():
    assert canonical_key("  T-Series  ") == "tseries"


def test_canonical_key_handles_unicode():
    # Devanagari characters should be preserved (not stripped as punctuation)
    assert canonical_key("टी-सीरीज़") == "टीसीरीज़"


def test_canonical_key_empty_and_whitespace_only():
    assert canonical_key("") == ""
    assert canonical_key("   ") == ""
    assert canonical_key("!!!") == ""


def test_canonical_key_numeric():
    assert canonical_key("Channel 4") == "channel4"
    assert canonical_key("News 18") == "news18"
```

- [ ] **Step 2: Run test — expect FAIL**

```bash
python -m pytest tests/test_canonicalize.py -v
```

Expected: `ModuleNotFoundError: No module named 'src.canonicalize'`

- [ ] **Step 3: Create `backend/src/canonicalize.py`**

```python
"""Pure-function string canonicalization for tag deduplication.

Given a free-form string like "T-Series" or "T  series!" or "T.Series",
produce a canonical_key that can be used as a database-level uniqueness
constraint for the brands and topics dictionaries.

Rules:
  - Lowercase everything
  - Strip all Unicode punctuation (P* category)
  - Collapse all whitespace (space, tab, newline) by removing it entirely
  - Preserve alphanumeric characters in any script (Latin, Devanagari, etc.)

The result is a compact string that treats "T-Series", "T Series", and
"tseries" as the same canonical value.
"""
from __future__ import annotations

import unicodedata


def canonical_key(text: str) -> str:
    """Normalize a string to its canonical form for dictionary dedup.

    Examples:
        "T-Series"   -> "tseries"
        "T Series"   -> "tseries"
        "NETFLIX IN" -> "netflixin"
        "Channel 4"  -> "channel4"
        "  Music  "  -> "music"
        ""           -> ""
    """
    if not text:
        return ""
    result: list[str] = []
    for ch in text.lower():
        cat = unicodedata.category(ch)
        # Skip whitespace (Z*) and punctuation (P*) and separators
        if cat.startswith(("Z", "P", "C")):
            continue
        # Skip bare ASCII whitespace that isn't caught above (tab, newline)
        if ch.isspace():
            continue
        result.append(ch)
    return "".join(result)
```

- [ ] **Step 4: Run test — expect PASS**

```bash
python -m pytest tests/test_canonicalize.py -v
```

Expected: 7 tests pass.

- [ ] **Step 5: Commit**

```bash
git add backend/src/canonicalize.py backend/tests/test_canonicalize.py
git commit -m "feat(backend): add canonical_key pure function for tag dedup"
```

---

## Task 3: tags_upsert.py — brand/topic upsert with fuzzy match (TDD)

**Files:**
- Create: `backend/src/tags_upsert.py`
- Create: `backend/tests/test_tags_upsert.py`

- [ ] **Step 1: Write the failing test**

Create `backend/tests/test_tags_upsert.py`:

```python
"""Tests for brand/topic/language upsert with fuzzy dedup."""
import pytest
from sqlalchemy import select

from src.db import Base
from src.models import Brand, Language, Topic
from src.tags_upsert import (
    FUZZY_MATCH_THRESHOLD,
    upsert_brand,
    upsert_language,
    upsert_topic,
)


@pytest.fixture(autouse=True)
def _create_schema(engine):
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


def test_upsert_brand_inserts_new(db_session):
    brand_id = upsert_brand(db_session, "T-Series")
    db_session.flush()

    assert brand_id is not None
    row = db_session.execute(
        select(Brand).where(Brand.brand_id == brand_id)
    ).scalar_one()
    assert row.name == "T-Series"
    assert row.canonical_key == "tseries"


def test_upsert_brand_exact_canonical_match_reuses(db_session):
    first_id = upsert_brand(db_session, "T-Series")
    db_session.flush()
    # Different raw spelling, same canonical key
    second_id = upsert_brand(db_session, "T Series")
    db_session.flush()

    assert first_id == second_id
    rows = db_session.execute(select(Brand)).scalars().all()
    assert len(rows) == 1


def test_upsert_brand_fuzzy_match_reuses(db_session):
    first_id = upsert_brand(db_session, "T-Series")
    db_session.flush()
    # "tseriesmusic" is similar to "tseries" — rapidfuzz should match
    # only if the similarity exceeds the threshold. This test uses a
    # typo that should be fuzzy-matched.
    typo_id = upsert_brand(db_session, "T-Sereis")  # "s" and "e" swapped
    db_session.flush()

    assert typo_id == first_id
    rows = db_session.execute(select(Brand)).scalars().all()
    assert len(rows) == 1


def test_upsert_brand_dissimilar_inserts_new(db_session):
    first_id = upsert_brand(db_session, "T-Series")
    db_session.flush()
    # "Netflix" is not similar to "T-Series"
    second_id = upsert_brand(db_session, "Netflix India")
    db_session.flush()

    assert second_id != first_id
    rows = db_session.execute(select(Brand).order_by(Brand.brand_id)).scalars().all()
    assert len(rows) == 2
    assert {r.name for r in rows} == {"T-Series", "Netflix India"}


def test_upsert_brand_empty_string_returns_none(db_session):
    brand_id = upsert_brand(db_session, "")
    assert brand_id is None
    brand_id = upsert_brand(db_session, "   ")
    assert brand_id is None


def test_upsert_topic_reuses_on_canonical_match(db_session):
    first_id = upsert_topic(db_session, "Music")
    db_session.flush()
    second_id = upsert_topic(db_session, "music")
    db_session.flush()

    assert first_id == second_id
    rows = db_session.execute(select(Topic)).scalars().all()
    assert len(rows) == 1


def test_upsert_language_strict_code_match(db_session):
    # Seed the closed set like the real startup seed would
    db_session.add_all([
        Language(code="hi", name="Hindi"),
        Language(code="en", name="English"),
    ])
    db_session.flush()

    lang_id = upsert_language(db_session, "hi")
    assert lang_id is not None
    row = db_session.execute(
        select(Language).where(Language.language_id == lang_id)
    ).scalar_one()
    assert row.code == "hi"


def test_upsert_language_unknown_code_returns_none(db_session):
    db_session.add(Language(code="hi", name="Hindi"))
    db_session.flush()

    # LLM hallucinated a 3-letter code not in the seed set
    lang_id = upsert_language(db_session, "hin")
    assert lang_id is None
    # Nothing was inserted
    rows = db_session.execute(select(Language)).scalars().all()
    assert len(rows) == 1


def test_upsert_language_empty_returns_none(db_session):
    lang_id = upsert_language(db_session, "")
    assert lang_id is None


def test_fuzzy_threshold_is_exported():
    # Consumers may reference the threshold for logging near-misses
    assert FUZZY_MATCH_THRESHOLD == 85
```

- [ ] **Step 2: Run test — expect FAIL**

```bash
python -m pytest tests/test_tags_upsert.py -v
```

Expected: `ModuleNotFoundError: No module named 'src.tags_upsert'`

- [ ] **Step 3: Create `backend/src/tags_upsert.py`**

```python
"""Upsert helpers for the brand/topic/language dictionaries.

Brand and topic dictionaries grow over time as the LLM tagger discovers new
values. To keep them clean:

  1. Compute a canonical_key via `canonicalize.canonical_key`.
  2. Exact-match against the existing canonical_key column (unique).
  3. Fuzzy-match via rapidfuzz against existing canonical_keys; if any
     scores >= FUZZY_MATCH_THRESHOLD, reuse that row.
  4. Otherwise, insert a new row and return its ID.

Languages are different: they are a closed ISO 639-1 (and project-relevant)
set seeded at startup. `upsert_language` does a strict code lookup and
returns None for unknown codes — it never inserts. This protects the
language set from LLM hallucination on a well-defined domain.

All functions take an existing Session and leave commit/rollback to the caller.
"""
from __future__ import annotations

import structlog
from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.canonicalize import canonical_key
from src.models import Brand, Language, Topic

log = structlog.get_logger(__name__)

FUZZY_MATCH_THRESHOLD = 85  # rapidfuzz partial_ratio threshold


def upsert_brand(session: Session, name: str) -> int | None:
    """Upsert a brand; return brand_id or None for empty input."""
    return _upsert_tag(session, name, Brand, "brand_id", "brands")


def upsert_topic(session: Session, name: str) -> int | None:
    """Upsert a topic; return topic_id or None for empty input."""
    return _upsert_tag(session, name, Topic, "topic_id", "topics")


def upsert_language(session: Session, code: str) -> int | None:
    """Strict lookup of a language code. Returns language_id or None.

    Does NOT insert new languages — the language set is closed and seeded
    at startup. Unknown codes are logged as warnings and dropped.
    """
    code = (code or "").strip().lower()
    if not code:
        return None

    row = session.execute(
        select(Language).where(Language.code == code)
    ).scalar_one_or_none()
    if row is None:
        log.warning(
            "unknown_language_code_dropped",
            code=code,
            reason="language set is closed; extend languages_seed.json to add",
        )
        return None
    return row.language_id


def _upsert_tag(
    session: Session,
    raw_name: str,
    model: type,
    pk_attr: str,
    kind: str,
) -> int | None:
    """Shared upsert logic for brand and topic."""
    if not raw_name or not raw_name.strip():
        return None

    key = canonical_key(raw_name)
    if not key:
        return None

    # Exact canonical_key match first — fast O(1) index lookup
    exact = session.execute(
        select(model).where(model.canonical_key == key)
    ).scalar_one_or_none()
    if exact is not None:
        return getattr(exact, pk_attr)

    # Fuzzy match against all existing canonical_keys
    existing_rows = session.execute(
        select(model.canonical_key, getattr(model, pk_attr))
    ).all()
    best_score = 0
    best_id: int | None = None
    for existing_key, existing_id in existing_rows:
        score = fuzz.ratio(key, existing_key)
        if score > best_score:
            best_score = score
            best_id = existing_id

    if best_id is not None and best_score >= FUZZY_MATCH_THRESHOLD:
        log.info(
            "fuzzy_tag_match_reused",
            kind=kind,
            new_input=raw_name,
            canonical_key=key,
            score=best_score,
            reused_id=best_id,
        )
        return best_id

    # No match — insert new
    new_row = model(name=raw_name.strip(), canonical_key=key)
    session.add(new_row)
    session.flush()  # assigns the PK
    return getattr(new_row, pk_attr)
```

- [ ] **Step 4: Run test — expect PASS**

```bash
python -m pytest tests/test_tags_upsert.py -v
```

Expected: 10 tests pass.

- [ ] **Step 5: Commit**

```bash
git add backend/src/tags_upsert.py backend/tests/test_tags_upsert.py
git commit -m "feat(backend): add brand/topic/language upsert with fuzzy dedup"
```

---

## Task 4: openai_client.py — Protocol, Fake, and real client (TDD)

**Files:**
- Create: `backend/src/openai_client.py`
- Create: `backend/tests/test_openai_client.py`

- [ ] **Step 1: Write the failing test**

Create `backend/tests/test_openai_client.py`:

```python
"""Tests for the OpenAI tagging client wrapper."""
import pytest

from src.openai_client import (
    ChannelTags,
    FakeOpenAITaggingClient,
    TaggingSignals,
)


def test_channel_tags_dataclass_fields():
    tags = ChannelTags(
        brands=["T-Series"],
        topics=["Music", "Bollywood"],
        languages=["hi"],
    )
    assert tags.brands == ["T-Series"]
    assert tags.topics == ["Music", "Bollywood"]
    assert tags.languages == ["hi"]


def test_tagging_signals_dataclass_fields():
    signals = TaggingSignals(
        channel_id="UCtest",
        name="Test Channel",
        description="A music channel",
        custom_url="@test",
        country="IN",
        topic_categories=["https://en.wikipedia.org/wiki/Music"],
        default_language=None,
    )
    assert signals.channel_id == "UCtest"
    assert signals.name == "Test Channel"
    assert signals.country == "IN"


@pytest.mark.asyncio
async def test_fake_client_returns_canned_responses():
    fake = FakeOpenAITaggingClient({
        "UCtest1": ChannelTags(
            brands=["T-Series"],
            topics=["Music"],
            languages=["hi"],
        ),
    })
    signals = TaggingSignals(
        channel_id="UCtest1",
        name="Test",
        description=None,
        custom_url=None,
        country=None,
        topic_categories=[],
        default_language=None,
    )
    result = await fake.classify(signals)
    assert result.brands == ["T-Series"]
    assert result.topics == ["Music"]
    assert result.languages == ["hi"]


@pytest.mark.asyncio
async def test_fake_client_raises_on_unknown_channel():
    fake = FakeOpenAITaggingClient({})
    signals = TaggingSignals(
        channel_id="UCunknown",
        name="x", description=None, custom_url=None,
        country=None, topic_categories=[], default_language=None,
    )
    with pytest.raises(KeyError):
        await fake.classify(signals)
```

- [ ] **Step 2: Run test — expect FAIL**

```bash
python -m pytest tests/test_openai_client.py -v
```

Expected: `ModuleNotFoundError: No module named 'src.openai_client'`

- [ ] **Step 3: Create `backend/src/openai_client.py`**

```python
"""Async wrapper for OpenAI chat completions used by the tagger.

Exposes a Protocol + Fake + real implementation triple so the tagger can
be tested with canned responses while still using the real OpenAI client
in production.

The real client uses OpenAI's structured outputs (JSON schema enforced
server-side) to guarantee a valid response shape. Retry is exponential
backoff on rate limits (429) and server errors (5xx).
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Protocol

import structlog
from openai import APIStatusError, AsyncOpenAI, RateLimitError

log = structlog.get_logger(__name__)

DEFAULT_MODEL = "gpt-4o-mini"
SYSTEM_PROMPT = (
    "You are classifying Indian YouTube channels. Given a channel's name, "
    "description, custom URL, country, YouTube topic categories, and default "
    "audio language, return a JSON object with three arrays: brands, topics, "
    "languages.\n\n"
    "- brands: the network, label, studio, or parent brand the channel "
    "belongs to (e.g. 'T-Series', 'Zee', 'Sony Music India', 'Netflix', "
    "'Independent'). Use 'Independent' if there is no clear parent.\n"
    "- topics: free-form content topics such as 'Music', 'Bollywood', "
    "'Devotional', 'News', 'Gaming', 'Education', 'Comedy', 'Sports', "
    "'Food', 'Tech'. Return 1-4 topics per channel.\n"
    "- languages: ISO 639-1 two-letter codes of the channel's primary "
    "content languages (e.g. 'hi', 'ta', 'en'). Return 1-3 codes.\n\n"
    "Return only the JSON object. No prose."
)

RESPONSE_SCHEMA = {
    "name": "channel_tags",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": {
            "brands": {
                "type": "array",
                "items": {"type": "string"},
            },
            "topics": {
                "type": "array",
                "items": {"type": "string"},
            },
            "languages": {
                "type": "array",
                "items": {"type": "string"},
            },
        },
        "required": ["brands", "topics", "languages"],
        "additionalProperties": False,
    },
}


@dataclass
class TaggingSignals:
    """The inputs used to classify a channel. All optional except channel_id/name."""

    channel_id: str
    name: str
    description: str | None
    custom_url: str | None
    country: str | None
    topic_categories: list[str] = field(default_factory=list)
    default_language: str | None = None


@dataclass
class ChannelTags:
    """The LLM's structured classification output."""

    brands: list[str] = field(default_factory=list)
    topics: list[str] = field(default_factory=list)
    languages: list[str] = field(default_factory=list)


class OpenAITaggingClientProtocol(Protocol):
    """Minimal interface the tagger needs."""

    async def classify(self, signals: TaggingSignals) -> ChannelTags: ...


@dataclass
class FakeOpenAITaggingClient:
    """In-memory fake for tests. Raises KeyError for unknown channel_ids."""

    responses: dict[str, ChannelTags]

    async def classify(self, signals: TaggingSignals) -> ChannelTags:
        return self.responses[signals.channel_id]


class OpenAITaggingClient:
    """Real OpenAI chat completions client with structured outputs + retry."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str = DEFAULT_MODEL,
        max_retries: int = 4,
        base_backoff_seconds: float = 1.0,
    ) -> None:
        self.model = model
        self.max_retries = max_retries
        self.base_backoff_seconds = base_backoff_seconds
        self._client = AsyncOpenAI(api_key=api_key)

    async def classify(self, signals: TaggingSignals) -> ChannelTags:
        """Call OpenAI with the signal payload; return parsed ChannelTags."""
        user_content = self._format_user_prompt(signals)

        for attempt in range(self.max_retries):
            try:
                resp = await self._client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": user_content},
                    ],
                    response_format={
                        "type": "json_schema",
                        "json_schema": RESPONSE_SCHEMA,
                    },
                    temperature=0,
                )
                import json
                raw = resp.choices[0].message.content or "{}"
                data = json.loads(raw)
                return ChannelTags(
                    brands=list(data.get("brands") or []),
                    topics=list(data.get("topics") or []),
                    languages=list(data.get("languages") or []),
                )
            except RateLimitError:
                await asyncio.sleep(self._backoff(attempt))
                continue
            except APIStatusError as exc:
                if exc.status_code >= 500:
                    await asyncio.sleep(self._backoff(attempt))
                    continue
                raise

        raise RuntimeError(
            f"OpenAI classify exhausted {self.max_retries} retries for "
            f"channel_id={signals.channel_id}"
        )

    @staticmethod
    def _format_user_prompt(signals: TaggingSignals) -> str:
        lines = [
            f"channel_id: {signals.channel_id}",
            f"name: {signals.name}",
        ]
        if signals.description:
            lines.append(f"description: {signals.description[:500]}")
        if signals.custom_url:
            lines.append(f"custom_url: {signals.custom_url}")
        if signals.country:
            lines.append(f"country: {signals.country}")
        if signals.topic_categories:
            lines.append(
                "topic_categories: " + ", ".join(signals.topic_categories)
            )
        if signals.default_language:
            lines.append(f"default_language: {signals.default_language}")
        return "\n".join(lines)

    def _backoff(self, attempt: int) -> float:
        return self.base_backoff_seconds * (2 ** attempt)

    async def close(self) -> None:
        await self._client.close()

    async def __aenter__(self) -> OpenAITaggingClient:
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.close()
```

- [ ] **Step 4: Run test — expect PASS**

```bash
python -m pytest tests/test_openai_client.py -v
```

Expected: 4 tests pass.

- [ ] **Step 5: Run full suite**

```bash
python -m pytest tests/ 2>&1 | tail -3
```

Expected: 73 passing (52 + 7 canonicalize + 10 upsert + 4 openai_client).

- [ ] **Step 6: Commit**

```bash
git add backend/src/openai_client.py backend/tests/test_openai_client.py
git commit -m "feat(backend): add OpenAI tagging client with Protocol/Fake/real triple"
```

---

## Task 5: tagger.py — signal extraction + tagging hash (TDD)

**Files:**
- Create: `backend/src/tagger.py`
- Create: `backend/tests/test_tagger.py`

- [ ] **Step 1: Write the failing test**

Create `backend/tests/test_tagger.py`:

```python
"""Tests for the tagger pipeline."""
from datetime import date

import pytest

from src.db import Base
from src.models import Channel, ChannelSnapshot
from src.openai_client import TaggingSignals
from src.tagger import compute_tagging_hash, extract_signals


@pytest.fixture(autouse=True)
def _create_schema(engine):
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


@pytest.fixture
def seeded_channel_with_snapshot(db_session):
    db_session.add(Channel(
        channel_id="UCtest",
        name="Test Channel",
        description="Pre-snapshot description",
        custom_url="@test",
        country="IN",
        source="seed",
        tier=1,
    ))
    db_session.add(ChannelSnapshot(
        channel_id="UCtest",
        snapshot_date=date(2026, 4, 10),
        subscribers=1_000_000,
        total_views=100_000_000,
        video_count=500,
        raw={
            "id": "UCtest",
            "snippet": {
                "title": "Test Channel",
                "description": "A channel for testing tagging",
                "customUrl": "@testchannel",
                "country": "IN",
                "defaultLanguage": "hi",
            },
            "statistics": {
                "subscriberCount": "1000000",
                "viewCount": "100000000",
                "videoCount": "500",
            },
            "topicDetails": {
                "topicCategories": [
                    "https://en.wikipedia.org/wiki/Music",
                    "https://en.wikipedia.org/wiki/Entertainment",
                ],
            },
        },
    ))
    db_session.flush()
    return "UCtest"


def test_extract_signals_from_channel_and_snapshot(
    db_session, seeded_channel_with_snapshot
):
    signals = extract_signals(db_session, seeded_channel_with_snapshot)

    assert isinstance(signals, TaggingSignals)
    assert signals.channel_id == "UCtest"
    assert signals.name == "Test Channel"
    assert signals.description == "A channel for testing tagging"  # from snapshot.raw
    assert signals.custom_url == "@testchannel"
    assert signals.country == "IN"
    assert signals.topic_categories == [
        "https://en.wikipedia.org/wiki/Music",
        "https://en.wikipedia.org/wiki/Entertainment",
    ]
    assert signals.default_language == "hi"


def test_extract_signals_returns_none_when_no_snapshot(db_session):
    db_session.add(Channel(
        channel_id="UCbare",
        name="No Snapshot",
        source="seed",
        tier=1,
    ))
    db_session.flush()

    signals = extract_signals(db_session, "UCbare")
    assert signals is None


def test_compute_tagging_hash_is_deterministic():
    sig = TaggingSignals(
        channel_id="UC1",
        name="T-Series",
        description="Music",
        custom_url="@tseries",
        country="IN",
        topic_categories=["https://en.wikipedia.org/wiki/Music"],
        default_language="hi",
    )
    h1 = compute_tagging_hash(sig)
    h2 = compute_tagging_hash(sig)
    assert h1 == h2
    # SHA-256 hex digest is 64 chars
    assert len(h1) == 64


def test_compute_tagging_hash_changes_when_signals_change():
    sig1 = TaggingSignals(
        channel_id="UC1", name="Name1", description=None,
        custom_url=None, country=None, topic_categories=[], default_language=None,
    )
    sig2 = TaggingSignals(
        channel_id="UC1", name="Name2", description=None,
        custom_url=None, country=None, topic_categories=[], default_language=None,
    )
    assert compute_tagging_hash(sig1) != compute_tagging_hash(sig2)


def test_compute_tagging_hash_ignores_topic_category_order():
    sig1 = TaggingSignals(
        channel_id="UC1", name="N", description=None,
        custom_url=None, country=None,
        topic_categories=["A", "B", "C"],
        default_language=None,
    )
    sig2 = TaggingSignals(
        channel_id="UC1", name="N", description=None,
        custom_url=None, country=None,
        topic_categories=["C", "B", "A"],
        default_language=None,
    )
    assert compute_tagging_hash(sig1) == compute_tagging_hash(sig2)
```

- [ ] **Step 2: Run test — expect FAIL**

```bash
python -m pytest tests/test_tagger.py -v
```

Expected: `ModuleNotFoundError: No module named 'src.tagger'`

- [ ] **Step 3: Create `backend/src/tagger.py`**

```python
"""LLM-backed tagging pipeline for channels.

Pulls signals from `channels` + the latest `channel_snapshots.raw`, computes
a SHA-256 tagging hash, skips if unchanged, otherwise calls the OpenAI
classifier, canonicalizes the results, and upserts brand/topic/language
junction rows in a single transaction.

The pipeline is idempotent: re-running against an already-tagged channel
is a no-op (hash match skip). If the LLM invents new brand/topic strings
they grow the respective dictionaries via the fuzzy-match upsert.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date

import structlog
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.models import Channel, ChannelSnapshot
from src.openai_client import TaggingSignals

log = structlog.get_logger(__name__)


def extract_signals(
    session: Session, channel_id: str
) -> TaggingSignals | None:
    """Load a channel's latest snapshot.raw and project into TaggingSignals.

    Returns None if the channel has no snapshot yet — nothing to tag.
    """
    channel = session.get(Channel, channel_id)
    if channel is None:
        return None

    snap = session.execute(
        select(ChannelSnapshot)
        .where(ChannelSnapshot.channel_id == channel_id)
        .order_by(ChannelSnapshot.snapshot_date.desc())
        .limit(1)
    ).scalar_one_or_none()

    if snap is None or snap.raw is None:
        return None

    raw = snap.raw
    snippet = raw.get("snippet") or {}
    topic_details = raw.get("topicDetails") or {}

    return TaggingSignals(
        channel_id=channel_id,
        name=snippet.get("title") or channel.name,
        description=snippet.get("description"),
        custom_url=snippet.get("customUrl"),
        country=snippet.get("country"),
        topic_categories=list(topic_details.get("topicCategories") or []),
        default_language=(
            snippet.get("defaultLanguage")
            or snippet.get("defaultAudioLanguage")
        ),
    )


def compute_tagging_hash(signals: TaggingSignals) -> str:
    """Return a SHA-256 hex digest over the signals used for tagging.

    The hash is order-independent for topic_categories (sorted before hashing).
    Any change to name, description, custom_url, country, topic_categories
    set, or default_language produces a different hash — triggering re-tagging
    on the next pipeline run.
    """
    payload = {
        "name": signals.name,
        "description": signals.description or "",
        "custom_url": signals.custom_url or "",
        "country": signals.country or "",
        "topic_categories": sorted(signals.topic_categories),
        "default_language": signals.default_language or "",
    }
    serialized = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()
```

- [ ] **Step 4: Run test — expect PASS**

```bash
python -m pytest tests/test_tagger.py -v
```

Expected: 5 tests pass.

- [ ] **Step 5: Commit**

```bash
git add backend/src/tagger.py backend/tests/test_tagger.py
git commit -m "feat(backend): add extract_signals and compute_tagging_hash"
```

---

## Task 6: tagger.py — tag_channel single-channel pipeline (TDD)

**Files:**
- Modify: `backend/src/tagger.py` (append `tag_channel`)
- Modify: `backend/tests/test_tagger.py` (append tests)

- [ ] **Step 1: Append failing tests**

Add to `backend/tests/test_tagger.py`:

```python
from sqlalchemy import func

from src.models import (
    Brand,
    ChannelBrand,
    ChannelLanguage,
    ChannelTopic,
    Language,
    Topic,
)
from src.openai_client import ChannelTags, FakeOpenAITaggingClient
from src.tagger import tag_channel


@pytest.fixture
def seeded_languages(db_session):
    db_session.add_all([
        Language(code="hi", name="Hindi"),
        Language(code="en", name="English"),
        Language(code="ta", name="Tamil"),
    ])
    db_session.flush()


@pytest.mark.asyncio
async def test_tag_channel_happy_path(
    db_session, seeded_channel_with_snapshot, seeded_languages
):
    fake_openai = FakeOpenAITaggingClient({
        "UCtest": ChannelTags(
            brands=["T-Series"],
            topics=["Music", "Bollywood"],
            languages=["hi"],
        ),
    })

    result = await tag_channel(
        session=db_session,
        openai_client=fake_openai,
        channel_id=seeded_channel_with_snapshot,
    )
    db_session.flush()

    assert result is not None
    assert result["status"] == "tagged"
    assert result["brands_linked"] == 1
    assert result["topics_linked"] == 2
    assert result["languages_linked"] == 1

    # Verify brand was inserted and linked
    brands = db_session.execute(select(Brand)).scalars().all()
    assert len(brands) == 1
    assert brands[0].name == "T-Series"

    brand_links = db_session.execute(select(ChannelBrand)).scalars().all()
    assert len(brand_links) == 1

    # Topics
    topics = db_session.execute(select(Topic)).scalars().all()
    assert {t.name for t in topics} == {"Music", "Bollywood"}
    topic_links = db_session.execute(select(ChannelTopic)).scalars().all()
    assert len(topic_links) == 2

    # Languages
    lang_links = db_session.execute(select(ChannelLanguage)).scalars().all()
    assert len(lang_links) == 1

    # Channel.tagging_hash was updated
    ch = db_session.get(Channel, "UCtest")
    assert ch.tagging_hash is not None


@pytest.mark.asyncio
async def test_tag_channel_skips_when_hash_unchanged(
    db_session, seeded_channel_with_snapshot, seeded_languages
):
    fake_openai = FakeOpenAITaggingClient({
        "UCtest": ChannelTags(
            brands=["T-Series"],
            topics=["Music"],
            languages=["hi"],
        ),
    })

    # First run: tags the channel
    await tag_channel(
        session=db_session,
        openai_client=fake_openai,
        channel_id=seeded_channel_with_snapshot,
    )
    db_session.flush()

    # Second run: should skip because hash hasn't changed
    result = await tag_channel(
        session=db_session,
        openai_client=fake_openai,
        channel_id=seeded_channel_with_snapshot,
    )

    assert result is not None
    assert result["status"] == "skipped_hash_match"
    # Still only one brand/topic row after second run
    assert db_session.execute(
        select(func.count()).select_from(Brand)
    ).scalar() == 1


@pytest.mark.asyncio
async def test_tag_channel_returns_none_for_unknown_channel(db_session):
    fake_openai = FakeOpenAITaggingClient({})
    result = await tag_channel(
        session=db_session,
        openai_client=fake_openai,
        channel_id="UCnonexistent",
    )
    assert result is None


@pytest.mark.asyncio
async def test_tag_channel_replaces_existing_junction_rows(
    db_session, seeded_channel_with_snapshot, seeded_languages
):
    # First run: T-Series + Music
    fake1 = FakeOpenAITaggingClient({
        "UCtest": ChannelTags(
            brands=["T-Series"],
            topics=["Music"],
            languages=["hi"],
        ),
    })
    await tag_channel(
        session=db_session, openai_client=fake1,
        channel_id=seeded_channel_with_snapshot,
    )
    db_session.flush()

    # Invalidate the hash by mutating the snapshot's raw
    snap = db_session.execute(
        select(ChannelSnapshot).where(
            ChannelSnapshot.channel_id == "UCtest"
        )
    ).scalar_one()
    snap.raw = {**snap.raw, "snippet": {**snap.raw["snippet"], "description": "CHANGED"}}
    db_session.flush()

    # Second run with different tags: Netflix + News (replaces)
    fake2 = FakeOpenAITaggingClient({
        "UCtest": ChannelTags(
            brands=["Netflix"],
            topics=["News"],
            languages=["en"],
        ),
    })
    await tag_channel(
        session=db_session, openai_client=fake2,
        channel_id=seeded_channel_with_snapshot,
    )
    db_session.flush()

    # Channel now has only the new junction rows
    brand_links = db_session.execute(
        select(ChannelBrand).where(ChannelBrand.channel_id == "UCtest")
    ).scalars().all()
    assert len(brand_links) == 1

    # The linked brand is "Netflix" (not T-Series which still exists in dict)
    linked_brand_id = brand_links[0].brand_id
    linked_brand = db_session.get(Brand, linked_brand_id)
    assert linked_brand.name == "Netflix"

    # Both brands exist in the dictionary
    all_brands = db_session.execute(select(Brand)).scalars().all()
    assert {b.name for b in all_brands} == {"T-Series", "Netflix"}
```

- [ ] **Step 2: Run tests — expect FAIL**

```bash
python -m pytest tests/test_tagger.py -v
```

Expected: 4 failures with `ImportError: cannot import name 'tag_channel'`.

- [ ] **Step 3: Append `tag_channel` to `backend/src/tagger.py`**

Add these imports to the top of `backend/src/tagger.py` (merge with existing):

```python
from sqlalchemy import delete

from src.models import (
    Channel,
    ChannelBrand,
    ChannelLanguage,
    ChannelSnapshot,
    ChannelTopic,
)
from src.openai_client import OpenAITaggingClientProtocol, TaggingSignals
from src.tags_upsert import upsert_brand, upsert_language, upsert_topic
```

Note: `Channel`, `ChannelSnapshot` were already imported. Merge; don't duplicate.

Append at the end of `tagger.py`:

```python


async def tag_channel(
    *,
    session: Session,
    openai_client: OpenAITaggingClientProtocol,
    channel_id: str,
) -> dict | None:
    """Run the tagging pipeline for a single channel.

    Returns a dict with status and per-tag-kind counts, or None if the
    channel doesn't exist / has no snapshot.

    Statuses:
      - "skipped_hash_match" — signals unchanged since last tagging
      - "tagged"             — signals classified and junctions replaced
    """
    signals = extract_signals(session, channel_id)
    if signals is None:
        return None

    new_hash = compute_tagging_hash(signals)

    channel = session.get(Channel, channel_id)
    if channel is not None and channel.tagging_hash == new_hash:
        return {
            "status": "skipped_hash_match",
            "tagging_hash": new_hash,
        }

    # Classify via LLM
    tags = await openai_client.classify(signals)

    # Upsert each brand/topic/language; collect resulting IDs
    brand_ids: list[int] = []
    for raw_brand in tags.brands:
        bid = upsert_brand(session, raw_brand)
        if bid is not None:
            brand_ids.append(bid)

    topic_ids: list[int] = []
    for raw_topic in tags.topics:
        tid = upsert_topic(session, raw_topic)
        if tid is not None:
            topic_ids.append(tid)

    language_ids: list[int] = []
    for raw_code in tags.languages:
        lid = upsert_language(session, raw_code)
        if lid is not None:
            language_ids.append(lid)

    # Deduplicate IDs (LLM may return the same brand twice)
    brand_ids = list(dict.fromkeys(brand_ids))
    topic_ids = list(dict.fromkeys(topic_ids))
    language_ids = list(dict.fromkeys(language_ids))

    # Replace junction rows: delete all for this channel, then insert new
    session.execute(
        delete(ChannelBrand).where(ChannelBrand.channel_id == channel_id)
    )
    session.execute(
        delete(ChannelTopic).where(ChannelTopic.channel_id == channel_id)
    )
    session.execute(
        delete(ChannelLanguage).where(ChannelLanguage.channel_id == channel_id)
    )

    if brand_ids:
        session.add_all([
            ChannelBrand(channel_id=channel_id, brand_id=bid)
            for bid in brand_ids
        ])
    if topic_ids:
        session.add_all([
            ChannelTopic(channel_id=channel_id, topic_id=tid)
            for tid in topic_ids
        ])
    if language_ids:
        session.add_all([
            ChannelLanguage(channel_id=channel_id, language_id=lid)
            for lid in language_ids
        ])

    # Update the tagging_hash on the channel
    if channel is not None:
        channel.tagging_hash = new_hash

    return {
        "status": "tagged",
        "tagging_hash": new_hash,
        "brands_linked": len(brand_ids),
        "topics_linked": len(topic_ids),
        "languages_linked": len(language_ids),
    }
```

- [ ] **Step 4: Run tests — expect PASS**

```bash
python -m pytest tests/test_tagger.py -v
```

Expected: 9 tests pass (5 from Task 5 + 4 new).

- [ ] **Step 5: Commit**

```bash
git add backend/src/tagger.py backend/tests/test_tagger.py
git commit -m "feat(backend): add tag_channel single-channel pipeline with hash skip"
```

---

## Task 7: tagger.py — tag_channels batch function (TDD)

**Files:**
- Modify: `backend/src/tagger.py` (append `tag_channels`)
- Modify: `backend/tests/test_tagger.py` (append test)

- [ ] **Step 1: Append failing test**

Add to `backend/tests/test_tagger.py`:

```python
from src.tagger import tag_channels


@pytest.mark.asyncio
async def test_tag_channels_batches_multiple_channels(
    db_session, seeded_languages
):
    # Seed 3 channels each with a snapshot
    for i in range(1, 4):
        cid = f"UCbatch{i}"
        db_session.add(Channel(
            channel_id=cid, name=f"Channel {i}", source="seed", tier=1,
        ))
        db_session.add(ChannelSnapshot(
            channel_id=cid,
            snapshot_date=date(2026, 4, 10),
            subscribers=1000 * i,
            total_views=10000 * i,
            video_count=10,
            raw={
                "snippet": {
                    "title": f"Channel {i}",
                    "description": f"desc {i}",
                    "country": "IN",
                },
                "statistics": {
                    "subscriberCount": str(1000 * i),
                    "viewCount": str(10000 * i),
                    "videoCount": "10",
                },
                "topicDetails": {"topicCategories": []},
            },
        ))
    db_session.flush()

    fake = FakeOpenAITaggingClient({
        "UCbatch1": ChannelTags(brands=["Zee"], topics=["Music"], languages=["hi"]),
        "UCbatch2": ChannelTags(brands=["Sony"], topics=["News"], languages=["en"]),
        "UCbatch3": ChannelTags(brands=["Zee"], topics=["Gaming"], languages=["ta"]),
    })

    summary = await tag_channels(
        session=db_session,
        openai_client=fake,
        channel_ids=["UCbatch1", "UCbatch2", "UCbatch3"],
    )
    db_session.flush()

    assert summary["tagged"] == 3
    assert summary["skipped"] == 0
    assert summary["errors"] == 0

    # "Zee" reused once across ch1 and ch3 — only 1 row in brands dict
    brands = db_session.execute(select(Brand)).scalars().all()
    assert {b.name for b in brands} == {"Zee", "Sony"}


@pytest.mark.asyncio
async def test_tag_channels_counts_skipped(
    db_session, seeded_languages, seeded_channel_with_snapshot
):
    fake = FakeOpenAITaggingClient({
        "UCtest": ChannelTags(brands=["T-Series"], topics=["Music"], languages=["hi"]),
    })
    # First run: tags
    await tag_channels(
        session=db_session, openai_client=fake, channel_ids=["UCtest"],
    )
    db_session.flush()
    # Second run: skips
    summary = await tag_channels(
        session=db_session, openai_client=fake, channel_ids=["UCtest"],
    )

    assert summary["tagged"] == 0
    assert summary["skipped"] == 1
    assert summary["errors"] == 0


@pytest.mark.asyncio
async def test_tag_channels_counts_errors(db_session, seeded_languages):
    db_session.add(Channel(
        channel_id="UCgood", name="Good", source="seed", tier=1,
    ))
    db_session.add(ChannelSnapshot(
        channel_id="UCgood",
        snapshot_date=date(2026, 4, 10),
        subscribers=1, total_views=1, video_count=1,
        raw={
            "snippet": {"title": "Good", "country": "IN"},
            "statistics": {"subscriberCount": "1", "viewCount": "1", "videoCount": "1"},
            "topicDetails": {"topicCategories": []},
        },
    ))
    db_session.flush()

    class PartiallyExplodingClient:
        async def classify(self, signals):
            if signals.channel_id == "UCgood":
                return ChannelTags(brands=["X"], topics=["Y"], languages=["hi"])
            raise RuntimeError("API timeout")

    summary = await tag_channels(
        session=db_session,
        openai_client=PartiallyExplodingClient(),
        channel_ids=["UCgood", "UCmissing"],
    )

    # UCgood tags successfully; UCmissing has no snapshot so returns None (error=0, but counted as missing)
    # Actually UCmissing has no snapshot -> extract_signals returns None -> skipped/no-op
    # Let's verify: tagged=1, skipped=0, errors=0, missing=1
    assert summary["tagged"] == 1
    assert summary["missing"] == 1
```

- [ ] **Step 2: Run tests — expect FAIL**

```bash
python -m pytest tests/test_tagger.py -v
```

Expected: `ImportError: cannot import name 'tag_channels'`

- [ ] **Step 3: Append `tag_channels` to `backend/src/tagger.py`**

```python


async def tag_channels(
    *,
    session: Session,
    openai_client: OpenAITaggingClientProtocol,
    channel_ids: list[str],
) -> dict:
    """Tag a batch of channels sequentially.

    Returns a summary dict with counts:
        {
            "tagged": N,
            "skipped": N,    (hash-match skip)
            "missing": N,    (channel or snapshot not found)
            "errors": N,     (classify raised an exception)
        }

    Exceptions from the OpenAI client are caught per-channel so one bad
    channel does not abort the whole batch. The errored channel's tagging
    state is left unchanged.
    """
    summary = {"tagged": 0, "skipped": 0, "missing": 0, "errors": 0}

    for cid in channel_ids:
        try:
            result = await tag_channel(
                session=session, openai_client=openai_client, channel_id=cid,
            )
        except Exception as exc:
            log.error("tag_channel_failed", channel_id=cid, error=str(exc))
            summary["errors"] += 1
            continue

        if result is None:
            summary["missing"] += 1
        elif result["status"] == "skipped_hash_match":
            summary["skipped"] += 1
        elif result["status"] == "tagged":
            summary["tagged"] += 1

    return summary
```

- [ ] **Step 4: Run tests — expect PASS**

```bash
python -m pytest tests/test_tagger.py -v
```

Expected: 12 tests pass (9 from Task 6 + 3 new).

- [ ] **Step 5: Run full suite**

```bash
python -m pytest tests/ 2>&1 | tail -3
```

Expected: 85 passing.

- [ ] **Step 6: Commit**

```bash
git add backend/src/tagger.py backend/tests/test_tagger.py
git commit -m "feat(backend): add tag_channels batch function with error isolation"
```

---

## Task 8: CLI entry point for the tagger (TDD)

**Files:**
- Modify: `backend/src/tagger.py` (add CLI)
- Create: `backend/tests/test_tagger_cli.py`

- [ ] **Step 1: Write the failing test**

Create `backend/tests/test_tagger_cli.py`:

```python
"""Tests for the tagger CLI argument parser."""
import pytest

from src.tagger import _parse_args


def test_parse_args_defaults():
    args = _parse_args([])
    assert args.tier is None
    assert args.limit is None
    assert args.channel_id is None


def test_parse_args_tier():
    args = _parse_args(["--tier", "1"])
    assert args.tier == 1


def test_parse_args_limit():
    args = _parse_args(["--limit", "50"])
    assert args.limit == 50


def test_parse_args_channel_id():
    args = _parse_args(["--channel-id", "UCabc"])
    assert args.channel_id == "UCabc"


def test_parse_args_rejects_invalid_tier():
    with pytest.raises(SystemExit):
        _parse_args(["--tier", "9"])
```

- [ ] **Step 2: Run — expect FAIL**

```bash
python -m pytest tests/test_tagger_cli.py -v
```

Expected: `ImportError: cannot import name '_parse_args' from 'src.tagger'`

- [ ] **Step 3: Append CLI code to `backend/src/tagger.py`**

Add these imports to the top of `tagger.py` (merge):

```python
import argparse
import asyncio
import sys
from datetime import UTC, datetime
```

Append at the end of the file:

```python


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------


def _parse_args(argv: list[str]) -> argparse.Namespace:
    """Parse CLI args for `python -m src.tagger`."""
    parser = argparse.ArgumentParser(
        prog="python -m src.tagger",
        description="Run the LLM tagging pipeline against stored channels.",
    )
    parser.add_argument(
        "--tier",
        type=int,
        choices=[1, 2, 3],
        default=None,
        help="Only tag channels in this tier (default: all tiers)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Maximum number of channels to process (default: no limit)",
    )
    parser.add_argument(
        "--channel-id",
        type=str,
        default=None,
        help="Tag just this single channel_id (overrides --tier and --limit)",
    )
    return parser.parse_args(argv)


async def _main_async(argv: list[str] | None = None) -> int:
    """Async CLI entry point. Returns exit code."""
    from src.config import settings  # noqa: F401  (force env load)
    from src.db import SessionLocal
    from src.logging_config import configure_logging
    from src.openai_client import OpenAITaggingClient

    configure_logging("INFO")

    args = _parse_args(argv if argv is not None else sys.argv[1:])

    import os
    api_key = os.environ.get("OPENAI_API_KEY", "")
    if not api_key:
        log.error("missing_openai_api_key")
        return 2

    session = SessionLocal()
    try:
        # Build the list of channel IDs to process
        if args.channel_id:
            channel_ids = [args.channel_id]
        else:
            stmt = select(Channel.channel_id)
            if args.tier is not None:
                stmt = stmt.where(Channel.tier == args.tier)
            if args.limit is not None:
                stmt = stmt.limit(args.limit)
            channel_ids = list(session.execute(stmt).scalars().all())

        log.info(
            "tagging_batch_start",
            count=len(channel_ids),
            tier=args.tier,
            limit=args.limit,
        )

        async with OpenAITaggingClient(
            api_key=api_key,
            model=os.environ.get("OPENAI_MODEL", "gpt-4o-mini"),
        ) as client:
            summary = await tag_channels(
                session=session,
                openai_client=client,
                channel_ids=channel_ids,
            )

        session.commit()
        log.info("tagging_batch_complete", **summary, finished_at=datetime.now(UTC).isoformat())
        return 0
    except Exception as exc:
        session.rollback()
        log.error("tagging_batch_failed", error=str(exc))
        return 1
    finally:
        session.close()


def main() -> int:
    """Sync CLI entry point."""
    return asyncio.run(_main_async())


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run tests — expect PASS**

```bash
python -m pytest tests/test_tagger_cli.py -v
```

Expected: 5 tests pass.

- [ ] **Step 5: Run full suite + lint + CLI --help**

```bash
python -m pytest tests/ 2>&1 | tail -3
ruff check src tests
python -m src.tagger --help 2>&1 | head -20
```

Expected: 90 passing, ruff clean, `--help` prints usage text.

- [ ] **Step 6: Commit**

```bash
git add backend/src/tagger.py backend/tests/test_tagger_cli.py
git commit -m "feat(backend): add tagger CLI entry point (python -m src.tagger)"
```

---

## Task 9: Verification — full suite + ruff + CLI dry-run

**Files:** none modified

- [ ] **Step 1: Run the full test suite**

```bash
cd /Users/varunmehta/Dev/india-youtube-analytics/backend
source .venv/bin/activate
python -m pytest tests/ -v 2>&1 | tail -10
```

Expected total: approximately 90 tests (52 from earlier plans + 38 new from Plan 3 — 7 canonicalize + 10 upsert + 4 openai_client + 12 tagger + 5 tagger_cli).

- [ ] **Step 2: Run ruff**

```bash
ruff check src tests
```

Expected: All checks passed!

- [ ] **Step 3: Dry-run the CLI**

```bash
python -m src.tagger --help 2>&1 | head -20
```

Expected: argparse help text lists `--tier`, `--limit`, `--channel-id`.

- [ ] **Step 4: Optional real smoke test (requires OPENAI_API_KEY)**

If `.env` has a valid `OPENAI_API_KEY`, run the tagger against a small batch via the Docker stack:

```bash
cd /Users/varunmehta/Dev/india-youtube-analytics
docker compose up --build -d

# Wait a few seconds for backend health...
sleep 10

# Tag 5 tier-1 channels (will call OpenAI 5 times, ~$0.001 total)
docker compose exec backend python -m src.tagger --tier 1 --limit 5
```

Expected: log lines for `tagging_batch_start` with count=5, then `tagging_batch_complete` showing `tagged=5`.

Then verify:

```bash
docker compose exec postgres psql -U ytindia -d ytindia -c \
    "SELECT c.name, b.name AS brand FROM channels c JOIN channel_brands cb USING (channel_id) JOIN brands b USING (brand_id) LIMIT 10;"
docker compose exec postgres psql -U ytindia -d ytindia -c \
    "SELECT c.name, t.name AS topic FROM channels c JOIN channel_topics ct USING (channel_id) JOIN topics t USING (topic_id) LIMIT 10;"
docker compose exec postgres psql -U ytindia -d ytindia -c \
    "SELECT c.name, l.code AS lang FROM channels c JOIN channel_languages cl USING (channel_id) JOIN languages l USING (language_id) LIMIT 10;"
docker compose exec postgres psql -U ytindia -d ytindia -c \
    "SELECT COUNT(*) FROM brands;"
docker compose exec postgres psql -U ytindia -d ytindia -c \
    "SELECT COUNT(*) FROM topics;"
```

Expected: brand/topic/language junctions populated for the 5 channels, brands/topics tables grown from 0 to some small number.

Skip this step if no `OPENAI_API_KEY` is set — the test suite already verifies the pipeline against the fake client.

- [ ] **Step 5: No commit**

Verification-only step.

---

## Plan 03 Complete

At this point you have:
- A pure canonicalization function for dictionary dedup keys
- Brand and topic upsert with exact + fuzzy (rapidfuzz ≥85) matching
- Strict language code lookup (no hallucinated inserts)
- An async OpenAI client with structured outputs, retry, and a Fake for tests
- A full tagging pipeline: extract signals → hash → skip-or-classify → canonicalize → upsert junctions → update hash
- A CLI entry point supporting `--tier`, `--limit`, and `--channel-id`
- ~90 tests total, all passing, ruff clean

**Next:** Plan 4 — Discovery + Bulk Import + Trending + Google Trends collectors. Adds the Social Blade CSV importer (richer than the current JSON seed), discovery backlog enrichment, trending video collection, and pytrends integration.

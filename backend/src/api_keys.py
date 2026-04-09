"""YouTube Data API key pool.

Holds a list of named API keys loaded from the environment. Tracks per-day
usage in the `api_key_usage` table. Provides a `pick()` method that returns
the least-used key that is not marked exhausted for today, and a
`mark_exhausted(name)` that flags a key as out-of-quota until the next UTC day.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from src.models import ApiKeyUsage


@dataclass
class ApiKeyRecord:
    """One named YouTube API key."""

    name: str
    key: str


@dataclass
class ApiKeyPool:
    """A pool of named API keys with rotation based on per-day usage.

    `pick()` returns the key with the lowest recorded usage today, skipping
    any key flagged as exhausted for today. Exhaustion flags are scoped to
    a single UTC day and reset automatically when `today` advances.
    """

    records: list[ApiKeyRecord] = field(default_factory=list)
    # map of (date, key_name) -> True; exhaustion scoped per day
    _exhausted: dict[tuple[date, str], bool] = field(default_factory=dict)

    @classmethod
    def from_env(cls) -> "ApiKeyPool":
        prefix = "YT_API_KEY_"
        records: list[ApiKeyRecord] = []
        for env_name, value in os.environ.items():
            if not env_name.startswith(prefix):
                continue
            if not value:
                continue
            name = env_name[len(prefix):].lower()
            records.append(ApiKeyRecord(name=name, key=value))

        if not records:
            raise RuntimeError(
                "No YT_API_KEY_* environment variables set. Set at least one "
                "(e.g. YT_API_KEY_PRIMARY) before constructing ApiKeyPool."
            )

        records.sort(key=lambda r: r.name)
        return cls(records=records)

    def pick(self, session: Session, today: date) -> ApiKeyRecord:
        """Return the least-used, non-exhausted key for today.

        Raises RuntimeError if every key is exhausted for today.
        """
        rows = session.execute(
            select(ApiKeyUsage.key_name, ApiKeyUsage.units_used).where(
                ApiKeyUsage.usage_date == today,
                ApiKeyUsage.key_name.in_([r.name for r in self.records]),
            )
        ).all()
        usage_by_name: dict[str, int] = {name: used for name, used in rows}

        candidates = [
            r for r in self.records
            if not self._exhausted.get((today, r.name), False)
        ]
        if not candidates:
            raise RuntimeError(
                f"all keys exhausted for {today.isoformat()}"
            )

        candidates.sort(key=lambda r: usage_by_name.get(r.name, 0))
        return candidates[0]

    def mark_exhausted(self, name: str, today: date) -> None:
        """Flag a key as out-of-quota for today."""
        self._exhausted[(today, name)] = True

    def record_usage(
        self,
        session: Session,
        name: str,
        units: int,
        today: date,
    ) -> None:
        """Increment a key's usage counter for today. Upserts on conflict."""
        stmt = insert(ApiKeyUsage).values(
            key_name=name,
            usage_date=today,
            units_used=units,
        ).on_conflict_do_update(
            index_elements=["key_name", "usage_date"],
            set_={"units_used": ApiKeyUsage.units_used + units},
        )
        session.execute(stmt)

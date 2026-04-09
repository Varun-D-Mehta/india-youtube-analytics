"""YouTube Data API key pool.

Holds a list of named API keys loaded from the environment. Tracks per-day
usage in the `api_key_usage` table. Provides a `pick()` method that returns
the least-used key that is not marked exhausted for today, and a
`mark_exhausted(name)` that flags a key as out-of-quota until the next UTC day.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field


@dataclass
class ApiKeyRecord:
    """One named YouTube API key."""

    name: str
    key: str


@dataclass
class ApiKeyPool:
    """A pool of named API keys loaded from env vars matching YT_API_KEY_*."""

    records: list[ApiKeyRecord] = field(default_factory=list)

    @classmethod
    def from_env(cls) -> "ApiKeyPool":
        """Discover keys from environment variables.

        Any variable matching `YT_API_KEY_<SUFFIX>` is included. The suffix
        is lowercased and used as the record name (e.g. `YT_API_KEY_PRIMARY`
        becomes name=`primary`). Empty values are skipped.

        Raises RuntimeError if no keys are found.
        """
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

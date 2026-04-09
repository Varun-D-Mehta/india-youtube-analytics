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
import json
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

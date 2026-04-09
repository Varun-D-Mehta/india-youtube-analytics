"""LLM-backed tagging pipeline for channels.

Pulls signals from `channels` + the latest `channel_snapshots.raw`, computes
a SHA-256 tagging hash, skips if unchanged, otherwise calls the OpenAI
classifier, canonicalizes the results, and upserts brand/topic/language
junction rows in a single transaction.

The pipeline is idempotent: re-running against an already-tagged channel
is a no-op (hash match skip). If the LLM invents new brand/topic strings
they grow the respective dictionaries via the fuzzy-match upsert.

Public API:
    extract_signals       — project channel+snapshot into TaggingSignals
    compute_tagging_hash  — SHA-256 over the signal fields
    tag_channel           — single-channel pipeline with hash-skip
    tag_channels          — batch wrapper with error isolation
"""

from __future__ import annotations

__all__ = [
    "extract_signals",
    "compute_tagging_hash",
    "tag_channel",
    "tag_channels",
]

import argparse
import asyncio
import hashlib
import json
import sys
from datetime import UTC, datetime

import structlog
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from src.models import (
    Channel,
    ChannelBrand,
    ChannelLanguage,
    ChannelSnapshot,
    ChannelTopic,
)
from src.openai_client import OpenAITaggingClientProtocol, TaggingSignals
from src.tags_upsert import upsert_brand, upsert_language, upsert_topic

log = structlog.get_logger(__name__)


def extract_signals(
    session: Session, channel_id: str
) -> TaggingSignals | None:
    """Load a channel's latest snapshot.raw and project into TaggingSignals.

    Returns None if the channel doesn't exist or has no snapshot yet.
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


async def tag_channel(
    *,
    session: Session,
    openai_client: OpenAITaggingClientProtocol,
    channel_id: str,
) -> dict | None:
    """Run the tagging pipeline for a single channel.

    Returns a dict with status and per-tag-kind counts, or None if the
    channel doesn't exist / has no snapshot.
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

    tags = await openai_client.classify(signals)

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

    brand_ids = list(dict.fromkeys(brand_ids))
    topic_ids = list(dict.fromkeys(topic_ids))
    language_ids = list(dict.fromkeys(language_ids))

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

    if channel is not None:
        channel.tagging_hash = new_hash

    return {
        "status": "tagged",
        "tagging_hash": new_hash,
        "brands_linked": len(brand_ids),
        "topics_linked": len(topic_ids),
        "languages_linked": len(language_ids),
    }


async def tag_channels(
    *,
    session: Session,
    openai_client: OpenAITaggingClientProtocol,
    channel_ids: list[str],
) -> dict:
    """Tag a batch of channels sequentially.

    Returns a summary dict with counts:
        {"tagged": N, "skipped": N, "missing": N, "errors": N}

    Exceptions from the OpenAI client are caught per-channel so one bad
    channel does not abort the whole batch.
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
    import os

    from src.db import SessionLocal
    from src.logging_config import configure_logging
    from src.openai_client import OpenAITaggingClient

    configure_logging("INFO")

    args = _parse_args(argv if argv is not None else sys.argv[1:])

    api_key = os.environ.get("OPENAI_API_KEY", "")
    if not api_key:
        log.error("missing_openai_api_key")
        return 2

    session = SessionLocal()
    try:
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
        log.info(
            "tagging_batch_complete",
            **summary,
            finished_at=datetime.now(UTC).isoformat(),
        )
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

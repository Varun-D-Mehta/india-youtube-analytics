"""Tests for the tagger pipeline."""
from datetime import date

import pytest
from sqlalchemy import func, select

from src.db import Base
from src.models import (
    Brand,
    Channel,
    ChannelBrand,
    ChannelLanguage,
    ChannelSnapshot,
    ChannelTopic,
    Language,
    Topic,
)
from src.openai_client import ChannelTags, FakeOpenAITaggingClient, TaggingSignals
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


@pytest.fixture
def seeded_languages(db_session):
    db_session.add_all([
        Language(code="hi", name="Hindi"),
        Language(code="en", name="English"),
        Language(code="ta", name="Tamil"),
    ])
    db_session.flush()


def test_extract_signals_from_channel_and_snapshot(
    db_session, seeded_channel_with_snapshot
):
    signals = extract_signals(db_session, seeded_channel_with_snapshot)

    assert isinstance(signals, TaggingSignals)
    assert signals.channel_id == "UCtest"
    assert signals.name == "Test Channel"
    assert signals.description == "A channel for testing tagging"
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


from src.tagger import tag_channel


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

    brands = db_session.execute(select(Brand)).scalars().all()
    assert len(brands) == 1
    assert brands[0].name == "T-Series"

    brand_links = db_session.execute(select(ChannelBrand)).scalars().all()
    assert len(brand_links) == 1

    topics = db_session.execute(select(Topic)).scalars().all()
    assert {t.name for t in topics} == {"Music", "Bollywood"}
    topic_links = db_session.execute(select(ChannelTopic)).scalars().all()
    assert len(topic_links) == 2

    lang_links = db_session.execute(select(ChannelLanguage)).scalars().all()
    assert len(lang_links) == 1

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

    await tag_channel(
        session=db_session,
        openai_client=fake_openai,
        channel_id=seeded_channel_with_snapshot,
    )
    db_session.flush()

    result = await tag_channel(
        session=db_session,
        openai_client=fake_openai,
        channel_id=seeded_channel_with_snapshot,
    )

    assert result is not None
    assert result["status"] == "skipped_hash_match"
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

    snap = db_session.execute(
        select(ChannelSnapshot).where(
            ChannelSnapshot.channel_id == "UCtest"
        )
    ).scalar_one()
    new_raw = dict(snap.raw)
    new_snippet = dict(snap.raw["snippet"])
    new_snippet["description"] = "CHANGED"
    new_raw["snippet"] = new_snippet
    snap.raw = new_raw
    db_session.flush()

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

    brand_links = db_session.execute(
        select(ChannelBrand).where(ChannelBrand.channel_id == "UCtest")
    ).scalars().all()
    assert len(brand_links) == 1

    linked_brand_id = brand_links[0].brand_id
    linked_brand = db_session.get(Brand, linked_brand_id)
    assert linked_brand.name == "Netflix"

    all_brands = db_session.execute(select(Brand)).scalars().all()
    assert {b.name for b in all_brands} == {"T-Series", "Netflix"}


from src.tagger import tag_channels


@pytest.mark.asyncio
async def test_tag_channels_batches_multiple_channels(
    db_session, seeded_languages
):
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

    brands = db_session.execute(select(Brand)).scalars().all()
    assert {b.name for b in brands} == {"Zee", "Sony"}


@pytest.mark.asyncio
async def test_tag_channels_counts_skipped(
    db_session, seeded_languages, seeded_channel_with_snapshot
):
    fake = FakeOpenAITaggingClient({
        "UCtest": ChannelTags(brands=["T-Series"], topics=["Music"], languages=["hi"]),
    })
    await tag_channels(
        session=db_session, openai_client=fake, channel_ids=["UCtest"],
    )
    db_session.flush()
    summary = await tag_channels(
        session=db_session, openai_client=fake, channel_ids=["UCtest"],
    )

    assert summary["tagged"] == 0
    assert summary["skipped"] == 1
    assert summary["errors"] == 0


@pytest.mark.asyncio
async def test_tag_channels_counts_missing(db_session, seeded_languages):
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

    fake = FakeOpenAITaggingClient({
        "UCgood": ChannelTags(brands=["X"], topics=["Y"], languages=["hi"]),
    })

    summary = await tag_channels(
        session=db_session,
        openai_client=fake,
        channel_ids=["UCgood", "UCmissing"],
    )

    assert summary["tagged"] == 1
    assert summary["missing"] == 1

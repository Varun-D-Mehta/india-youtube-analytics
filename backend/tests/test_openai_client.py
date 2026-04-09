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

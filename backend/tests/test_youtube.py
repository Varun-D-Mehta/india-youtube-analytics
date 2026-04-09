"""Tests for the YouTube Data API client."""
from datetime import date

import httpx
import pytest
import respx
from sqlalchemy import select

from src.api_keys import ApiKeyPool, ApiKeyRecord
from src.db import Base
from src.models import ApiKeyUsage
from src.youtube import ChannelData, YoutubeClient


@pytest.fixture(autouse=True)
def _create_schema(engine):
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


@respx.mock
@pytest.mark.asyncio
async def test_channels_list_returns_parsed_channel_data(db_session):
    pool = ApiKeyPool(records=[ApiKeyRecord(name="primary", key="testkey")])
    client = YoutubeClient(pool=pool, session=db_session)

    respx.get("https://www.googleapis.com/youtube/v3/channels").mock(
        return_value=httpx.Response(
            200,
            json={
                "kind": "youtube#channelListResponse",
                "pageInfo": {"totalResults": 2, "resultsPerPage": 2},
                "items": [
                    {
                        "kind": "youtube#channel",
                        "id": "UCchannel1",
                        "snippet": {
                            "title": "Channel One",
                            "description": "desc one",
                            "customUrl": "@chone",
                            "country": "IN",
                        },
                        "statistics": {
                            "viewCount": "1234567890",
                            "subscriberCount": "50000000",
                            "hiddenSubscriberCount": False,
                            "videoCount": "1234",
                        },
                        "topicDetails": {
                            "topicCategories": [
                                "https://en.wikipedia.org/wiki/Music",
                            ],
                        },
                    },
                    {
                        "kind": "youtube#channel",
                        "id": "UCchannel2",
                        "snippet": {
                            "title": "Channel Two",
                            "description": "",
                        },
                        "statistics": {
                            "viewCount": "42",
                            "subscriberCount": "10",
                            "hiddenSubscriberCount": False,
                            "videoCount": "1",
                        },
                    },
                ],
            },
        )
    )

    result = await client.channels_list(
        ["UCchannel1", "UCchannel2"], today=date(2026, 4, 10)
    )

    assert len(result) == 2
    ch1 = next(r for r in result if r.channel_id == "UCchannel1")
    assert isinstance(ch1, ChannelData)
    assert ch1.name == "Channel One"
    assert ch1.description == "desc one"
    assert ch1.custom_url == "@chone"
    assert ch1.country == "IN"
    assert ch1.subscribers == 50_000_000
    assert ch1.total_views == 1_234_567_890
    assert ch1.video_count == 1234
    assert ch1.topic_categories == ["https://en.wikipedia.org/wiki/Music"]
    assert ch1.raw["id"] == "UCchannel1"

    ch2 = next(r for r in result if r.channel_id == "UCchannel2")
    assert ch2.name == "Channel Two"
    assert ch2.description == ""
    assert ch2.custom_url is None
    assert ch2.country is None
    assert ch2.subscribers == 10
    assert ch2.topic_categories == []


@respx.mock
@pytest.mark.asyncio
async def test_channels_list_batches_ids_at_50(db_session):
    pool = ApiKeyPool(records=[ApiKeyRecord(name="primary", key="testkey")])
    client = YoutubeClient(pool=pool, session=db_session)

    ids = [f"UCchannel{i:03d}" for i in range(75)]

    call_count = 0

    def responder(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        requested_ids = request.url.params["id"].split(",")
        items = [
            {
                "id": cid,
                "snippet": {"title": f"title_{cid}"},
                "statistics": {
                    "viewCount": "1",
                    "subscriberCount": "1",
                    "hiddenSubscriberCount": False,
                    "videoCount": "1",
                },
            }
            for cid in requested_ids
        ]
        return httpx.Response(200, json={"items": items})

    respx.get("https://www.googleapis.com/youtube/v3/channels").mock(
        side_effect=responder
    )

    result = await client.channels_list(ids, today=date(2026, 4, 10))

    assert call_count == 2, f"expected 2 batched calls, got {call_count}"
    assert len(result) == 75
    assert {r.channel_id for r in result} == set(ids)


@respx.mock
@pytest.mark.asyncio
async def test_channels_list_records_usage_per_call(db_session):
    pool = ApiKeyPool(records=[ApiKeyRecord(name="primary", key="testkey")])
    client = YoutubeClient(pool=pool, session=db_session)

    respx.get("https://www.googleapis.com/youtube/v3/channels").mock(
        return_value=httpx.Response(200, json={"items": []})
    )

    ids = [f"UC{i:03d}" for i in range(150)]
    await client.channels_list(ids, today=date(2026, 4, 10))
    db_session.flush()

    usage = db_session.execute(
        select(ApiKeyUsage).where(
            ApiKeyUsage.key_name == "primary",
            ApiKeyUsage.usage_date == date(2026, 4, 10),
        )
    ).scalar_one()
    # channels.list with default parts costs 1 unit per call; 3 batches = 3 units
    assert usage.units_used == 3


@respx.mock
@pytest.mark.asyncio
async def test_channels_list_retries_on_500_then_succeeds(db_session):
    pool = ApiKeyPool(records=[ApiKeyRecord(name="primary", key="testkey")])
    client = YoutubeClient(
        pool=pool, session=db_session, base_backoff_seconds=0.01
    )

    call_count = 0

    def responder(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        if call_count < 3:
            return httpx.Response(503, json={"error": "Service Unavailable"})
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "id": "UCch1",
                        "snippet": {"title": "ok"},
                        "statistics": {
                            "viewCount": "1",
                            "subscriberCount": "1",
                            "hiddenSubscriberCount": False,
                            "videoCount": "1",
                        },
                    }
                ]
            },
        )

    respx.get("https://www.googleapis.com/youtube/v3/channels").mock(
        side_effect=responder
    )

    result = await client.channels_list(["UCch1"], today=date(2026, 4, 10))

    assert call_count == 3
    assert len(result) == 1
    assert result[0].channel_id == "UCch1"


@respx.mock
@pytest.mark.asyncio
async def test_channels_list_raises_after_max_retries(db_session):
    pool = ApiKeyPool(records=[ApiKeyRecord(name="primary", key="testkey")])
    client = YoutubeClient(
        pool=pool,
        session=db_session,
        max_retries=3,
        base_backoff_seconds=0.001,
    )

    respx.get("https://www.googleapis.com/youtube/v3/channels").mock(
        return_value=httpx.Response(502, json={"error": "Bad Gateway"})
    )

    with pytest.raises((RuntimeError, httpx.HTTPStatusError)):
        await client.channels_list(["UCch1"], today=date(2026, 4, 10))


@respx.mock
@pytest.mark.asyncio
async def test_channels_list_rotates_key_on_quota_exceeded(db_session):
    pool = ApiKeyPool(
        records=[
            ApiKeyRecord(name="primary", key="primary_key"),
            ApiKeyRecord(name="fallback_1", key="fallback_1_key"),
        ]
    )
    client = YoutubeClient(
        pool=pool, session=db_session, base_backoff_seconds=0.001
    )

    used_keys: list[str] = []

    def responder(request: httpx.Request) -> httpx.Response:
        key = request.url.params["key"]
        used_keys.append(key)
        if key == "primary_key":
            return httpx.Response(
                403,
                json={
                    "error": {
                        "code": 403,
                        "errors": [
                            {
                                "domain": "youtube.quota",
                                "reason": "quotaExceeded",
                                "message": "quota exceeded",
                            }
                        ],
                    }
                },
            )
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "id": "UCch1",
                        "snippet": {"title": "ok"},
                        "statistics": {
                            "viewCount": "1",
                            "subscriberCount": "1",
                            "hiddenSubscriberCount": False,
                            "videoCount": "1",
                        },
                    }
                ]
            },
        )

    respx.get("https://www.googleapis.com/youtube/v3/channels").mock(
        side_effect=responder
    )

    result = await client.channels_list(["UCch1"], today=date(2026, 4, 10))

    assert len(result) == 1
    assert used_keys == ["primary_key", "fallback_1_key"]


@respx.mock
@pytest.mark.asyncio
async def test_channels_list_raises_when_all_keys_exhausted(db_session):
    pool = ApiKeyPool(
        records=[
            ApiKeyRecord(name="primary", key="primary_key"),
        ]
    )
    client = YoutubeClient(
        pool=pool, session=db_session, base_backoff_seconds=0.001
    )

    respx.get("https://www.googleapis.com/youtube/v3/channels").mock(
        return_value=httpx.Response(
            403,
            json={
                "error": {
                    "code": 403,
                    "errors": [{"reason": "quotaExceeded"}],
                }
            },
        )
    )

    with pytest.raises(RuntimeError, match="all keys exhausted"):
        await client.channels_list(["UCch1"], today=date(2026, 4, 10))


@respx.mock
@pytest.mark.asyncio
async def test_videos_list_trending_returns_items(db_session):
    pool = ApiKeyPool(records=[ApiKeyRecord(name="primary", key="testkey")])
    client = YoutubeClient(pool=pool, session=db_session)

    respx.get("https://www.googleapis.com/youtube/v3/videos").mock(
        return_value=httpx.Response(
            200,
            json={
                "kind": "youtube#videoListResponse",
                "items": [
                    {
                        "kind": "youtube#video",
                        "id": "vid001",
                        "snippet": {
                            "title": "Top Song",
                            "channelId": "UCmusic",
                            "channelTitle": "Music Channel",
                            "categoryId": "10",
                        },
                        "statistics": {
                            "viewCount": "5000000",
                            "likeCount": "100000",
                            "commentCount": "5000",
                        },
                    },
                    {
                        "kind": "youtube#video",
                        "id": "vid002",
                        "snippet": {
                            "title": "Second Song",
                            "channelId": "UCmusic2",
                            "channelTitle": "Music Channel 2",
                            "categoryId": "10",
                        },
                        "statistics": {
                            "viewCount": "4000000",
                        },
                    },
                ],
            },
        )
    )

    from src.youtube import TrendingVideoData  # noqa: F401

    results = await client.videos_list_trending(
        category_id="10", today=date(2026, 4, 10), region_code="IN", max_results=50
    )

    assert len(results) == 2
    assert results[0].video_id == "vid001"
    assert results[0].title == "Top Song"
    assert results[0].channel_id == "UCmusic"
    assert results[0].channel_title == "Music Channel"
    assert results[0].category_id == "10"
    assert results[0].views == 5_000_000


@respx.mock
@pytest.mark.asyncio
async def test_videos_list_trending_records_usage(db_session):
    from sqlalchemy import select

    from src.models import ApiKeyUsage

    pool = ApiKeyPool(records=[ApiKeyRecord(name="primary", key="testkey")])
    client = YoutubeClient(pool=pool, session=db_session)

    respx.get("https://www.googleapis.com/youtube/v3/videos").mock(
        return_value=httpx.Response(200, json={"items": []})
    )

    await client.videos_list_trending(
        category_id="10", today=date(2026, 4, 10),
    )
    db_session.flush()

    usage = db_session.execute(
        select(ApiKeyUsage).where(
            ApiKeyUsage.key_name == "primary",
            ApiKeyUsage.usage_date == date(2026, 4, 10),
        )
    ).scalar_one()
    assert usage.units_used == 1


@respx.mock
@pytest.mark.asyncio
async def test_playlist_items_list_returns_video_ids(db_session):
    pool = ApiKeyPool(records=[ApiKeyRecord(name="primary", key="testkey")])
    client = YoutubeClient(pool=pool, session=db_session)

    respx.get("https://www.googleapis.com/youtube/v3/playlistItems").mock(
        return_value=httpx.Response(
            200,
            json={
                "items": [
                    {
                        "snippet": {
                            "resourceId": {"videoId": "vid1"},
                            "publishedAt": "2026-04-01T12:00:00Z",
                            "title": "Video 1",
                            "position": 0,
                        },
                    },
                    {
                        "snippet": {
                            "resourceId": {"videoId": "vid2"},
                            "publishedAt": "2026-04-02T12:00:00Z",
                            "title": "Video 2",
                            "position": 1,
                        },
                    },
                ],
            },
        )
    )

    result = await client.playlist_items_list(
        playlist_id="UUxxx", today=date(2026, 4, 10), max_results=50
    )

    assert len(result) == 2
    assert result[0] == "vid1"
    assert result[1] == "vid2"


@respx.mock
@pytest.mark.asyncio
async def test_videos_list_returns_parsed_video_data(db_session):
    from src.youtube import VideoData  # noqa: F401

    pool = ApiKeyPool(records=[ApiKeyRecord(name="primary", key="testkey")])
    client = YoutubeClient(pool=pool, session=db_session)

    respx.get("https://www.googleapis.com/youtube/v3/videos").mock(
        return_value=httpx.Response(
            200,
            json={
                "items": [
                    {
                        "id": "vid1",
                        "snippet": {
                            "channelId": "UCchan",
                            "title": "Video One",
                            "description": "desc",
                            "publishedAt": "2026-04-01T12:00:00Z",
                            "tags": ["music", "bollywood"],
                        },
                        "contentDetails": {
                            "duration": "PT3M45S",
                        },
                        "statistics": {
                            "viewCount": "100000",
                            "likeCount": "5000",
                            "commentCount": "200",
                        },
                    },
                ],
            },
        )
    )

    result = await client.videos_list(
        video_ids=["vid1"], today=date(2026, 4, 10)
    )

    assert len(result) == 1
    v = result[0]
    assert v.video_id == "vid1"
    assert v.channel_id == "UCchan"
    assert v.title == "Video One"
    assert v.description == "desc"
    assert v.tags == ["music", "bollywood"]
    assert v.duration_seconds == 225  # 3m45s
    assert v.views == 100_000
    assert v.likes == 5_000
    assert v.comments == 200


@respx.mock
@pytest.mark.asyncio
async def test_videos_list_batches_at_50(db_session):
    pool = ApiKeyPool(records=[ApiKeyRecord(name="primary", key="testkey")])
    client = YoutubeClient(pool=pool, session=db_session)

    call_count = 0

    def responder(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        requested = request.url.params["id"].split(",")
        items = [
            {
                "id": vid,
                "snippet": {
                    "channelId": "UCx", "title": vid,
                    "description": "", "publishedAt": "2026-04-01T12:00:00Z",
                },
                "contentDetails": {"duration": "PT1M"},
                "statistics": {"viewCount": "1", "likeCount": "1", "commentCount": "1"},
            }
            for vid in requested
        ]
        return httpx.Response(200, json={"items": items})

    respx.get("https://www.googleapis.com/youtube/v3/videos").mock(
        side_effect=responder
    )

    ids = [f"vid{i:03d}" for i in range(75)]
    result = await client.videos_list(video_ids=ids, today=date(2026, 4, 10))

    assert call_count == 2
    assert len(result) == 75

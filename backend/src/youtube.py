"""Async YouTube Data API v3 client.

Thin wrapper around httpx for the specific calls the collector needs.
Handles batching, API key rotation via ApiKeyPool, retry with exponential
backoff, and per-call quota-unit tracking.

All calls are async. Construct one client per collection run and reuse it
for the duration of the run.
"""
from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import httpx
from sqlalchemy.orm import Session

from src.api_keys import ApiKeyPool

YT_API_BASE = "https://www.googleapis.com/youtube/v3"
CHANNELS_BATCH_SIZE = 50  # YouTube Data API max id= list length
CHANNELS_PART = "snippet,statistics,topicDetails"
CHANNELS_QUOTA_COST = 1  # cost per call regardless of batch size


@dataclass
class ChannelData:
    """Parsed channel data from a channels.list response.

    Strings like viewCount/subscriberCount/videoCount are converted to int.
    Missing optional fields become None/empty.
    """

    channel_id: str
    name: str
    description: str | None
    custom_url: str | None
    country: str | None
    subscribers: int
    total_views: int
    video_count: int
    topic_categories: list[str] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_api_item(cls, item: dict[str, Any]) -> ChannelData:
        snippet = item.get("snippet") or {}
        stats = item.get("statistics") or {}
        topic = item.get("topicDetails") or {}
        return cls(
            channel_id=item["id"],
            name=snippet.get("title", ""),
            description=snippet.get("description"),
            custom_url=snippet.get("customUrl"),
            country=snippet.get("country"),
            subscribers=int(stats.get("subscriberCount", "0") or "0"),
            total_views=int(stats.get("viewCount", "0") or "0"),
            video_count=int(stats.get("videoCount", "0") or "0"),
            topic_categories=list(topic.get("topicCategories") or []),
            raw=item,
        )


@dataclass
class TrendingVideoData:
    """Parsed trending video row from videos.list?chart=mostPopular."""

    video_id: str
    title: str
    channel_id: str
    channel_title: str
    category_id: str
    views: int
    likes: int
    comments: int
    raw: dict[str, object] = field(default_factory=dict)

    @classmethod
    def from_api_item(cls, item: dict) -> TrendingVideoData:
        snippet = item.get("snippet") or {}
        stats = item.get("statistics") or {}
        return cls(
            video_id=item["id"],
            title=snippet.get("title", ""),
            channel_id=snippet.get("channelId", ""),
            channel_title=snippet.get("channelTitle", ""),
            category_id=snippet.get("categoryId", ""),
            views=int(stats.get("viewCount", "0") or "0"),
            likes=int(stats.get("likeCount", "0") or "0"),
            comments=int(stats.get("commentCount", "0") or "0"),
            raw=item,
        )


_DURATION_RE = re.compile(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$")


def _parse_iso8601_duration(s: str) -> int:
    m = _DURATION_RE.match(s or "PT0S")
    if not m:
        return 0
    hours = int(m.group(1) or 0)
    minutes = int(m.group(2) or 0)
    seconds = int(m.group(3) or 0)
    return hours * 3600 + minutes * 60 + seconds


@dataclass
class VideoData:
    """Parsed video row from videos.list."""

    video_id: str
    channel_id: str
    title: str
    description: str | None
    published_at: str
    duration_seconds: int
    tags: list[str]
    views: int
    likes: int
    comments: int
    raw: dict[str, object] = field(default_factory=dict)

    @classmethod
    def from_api_item(cls, item: dict) -> VideoData:
        snippet = item.get("snippet") or {}
        content = item.get("contentDetails") or {}
        stats = item.get("statistics") or {}
        return cls(
            video_id=item["id"],
            channel_id=snippet.get("channelId", ""),
            title=snippet.get("title", ""),
            description=snippet.get("description") or None,
            published_at=snippet.get("publishedAt", ""),
            duration_seconds=_parse_iso8601_duration(content.get("duration", "PT0S")),
            tags=list(snippet.get("tags") or []),
            views=int(stats.get("viewCount", "0") or "0"),
            likes=int(stats.get("likeCount", "0") or "0"),
            comments=int(stats.get("commentCount", "0") or "0"),
            raw=item,
        )


class YoutubeClient:
    """Async YouTube Data API client with key rotation and retry."""

    def __init__(
        self,
        pool: ApiKeyPool,
        session: Session,
        *,
        http_client: httpx.AsyncClient | None = None,
        max_retries: int = 5,
        base_backoff_seconds: float = 1.0,
    ) -> None:
        self.pool = pool
        self.session = session
        self.max_retries = max_retries
        self.base_backoff_seconds = base_backoff_seconds
        self._http_client = http_client

    async def _get_http_client(self) -> httpx.AsyncClient:
        if self._http_client is None:
            self._http_client = httpx.AsyncClient(timeout=30.0)
        return self._http_client

    async def channels_list(
        self,
        channel_ids: list[str],
        *,
        today: date,
    ) -> list[ChannelData]:
        """Fetch channel data for up to N IDs, batching at 50 per call.

        Records quota usage per call via ApiKeyPool. Returns a flat list
        of ChannelData in the order returned by the API (not guaranteed
        to match input order).
        """
        if not channel_ids:
            return []

        results: list[ChannelData] = []
        seen: set[str] = set()
        unique_ids = []
        for cid in channel_ids:
            if cid not in seen:
                seen.add(cid)
                unique_ids.append(cid)

        for start in range(0, len(unique_ids), CHANNELS_BATCH_SIZE):
            batch = unique_ids[start : start + CHANNELS_BATCH_SIZE]
            payload = await self._call_channels(batch, today=today)
            items = payload.get("items") or []
            for item in items:
                results.append(ChannelData.from_api_item(item))

        return results

    async def _call_channels(
        self, batch_ids: list[str], *, today: date
    ) -> dict[str, Any]:
        """Make a single channels.list call with retry + rotation."""
        http = await self._get_http_client()
        params_base = {
            "part": CHANNELS_PART,
            "id": ",".join(batch_ids),
            "maxResults": CHANNELS_BATCH_SIZE,
        }

        last_exc: Exception | None = None
        for attempt in range(self.max_retries):
            key_record = self.pool.pick(self.session, today=today)
            params = {**params_base, "key": key_record.key}
            try:
                resp = await http.get(f"{YT_API_BASE}/channels", params=params)
            except httpx.RequestError as exc:
                last_exc = exc
                await asyncio.sleep(self._backoff(attempt))
                continue

            if resp.status_code == 200:
                self.pool.record_usage(
                    self.session,
                    name=key_record.name,
                    units=CHANNELS_QUOTA_COST,
                    today=today,
                )
                return resp.json()

            if self._is_quota_exceeded(resp):
                self.pool.mark_exhausted(key_record.name, today=today)
                continue

            if resp.status_code in (500, 502, 503, 504):
                await asyncio.sleep(self._backoff(attempt))
                continue

            resp.raise_for_status()

        raise RuntimeError(
            f"channels.list exhausted {self.max_retries} attempts; last error: {last_exc}"
        )

    async def videos_list_trending(
        self,
        *,
        category_id: str,
        today: date,
        region_code: str = "IN",
        max_results: int = 50,
    ) -> list[TrendingVideoData]:
        """Fetch trending videos for a category/region.

        Uses chart=mostPopular. Costs 1 quota unit per call regardless
        of maxResults.
        """
        http = await self._get_http_client()
        params_base = {
            "part": "snippet,statistics",
            "chart": "mostPopular",
            "regionCode": region_code,
            "videoCategoryId": category_id,
            "maxResults": max_results,
        }

        for attempt in range(self.max_retries):
            key_record = self.pool.pick(self.session, today=today)
            params = {**params_base, "key": key_record.key}
            try:
                resp = await http.get(
                    f"{YT_API_BASE}/videos", params=params
                )
            except httpx.RequestError:
                await asyncio.sleep(self._backoff(attempt))
                continue

            if resp.status_code == 200:
                self.pool.record_usage(
                    self.session,
                    name=key_record.name,
                    units=1,
                    today=today,
                )
                payload = resp.json()
                return [
                    TrendingVideoData.from_api_item(item)
                    for item in (payload.get("items") or [])
                ]

            if self._is_quota_exceeded(resp):
                self.pool.mark_exhausted(key_record.name, today=today)
                continue

            if resp.status_code in (500, 502, 503, 504):
                await asyncio.sleep(self._backoff(attempt))
                continue

            resp.raise_for_status()

        raise RuntimeError(
            f"videos.list trending exhausted {self.max_retries} attempts for "
            f"category={category_id}"
        )

    async def playlist_items_list(
        self,
        *,
        playlist_id: str,
        today: date,
        max_results: int = 50,
    ) -> list[str]:
        """Return up to max_results video IDs from a playlist."""
        http = await self._get_http_client()
        params_base = {
            "part": "snippet",
            "playlistId": playlist_id,
            "maxResults": max_results,
        }

        for attempt in range(self.max_retries):
            key_record = self.pool.pick(self.session, today=today)
            params = {**params_base, "key": key_record.key}
            try:
                resp = await http.get(
                    f"{YT_API_BASE}/playlistItems", params=params
                )
            except httpx.RequestError:
                await asyncio.sleep(self._backoff(attempt))
                continue

            if resp.status_code == 200:
                self.pool.record_usage(
                    self.session, name=key_record.name, units=1, today=today,
                )
                payload = resp.json()
                return [
                    item["snippet"]["resourceId"]["videoId"]
                    for item in (payload.get("items") or [])
                    if item.get("snippet", {}).get("resourceId", {}).get("videoId")
                ]

            if self._is_quota_exceeded(resp):
                self.pool.mark_exhausted(key_record.name, today=today)
                continue

            if resp.status_code in (500, 502, 503, 504):
                await asyncio.sleep(self._backoff(attempt))
                continue

            resp.raise_for_status()

        raise RuntimeError(
            f"playlistItems.list exhausted retries for playlist={playlist_id}"
        )

    async def videos_list(
        self,
        *,
        video_ids: list[str],
        today: date,
    ) -> list[VideoData]:
        """Fetch video details for a list of video IDs, batched at 50."""
        if not video_ids:
            return []

        results: list[VideoData] = []
        for start in range(0, len(video_ids), 50):
            batch = video_ids[start:start + 50]
            payload = await self._call_videos_list(batch, today=today)
            items = payload.get("items") or []
            for item in items:
                results.append(VideoData.from_api_item(item))
        return results

    async def _call_videos_list(
        self, batch_ids: list[str], *, today: date
    ) -> dict:
        http = await self._get_http_client()
        params_base = {
            "part": "snippet,contentDetails,statistics",
            "id": ",".join(batch_ids),
            "maxResults": 50,
        }

        for attempt in range(self.max_retries):
            key_record = self.pool.pick(self.session, today=today)
            params = {**params_base, "key": key_record.key}
            try:
                resp = await http.get(
                    f"{YT_API_BASE}/videos", params=params
                )
            except httpx.RequestError:
                await asyncio.sleep(self._backoff(attempt))
                continue

            if resp.status_code == 200:
                self.pool.record_usage(
                    self.session, name=key_record.name, units=1, today=today,
                )
                return resp.json()

            if self._is_quota_exceeded(resp):
                self.pool.mark_exhausted(key_record.name, today=today)
                continue

            if resp.status_code in (500, 502, 503, 504):
                await asyncio.sleep(self._backoff(attempt))
                continue

            resp.raise_for_status()

        raise RuntimeError(
            f"videos.list exhausted retries for batch of {len(batch_ids)} videos"
        )

    @staticmethod
    def _is_quota_exceeded(resp: httpx.Response) -> bool:
        if resp.status_code != 403:
            return False
        try:
            body = resp.json()
        except ValueError:
            return False
        errors = ((body.get("error") or {}).get("errors")) or []
        return any(e.get("reason") == "quotaExceeded" for e in errors)

    def _backoff(self, attempt: int) -> float:
        return self.base_backoff_seconds * (2**attempt)

    async def close(self) -> None:
        if self._http_client is not None:
            await self._http_client.aclose()
            self._http_client = None

    async def __aenter__(self) -> YoutubeClient:
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.close()

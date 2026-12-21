"""Official YouTube Data API v3 research client for SHIVI AI.

Uses lightweight REST requests (no heavy SDK needed), tracks daily quota usage
honestly, retries transient network errors, and NEVER invents missing metrics.
"""

from __future__ import annotations

import logging
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlparse

import requests

from config.settings import Settings
from src.memory_manager import MemoryManager

YOUTUBE_API_BASE = "https://www.googleapis.com/youtube/v3"

# Official YouTube Data API v3 unit costs for endpoints we use
QUOTA_COST_SEARCH = 100
QUOTA_COST_VIDEOS = 1
QUOTA_COST_CHANNELS = 1
QUOTA_COST_PLAYLIST_ITEMS = 1

_ISO_DURATION_RE = re.compile(
    r"^P(?:(?P<days>\d+)D)?(?:T(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+)S)?)?$"
)
_CHANNEL_ID_RE = re.compile(r"^UC[A-Za-z0-9_-]{22}$")


class YouTubeAPIError(RuntimeError):
    """Raised when a YouTube Data API request fails."""


class YouTubeQuotaExceededError(YouTubeAPIError):
    """Raised when daily quota budget (local soft cap or API hard cap) is exceeded."""


class YouTubeConfigError(ValueError):
    """Raised when YouTube API key or channel reference is missing/invalid."""


def parse_iso_duration(duration: str | None) -> int | None:
    """Parse an ISO-8601 duration string (e.g. 'PT4M13S') into total seconds."""
    if not duration:
        return None
    match = _ISO_DURATION_RE.match(duration.strip())
    if not match:
        return None
    days = int(match.group("days") or 0)
    hours = int(match.group("hours") or 0)
    minutes = int(match.group("minutes") or 0)
    seconds = int(match.group("seconds") or 0)
    return days * 86400 + hours * 3600 + minutes * 60 + seconds


def parse_channel_reference(url_or_handle: str) -> dict[str, str]:
    """Parse a YouTube channel URL, @handle, or UC... channel ID.

    Returns a dict with keys: {"kind": "handle"|"id"|"username"|"query", "value": str}.
    """
    raw = (url_or_handle or "").strip()
    if not raw:
        raise YouTubeConfigError("YouTube channel URL or handle is empty.")

    if _CHANNEL_ID_RE.match(raw):
        return {"kind": "id", "value": raw}

    if raw.startswith("@") and "/" not in raw:
        return {"kind": "handle", "value": raw}

    if not raw.startswith(("http://", "https://")):
        if "youtube.com" in raw or "youtu.be" in raw:
            raw = "https://" + raw
        else:
            return {"kind": "query", "value": raw}

    parsed = urlparse(raw)
    path_parts = [p for p in parsed.path.split("/") if p]
    if not path_parts:
        raise YouTubeConfigError(f"Could not extract channel identifier from URL: {url_or_handle!r}")

    first = path_parts[0]
    if first.startswith("@"):
        return {"kind": "handle", "value": first}
    if first == "channel" and len(path_parts) >= 2 and _CHANNEL_ID_RE.match(path_parts[1]):
        return {"kind": "id", "value": path_parts[1]}
    if first == "user" and len(path_parts) >= 2:
        return {"kind": "username", "value": path_parts[1]}
    if first == "c" and len(path_parts) >= 2:
        return {"kind": "query", "value": path_parts[1]}

    # Fallback: treat single path segment as possible handle or query
    return {"kind": "query", "value": first}


def _to_int_or_none(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _parse_published_dt(iso_str: str) -> datetime:
    normalized = iso_str.strip().replace("Z", "+00:00")
    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def compute_video_metrics(
    published_at: str,
    view_count: int | None,
    like_count: int | None,
    comment_count: int | None,
    now_utc: datetime | None = None,
) -> tuple[float, float | None, float | None]:
    """Compute (age_hours, views_per_hour, engagement_rate) from verified stats.

    engagement_rate is (likes + comments) / views when ALL required values exist
    and views > 0. Missing values stay None (never fabricated as zero).
    """
    reference_now = now_utc or datetime.now(timezone.utc)
    published_dt = _parse_published_dt(published_at)
    age_hours = max((reference_now - published_dt).total_seconds() / 3600.0, 0.25)

    views_per_hour: float | None = None
    if view_count is not None:
        views_per_hour = round(view_count / age_hours, 2)

    engagement_rate: float | None = None
    if view_count is not None and view_count > 0 and (like_count is not None or comment_count is not None):
        interactions = (like_count or 0) + (comment_count or 0)
        engagement_rate = round(interactions / view_count, 5)

    return round(age_hours, 2), views_per_hour, engagement_rate


class YouTubeResearchClient:
    """Quota-aware client for the official YouTube Data API v3."""

    def __init__(
        self,
        settings: Settings,
        memory: MemoryManager | None = None,
        session: requests.Session | None = None,
        logger: logging.Logger | None = None,
        max_retries: int = 3,
        retry_backoff_seconds: float = 1.5,
    ) -> None:
        self.settings = settings
        self.memory = memory
        self.session = session or requests.Session()
        self.logger = logger or logging.getLogger("shivi_ai.youtube")
        self.max_retries = max_retries
        self.retry_backoff_seconds = retry_backoff_seconds
        self.session_quota_used = 0

    def _today_key(self) -> str:
        return datetime.now(self.settings.timezone).strftime("%Y-%m-%d")

    def _check_api_key(self) -> str:
        if not self.settings.youtube_api_key:
            raise YouTubeConfigError(
                "YOUTUBE_API_KEY is not set. Add it to your local .env file or GitHub Secrets."
            )
        return self.settings.youtube_api_key

    def get_daily_quota_used(self) -> int:
        if self.memory is not None:
            return self.memory.get_quota_used(self._today_key())
        return self.session_quota_used

    def _consume_quota(self, units: int) -> None:
        current = self.get_daily_quota_used()
        budget = self.settings.youtube_daily_quota_budget
        if current + units > budget:
            raise YouTubeQuotaExceededError(
                f"Local YouTube quota budget reached: used {current}, need {units}, budget {budget}."
            )
        self.session_quota_used += units
        if self.memory is not None:
            self.memory.add_quota_usage(self._today_key(), units)

    def _request(self, endpoint: str, params: dict[str, Any], quota_cost: int) -> dict[str, Any]:
        api_key = self._check_api_key()
        # Check soft budget BEFORE sending network call.
        current = self.get_daily_quota_used()
        if current + quota_cost > self.settings.youtube_daily_quota_budget:
            raise YouTubeQuotaExceededError(
                f"Local YouTube quota budget reached before calling {endpoint}: "
                f"used {current}, cost {quota_cost}, budget {self.settings.youtube_daily_quota_budget}."
            )

        url = f"{YOUTUBE_API_BASE}/{endpoint}"
        request_params = {**params, "key": api_key}

        last_error: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                response = self.session.get(url, params=request_params, timeout=20)
            except requests.RequestException as exc:
                last_error = exc
                self.logger.warning(
                    "YouTube API network error on %s (attempt %d/%d): %s",
                    endpoint,
                    attempt,
                    self.max_retries,
                    exc,
                )
                if attempt < self.max_retries:
                    time.sleep(self.retry_backoff_seconds * attempt)
                continue

            if response.status_code == 200:
                self._consume_quota(quota_cost)
                return response.json()

            # Inspect JSON error details cleanly
            error_reason = ""
            error_message = response.text[:300]
            try:
                payload = response.json()
                err = payload.get("error", {})
                error_message = err.get("message", error_message)
                errors = err.get("errors", [])
                if errors and isinstance(errors, list):
                    error_reason = errors[0].get("reason", "")
            except ValueError:
                pass

            if error_reason in {"quotaExceeded", "dailyLimitExceeded"}:
                raise YouTubeQuotaExceededError(f"YouTube API quota exceeded: {error_message}")

            if response.status_code in {429, 500, 502, 503, 504} and attempt < self.max_retries:
                self.logger.warning(
                    "YouTube API HTTP %d on %s (attempt %d/%d): %s",
                    response.status_code,
                    endpoint,
                    attempt,
                    self.max_retries,
                    error_message,
                )
                time.sleep(self.retry_backoff_seconds * attempt)
                continue

            raise YouTubeAPIError(
                f"YouTube API {endpoint} failed (HTTP {response.status_code}, reason={error_reason}): {error_message}"
            )

        raise YouTubeAPIError(f"YouTube API {endpoint} failed after {self.max_retries} attempts: {last_error}")

    # --- Channel Endpoints ---

    @staticmethod
    def _normalize_channel_item(item: dict[str, Any]) -> dict[str, Any]:
        snippet = item.get("snippet", {})
        stats = item.get("statistics", {})
        content_details = item.get("contentDetails", {})
        related = content_details.get("relatedPlaylists", {})
        hidden_subs = bool(stats.get("hiddenSubscriberCount", False))
        return {
            "channel_id": item["id"],
            "handle": snippet.get("customUrl", ""),
            "title": snippet.get("title", ""),
            "description": snippet.get("description", ""),
            "published_at": snippet.get("publishedAt", ""),
            "subscriber_count": None if hidden_subs else _to_int_or_none(stats.get("subscriberCount")),
            "video_count": _to_int_or_none(stats.get("videoCount")),
            "view_count": _to_int_or_none(stats.get("viewCount")),
            "uploads_playlist_id": related.get("uploads"),
            "country": snippet.get("country", ""),
        }

    def resolve_channel(self, url_or_handle: str) -> dict[str, Any]:
        """Resolve a channel URL, @handle, or ID into normalized channel metadata."""
        ref = parse_channel_reference(url_or_handle)
        part = "snippet,statistics,contentDetails"

        if ref["kind"] == "id":
            data = self._request("channels", {"part": part, "id": ref["value"]}, QUOTA_COST_CHANNELS)
        elif ref["kind"] == "handle":
            data = self._request("channels", {"part": part, "forHandle": ref["value"]}, QUOTA_COST_CHANNELS)
        elif ref["kind"] == "username":
            data = self._request("channels", {"part": part, "forUsername": ref["value"]}, QUOTA_COST_CHANNELS)
        else:
            # Last resort: 100-unit search to locate channel ID
            search_data = self._request(
                "search",
                {"part": "snippet", "type": "channel", "q": ref["value"], "maxResults": 1},
                QUOTA_COST_SEARCH,
            )
            items = search_data.get("items", [])
            if not items:
                raise YouTubeAPIError(f"Channel not found for query: {ref['value']!r}")
            channel_id = items[0]["id"]["channelId"]
            data = self._request("channels", {"part": part, "id": channel_id}, QUOTA_COST_CHANNELS)

        items = data.get("items", [])
        if not items:
            raise YouTubeAPIError(f"No YouTube channel found for {url_or_handle!r}.")
        return self._normalize_channel_item(items[0])

    def get_channels_by_ids(self, channel_ids: list[str]) -> dict[str, dict[str, Any]]:
        """Batch-fetch channel statistics (up to 50 IDs per 1-unit call)."""
        unique_ids = [cid for cid in dict.fromkeys(channel_ids) if cid]
        results: dict[str, dict[str, Any]] = {}
        for i in range(0, len(unique_ids), 50):
            batch = unique_ids[i : i + 50]
            data = self._request(
                "channels",
                {"part": "snippet,statistics,contentDetails", "id": ",".join(batch)},
                QUOTA_COST_CHANNELS,
            )
            for item in data.get("items", []):
                normalized = self._normalize_channel_item(item)
                results[normalized["channel_id"]] = normalized
        return results

    # --- Video Endpoints ---

    @staticmethod
    def _normalize_video_item(
        item: dict[str, Any],
        channel_stats: dict[str, Any] | None = None,
        query_used: str = "",
        now_utc: datetime | None = None,
    ) -> dict[str, Any]:
        snippet = item.get("snippet", {})
        stats = item.get("statistics", {})
        content = item.get("contentDetails", {})

        video_id = item["id"]
        published_at = snippet.get("publishedAt", "")
        title = snippet.get("title", "")
        description = snippet.get("description", "")
        tags = snippet.get("tags") or []
        duration_seconds = parse_iso_duration(content.get("duration"))

        view_count = _to_int_or_none(stats.get("viewCount"))
        like_count = _to_int_or_none(stats.get("likeCount"))
        comment_count = _to_int_or_none(stats.get("commentCount"))

        age_hours, views_per_hour, engagement_rate = (
            compute_video_metrics(published_at, view_count, like_count, comment_count, now_utc=now_utc)
            if published_at
            else (None, None, None)
        )

        # Short detection: YouTube Shorts now allow up to 180s (3 min).
        is_short: bool | None = None
        if duration_seconds is not None:
            is_short = duration_seconds <= 180
        elif any(tag in f"{title} {description}".lower() for tag in ("#shorts", "#reels", "youtube shorts")):
            is_short = True

        subscriber_count = channel_stats.get("subscriber_count") if channel_stats else None
        views_to_subs_ratio: float | None = None
        if view_count is not None and subscriber_count is not None and subscriber_count > 0:
            views_to_subs_ratio = round(view_count / subscriber_count, 3)

        return {
            "video_id": video_id,
            "channel_id": snippet.get("channelId", ""),
            "channel_title": snippet.get("channelTitle", ""),
            "channel_subscriber_count": subscriber_count,
            "title": title,
            "description": description,
            "tags": tags,
            "published_at": published_at,
            "duration_seconds": duration_seconds,
            "age_hours": age_hours,
            "view_count": view_count,
            "like_count": like_count,
            "comment_count": comment_count,
            "views_per_hour": views_per_hour,
            "engagement_rate": engagement_rate,
            "views_to_subs_ratio": views_to_subs_ratio,
            "is_short": is_short,
            "url": f"https://www.youtube.com/watch?v={video_id}",
            "query_used": query_used,
            "data_source": "youtube_data_api_v3",
        }

    def get_videos_by_ids(
        self,
        video_ids: list[str],
        include_channel_stats: bool = True,
        query_used: str = "",
        now_utc: datetime | None = None,
    ) -> list[dict[str, Any]]:
        """Batch-fetch full video metadata and stats (1 unit per 50 videos)."""
        unique_ids = [vid for vid in dict.fromkeys(video_ids) if vid]
        raw_items: list[dict[str, Any]] = []
        for i in range(0, len(unique_ids), 50):
            batch = unique_ids[i : i + 50]
            data = self._request(
                "videos",
                {"part": "snippet,statistics,contentDetails", "id": ",".join(batch)},
                QUOTA_COST_VIDEOS,
            )
            raw_items.extend(data.get("items", []))

        channel_map: dict[str, dict[str, Any]] = {}
        if include_channel_stats and raw_items:
            channel_ids = [item.get("snippet", {}).get("channelId", "") for item in raw_items]
            channel_map = self.get_channels_by_ids(channel_ids)

        return [
            self._normalize_video_item(
                item,
                channel_stats=channel_map.get(item.get("snippet", {}).get("channelId", "")),
                query_used=query_used,
                now_utc=now_utc,
            )
            for item in raw_items
        ]

    def fetch_channel_recent_videos(
        self,
        uploads_playlist_id: str,
        max_results: int = 25,
    ) -> list[dict[str, Any]]:
        """Fetch recent uploads from a channel's uploads playlist (low quota cost!)."""
        if not uploads_playlist_id:
            return []
        capped = max(1, min(max_results, 50))
        data = self._request(
            "playlistItems",
            {
                "part": "contentDetails",
                "playlistId": uploads_playlist_id,
                "maxResults": capped,
            },
            QUOTA_COST_PLAYLIST_ITEMS,
        )
        video_ids = [
            item.get("contentDetails", {}).get("videoId", "")
            for item in data.get("items", [])
            if item.get("contentDetails", {}).get("videoId")
        ]
        if not video_ids:
            return []
        return self.get_videos_by_ids(video_ids, include_channel_stats=False)

    def search_recent_videos(
        self,
        query: str,
        hours: int | None = None,
        max_results: int = 15,
        region_code: str | None = None,
        relevance_language: str | None = None,
        order: str = "viewCount",
        video_duration: str | None = None,
        now_utc: datetime | None = None,
    ) -> list[dict[str, Any]]:
        """Search YouTube for videos published within the last `hours` window."""
        window_hours = hours or self.settings.research_window_hours
        ref_now = now_utc or datetime.now(timezone.utc)
        published_after = (ref_now - timedelta(hours=window_hours)).strftime("%Y-%m-%dT%H:%M:%SZ")

        params: dict[str, Any] = {
            "part": "snippet",
            "type": "video",
            "q": query,
            "publishedAfter": published_after,
            "maxResults": max(1, min(max_results, 50)),
            "order": order,
            "regionCode": region_code or self.settings.target_region,
        }
        if relevance_language:
            params["relevanceLanguage"] = relevance_language
        # For long-form research, YouTube API accepts "medium" (4-20 min) or "long" (>20 min)
        duration_filter = video_duration
        if duration_filter is None and self.settings.content_format_focus == "long_form_only":
            duration_filter = "medium"
        if duration_filter in {"short", "medium", "long"}:
            params["videoDuration"] = duration_filter

        search_data = self._request("search", params, QUOTA_COST_SEARCH)
        video_ids = [
            item.get("id", {}).get("videoId", "")
            for item in search_data.get("items", [])
            if item.get("id", {}).get("videoId")
        ]
        if not video_ids:
            return []

        return self.get_videos_by_ids(
            video_ids,
            include_channel_stats=True,
            query_used=query,
            now_utc=ref_now,
        )

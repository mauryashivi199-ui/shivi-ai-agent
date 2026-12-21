"""Unit tests for src/youtube_research.py (no real network calls)."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from config.settings import Settings
from src.memory_manager import MemoryManager
from src.youtube_research import (
    YouTubeQuotaExceededError,
    YouTubeResearchClient,
    compute_video_metrics,
    parse_channel_reference,
    parse_iso_duration,
)


class _FakeResponse:
    def __init__(self, status_code: int, payload: dict) -> None:
        self.status_code = status_code
        self._payload = payload
        self.text = str(payload)

    def json(self) -> dict:
        return self._payload


class TestYouTubeHelpers(unittest.TestCase):
    def test_parse_channel_reference_variants(self) -> None:
        self.assertEqual(
            parse_channel_reference("https://www.youtube.com/@shiviverse-r6o"),
            {"kind": "handle", "value": "@shiviverse-r6o"},
        )
        self.assertEqual(
            parse_channel_reference("@shiviverse-r6o"),
            {"kind": "handle", "value": "@shiviverse-r6o"},
        )
        self.assertEqual(
            parse_channel_reference("https://www.youtube.com/channel/UC1234567890123456789012"),
            {"kind": "id", "value": "UC1234567890123456789012"},
        )
        self.assertEqual(
            parse_channel_reference("https://www.youtube.com/user/ExampleUser"),
            {"kind": "username", "value": "ExampleUser"},
        )

    def test_parse_iso_duration(self) -> None:
        self.assertEqual(parse_iso_duration("PT45S"), 45)
        self.assertEqual(parse_iso_duration("PT4M13S"), 253)
        self.assertEqual(parse_iso_duration("PT1H2M3S"), 3723)
        self.assertIsNone(parse_iso_duration("invalid"))

    def test_compute_video_metrics_verified_and_missing(self) -> None:
        now = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
        age_h, vph, eng = compute_video_metrics(
            published_at="2026-12-21T02:00:00Z",
            view_count=1000,
            like_count=80,
            comment_count=20,
            now_utc=now,
        )
        self.assertEqual(age_h, 10.0)
        self.assertEqual(vph, 100.0)
        self.assertEqual(eng, 0.1)

        # Missing like/comment stats must remain None (never fabricated!)
        _, vph2, eng2 = compute_video_metrics(
            published_at="2026-12-21T02:00:00Z",
            view_count=500,
            like_count=None,
            comment_count=None,
            now_utc=now,
        )
        self.assertEqual(vph2, 50.0)
        self.assertIsNone(eng2)


class TestYouTubeClient(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "yt_test.db"
        self.memory = MemoryManager(self.db_path)
        self.settings = Settings(
            youtube_api_key="fake-api-key",
            youtube_daily_quota_budget=150,
            db_path=self.db_path,
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_resolve_channel_by_handle_and_quota_tracking(self) -> None:
        fake_session = mock.Mock()
        fake_session.get.return_value = _FakeResponse(
            200,
            {
                "items": [
                    {
                        "id": "UC1234567890123456789012",
                        "snippet": {
                            "title": "Shiviverse",
                            "customUrl": "@shiviverse-r6o",
                            "description": "AI & Python tutorials in Hinglish",
                        },
                        "statistics": {
                            "subscriberCount": "1200",
                            "videoCount": "15",
                            "viewCount": "50000",
                        },
                        "contentDetails": {"relatedPlaylists": {"uploads": "UU12345"}},
                    }
                ]
            },
        )
        client = YouTubeResearchClient(self.settings, memory=self.memory, session=fake_session)
        ch = client.resolve_channel("https://www.youtube.com/@shiviverse-r6o")
        self.assertEqual(ch["channel_id"], "UC1234567890123456789012")
        self.assertEqual(ch["uploads_playlist_id"], "UU12345")
        self.assertEqual(client.get_daily_quota_used(), 1)

    def test_quota_budget_blocks_excess_search(self) -> None:
        fake_session = mock.Mock()
        client = YouTubeResearchClient(self.settings, memory=self.memory, session=fake_session)
        self.memory.add_quota_usage(client._today_key(), 100)  # Only 50 left; search needs 100
        with self.assertRaises(YouTubeQuotaExceededError):
            client.search_recent_videos("AI agents Hindi")
        fake_session.get.assert_not_called()

    def test_search_recent_videos_enriches_with_channel_stats(self) -> None:
        fake_session = mock.Mock()
        fake_session.get.side_effect = [
            _FakeResponse(200, {"items": [{"id": {"videoId": "abc123"}}]}),
            _FakeResponse(
                200,
                {
                    "items": [
                        {
                            "id": "abc123",
                            "snippet": {
                                "channelId": "UCchan1",
                                "channelTitle": "Tech Creator",
                                "title": "Build AI Agent in 10 Min",
                                "description": "Hindi guide",
                                "tags": ["ai", "python"],
                                "publishedAt": "2026-12-21T00:00:00Z",
                            },
                            "statistics": {"viewCount": "4000", "likeCount": "300", "commentCount": "50"},
                            "contentDetails": {"duration": "PT8M30S"},
                        }
                    ]
                },
            ),
            _FakeResponse(
                200,
                {
                    "items": [
                        {
                            "id": "UCchan1",
                            "snippet": {"title": "Tech Creator", "customUrl": "@techcreator"},
                            "statistics": {"subscriberCount": "2000", "videoCount": "40", "viewCount": "100000"},
                        }
                    ]
                },
            ),
        ]
        now = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)
        client = YouTubeResearchClient(self.settings, memory=self.memory, session=fake_session)
        videos = client.search_recent_videos("AI agent", now_utc=now)
        self.assertEqual(len(videos), 1)
        v = videos[0]
        self.assertEqual(v["url"], "https://www.youtube.com/watch?v=abc123")
        self.assertEqual(v["views_per_hour"], 400.0)
        self.assertEqual(v["views_to_subs_ratio"], 2.0)
        self.assertFalse(v["is_short"])
        self.assertEqual(client.get_daily_quota_used(), 102)  # 100 search + 1 videos + 1 channels


if __name__ == "__main__":
    unittest.main()

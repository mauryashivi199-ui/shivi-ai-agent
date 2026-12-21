"""Unit tests for src/trend_detector.py."""

from __future__ import annotations

import unittest
from datetime import datetime, timezone

from config.settings import Settings
from src.trend_detector import TrendDetector, detect_recurring_topics, score_video


class TestTrendDetector(unittest.TestCase):
    def test_score_video_favors_breakout_over_raw_views(self) -> None:
        huge_slow = {
            "video_id": "v_big",
            "title": "General tech update",
            "view_count": 5000,
            "views_per_hour": 120.0,
            "engagement_rate": 0.015,
            "views_to_subs_ratio": 0.01,
            "age_hours": 40.0,
        }
        small_breakout = {
            "video_id": "v_small",
            "title": "AI agent project Hindi",
            "view_count": 3000,
            "views_per_hour": 300.0,
            "engagement_rate": 0.08,
            "views_to_subs_ratio": 3.0,
            "age_hours": 10.0,
        }
        s_big = score_video(huge_slow)
        s_small = score_video(small_breakout, recurring_bonus=6.0)
        self.assertGreater(s_small["trend_score"], s_big["trend_score"])
        self.assertEqual(s_small["data_quality"], "complete")
        self.assertTrue(s_small["is_score_estimate"])

    def test_recurring_topics_requires_multiple_distinct_creators(self) -> None:
        videos = [
            {"video_id": "1", "channel_id": "c1", "title": "Gemini agent tutorial", "tags": []},
            {"video_id": "2", "channel_id": "c1", "title": "Gemini agent part 2", "tags": []},
            {"video_id": "3", "channel_id": "c2", "title": "Build docker app fast", "tags": []},
            {"video_id": "4", "channel_id": "c3", "title": "Docker roadmap 2027", "tags": []},
        ]
        recurring = detect_recurring_topics(videos, min_creators=2)
        topics = {r["topic"] for r in recurring}
        self.assertIn("docker", topics)
        self.assertNotIn("gemini", topics)  # Only 1 creator!

    def test_detector_filters_old_own_and_excluded_videos(self) -> None:
        now = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
        settings = Settings(research_window_hours=48, excluded_keywords=("prank", "giveaway"))
        detector = TrendDetector(settings)
        raw = [
            {
                "video_id": "ok1",
                "channel_id": "c_other",
                "channel_title": "Creator A",
                "title": "Build Python AI Agent in Hinglish",
                "description": "",
                "tags": ["python", "agent"],
                "published_at": "2026-12-21T02:00:00Z",
                "view_count": 2000,
                "views_per_hour": 200.0,
                "engagement_rate": 0.07,
                "views_to_subs_ratio": 1.5,
                "age_hours": 10.0,
            },
            {
                "video_id": "own1",
                "channel_id": "c_owner",
                "title": "My own video",
                "published_at": "2026-12-21T05:00:00Z",
            },
            {
                "video_id": "old1",
                "channel_id": "c_other2",
                "title": "Old Python video",
                "published_at": "2026-12-10T00:00:00Z",
            },
            {
                "video_id": "bad1",
                "channel_id": "c_other3",
                "title": "iPhone giveaway prank",
                "published_at": "2026-12-21T05:00:00Z",
            },
            {
                "video_id": "short1",
                "channel_id": "c_other4",
                "title": "Quick Python tip in 60 sec",
                "published_at": "2026-12-21T05:00:00Z",
                "duration_seconds": 60,
                "is_short": True,
            },
        ]
        result = detector.analyze(
            raw,
            owner_channel_id="c_owner",
            owner_baseline={"status": "verified", "median_views_per_hour": 50.0},
            now_utc=now,
        )
        self.assertEqual(result["eligible_count"], 1)
        self.assertEqual(result["rejected_count"], 4)
        self.assertIn("4.0x", result["opportunities"][0]["baseline_comparison"])


if __name__ == "__main__":
    unittest.main()

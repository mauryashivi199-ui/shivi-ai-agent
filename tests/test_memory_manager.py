"""Unit tests for src/memory_manager.py."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.memory_manager import MemoryManager


class TestMemoryManager(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test_shivi.db"
        self.memory = MemoryManager(self.db_path)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_quota_tracking_accumulates(self) -> None:
        self.assertEqual(self.memory.get_quota_used("2026-12-21"), 0)
        self.assertEqual(self.memory.add_quota_usage("2026-12-21", 100), 100)
        self.assertEqual(self.memory.add_quota_usage("2026-12-21", 2), 102)
        self.assertEqual(self.memory.get_quota_used("2026-12-22"), 0)

    def test_daily_run_prevents_duplicate_email_flag_reset(self) -> None:
        date = "2026-12-21"
        self.assertFalse(self.memory.has_email_sent_for_date(date))
        self.memory.start_daily_run(date)
        self.memory.finish_daily_run(date, status="success", email_sent=True, quota_used=512)
        self.assertTrue(self.memory.has_email_sent_for_date(date))

        # Re-finishing with email_sent=False must NOT erase email_sent=True
        self.memory.finish_daily_run(date, status="skipped", email_sent=False, quota_used=512)
        self.assertTrue(self.memory.has_email_sent_for_date(date))

    def test_channel_and_video_snapshots_persist(self) -> None:
        self.memory.upsert_channel(
            {
                "channel_id": "UC1234567890123456789012",
                "handle": "@shiviverse-r6o",
                "title": "Shiviverse",
                "subscriber_count": 1000,
                "video_count": 10,
                "view_count": 25000,
                "uploads_playlist_id": "UU123",
            },
            is_owner=True,
            detected_niche="AI, Agents & Automation",
            baseline={"status": "verified", "median_views": 500},
        )
        owner = self.memory.get_owner_channel()
        self.assertIsNotNone(owner)
        self.assertEqual(owner["detected_niche"], "AI, Agents & Automation")
        self.assertEqual(owner["baseline"]["median_views"], 500)

        video = {
            "video_id": "vid_001",
            "channel_id": "UC1234567890123456789012",
            "channel_title": "Shiviverse",
            "title": "Build Your First AI Agent in Python",
            "description": "Hindi tutorial",
            "tags": ["ai", "python"],
            "published_at": "2026-12-20T10:00:00Z",
            "duration_seconds": 600,
            "view_count": 100,
            "like_count": 10,
            "comment_count": 2,
            "views_per_hour": 10.0,
            "engagement_rate": 0.12,
            "is_short": False,
        }
        self.memory.upsert_videos([video], source="owner_channel")
        video["view_count"] = 250
        self.memory.upsert_videos([video], source="owner_channel")

        snapshots = self.memory.get_video_snapshots("vid_001")
        self.assertEqual(len(snapshots), 2)
        self.assertEqual(snapshots[0]["view_count"], 100)
        self.assertEqual(snapshots[1]["view_count"], 250)

    def test_covered_topics_and_recommendation_feedback(self) -> None:
        self.memory.add_covered_topics([("Python AI Agent Tutorial!", "vid_001")])
        covered = self.memory.get_covered_topic_keys()
        self.assertIn("python ai agent tutorial", covered)

        rec_id = self.memory.save_recommendation(
            run_date="2026-12-21",
            topic="Gemini API Free Tier Project",
            suggested_title="Build AI App with Free Gemini API",
            video_format="Long Video",
        )
        self.assertIn("gemini api free tier project", self.memory.get_recent_recommendation_keys(days=14))
        self.memory.update_recommendation_status(rec_id, "selected")
        self.assertIn("gemini api free tier project", self.memory.get_feedback_topic_keys("selected"))
        with self.assertRaises(ValueError):
            self.memory.update_recommendation_status(rec_id, "invalid_status")


if __name__ == "__main__":
    unittest.main()

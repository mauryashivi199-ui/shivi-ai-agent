"""Unit tests for src/channel_analyzer.py."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from config.settings import Settings
from src.channel_analyzer import (
    ChannelAnalyzer,
    compute_channel_baseline,
    detect_niche,
    generate_research_queries,
)
from src.memory_manager import MemoryManager


class TestChannelAnalyzer(unittest.TestCase):
    def test_detect_niche_manual_override_wins(self) -> None:
        niche, source = detect_niche("My Channel", "Python and Docker", [], manual_override="DevOps Hinglish")
        self.assertEqual(niche, "DevOps Hinglish")
        self.assertEqual(source, "manual_override")

    def test_detect_niche_inferred_from_videos(self) -> None:
        videos = [
            {"title": "Build AI Agent with Python", "tags": ["ai", "agent", "llm"]},
            {"title": "Gemini API Automation Tutorial", "tags": ["gemini", "automation"]},
        ]
        niche, source = detect_niche("Shiviverse", "Learn AI tools", videos)
        self.assertEqual(source, "inferred_from_channel")
        self.assertIn("AI, Agents & Automation", niche)

    def test_compute_channel_baseline_insufficient_data(self) -> None:
        baseline = compute_channel_baseline([{"view_count": 50, "views_per_hour": 2.0, "engagement_rate": 0.1}])
        self.assertEqual(baseline["status"], "insufficient_data")
        self.assertEqual(baseline["sample_size"], 1)

    def test_analyzer_persists_channel_and_covered_topics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "analyzer.db"
            memory = MemoryManager(db_path)
            settings = Settings(
                youtube_channel_url="https://www.youtube.com/@shiviverse-r6o",
                youtube_api_key="fake",
                seed_keywords=("AI agents tutorial Hindi", "Python projects freshers"),
                db_path=db_path,
            )
            fake_client = mock.Mock()
            fake_client.resolve_channel.return_value = {
                "channel_id": "UC1234567890123456789012",
                "handle": "@shiviverse-r6o",
                "title": "Shiviverse",
                "description": "AI agents, Python, and tech careers in Hinglish",
                "subscriber_count": 500,
                "video_count": 3,
                "view_count": 3000,
                "uploads_playlist_id": "UU12345",
            }
            fake_client.fetch_channel_recent_videos.return_value = [
                {
                    "video_id": "v1",
                    "channel_id": "UC1234567890123456789012",
                    "channel_title": "Shiviverse",
                    "title": "Python AI Agent Tutorial",
                    "description": "",
                    "tags": ["python", "ai", "agent"],
                    "published_at": "2026-12-18T10:00:00Z",
                    "view_count": 1200,
                    "like_count": 100,
                    "comment_count": 15,
                    "views_per_hour": 20.0,
                    "engagement_rate": 0.0958,
                    "is_short": False,
                },
                {
                    "video_id": "v2",
                    "channel_id": "UC1234567890123456789012",
                    "channel_title": "Shiviverse",
                    "title": "Docker Basics for Freshers",
                    "description": "",
                    "tags": ["docker", "devops"],
                    "published_at": "2026-12-15T10:00:00Z",
                    "view_count": 900,
                    "like_count": 60,
                    "comment_count": 10,
                    "views_per_hour": 10.0,
                    "engagement_rate": 0.0778,
                    "is_short": False,
                },
                {
                    "video_id": "v3",
                    "channel_id": "UC1234567890123456789012",
                    "channel_title": "Shiviverse",
                    "title": "Free AI Tools for Students",
                    "description": "",
                    "tags": ["ai", "students"],
                    "published_at": "2026-12-10T10:00:00Z",
                    "view_count": 1500,
                    "like_count": 130,
                    "comment_count": 20,
                    "views_per_hour": 8.0,
                    "engagement_rate": 0.1,
                    "is_short": True,
                },
            ]

            analyzer = ChannelAnalyzer(settings, fake_client, memory)
            analysis = analyzer.analyze_owner_channel()

            self.assertEqual(analysis["baseline"]["status"], "verified")
            self.assertEqual(analysis["baseline"]["median_views"], 1200)
            self.assertIn("python ai agent tutorial", memory.get_covered_topic_keys())
            self.assertIsNotNone(memory.get_owner_channel())
            queries = generate_research_queries(analysis, settings, max_queries=4)
            self.assertGreaterEqual(len(queries), 2)
            self.assertLessEqual(len(queries), 4)


if __name__ == "__main__":
    unittest.main()

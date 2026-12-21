"""Unit tests for src/competitor_analyzer.py."""

from __future__ import annotations

import unittest

from src.competitor_analyzer import CompetitorAnalyzer


class TestCompetitorAnalyzer(unittest.TestCase):
    def test_top_competitor_videos_and_content_gaps(self) -> None:
        analyzer = CompetitorAnalyzer()
        scored = [
            {
                "video_id": "v1",
                "channel_id": "c1",
                "channel_title": "Creator One",
                "channel_subscriber_count": 5000,
                "title": "FastAPI AI Agent Tutorial",
                "published_at": "2026-12-21T01:00:00Z",
                "view_count": 8000,
                "views_per_hour": 800.0,
                "engagement_rate": 0.08,
                "views_to_subs_ratio": 1.6,
                "trend_score": 82.0,
                "is_short": False,
                "url": "https://www.youtube.com/watch?v=v1",
            },
            {
                "video_id": "v2",
                "channel_id": "c2",
                "channel_title": "Creator Two",
                "channel_subscriber_count": 2000,
                "title": "Docker Compose in 60 Seconds",
                "published_at": "2026-12-21T04:00:00Z",
                "view_count": 4000,
                "views_per_hour": 500.0,
                "engagement_rate": 0.06,
                "views_to_subs_ratio": 2.0,
                "trend_score": 78.0,
                "is_short": True,
                "url": "https://www.youtube.com/watch?v=v2",
            },
        ]
        recurring = [
            {"topic": "docker", "creator_count": 3},
            {"topic": "fastapi", "creator_count": 2},
        ]
        result = analyzer.analyze(
            scored,
            recurring_topics=recurring,
            owner_covered_keys={"fastapi basics"},
            top_videos_n=5,
        )
        self.assertEqual(len(result["top_competitor_videos"]), 2)
        gap_topics = [g["topic"] for g in result["content_gaps"]]
        self.assertIn("docker", gap_topics)
        self.assertNotIn("fastapi", gap_topics)


if __name__ == "__main__":
    unittest.main()

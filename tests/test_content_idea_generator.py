"""Unit tests for src/content_idea_generator.py."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from config.settings import Settings
from src.content_idea_generator import ContentIdeaGenerator
from src.memory_manager import MemoryManager


class TestContentIdeaGenerator(unittest.TestCase):
    def test_generates_original_ideas_and_skips_recent_repeats(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "ideas.db"
            memory = MemoryManager(db_path)
            settings = Settings(db_path=db_path)
            gen = ContentIdeaGenerator(settings, memory=memory)

            trend_result = {
                "opportunities": [
                    {
                        "video_id": "v1",
                        "title": "Build AI Agent with Python",
                        "url": "https://www.youtube.com/watch?v=v1",
                        "trend_score": 85.0,
                        "data_quality": "complete",
                        "momentum_reason": "500 views/hr",
                        "is_short": False,
                        "duration_seconds": 600,
                    },
                    {
                        "video_id": "v2",
                        "title": "Docker basics quick tip",
                        "url": "https://www.youtube.com/watch?v=v2",
                        "trend_score": 76.0,
                        "data_quality": "partial",
                        "momentum_reason": "300 views/hr",
                        "is_short": True,
                        "duration_seconds": 55,
                    },
                ],
                "rejected": [{"title": "Prank video", "reason": "Matched excluded keyword: 'prank'"}],
            }
            comp_result = {
                "top_competitor_videos": [],
                "content_gaps": [
                    {"topic": "agents", "creator_count": 3, "reason": "Covered by 3 creators."},
                    {"topic": "docker", "creator_count": 2, "reason": "Covered by 2 creators."},
                ],
            }

            first = gen.generate(trend_result, comp_result, run_date="2026-12-21", persist_memory=True)
            self.assertEqual(len(first["top_3_ideas"]), 2)
            for idea in first["top_3_ideas"]:
                self.assertIn("Long-Form", idea["suggested_format"])
                self.assertNotIn("Short", idea["suggested_format"])
            self.assertIsNotNone(first["best_idea_today"])
            self.assertIsNotNone(first["production_plan"])
            self.assertTrue(first["best_idea_today"]["is_timing_estimate"])

            # Second run on same day should skip already-recommended topics!
            second = gen.generate(trend_result, comp_result, run_date="2026-12-21", persist_memory=False)
            self.assertEqual(len(second["top_3_ideas"]), 0)
            avoid_reasons = " ".join(a["reason"] for a in second["topics_to_avoid"])
            self.assertIn("14 days", avoid_reasons)


if __name__ == "__main__":
    unittest.main()

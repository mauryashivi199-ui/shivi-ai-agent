"""Unit tests for src/email_reporter.py and src/main.py."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from config.settings import Settings
from src.email_reporter import EmailReporter, render_failure_report, render_html_report
from src.main import run_daily_pipeline


class TestEmailAndMain(unittest.TestCase):
    def test_render_html_report_contains_all_required_sections_and_links(self) -> None:
        settings = Settings()
        strategy = {
            "top_opportunities": [
                {
                    "video_id": "v1",
                    "title": "Build AI Agent in Python",
                    "channel_title": "Creator A",
                    "duration_seconds": 620,
                    "view_count": 4500,
                    "views_per_hour": 450.0,
                    "engagement_rate": 0.08,
                    "trend_score": 84.2,
                    "data_quality": "complete",
                    "url": "https://www.youtube.com/watch?v=v1",
                }
            ],
            "top_competitor_videos": [
                {
                    "creator_name": "Creator A",
                    "title": "Build AI Agent in Python",
                    "published_at": "2026-12-21T02:00:00Z",
                    "view_count": 4500,
                    "views_per_hour": 450.0,
                    "engagement_rate": 0.08,
                    "url": "https://www.youtube.com/watch?v=v1",
                    "why_it_matters": "Strong velocity.",
                }
            ],
            "content_gaps": [{"topic": "agents", "reason": "Not yet covered."}],
            "top_3_ideas": [
                {
                    "rank": 1,
                    "topic": "Free AI Agent Guide",
                    "suggested_format": "Long-Form Deep Dive (10–15 min)",
                    "estimated_effort": "4–6 hours",
                    "reason": "High momentum.",
                    "source_video_title": "Build AI Agent in Python",
                    "source_video_url": "https://www.youtube.com/watch?v=v1",
                }
            ],
            "best_idea_today": {"topic": "Free AI Agent Guide"},
            "production_plan": {
                "research": ["Check docs"],
                "record": ["Record 1080p"],
                "edit": ["Add chapters"],
                "publish": ["Upload unlisted first"],
            },
            "topics_to_avoid": [{"topic": "Shorts", "reason": "Long-form only"}],
            "tomorrow_prep": ["Test demo"],
        }
        script_pkg = {
            "provider_used": "fallback",
            "topic": "Free AI Agent Guide",
            "video_format": "Long-Form Deep Dive (10–15 min)",
            "seo_titles": ["T1", "T2", "T3"],
            "thumbnail_concept": {
                "headline_text": "FREE GUIDE",
                "visual_layout": "Split layout",
                "colors": "Dark + Yellow",
                "mobile_check": "Readable",
            },
            "opening_hook": "Hook text",
            "video_structure": ["00:00 Intro"],
            "full_script": "Complete Hinglish script",
            "youtube_description": "SEO description",
            "keywords": ["python", "ai"],
            "hashtags": ["#AI"],
            "call_to_action": "Subscribe!",
            "publishing_strategy": {
                "best_time_ist": "Estimate: 7 PM IST",
                "first_24h_checklist": ["Pin comment"],
            },
        }
        html_out = render_html_report(
            settings=settings,
            run_date="2026-12-21",
            channel_analysis={"detected_niche": "AI & Python", "baseline": {"status": "verified", "median_views": 500}},
            strategy=strategy,
            script_package=script_pkg,
            quota_used=512,
        )
        self.assertIn("https://www.youtube.com/watch?v=v1", html_out)
        self.assertIn("Top 3 Long-Video Ideas", html_out)
        self.assertIn("Complete Hindi/Hinglish Script", html_out)
        self.assertIn("Practical Production Checklist", html_out)

    def test_dry_run_saves_preview_without_smtp(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            settings = Settings(dry_run=True, reports_dir=tmp_path / "reports", logs_dir=tmp_path / "logs")
            reporter = EmailReporter(settings)
            sent, path = reporter.send_html_email("Test", "<html>ok</html>", run_date="2026-12-21")
            self.assertFalse(sent)
            self.assertTrue(path.exists())

    def test_failure_report_is_honest(self) -> None:
        html_out = render_failure_report(Settings(), "2026-12-21", "quotaExceeded")
        self.assertIn("no fake trends", html_out)
        self.assertIn("quotaExceeded", html_out)

    def test_main_pipeline_dry_run_end_to_end_with_mocked_youtube(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            settings = Settings(
                youtube_channel_url="https://www.youtube.com/@shiviverse-r6o",
                youtube_api_key="fake-yt",
                ai_provider="none",
                dry_run=True,
                db_path=tmp_path / "m.db",
                reports_dir=tmp_path / "reports",
                logs_dir=tmp_path / "logs",
                seed_keywords=("AI agents Hindi",),
            )
            now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            with mock.patch("src.main.YouTubeResearchClient") as MockClient:
                instance = MockClient.return_value
                instance.resolve_channel.return_value = {
                    "channel_id": "UCowner123456789012345",
                    "title": "Shiviverse",
                    "handle": "@shiviverse-r6o",
                    "description": "AI & Python Hinglish",
                    "uploads_playlist_id": "UUowner",
                }
                instance.fetch_channel_recent_videos.return_value = []
                instance.search_recent_videos.return_value = [
                    {
                        "video_id": "vid_long_1",
                        "channel_id": "UCcomp1",
                        "channel_title": "Comp Channel",
                        "channel_subscriber_count": 3000,
                        "title": "Build Free AI Agent Project in Python Hindi",
                        "description": "Full long-form tutorial",
                        "tags": ["python", "ai", "agent"],
                        "published_at": now_iso,
                        "duration_seconds": 720,
                        "age_hours": 5.0,
                        "view_count": 2500,
                        "like_count": 200,
                        "comment_count": 30,
                        "views_per_hour": 500.0,
                        "engagement_rate": 0.092,
                        "views_to_subs_ratio": 0.833,
                        "is_short": False,
                        "url": "https://www.youtube.com/watch?v=vid_long_1",
                    }
                ]
                instance.get_daily_quota_used.return_value = 105

                import logging
                test_logger = logging.getLogger("shivi_ai_test_e2e")
                test_logger.handlers.clear()
                test_logger.addHandler(logging.NullHandler())
                result = run_daily_pipeline(settings=settings, logger=test_logger)

            self.assertEqual(result["status"], "success")
            self.assertFalse(result["email_sent"])
            self.assertTrue(Path(result["preview_path"]).exists())


if __name__ == "__main__":
    unittest.main()

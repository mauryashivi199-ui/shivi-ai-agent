"""Unit tests for src/ai_brain.py and src/script_generator.py."""

from __future__ import annotations

import unittest
from unittest import mock

from config.settings import Settings
from src.ai_brain import AIBrain
from src.script_generator import ScriptGenerator


class _FakeResp:
    def __init__(self, status_code: int, payload: dict) -> None:
        self.status_code = status_code
        self._payload = payload
        self.text = str(payload)

    def json(self) -> dict:
        return self._payload


class TestAIBrainAndScriptGenerator(unittest.TestCase):
    def test_brain_uses_fallback_without_api_key(self) -> None:
        settings = Settings(ai_provider="gemini", gemini_api_key="")
        brain = AIBrain(settings)
        self.assertEqual(brain.active_provider, "fallback")
        text, used = brain.generate_text("Hello")
        self.assertIsNone(text)
        self.assertEqual(used, "fallback")

    def test_script_generator_fallback_produces_long_form_hinglish_package(self) -> None:
        settings = Settings(ai_provider="none", target_script_min_minutes=8, target_script_max_minutes=15)
        gen = ScriptGenerator(settings, AIBrain(settings))
        best_idea = {
            "topic": "End-to-end AI Agent project in Python",
            "suggested_format": "Long-Form Deep Dive (10–15 min)",
            "source_video_url": "https://www.youtube.com/watch?v=demo123",
            "why_gaining_attention": "Strong velocity",
        }
        pkg = gen.generate_package(best_idea)
        self.assertIsNotNone(pkg)
        self.assertEqual(pkg["provider_used"], "fallback")
        self.assertEqual(len(pkg["seo_titles"]), 3)
        self.assertIn("8–15 MINUTES", pkg["full_script"])
        self.assertIn("HOOK", pkg["full_script"])
        self.assertIn("thumbnail_concept", pkg)
        self.assertTrue(pkg["publishing_strategy"]["is_timing_estimate"])

    def test_script_generator_parses_gemini_json_response(self) -> None:
        settings = Settings(ai_provider="gemini", gemini_api_key="fake-key")
        fake_session = mock.Mock()
        fake_session.post.return_value = _FakeResp(
            200,
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": (
                                        "```json\n"
                                        '{"seo_titles":["T1","T2","T3"],'
                                        '"opening_hook":"Custom Hinglish Hook",'
                                        '"full_script":"Full 10 min script here"}\n'
                                        "```"
                                    )
                                }
                            ]
                        }
                    }
                ]
            },
        )
        gen = ScriptGenerator(settings, AIBrain(settings, session=fake_session))
        pkg = gen.generate_package(
            {
                "topic": "Docker Roadmap for Freshers",
                "suggested_format": "Long-Form Tutorial (8–12 min)",
                "source_video_url": "https://www.youtube.com/watch?v=x",
                "why_gaining_attention": "Rising topic",
            }
        )
        self.assertEqual(pkg["provider_used"], "gemini")
        self.assertEqual(pkg["seo_titles"], ["T1", "T2", "T3"])
        self.assertEqual(pkg["opening_hook"], "Custom Hinglish Hook")
        # Fallback fills missing keys safely
        self.assertIn("thumbnail_concept", pkg)
        self.assertIn("publishing_strategy", pkg)


if __name__ == "__main__":
    unittest.main()

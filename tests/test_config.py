"""Unit tests for Phase 1 configuration and logging (config/settings.py)."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from config.settings import load_settings, setup_logging


class TestSettings(unittest.TestCase):
    def _write_temp_niche(self, directory: Path, payload: dict) -> Path:
        path = directory / "niches.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def test_defaults_and_summary_hide_secrets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            niches_file = self._write_temp_niche(
                tmp_path,
                {
                    "manual_niche_override": "AI & Python Tutorials",
                    "seed_keywords": ["AI agents", "Python projects"],
                    "competitor_channel_urls": [],
                    "excluded_keywords": ["Prank"],
                },
            )
            env = {
                "YOUTUBE_API_KEY": "super-secret-yt-key",
                "GEMINI_API_KEY": "super-secret-gemini-key",
                "GMAIL_ADDRESS": "test@example.com",
                "GMAIL_APP_PASSWORD": "abcd efgh ijkl mnop",
                "OWNER_EMAIL": "owner@example.com",
                "DRY_RUN": "false",
                "SHIVI_DB_PATH": str(tmp_path / "test.db"),
            }
            with mock.patch.dict(os.environ, env, clear=True):
                cfg = load_settings(env_file=None, niches_file=niches_file)

            self.assertEqual(cfg.agent_name, "SHIVI AI")
            self.assertEqual(cfg.channel_niche, "AI & Python Tutorials")
            self.assertEqual(cfg.excluded_keywords, ("prank",))
            self.assertFalse(cfg.dry_run)
            self.assertEqual(cfg.missing_for_youtube(), [])
            self.assertEqual(cfg.missing_for_email(), [])

            summary_text = json.dumps(cfg.summary())
            self.assertNotIn("super-secret-yt-key", summary_text)
            self.assertNotIn("super-secret-gemini-key", summary_text)
            self.assertNotIn("abcd efgh ijkl mnop", summary_text)
            self.assertTrue(cfg.summary()["youtube_api_key_set"])

    def test_env_niche_overrides_json_niche(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            niches_file = self._write_temp_niche(
                Path(tmp),
                {"manual_niche_override": "JSON Niche", "seed_keywords": []},
            )
            with mock.patch.dict(os.environ, {"CHANNEL_NICHE": "ENV Niche"}, clear=True):
                cfg = load_settings(env_file=None, niches_file=niches_file)
            self.assertEqual(cfg.channel_niche, "ENV Niche")

    def test_invalid_ai_provider_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            niches_file = self._write_temp_niche(Path(tmp), {})
            with mock.patch.dict(os.environ, {"AI_PROVIDER": "paid_unknown"}, clear=True):
                with self.assertRaises(ValueError):
                    load_settings(env_file=None, niches_file=niches_file)

    def test_invalid_quota_budget_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            niches_file = self._write_temp_niche(Path(tmp), {})
            with mock.patch.dict(os.environ, {"YOUTUBE_DAILY_QUOTA_BUDGET": "50"}, clear=True):
                with self.assertRaises(ValueError):
                    load_settings(env_file=None, niches_file=niches_file)

    def test_missing_keys_reported_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            niches_file = self._write_temp_niche(Path(tmp), {})
            with mock.patch.dict(os.environ, {}, clear=True):
                cfg = load_settings(env_file=None, niches_file=niches_file)
            self.assertEqual(cfg.missing_for_youtube(), ["YOUTUBE_API_KEY"])
            self.assertEqual(
                cfg.missing_for_email(),
                ["GMAIL_ADDRESS", "GMAIL_APP_PASSWORD", "OWNER_EMAIL"],
            )

    def test_timezone_asia_kolkata_valid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            niches_file = self._write_temp_niche(Path(tmp), {})
            with mock.patch.dict(os.environ, {"TIMEZONE": "Asia/Kolkata"}, clear=True):
                cfg = load_settings(env_file=None, niches_file=niches_file)
            self.assertEqual(str(cfg.timezone), "Asia/Kolkata")

    def test_setup_logging_creates_log_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            niches_file = self._write_temp_niche(tmp_path, {})
            with mock.patch.dict(os.environ, {"SHIVI_DB_PATH": str(tmp_path / "m.db")}, clear=True):
                cfg = load_settings(env_file=None, niches_file=niches_file)
            cfg = cfg.__class__(
                **{
                    **cfg.__dict__,
                    "logs_dir": tmp_path / "logs",
                    "reports_dir": tmp_path / "reports",
                }
            )
            logger = setup_logging(cfg, log_filename="phase1_test.log")
            logger.info("Test log entry")
            for handler in list(logger.handlers):
                handler.flush()
                handler.close()
                logger.removeHandler(handler)
            self.assertTrue((tmp_path / "logs" / "phase1_test.log").exists())


if __name__ == "__main__":
    unittest.main()

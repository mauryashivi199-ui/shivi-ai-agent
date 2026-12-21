"""Centralized configuration and logging setup for SHIVI AI.

Loads defaults from config/niches.json and secrets/overrides from .env
(or environment variables in GitHub Actions). Never hardcodes credentials.
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - fallback if python-dotenv is absent
    def load_dotenv(dotenv_path: Path | None = None, override: bool = False) -> bool:
        return False


# --- Project Paths ---
BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = BASE_DIR / "config"
DATA_DIR = BASE_DIR / "data"
LOGS_DIR = BASE_DIR / "logs"
REPORTS_DIR = BASE_DIR / "reports"
ENV_FILE = BASE_DIR / ".env"
NICHES_FILE = CONFIG_DIR / "niches.json"
DEFAULT_DB_PATH = DATA_DIR / "shivi_memory.db"


def _parse_bool(value: str | None, default: bool = False) -> bool:
    """Convert common env string values into a boolean."""
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_int(value: str | None, default: int, min_value: int = 1) -> int:
    """Safely parse a positive integer from an environment variable."""
    if value is None or value.strip() == "":
        return default
    try:
        parsed = int(value.strip())
    except ValueError as exc:
        raise ValueError(f"Expected an integer, got {value!r}") from exc
    if parsed < min_value:
        raise ValueError(f"Expected integer >= {min_value}, got {parsed}")
    return parsed


def load_niche_config(path: Path = NICHES_FILE) -> dict[str, Any]:
    """Load editable niche preferences from config/niches.json."""
    if not path.exists():
        return {
            "manual_niche_override": "",
            "seed_keywords": [],
            "competitor_channel_urls": [],
            "excluded_keywords": [],
        }
    with path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object in {path}")
    return data


@dataclass(frozen=True)
class Settings:
    """Immutable runtime settings for SHIVI AI."""

    # Identity & audience
    agent_name: str = "SHIVI AI"
    owner_name: str = "Shivangi"
    youtube_channel_url: str = ""
    channel_niche: str = ""
    target_audience: str = "Students, freshers, aspiring developers, and technology enthusiasts"
    content_language: str = "Hindi and Hinglish"
    target_region: str = "IN"
    research_window_hours: int = 48

    # Schedule
    timezone_name: str = "Asia/Kolkata"
    report_time_ist: str = "06:00"

    # API & AI config (secrets come ONLY from env)
    youtube_api_key: str = ""
    ai_provider: str = "gemini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2"

    # Email config
    gmail_address: str = ""
    gmail_app_password: str = ""
    owner_email: str = ""

    # Operational safety & long-form-only rules
    content_format_focus: str = "long_form_only"
    min_research_duration_seconds: int = 240  # >= 4 min (strictly excludes <= 3 min Shorts!)
    target_script_min_minutes: int = 8
    target_script_max_minutes: int = 15
    top_video_ideas_count: int = 3
    youtube_daily_quota_budget: int = 2500
    dry_run: bool = True
    log_level: str = "INFO"

    # File paths
    db_path: Path = DEFAULT_DB_PATH
    logs_dir: Path = LOGS_DIR
    reports_dir: Path = REPORTS_DIR

    # Editable niche overrides from JSON
    seed_keywords: tuple[str, ...] = field(default_factory=tuple)
    competitor_channel_urls: tuple[str, ...] = field(default_factory=tuple)
    excluded_keywords: tuple[str, ...] = field(default_factory=tuple)

    @property
    def timezone(self) -> ZoneInfo:
        """Return ZoneInfo object for configured timezone."""
        return ZoneInfo(self.timezone_name)

    def missing_for_youtube(self) -> list[str]:
        """List required environment keys missing for live YouTube research."""
        missing: list[str] = []
        if not self.youtube_api_key:
            missing.append("YOUTUBE_API_KEY")
        return missing

    def missing_for_email(self) -> list[str]:
        """List required environment keys missing for Gmail SMTP delivery."""
        missing: list[str] = []
        if not self.gmail_address:
            missing.append("GMAIL_ADDRESS")
        if not self.gmail_app_password:
            missing.append("GMAIL_APP_PASSWORD")
        if not self.owner_email:
            missing.append("OWNER_EMAIL")
        return missing

    def summary(self) -> dict[str, Any]:
        """Return a safe, secret-free summary for logs and startup checks."""
        return {
            "agent_name": self.agent_name,
            "owner_name": self.owner_name,
            "channel_configured": bool(self.youtube_channel_url),
            "niche": self.channel_niche or "(auto-detect)",
            "target_region": self.target_region,
            "content_language": self.content_language,
            "research_window_hours": self.research_window_hours,
            "timezone": self.timezone_name,
            "report_time_ist": self.report_time_ist,
            "ai_provider": self.ai_provider,
            "youtube_api_key_set": bool(self.youtube_api_key),
            "gemini_api_key_set": bool(self.gemini_api_key),
            "gmail_configured": not self.missing_for_email(),
            "content_format_focus": self.content_format_focus,
            "min_research_duration_seconds": self.min_research_duration_seconds,
            "target_script_minutes": f"{self.target_script_min_minutes}-{self.target_script_max_minutes}",
            "top_video_ideas_count": self.top_video_ideas_count,
            "youtube_daily_quota_budget": self.youtube_daily_quota_budget,
            "dry_run": self.dry_run,
            "seed_keyword_count": len(self.seed_keywords),
            "db_path": str(self.db_path),
        }


def load_settings(
    env_file: Path | None = ENV_FILE,
    niches_file: Path = NICHES_FILE,
    override_env: bool = False,
) -> Settings:
    """Build Settings from .env, process environment, and config/niches.json."""
    if env_file is not None and env_file.exists():
        load_dotenv(dotenv_path=env_file, override=override_env)

    niche_data = load_niche_config(niches_file)
    env_niche = os.getenv("CHANNEL_NICHE", "").strip()
    json_niche = str(niche_data.get("manual_niche_override", "")).strip()
    resolved_niche = env_niche or json_niche

    provider = os.getenv("AI_PROVIDER", "gemini").strip().lower()
    if provider not in {"gemini", "ollama", "none"}:
        raise ValueError(f"Unsupported AI_PROVIDER {provider!r}. Use 'gemini', 'ollama', or 'none'.")

    settings = Settings(
        agent_name=os.getenv("AGENT_NAME", "SHIVI AI").strip() or "SHIVI AI",
        owner_name=os.getenv("OWNER_NAME", "Shivangi").strip() or "Shivangi",
        youtube_channel_url=os.getenv("YOUTUBE_CHANNEL_URL", "").strip(),
        channel_niche=resolved_niche,
        target_audience=os.getenv(
            "TARGET_AUDIENCE",
            "Students, freshers, aspiring developers, and technology enthusiasts",
        ).strip(),
        content_language=os.getenv("CONTENT_LANGUAGE", "Hindi and Hinglish").strip(),
        target_region=os.getenv("TARGET_REGION", "IN").strip().upper() or "IN",
        research_window_hours=_parse_int(os.getenv("RESEARCH_WINDOW_HOURS"), default=48),
        timezone_name=os.getenv("TIMEZONE", "Asia/Kolkata").strip() or "Asia/Kolkata",
        report_time_ist=os.getenv("REPORT_TIME_IST", "06:00").strip() or "06:00",
        youtube_api_key=os.getenv("YOUTUBE_API_KEY", "").strip(),
        ai_provider=provider,
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash",
        ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").strip().rstrip("/"),
        ollama_model=os.getenv("OLLAMA_MODEL", "llama3.2").strip() or "llama3.2",
        gmail_address=os.getenv("GMAIL_ADDRESS", "").strip(),
        gmail_app_password=os.getenv("GMAIL_APP_PASSWORD", "").strip(),
        owner_email=os.getenv("OWNER_EMAIL", "").strip(),
        content_format_focus=os.getenv("CONTENT_FORMAT_FOCUS", "long_form_only").strip().lower() or "long_form_only",
        min_research_duration_seconds=_parse_int(
            os.getenv("MIN_RESEARCH_DURATION_SECONDS"), default=240, min_value=181
        ),
        target_script_min_minutes=_parse_int(
            os.getenv("TARGET_SCRIPT_MIN_MINUTES"), default=8, min_value=8
        ),
        target_script_max_minutes=_parse_int(
            os.getenv("TARGET_SCRIPT_MAX_MINUTES"), default=15, min_value=8
        ),
        top_video_ideas_count=_parse_int(
            os.getenv("TOP_VIDEO_IDEAS_COUNT"), default=3, min_value=1
        ),
        youtube_daily_quota_budget=_parse_int(
            os.getenv("YOUTUBE_DAILY_QUOTA_BUDGET"), default=2500, min_value=100
        ),
        dry_run=_parse_bool(os.getenv("DRY_RUN"), default=True),
        log_level=os.getenv("LOG_LEVEL", "INFO").strip().upper() or "INFO",
        db_path=Path(os.getenv("SHIVI_DB_PATH", str(DEFAULT_DB_PATH))),
        seed_keywords=tuple(str(k).strip() for k in niche_data.get("seed_keywords", []) if str(k).strip()),
        competitor_channel_urls=tuple(
            str(u).strip() for u in niche_data.get("competitor_channel_urls", []) if str(u).strip()
        ),
        excluded_keywords=tuple(
            str(k).strip().lower() for k in niche_data.get("excluded_keywords", []) if str(k).strip()
        ),
    )
    # Validate timezone immediately so misconfiguration fails loudly.
    _ = settings.timezone
    return settings


def ensure_runtime_dirs(settings: Settings) -> None:
    """Create runtime directories (data, logs, reports) if they do not exist."""
    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    settings.logs_dir.mkdir(parents=True, exist_ok=True)
    settings.reports_dir.mkdir(parents=True, exist_ok=True)


def setup_logging(settings: Settings, log_filename: str = "shivi_ai.log") -> logging.Logger:
    """Configure console and file logging without duplicating handlers."""
    ensure_runtime_dirs(settings)
    logger = logging.getLogger("shivi_ai")
    level = getattr(logging, settings.log_level, logging.INFO)
    logger.setLevel(level)

    if not logger.handlers:
        formatter = logging.Formatter(
            fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)

        file_handler = logging.FileHandler(settings.logs_dir / log_filename, encoding="utf-8")
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

    return logger


if __name__ == "__main__":
    cfg = load_settings()
    log = setup_logging(cfg)
    log.info("SHIVI AI configuration loaded successfully.")
    print(json.dumps(cfg.summary(), indent=2))

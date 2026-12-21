"""Lightweight local scheduler for testing SHIVI AI at a chosen IST time.

For daily 6:00 AM IST cloud automation, use .github/workflows/daily_report.yml.
Run locally:
    python -m src.scheduler
"""

from __future__ import annotations

import logging
import time
from datetime import datetime

from config.settings import load_settings, setup_logging
from src.main import run_daily_pipeline


def run_scheduler_loop(poll_seconds: int = 30) -> None:
    """Wait until configured REPORT_TIME_IST each day and trigger main pipeline."""
    settings = load_settings()
    logger = setup_logging(settings)
    target_time = settings.report_time_ist
    logger.info("Local scheduler started. Target time: %s (%s)", target_time, settings.timezone_name)

    last_triggered_date = ""
    while True:
        now = datetime.now(settings.timezone)
        current_hm = now.strftime("%H:%M")
        today_str = now.strftime("%Y-%m-%d")

        if current_hm == target_time and last_triggered_date != today_str:
            logger.info("Triggering SHIVI AI daily pipeline for %s...", today_str)
            try:
                run_daily_pipeline(settings=settings, logger=logger)
            except Exception as exc:
                logger.exception("Scheduled run failed: %s", exc)
            last_triggered_date = today_str

        time.sleep(poll_seconds)


if __name__ == "__main__":
    try:
        run_scheduler_loop()
    except KeyboardInterrupt:
        logging.getLogger("shivi_ai").info("Local scheduler stopped by user.")

"""Main orchestrator for SHIVI AI — Long-Form YouTube Intelligence Agent.

Usage:
    python -m src.main
    python -m src.main --force        # Re-run even if today's email was already sent
    python -m src.main --dry-run      # Generate HTML preview only, never send email
"""

from __future__ import annotations

import argparse
import logging
import sys
from dataclasses import replace
from datetime import datetime
from typing import Any

from config.settings import Settings, load_settings, setup_logging
from src.ai_brain import AIBrain
from src.channel_analyzer import ChannelAnalyzer
from src.competitor_analyzer import CompetitorAnalyzer
from src.content_idea_generator import ContentIdeaGenerator
from src.email_reporter import EmailReporter, render_failure_report, render_html_report
from src.memory_manager import MemoryManager
from src.script_generator import ScriptGenerator
from src.trend_detector import TrendDetector
from src.youtube_research import (
    YouTubeAPIError,
    YouTubeConfigError,
    YouTubeQuotaExceededError,
    YouTubeResearchClient,
)


def run_daily_pipeline(
    settings: Settings | None = None,
    logger: logging.Logger | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Execute the full SHIVI AI daily long-form research & email pipeline."""
    cfg = settings or load_settings()
    log = logger or setup_logging(cfg)
    memory = MemoryManager(cfg.db_path)
    reporter = EmailReporter(cfg, logger=log)

    run_date = datetime.now(cfg.timezone).strftime("%Y-%m-%d")
    log.info("=== SHIVI AI Daily Run Started (%s | format=%s | dry_run=%s) ===", run_date, cfg.content_format_focus, cfg.dry_run)

    # Duplicate-email guard
    if not force and not cfg.dry_run and memory.has_email_sent_for_date(run_date):
        log.info("Report email already sent for %s. Skipping duplicate run.", run_date)
        return {"status": "skipped_duplicate", "run_date": run_date, "email_sent": True}

    memory.start_daily_run(run_date)
    warnings: list[str] = []
    client = YouTubeResearchClient(cfg, memory=memory, logger=log)

    try:
        # 1. Analyze owner channel (niche, baseline, covered topics)
        channel_analysis: dict[str, Any] | None = None
        if cfg.youtube_channel_url:
            analyzer = ChannelAnalyzer(cfg, client, memory, logger=log)
            channel_analysis = analyzer.analyze_owner_channel(max_videos=25)
        else:
            warnings.append("YOUTUBE_CHANNEL_URL is empty; using seed keywords from config/niches.json.")

        queries = (
            (channel_analysis or {}).get("research_queries")
            or list(cfg.seed_keywords[:5])
        )
        if not queries:
            raise YouTubeConfigError("No research queries or seed keywords configured.")

        # 2. Search last 48h long-form videos (quota-capped)
        raw_videos: list[dict[str, Any]] = []
        for query in queries[:5]:
            try:
                found = client.search_recent_videos(query=query, max_results=15)
                raw_videos.extend(found)
                log.info("Query '%s' returned %d candidate video(s).", query, len(found))
            except YouTubeQuotaExceededError as exc:
                warnings.append(f"YouTube quota limit reached mid-run: {exc}")
                log.warning("Stopping further searches due to quota limit: %s", exc)
                break
            except YouTubeAPIError as exc:
                warnings.append(f"Search failed for '{query}': {exc}")
                log.warning("Search failed for '%s': %s", query, exc)

        # Persist verified research videos into SQLite
        if raw_videos:
            memory.upsert_videos(raw_videos, source="research", record_snapshot=True)

        # 3. Optional pinned competitor IDs from config/niches.json
        configured_competitor_ids: set[str] = set()
        for url in cfg.competitor_channel_urls[:5]:
            try:
                comp_ch = client.resolve_channel(url)
                configured_competitor_ids.add(comp_ch["channel_id"])
            except Exception as exc:
                warnings.append(f"Could not resolve competitor URL '{url}': {exc}")

        # 4. Trend detection (strictly long-form, multi-signal)
        owner_ch = (channel_analysis or {}).get("channel") or {}
        detector = TrendDetector(cfg)
        trend_result = detector.analyze(
            raw_videos=raw_videos,
            owner_channel_id=owner_ch.get("channel_id"),
            owner_baseline=(channel_analysis or {}).get("baseline"),
            top_n=10,
        )
        if trend_result["eligible_count"] == 0:
            warnings.append("No eligible long-form videos (>= 4 min) found in the 48h window.")

        # 5. Competitor analysis + content gaps
        competitor_analyzer = CompetitorAnalyzer(memory=memory)
        competitor_result = competitor_analyzer.analyze(
            scored_videos=trend_result["all_scored"],
            recurring_topics=trend_result["recurring_topics"],
            configured_competitor_ids=configured_competitor_ids,
            top_videos_n=5,
        )

        # 6. Original Top 3 long-form ideas + Best 1 + checklist
        idea_gen = ContentIdeaGenerator(cfg, memory=memory)
        strategy = idea_gen.generate(
            trend_result=trend_result,
            competitor_result=competitor_result,
            channel_analysis=channel_analysis,
            run_date=run_date,
            persist_memory=not cfg.dry_run,
        )

        # 7. Complete 8–15 min Hindi/Hinglish script package
        brain = AIBrain(cfg, logger=log)
        script_gen = ScriptGenerator(cfg, brain=brain)
        script_package = script_gen.generate_package(
            best_idea=strategy.get("best_idea_today"),
            channel_analysis=channel_analysis,
        )

        quota_used = client.get_daily_quota_used()

        # 8. Render & send HTML email report
        html_body = render_html_report(
            settings=cfg,
            run_date=run_date,
            channel_analysis=channel_analysis,
            strategy=strategy,
            script_package=script_package,
            quota_used=quota_used,
            warnings=warnings,
        )
        subject = f"{cfg.agent_name} — Daily Long-Form YouTube Strategy ({run_date})"
        email_sent, preview_path = reporter.send_html_email(
            subject=subject,
            html_content=html_body,
            run_date=run_date,
            suffix="report",
        )

        memory.finish_daily_run(
            run_date=run_date,
            status="success" if strategy["data_status"] == "verified" else "partial_no_data",
            email_sent=email_sent,
            quota_used=quota_used,
            error_summary="; ".join(warnings),
        )
        log.info(
            "=== SHIVI AI Run Finished | status=%s | email_sent=%s | quota=%d | preview=%s ===",
            strategy["data_status"],
            email_sent,
            quota_used,
            preview_path,
        )
        return {
            "status": "success",
            "run_date": run_date,
            "email_sent": email_sent,
            "quota_used": quota_used,
            "preview_path": str(preview_path),
            "warnings": warnings,
        }

    except Exception as exc:
        err_msg = str(exc)
        quota_used = client.get_daily_quota_used()
        log.exception("SHIVI AI run failed: %s", err_msg)

        failure_html = render_failure_report(cfg, run_date=run_date, error_message=err_msg)
        email_sent = False
        preview_path = None
        try:
            email_sent, preview_path = reporter.send_html_email(
                subject=f"{cfg.agent_name} — Daily Research Failed ({run_date})",
                html_content=failure_html,
                run_date=run_date,
                suffix="failure",
            )
        except Exception as mail_exc:
            log.error("Could not send failure notification email: %s", mail_exc)

        memory.finish_daily_run(
            run_date=run_date,
            status="failed",
            email_sent=email_sent,
            quota_used=quota_used,
            error_summary=err_msg,
        )
        return {
            "status": "failed",
            "run_date": run_date,
            "email_sent": email_sent,
            "quota_used": quota_used,
            "preview_path": str(preview_path) if preview_path else None,
            "error": err_msg,
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SHIVI AI — Long-Form YouTube Research Agent")
    parser.add_argument("--force", action="store_true", help="Ignore duplicate-email guard for today")
    parser.add_argument("--dry-run", action="store_true", help="Generate HTML preview without sending email")
    args = parser.parse_args(argv)

    cfg = load_settings()
    if args.dry_run:
        cfg = replace(cfg, dry_run=True)

    result = run_daily_pipeline(settings=cfg, force=args.force)
    return 0 if result["status"] in {"success", "skipped_duplicate"} else 1


if __name__ == "__main__":
    sys.exit(main())

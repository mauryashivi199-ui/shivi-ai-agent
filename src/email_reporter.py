"""HTML email report builder & Gmail SMTP sender for SHIVI AI.

Features:
- Mobile-readable HTML report with clickable YouTube links
- Clearly distinguishes verified data from estimates
- Sends honest failure alerts if APIs fail (never sends fake trend reports)
- Saves local HTML preview into reports/
- Supports DRY_RUN=true for safe local testing
"""

from __future__ import annotations

import html
import logging
import smtplib
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from config.settings import Settings


def _esc(value: Any) -> str:
    return html.escape(str(value if value is not None else "N/A"))


def _fmt_num(value: Any) -> str:
    if value is None:
        return "N/A"
    if isinstance(value, (int, float)):
        return f"{int(value):,}"
    return _esc(value)


def _fmt_pct(value: float | None) -> str:
    if value is None:
        return "N/A"
    return f"{value * 100:.2f}%"


def _fmt_duration(seconds: int | None) -> str:
    if seconds is None:
        return "N/A"
    mins, secs = divmod(int(seconds), 60)
    return f"{mins}m {secs:02d}s"


def render_html_report(
    settings: Settings,
    run_date: str,
    channel_analysis: dict[str, Any] | None,
    strategy: dict[str, Any],
    script_package: dict[str, Any] | None,
    quota_used: int = 0,
    warnings: list[str] | None = None,
) -> str:
    """Render the full SHIVI AI Daily Long-Form YouTube Intelligence Report in HTML."""
    opportunities = strategy.get("top_opportunities") or []
    competitors = strategy.get("top_competitor_videos") or []
    top_ideas = strategy.get("top_3_ideas") or []
    best_idea = strategy.get("best_idea_today")
    prod_plan = strategy.get("production_plan") or {}
    gaps = strategy.get("content_gaps") or []
    avoid_list = strategy.get("topics_to_avoid") or []
    tomorrow = strategy.get("tomorrow_prep") or []

    niche_label = (
        (channel_analysis or {}).get("detected_niche")
        or settings.channel_niche
        or "Not yet detected"
    )
    baseline = (channel_analysis or {}).get("baseline") or {}
    baseline_text = (
        f"Median views: {_fmt_num(baseline.get('median_views'))} | "
        f"Median views/hr: {baseline.get('median_views_per_hour') or 'N/A'} "
        f"({baseline.get('status', 'insufficient_data')})"
    )

    warn_html = ""
    if warnings:
        items = "".join(f"<li>{_esc(w)}</li>" for w in warnings)
        warn_html = (
            "<div style='background:#fef3c7;border-left:4px solid #d97706;padding:12px 16px;"
            f"margin:16px 0;border-radius:6px;'><strong>Data & System Notes:</strong><ul>{items}</ul></div>"
        )

    # 1. Top 10 Opportunities
    opp_rows = ""
    for i, v in enumerate(opportunities[:10], start=1):
        url = _esc(v.get("url", ""))
        opp_rows += (
            "<tr>"
            f"<td style='padding:8px;border-bottom:1px solid #e2e8f0;'>{i}</td>"
            f"<td style='padding:8px;border-bottom:1px solid #e2e8f0;'>"
            f"<a href='{url}' style='color:#1d4ed8;text-decoration:none;font-weight:600;'>{_esc(v.get('title'))}</a>"
            f"<br><span style='color:#64748b;font-size:12px;'>{_esc(v.get('channel_title'))} • {_fmt_duration(v.get('duration_seconds'))} • Quality: {_esc(v.get('data_quality'))}</span>"
            "</td>"
            f"<td style='padding:8px;border-bottom:1px solid #e2e8f0;'>{_fmt_num(v.get('view_count'))}</td>"
            f"<td style='padding:8px;border-bottom:1px solid #e2e8f0;'>{v.get('views_per_hour') if v.get('views_per_hour') is not None else 'N/A'}</td>"
            f"<td style='padding:8px;border-bottom:1px solid #e2e8f0;'>{_fmt_pct(v.get('engagement_rate'))}</td>"
            f"<td style='padding:8px;border-bottom:1px solid #e2e8f0;'><strong>{_esc(v.get('trend_score'))}</strong></td>"
            "</tr>"
        )
    if not opp_rows:
        opp_rows = "<tr><td colspan='6' style='padding:12px;color:#64748b;'>No verified long-form videos passed the 48h filter today.</td></tr>"

    # 2. Content Gaps & Emerging Trends
    gap_html = "".join(
        f"<li><strong>{_esc(g.get('topic'))}</strong> — {_esc(g.get('reason'))}</li>"
        for g in gaps[:6]
    ) or "<li>No distinct multi-creator gaps identified yet.</li>"

    # 3. Competitor Analysis
    comp_html = ""
    for c in competitors[:5]:
        comp_html += (
            "<div style='border:1px solid #e2e8f0;border-radius:8px;padding:12px;margin-bottom:10px;'>"
            f"<div style='font-weight:700;color:#0f172a;'><a href='{_esc(c.get('url'))}' style='color:#1d4ed8;text-decoration:none;'>{_esc(c.get('title'))}</a></div>"
            f"<div style='font-size:13px;color:#475569;margin:4px 0;'>Creator: <strong>{_esc(c.get('creator_name'))}</strong> • Published: {_esc(str(c.get('published_at', ''))[:16].replace('T', ' '))} UTC</div>"
            f"<div style='font-size:13px;color:#334155;'>Views: {_fmt_num(c.get('view_count'))} | Views/hr: {c.get('views_per_hour') if c.get('views_per_hour') is not None else 'N/A'} | Engagement: {_fmt_pct(c.get('engagement_rate'))}</div>"
            f"<div style='font-size:13px;color:#0f766e;margin-top:4px;'><strong>Why it matters:</strong> {_esc(c.get('why_it_matters'))}</div>"
            "</div>"
        )
    if not comp_html:
        comp_html = "<p style='color:#64748b;'>No competitor long-form videos available for this run.</p>"

    # 4. Top 3 Long-Video Ideas
    ideas_html = ""
    for idea in top_ideas[:3]:
        ideas_html += (
            "<div style='background:#f8fafc;border-left:4px solid #2563eb;padding:12px;margin-bottom:10px;border-radius:4px;'>"
            f"<div style='font-weight:700;color:#0f172a;'>#{idea.get('rank')}: {_esc(idea.get('topic'))}</div>"
            f"<div style='font-size:13px;color:#334155;margin:4px 0;'><strong>Format:</strong> {_esc(idea.get('suggested_format'))} | <strong>Effort:</strong> {_esc(idea.get('estimated_effort'))}</div>"
            f"<div style='font-size:13px;color:#475569;'>{_esc(idea.get('reason'))}</div>"
            f"<div style='font-size:12px;color:#64748b;margin-top:4px;'>Inspiration (do not copy): <a href='{_esc(idea.get('source_video_url'))}' style='color:#1d4ed8;'>{_esc(idea.get('source_video_title'))}</a></div>"
            "</div>"
        )
    if not ideas_html:
        ideas_html = "<p style='color:#64748b;'>No fresh long-form ideas generated today (check warnings above).</p>"

    # 5. Best Topic + Complete 8-15 Min Script Guide
    script_html = ""
    if best_idea and script_package:
        titles_li = "".join(f"<li>{_esc(t)}</li>" for t in (script_package.get("seo_titles") or []))
        struct_li = "".join(f"<li>{_esc(s)}</li>" for s in (script_package.get("video_structure") or []))
        kw_str = ", ".join(_esc(k) for k in (script_package.get("keywords") or []))
        hash_str = " ".join(_esc(h) for h in (script_package.get("hashtags") or []))
        thumb = script_package.get("thumbnail_concept") or {}
        pub = script_package.get("publishing_strategy") or {}
        pub_li = "".join(f"<li>{_esc(p)}</li>" for p in (pub.get("first_24h_checklist") or []))

        script_html = f"""
        <div style='background:#eff6ff;border:1px solid #bfdbfe;border-radius:10px;padding:16px;margin-top:12px;'>
          <div style='font-size:12px;text-transform:uppercase;color:#1d4ed8;font-weight:700;'>Best Long-Form Video For Today</div>
          <h3 style='margin:6px 0 8px;color:#0f172a;'>{_esc(script_package.get('topic'))}</h3>
          <p style='margin:4px 0;font-size:13px;color:#334155;'><strong>Format:</strong> {_esc(script_package.get('video_format'))} &nbsp;|&nbsp; <strong>Script Engine:</strong> {_esc(script_package.get('provider_used'))}</p>

          <h4 style='margin:14px 0 6px;color:#1e293b;'>3 SEO-Friendly Titles</h4>
          <ol style='margin:0;padding-left:20px;font-size:14px;'>{titles_li}</ol>

          <h4 style='margin:14px 0 6px;color:#1e293b;'>Thumbnail Concept & Design Guidance</h4>
          <ul style='margin:0;padding-left:20px;font-size:13px;color:#334155;'>
            <li><strong>Text:</strong> {_esc(thumb.get('headline_text'))}</li>
            <li><strong>Layout:</strong> {_esc(thumb.get('visual_layout'))}</li>
            <li><strong>Colors:</strong> {_esc(thumb.get('colors'))}</li>
            <li><strong>Mobile Check:</strong> {_esc(thumb.get('mobile_check'))}</li>
          </ul>

          <h4 style='margin:14px 0 6px;color:#1e293b;'>Opening Hook (First 5–10 Seconds)</h4>
          <p style='background:#ffffff;padding:10px 12px;border-left:3px solid #1d4ed8;font-size:14px;'>{_esc(script_package.get('opening_hook'))}</p>

          <h4 style='margin:14px 0 6px;color:#1e293b;'>Video Structure</h4>
          <ul style='margin:0;padding-left:20px;font-size:13px;'>{struct_li}</ul>

          <h4 style='margin:14px 0 6px;color:#1e293b;'>Complete Hindi/Hinglish Script (8–15 Min)</h4>
          <pre style='white-space:pre-wrap;font-family:Segoe UI,Arial,sans-serif;font-size:13px;line-height:1.55;background:#ffffff;padding:14px;border-radius:8px;border:1px solid #cbd5e1;'>{_esc(script_package.get('full_script'))}</pre>

          <h4 style='margin:14px 0 6px;color:#1e293b;'>SEO Description</h4>
          <pre style='white-space:pre-wrap;font-family:Segoe UI,Arial,sans-serif;font-size:13px;background:#ffffff;padding:12px;border-radius:8px;border:1px solid #cbd5e1;'>{_esc(script_package.get('youtube_description'))}</pre>

          <p style='font-size:13px;'><strong>Keywords:</strong> {kw_str}</p>
          <p style='font-size:13px;'><strong>Hashtags:</strong> {hash_str}</p>
          <p style='font-size:13px;'><strong>Call to Action:</strong> {_esc(script_package.get('call_to_action'))}</p>

          <h4 style='margin:14px 0 6px;color:#1e293b;'>Publishing Strategy</h4>
          <p style='font-size:13px;margin:4px 0;'><strong>Best Time (Estimate):</strong> {_esc(pub.get('best_time_ist'))}</p>
          <ul style='margin:0;padding-left:20px;font-size:13px;'>{pub_li}</ul>
        </div>
        """

    # 6. Practical Production Checklist
    prod_html = ""
    if prod_plan:
        sections = []
        for stage in ("research", "record", "edit", "publish"):
            items = "".join(f"<li>{_esc(x)}</li>" for x in (prod_plan.get(stage) or []))
            sections.append(f"<p style='margin:8px 0 2px;'><strong>{stage.title()}:</strong></p><ul style='margin:0;padding-left:20px;font-size:13px;'>{items}</ul>")
        prod_html = "".join(sections)

    avoid_html = "".join(
        f"<li><strong>{_esc(a.get('topic'))}:</strong> {_esc(a.get('reason'))}</li>"
        for a in avoid_list[:6]
    )
    tomorrow_html = "".join(f"<li>{_esc(t)}</li>" for t in tomorrow)

    return f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><title>SHIVI AI — Daily Long-Form Report ({_esc(run_date)})</title></head>
<body style="font-family:Segoe UI,Arial,sans-serif;background:#f1f5f9;margin:0;padding:16px;color:#0f172a;">
  <div style="max-width:780px;margin:0 auto;background:#ffffff;border-radius:12px;overflow:hidden;box-shadow:0 2px 8px rgba(0,0,0,0.06);">
    <div style="background:linear-gradient(135deg,#0f172a,#1d4ed8);color:#ffffff;padding:24px;">
      <div style="font-size:12px;letter-spacing:1.2px;text-transform:uppercase;opacity:0.85;">{_esc(settings.agent_name)} • Long-Form Videos Only</div>
      <h1 style="margin:6px 0 4px;font-size:22px;">Daily YouTube Intelligence Report</h1>
      <div style="font-size:13px;opacity:0.9;">Date: {_esc(run_date)} • Region: {_esc(settings.target_region)} • Language: {_esc(settings.content_language)} • Quota used: {quota_used}/{settings.youtube_daily_quota_budget}</div>
    </div>

    <div style="padding:22px;">
      <p style="margin-top:0;font-size:14px;">Good morning <strong>{_esc(settings.owner_name)}</strong>! Niche: <strong>{_esc(niche_label)}</strong><br>
      <span style="color:#64748b;font-size:12px;">Channel baseline: {_esc(baseline_text)}</span></p>
      {warn_html}

      <h2 style="border-bottom:2px solid #e2e8f0;padding-bottom:6px;font-size:17px;">1. Top 10 Relevant Long-Form Videos (Last {settings.research_window_hours}h)</h2>
      <table style="width:100%;border-collapse:collapse;font-size:13px;">
        <thead>
          <tr style="background:#f8fafc;text-align:left;">
            <th style="padding:8px;">#</th><th style="padding:8px;">Video & Channel</th>
            <th style="padding:8px;">Views</th><th style="padding:8px;">Views/hr</th>
            <th style="padding:8px;">Eng.</th><th style="padding:8px;">Score*</th>
          </tr>
        </thead>
        <tbody>{opp_rows}</tbody>
      </table>
      <p style="font-size:11px;color:#64748b;">*Score (0–100) is a SHIVI AI estimate combining views/hr, views-to-subscribers ratio, engagement, freshness, and multi-creator topic recurrence. Raw stats come directly from YouTube Data API v3.</p>

      <h2 style="border-bottom:2px solid #e2e8f0;padding-bottom:6px;font-size:17px;">2. Emerging Trends & Content Gaps</h2>
      <ul style="font-size:13px;padding-left:20px;">{gap_html}</ul>

      <h2 style="border-bottom:2px solid #e2e8f0;padding-bottom:6px;font-size:17px;">3. Top 5 Competitor Long-Form Videos</h2>
      {comp_html}

      <h2 style="border-bottom:2px solid #e2e8f0;padding-bottom:6px;font-size:17px;">4. Top 3 Long-Video Ideas For You (8–15 Min)</h2>
      {ideas_html}

      <h2 style="border-bottom:2px solid #e2e8f0;padding-bottom:6px;font-size:17px;">5. Today's Best Topic & Full Hinglish Script</h2>
      {script_html or "<p style='color:#64748b;'>No script generated because no eligible long-form idea was available.</p>"}

      {f"<h2 style='border-bottom:2px solid #e2e8f0;padding-bottom:6px;font-size:17px;'>6. Practical Production Checklist</h2>{prod_html}" if prod_html else ""}

      <h2 style="border-bottom:2px solid #e2e8f0;padding-bottom:6px;font-size:17px;">7. Topics To Avoid</h2>
      <ul style="font-size:13px;padding-left:20px;">{avoid_html}</ul>

      <h2 style="border-bottom:2px solid #e2e8f0;padding-bottom:6px;font-size:17px;">8. Tomorrow's Prep Suggestions</h2>
      <ul style="font-size:13px;padding-left:20px;">{tomorrow_html}</ul>
    </div>

    <div style="background:#f8fafc;padding:14px 22px;font-size:12px;color:#64748b;text-align:center;">
      Sent automatically by {_esc(settings.agent_name)} • Long-Form YouTube Strategy Only • Never modifies or publishes to your channel.
    </div>
  </div>
</body>
</html>"""


def render_failure_report(settings: Settings, run_date: str, error_message: str) -> str:
    """Render an honest failure alert (never fabricates trend data)."""
    return f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><title>SHIVI AI — Run Failed ({_esc(run_date)})</title></head>
<body style="font-family:Segoe UI,Arial,sans-serif;padding:20px;color:#0f172a;">
  <div style="max-width:640px;margin:0 auto;border:1px solid #fecaca;background:#fef2f2;border-radius:10px;padding:20px;">
    <h2 style="color:#b91c1c;margin-top:0;">{_esc(settings.agent_name)} — Daily Research Incomplete ({_esc(run_date)})</h2>
    <p>Hi {_esc(settings.owner_name)},</p>
    <p>Today's report could <strong>not</strong> be completed with verified YouTube data. Per SHIVI AI's honesty rule, no fake trends were generated.</p>
    <p style="background:#ffffff;padding:12px;border-radius:6px;border:1px solid #fca5a5;"><strong>Reason:</strong> {_esc(error_message)}</p>
    <p style="font-size:13px;color:#475569;">Please check your GitHub Actions logs, API keys/secrets, or daily YouTube Data API quota (10,000 units/day).</p>
  </div>
</body>
</html>"""


class EmailReporter:
    """Saves HTML report previews and sends them via Gmail SMTP."""

    def __init__(self, settings: Settings, logger: logging.Logger | None = None) -> None:
        self.settings = settings
        self.logger = logger or logging.getLogger("shivi_ai.email")

    def save_preview(self, html_content: str, run_date: str, suffix: str = "report") -> Path:
        """Write an HTML copy of the email to reports/ for easy inspection."""
        self.settings.reports_dir.mkdir(parents=True, exist_ok=True)
        out_path = self.settings.reports_dir / f"shivi_ai_{run_date}_{suffix}.html"
        out_path.write_text(html_content, encoding="utf-8")
        return out_path

    def send_html_email(
        self,
        subject: str,
        html_content: str,
        run_date: str,
        suffix: str = "report",
    ) -> tuple[bool, Path]:
        """Save preview and send via Gmail SMTP unless DRY_RUN=true."""
        preview_path = self.save_preview(html_content, run_date=run_date, suffix=suffix)
        if self.settings.dry_run:
            self.logger.info("DRY_RUN=true — saved HTML preview at %s (email not sent).", preview_path)
            return False, preview_path

        missing = self.settings.missing_for_email()
        if missing:
            raise ValueError(f"Cannot send email; missing env secret(s): {', '.join(missing)}")

        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = self.settings.gmail_address
        msg["To"] = self.settings.owner_email
        msg.set_content("This is an HTML report from SHIVI AI. Please open it in an HTML-capable email client.")
        msg.add_alternative(html_content, subtype="html")

        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as smtp:
            smtp.login(self.settings.gmail_address, self.settings.gmail_app_password)
            smtp.send_message(msg)

        self.logger.info("Daily report email sent to %s (preview: %s).", self.settings.owner_email, preview_path)
        return True, preview_path

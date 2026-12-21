"""Multi-signal YouTube trend detector for SHIVI AI.

Never calls a video "trending" based on raw view count alone. Evaluates:
- strict 48h (configurable) publication window
- views per hour (velocity)
- engagement rate (when likes/comments are available)
- views-to-subscribers ratio (channel breakout signal, when public)
- recurring topic clusters across MULTIPLE distinct creators
- excluded/irrelevant keyword filtering
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from config.settings import Settings
from src.channel_analyzer import _STOP_WORDS

_LOW_VALUE_HINTS = {
    "prank", "roast", "drama", "gossip", "giveaway", "freefire", "pubg", "bgmi",
    "reaction", "unboxing", "vlog", "song", "trailer", "movie", "cricket",
}


def _parse_iso_utc(iso_str: str) -> datetime | None:
    if not iso_str:
        return None
    try:
        dt = datetime.fromisoformat(iso_str.strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _extract_topic_tokens(title: str, tags: list[str] | None = None) -> set[str]:
    text = title or ""
    if tags:
        text += " " + " ".join(tags[:10])
    tokens = re.findall(r"[A-Za-z][A-Za-z0-9+#]{2,}", text.lower())
    return {t for t in tokens if t not in _STOP_WORDS and not t.isdigit()}


def _is_excluded(video: dict[str, Any], excluded_keywords: tuple[str, ...]) -> str | None:
    """Return the matched excluded keyword reason, or None if relevant."""
    haystack = f"{video.get('title', '')} {video.get('description', '')}".lower()
    for kw in excluded_keywords:
        if kw and kw in haystack:
            return f"Matched excluded keyword: '{kw}'"
    title_tokens = set(re.findall(r"[a-z0-9]+", (video.get("title") or "").lower()))
    overlap = title_tokens & _LOW_VALUE_HINTS
    if overlap:
        return f"Off-niche signal in title: '{sorted(overlap)[0]}'"
    return None


def score_video(
    video: dict[str, Any],
    owner_baseline: dict[str, Any] | None = None,
    recurring_bonus: float = 0.0,
) -> dict[str, Any]:
    """Compute a transparent 0-100 opportunity score with verified vs estimated labels."""
    vph = video.get("views_per_hour")
    eng = video.get("engagement_rate")
    vts = video.get("views_to_subs_ratio")
    age_hours = video.get("age_hours")
    view_count = video.get("view_count")

    verified_fields: list[str] = []
    missing_fields: list[str] = []

    if view_count is not None:
        verified_fields.append("view_count")
    else:
        missing_fields.append("view_count")

    if vph is not None:
        verified_fields.append("views_per_hour")
    else:
        missing_fields.append("views_per_hour")

    if eng is not None:
        verified_fields.append("engagement_rate")
    else:
        missing_fields.append("engagement_rate")

    if vts is not None:
        verified_fields.append("views_to_subs_ratio")
    else:
        missing_fields.append("channel_subscriber_count")

    # 1. Velocity score (0-35): log-scaled so huge channels don't crush smaller breakout hits
    velocity_score = 0.0
    if vph is not None and vph > 0:
        velocity_score = min(35.0, (math.log10(vph + 1.0) / 3.5) * 35.0)

    # 2. Breakout ratio score (0-25): views relative to channel size
    breakout_score = 0.0
    if vts is not None and vts > 0:
        # 1.0x subscribers in <=48h is very strong -> ~18 pts; 3.0x+ -> full 25 pts
        breakout_score = min(25.0, (math.log2(vts + 1.0) / 2.0) * 25.0)

    # 3. Engagement score (0-20): likes+comments per view
    engagement_score = 0.0
    if eng is not None and eng > 0:
        # 8%+ engagement gets full 20 points
        engagement_score = min(20.0, (eng / 0.08) * 20.0)

    # 4. Freshness score (0-10): newer inside 48h window scores slightly higher
    freshness_score = 0.0
    if age_hours is not None:
        freshness_score = max(0.0, min(10.0, ((48.0 - min(age_hours, 48.0)) / 48.0) * 10.0))

    # 5. Recurring multi-creator topic bonus (0-10)
    capped_recurring = max(0.0, min(10.0, recurring_bonus))

    total_score = round(
        velocity_score + breakout_score + engagement_score + freshness_score + capped_recurring,
        1,
    )

    if len(verified_fields) >= 4:
        data_quality = "complete"
    elif len(verified_fields) >= 2:
        data_quality = "partial"
    else:
        data_quality = "insufficient"

    # Optional comparison against Shivangi's own baseline (only when verified)
    baseline_note = "Channel baseline unavailable (need >= 3 recent channel videos)."
    if owner_baseline and owner_baseline.get("status") == "verified":
        base_vph = owner_baseline.get("median_views_per_hour")
        if base_vph and base_vph > 0 and vph is not None:
            ratio = round(vph / base_vph, 2)
            baseline_note = f"Velocity is {ratio}x your channel median ({base_vph} views/hr)."
        else:
            baseline_note = "Channel baseline exists, but views/hr comparison is unavailable."

    # Build human-readable reasons (transparent, no hype)
    reasons: list[str] = []
    if vph is not None:
        reasons.append(f"{vph:,.1f} views/hr")
    if vts is not None:
        reasons.append(f"{vts:.2f}x channel subscribers")
    if eng is not None:
        reasons.append(f"{eng * 100:.2f}% engagement")
    if capped_recurring >= 4.0:
        reasons.append("recurring topic across multiple creators")
    if not reasons:
        reasons.append("insufficient public metrics to verify momentum")

    return {
        **video,
        "trend_score": total_score,
        "score_breakdown": {
            "velocity": round(velocity_score, 1),
            "breakout": round(breakout_score, 1),
            "engagement": round(engagement_score, 1),
            "freshness": round(freshness_score, 1),
            "recurring_topic": round(capped_recurring, 1),
        },
        "data_quality": data_quality,
        "verified_fields": verified_fields,
        "missing_fields": missing_fields,
        "is_score_estimate": True,
        "baseline_comparison": baseline_note,
        "momentum_reason": ", ".join(reasons),
    }


def detect_recurring_topics(videos: list[dict[str, Any]], min_creators: int = 2) -> list[dict[str, Any]]:
    """Find keywords appearing across at least `min_creators` distinct channels."""
    topic_channels: dict[str, set[str]] = defaultdict(set)
    topic_videos: dict[str, list[str]] = defaultdict(list)

    for video in videos:
        channel_id = video.get("channel_id", "")
        video_id = video.get("video_id", "")
        if not channel_id or not video_id:
            continue
        tokens = _extract_topic_tokens(video.get("title", ""), video.get("tags"))
        for token in tokens:
            topic_channels[token].add(channel_id)
            topic_videos[token].append(video_id)

    recurring: list[dict[str, Any]] = []
    for token, creators in topic_channels.items():
        if len(creators) >= min_creators:
            recurring.append(
                {
                    "topic": token,
                    "creator_count": len(creators),
                    "video_count": len(set(topic_videos[token])),
                    "video_ids": sorted(set(topic_videos[token])),
                }
            )
    recurring.sort(key=lambda x: (x["creator_count"], x["video_count"], x["topic"]), reverse=True)
    return recurring


class TrendDetector:
    """Filters, deduplicates, clusters, and scores 48h YouTube research videos."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def analyze(
        self,
        raw_videos: list[dict[str, Any]],
        owner_channel_id: str | None = None,
        owner_baseline: dict[str, Any] | None = None,
        now_utc: datetime | None = None,
        top_n: int = 10,
    ) -> dict[str, Any]:
        """Return scored opportunities, recurring topics, and filtered-out items."""
        ref_now = now_utc or datetime.now(timezone.utc)
        max_age = float(self.settings.research_window_hours)

        # 1. Deduplicate and filter
        seen_ids: set[str] = set()
        eligible: list[dict[str, Any]] = []
        rejected: list[dict[str, Any]] = []

        for video in raw_videos:
            vid = video.get("video_id", "")
            if not vid or vid in seen_ids:
                continue
            seen_ids.add(vid)

            if owner_channel_id and video.get("channel_id") == owner_channel_id:
                rejected.append({"video_id": vid, "title": video.get("title", ""), "reason": "Own channel video"})
                continue

            pub_dt = _parse_iso_utc(video.get("published_at", ""))
            if pub_dt is not None:
                age_hours = (ref_now - pub_dt).total_seconds() / 3600.0
                if age_hours > max_age + 0.5:
                    rejected.append(
                        {
                            "video_id": vid,
                            "title": video.get("title", ""),
                            "reason": f"Outside {int(max_age)}h window ({age_hours:.1f}h old)",
                        }
                    )
                    continue

            excl_reason = _is_excluded(video, self.settings.excluded_keywords)
            if excl_reason:
                rejected.append({"video_id": vid, "title": video.get("title", ""), "reason": excl_reason})
                continue

            # Strict long-form-only filter: reject Shorts, Reels, and short videos
            if self.settings.content_format_focus == "long_form_only":
                if video.get("is_short") is True:
                    rejected.append(
                        {"video_id": vid, "title": video.get("title", ""), "reason": "Short-form video excluded (long-form only)"}
                    )
                    continue
                duration_s = video.get("duration_seconds")
                if duration_s is not None and duration_s < self.settings.min_research_duration_seconds:
                    rejected.append(
                        {
                            "video_id": vid,
                            "title": video.get("title", ""),
                            "reason": (
                                f"Too short for long-form focus ({duration_s}s < "
                                f"{self.settings.min_research_duration_seconds}s)"
                            ),
                        }
                    )
                    continue

            eligible.append(video)

        # 2. Multi-creator recurring topic clusters
        recurring_topics = detect_recurring_topics(eligible, min_creators=2)
        video_recurring_bonus: dict[str, float] = defaultdict(float)
        for topic_info in recurring_topics[:15]:
            bonus = 4.0 if topic_info["creator_count"] == 2 else min(10.0, 2.5 * topic_info["creator_count"])
            for vid in topic_info["video_ids"]:
                video_recurring_bonus[vid] = max(video_recurring_bonus[vid], bonus)

        # 3. Score eligible videos
        scored = [
            score_video(
                video,
                owner_baseline=owner_baseline,
                recurring_bonus=video_recurring_bonus.get(video["video_id"], 0.0),
            )
            for video in eligible
        ]
        scored.sort(key=lambda x: (x["trend_score"], x.get("views_per_hour") or 0.0), reverse=True)

        return {
            "total_input": len(raw_videos),
            "eligible_count": len(eligible),
            "rejected_count": len(rejected),
            "recurring_topics": recurring_topics[:10],
            "opportunities": scored[:top_n],
            "all_scored": scored,
            "rejected": rejected[:20],
            "data_status": "verified" if scored else "insufficient_data",
            "note": (
                f"Scored {len(scored)} relevant video(s) within {int(max_age)}h."
                if scored
                else "No relevant videos passed the recency and relevance filters."
            ),
        }

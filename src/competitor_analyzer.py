"""Competitor activity and content-gap analyzer for SHIVI AI."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from src.channel_analyzer import extract_keywords
from src.memory_manager import MemoryManager


def _build_why_it_matters(video: dict[str, Any], recurring_set: set[str]) -> str:
    parts: list[str] = []
    vts = video.get("views_to_subs_ratio")
    vph = video.get("views_per_hour")
    eng = video.get("engagement_rate")

    if vts is not None and vts >= 1.0:
        parts.append(f"Outperforming creator size ({vts:.2f}x subscribers)")
    elif vph is not None and vph >= 100:
        parts.append(f"Strong early velocity ({vph:,.1f} views/hr)")

    if eng is not None and eng >= 0.05:
        parts.append(f"high viewer engagement ({eng * 100:.2f}%)")

    title_lower = (video.get("title") or "").lower()
    matched_topics = [t for t in recurring_set if t in title_lower]
    if matched_topics:
        parts.append(f"part of rising multi-creator topic '{matched_topics[0]}'")

    duration_s = video.get("duration_seconds")
    if duration_s is not None and duration_s >= 480:
        parts.append(f"strong long-form depth ({duration_s // 60} min video)")
    elif video.get("is_short") is False:
        parts.append("long-form format resonates with viewers")

    if not parts:
        return "Relevant recent upload in your niche; watch for follow-up audience interest."
    return "; ".join(parts).capitalize() + "."


class CompetitorAnalyzer:
    """Identifies active niche competitors, top recent videos, and content gaps."""

    def __init__(self, memory: MemoryManager | None = None) -> None:
        self.memory = memory

    def analyze(
        self,
        scored_videos: list[dict[str, Any]],
        recurring_topics: list[dict[str, Any]] | None = None,
        owner_covered_keys: set[str] | None = None,
        configured_competitor_ids: set[str] | None = None,
        top_videos_n: int = 5,
    ) -> dict[str, Any]:
        """Summarize top competitor videos, active creators, and uncovered topic gaps."""
        covered = owner_covered_keys
        if covered is None:
            covered = self.memory.get_covered_topic_keys() if self.memory else set()
        covered_blob = " ".join(covered).lower()

        configured_ids = configured_competitor_ids or set()
        recurring = recurring_topics or []
        recurring_set = {t["topic"].lower() for t in recurring[:10] if t.get("topic")}

        # Group by creator
        by_creator: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for video in scored_videos:
            cid = video.get("channel_id", "")
            if cid:
                by_creator[cid].append(video)

        competitor_channels: list[dict[str, Any]] = []
        for cid, vids in by_creator.items():
            best_score = max(v.get("trend_score", 0.0) for v in vids)
            avg_vph_vals = [v["views_per_hour"] for v in vids if v.get("views_per_hour") is not None]
            competitor_channels.append(
                {
                    "channel_id": cid,
                    "channel_title": vids[0].get("channel_title", "Unknown"),
                    "subscriber_count": vids[0].get("channel_subscriber_count"),
                    "recent_video_count": len(vids),
                    "best_trend_score": best_score,
                    "avg_views_per_hour": (
                        round(sum(avg_vph_vals) / len(avg_vph_vals), 1) if avg_vph_vals else None
                    ),
                    "is_pinned_competitor": cid in configured_ids,
                }
            )
        competitor_channels.sort(
            key=lambda c: (c["is_pinned_competitor"], c["best_trend_score"], c["recent_video_count"]),
            reverse=True,
        )

        # Select top 5 competitor videos (prioritize pinned competitors + distinct creators)
        ranked = sorted(
            scored_videos,
            key=lambda v: (
                v.get("channel_id", "") in configured_ids,
                v.get("trend_score", 0.0),
                v.get("views_per_hour") or 0.0,
            ),
            reverse=True,
        )
        top_competitor_videos: list[dict[str, Any]] = []
        used_creators: set[str] = set()
        for video in ranked:
            cid = video.get("channel_id", "")
            if cid in used_creators and len(ranked) > top_videos_n:
                continue
            used_creators.add(cid)
            top_competitor_videos.append(self._format_competitor_video(video, recurring_set))
            if len(top_competitor_videos) >= top_videos_n:
                break

        # If distinct-creator pass returned fewer than requested, fill remaining slots
        if len(top_competitor_videos) < top_videos_n:
            existing_ids = {v["video_id"] for v in top_competitor_videos}
            for video in ranked:
                if video["video_id"] in existing_ids:
                    continue
                top_competitor_videos.append(self._format_competitor_video(video, recurring_set))
                if len(top_competitor_videos) >= top_videos_n:
                    break

        # Content gaps: recurring/high-signal keywords not yet in Shivangi's covered topics
        candidate_keywords = [t["topic"] for t in recurring]
        if not candidate_keywords:
            candidate_keywords = extract_keywords([v.get("title", "") for v in scored_videos[:15]], top_n=10)

        content_gaps: list[dict[str, Any]] = []
        for kw in candidate_keywords:
            kw_low = kw.lower()
            if kw_low not in covered_blob:
                match_info = next((t for t in recurring if t["topic"].lower() == kw_low), None)
                content_gaps.append(
                    {
                        "topic": kw,
                        "creator_count": match_info["creator_count"] if match_info else 1,
                        "reason": (
                            f"Covered by {match_info['creator_count']} creators recently, not yet on your channel."
                            if match_info
                            else "Appearing in top recent niche videos, not yet on your channel."
                        ),
                    }
                )
            if len(content_gaps) >= 8:
                break

        return {
            "active_competitors": competitor_channels[:8],
            "top_competitor_videos": top_competitor_videos,
            "content_gaps": content_gaps,
        }

    @staticmethod
    def _format_competitor_video(video: dict[str, Any], recurring_set: set[str]) -> dict[str, Any]:
        return {
            "video_id": video["video_id"],
            "creator_name": video.get("channel_title", "Unknown Creator"),
            "title": video.get("title", ""),
            "published_at": video.get("published_at", ""),
            "view_count": video.get("view_count"),
            "like_count": video.get("like_count"),
            "comment_count": video.get("comment_count"),
            "views_per_hour": video.get("views_per_hour"),
            "engagement_rate": video.get("engagement_rate"),
            "url": video.get("url", f"https://www.youtube.com/watch?v={video['video_id']}"),
            "trend_score": video.get("trend_score"),
            "why_it_matters": _build_why_it_matters(video, recurring_set),
        }

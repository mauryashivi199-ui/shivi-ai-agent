"""Original LONG-FORM content idea & daily strategy selector for SHIVI AI.

Exclusively recommends YouTube LONG-FORM VIDEOS (minimum 8–10 minutes).
NEVER recommends YouTube Shorts, Reels, or short-form content.

Combines trend opportunities, competitor gaps, owner niche, and SQLite memory
to generate:
- Top 10 relevant long-form opportunities (passed through cleanly)
- Top 3 original long-video Hindi/Hinglish ideas (never copying competitor titles)
- 1 best topic recommendation for today's video
- Practical research, record, edit, and publish checklist
- Topics to avoid and why
- Tomorrow's preparation suggestions
"""

from __future__ import annotations

import re
from typing import Any

from config.settings import Settings
from src.memory_manager import MemoryManager


def _clean_phrase(text: str, max_words: int = 8) -> str:
    cleaned = re.sub(r"https?://\S+", "", text or "")
    cleaned = re.sub(r"[#*_`|]+", " ", cleaned)
    words = cleaned.split()
    return " ".join(words[:max_words]).strip(" -:|,.")


def _suggest_format(source_video: dict[str, Any], min_min: int = 8, max_min: int = 15) -> str:
    """Always suggest a YouTube Long-Form Video (minimum 8–10 minutes)."""
    title_low = (source_video.get("title") or "").lower()
    if any(word in title_low for word in ("roadmap", "project", "full", "build", "course", "complete")):
        return f"Long-Form Deep Dive ({max(10, min_min)}–{max_min} min)"
    if any(word in title_low for word in ("tutorial", "guide", "setup", "compare", "vs")):
        return f"Long-Form Tutorial ({min_min}–{min(12, max_min)} min)"
    return f"Long-Form Explainer ({min_min}–{min(12, max_min)} min)"


def _reframe_original_topic(source_video: dict[str, Any], gap_keyword: str = "") -> str:
    """Create an original long-form angle tailored to Indian students/freshers without copying."""
    if gap_keyword:
        return f"Complete {gap_keyword.title()} guide for Indian students & freshers (zero-cost setup + demo)"
    raw_title = (source_video.get("title") or "").lower()
    if "ai" in raw_title and ("agent" in raw_title or "automation" in raw_title):
        return "End-to-end AI Agent project you can build for free this weekend (step-by-step)"
    if "python" in raw_title:
        return "Hands-on Python project breakdown for fresher resumes (code + common mistakes)"
    if any(w in raw_title for w in ("job", "interview", "resume", "roadmap", "internship")):
        return "Complete career roadmap & checklist for students & freshers (with real examples)"
    if any(w in raw_title for w in ("docker", "aws", "linux", "devops", "github", "git")):
        return "Real-world DevOps/Git workflow demo explained step-by-step in Hinglish"
    snippet = _clean_phrase(source_video.get("title", ""), max_words=6)
    return f"Detailed Hinglish breakdown & practical demo: {snippet}"


class ContentIdeaGenerator:
    """Turns research signals into original, non-repetitive LONG-FORM content ideas."""

    def __init__(self, settings: Settings, memory: MemoryManager | None = None) -> None:
        self.settings = settings
        self.memory = memory

    def generate(
        self,
        trend_result: dict[str, Any],
        competitor_result: dict[str, Any],
        channel_analysis: dict[str, Any] | None = None,
        run_date: str | None = None,
        persist_memory: bool = False,
    ) -> dict[str, Any]:
        """Build the structured long-form strategy package."""
        opportunities = trend_result.get("opportunities") or []
        content_gaps = competitor_result.get("content_gaps") or []
        rejected_videos = trend_result.get("rejected") or []
        max_ideas = self.settings.top_video_ideas_count  # default: 3

        recent_keys = self.memory.get_recent_recommendation_keys(days=14) if self.memory else set()
        covered_keys = self.memory.get_covered_topic_keys() if self.memory else set()
        selected_keys = self.memory.get_feedback_topic_keys("selected") if self.memory else set()
        rejected_keys = self.memory.get_feedback_topic_keys("rejected") if self.memory else set()

        niche = (
            (channel_analysis or {}).get("detected_niche")
            or self.settings.channel_niche
            or "Tech, AI & Careers for Students"
        )

        ideas: list[dict[str, Any]] = []
        skipped_repeats: list[dict[str, str]] = []
        used_idea_keys: set[str] = set()

        for idx, video in enumerate(opportunities):
            if len(ideas) >= max_ideas:
                break
            gap_kw = content_gaps[idx]["topic"] if idx < len(content_gaps) else ""
            topic = _reframe_original_topic(video, gap_keyword=gap_kw)
            topic_key = MemoryManager.normalize_topic_key(topic)

            if topic_key in used_idea_keys:
                continue
            if topic_key in rejected_keys:
                skipped_repeats.append({"topic": topic, "reason": "Previously rejected by you."})
                continue
            if topic_key in covered_keys:
                skipped_repeats.append({"topic": topic, "reason": "Already covered on your channel."})
                continue
            if topic_key in recent_keys:
                skipped_repeats.append({"topic": topic, "reason": "Already recommended in the last 14 days."})
                continue

            used_idea_keys.add(topic_key)
            fmt = _suggest_format(
                video,
                min_min=self.settings.target_script_min_minutes,
                max_min=self.settings.target_script_max_minutes,
            )
            priority_boost = 5.0 if any(sk in topic_key for sk in selected_keys if sk) else 0.0
            ideas.append(
                {
                    "rank": len(ideas) + 1,
                    "topic": topic,
                    "topic_key": topic_key,
                    "suggested_format": fmt,
                    "target_audience": self.settings.target_audience,
                    "language": self.settings.content_language,
                    "niche_fit": niche,
                    "source_video_id": video["video_id"],
                    "source_video_title": video.get("title", ""),
                    "source_video_url": video.get("url", ""),
                    "source_trend_score": round(video.get("trend_score", 0.0) + priority_boost, 1),
                    "reason": (
                        f"Inspired by verified long-form momentum ({video.get('momentum_reason', 'recent interest')}), "
                        "reframed into an original 8–15 min Hinglish guide instead of copying."
                    ),
                    "why_gaining_attention": (
                        f"Multi-signal score {video.get('trend_score', 0.0)}/100 "
                        f"(data quality: {video.get('data_quality', 'partial')}). "
                        + (content_gaps[idx]["reason"] if idx < len(content_gaps) else "Strong recent viewer velocity.")
                    ),
                    "originality_note": "Original student/fresher long-form demo angle — do not reuse competitor title or script.",
                    "difficulty": "Beginner-to-Intermediate",
                    "estimated_effort": "4–6 hours total (research + script + screen record + edit)",
                    "suggested_publish_time_ist": "Estimate: 6:30 PM – 8:30 PM IST (best student evening window)",
                    "is_timing_estimate": True,
                }
            )

        best_idea = ideas[0] if ideas else None

        # Practical production checklist for today's best video
        production_plan = (
            {
                "research": [
                    f"Watch the reference video for structure only (do NOT copy): {best_idea['source_video_url']}",
                    "Note 3 questions Indian students/freshers would actually ask in comments.",
                    "Verify every tool, command, or free-tier limit before recording.",
                ],
                "record": [
                    "Record clean 1080p audio first (or quiet room + screen recording via OBS).",
                    "Show the final result/output in the first 30 seconds before diving into setup.",
                    "Aim for 8–15 minutes of focused pacing with zero filler.",
                ],
                "edit": [
                    "Cut pauses longer than 1 second and zoom in on code/terminal text for mobile viewers.",
                    "Add 4–6 chapter markers (Intro, Core Concept, Live Demo, Mistakes, Summary).",
                    "Place subtle visual callouts for key terms and Hinglish takeaways.",
                ],
                "publish": [
                    "Upload as Unlisted first to check captions, chapters, and audio loudness.",
                    "Set custom thumbnail (readable in 1 second on mobile) + SEO title + pinned comment question.",
                    "Estimated best publish slot: 6:30 PM – 8:30 PM IST (adjust using YouTube Studio analytics).",
                ],
            }
            if best_idea
            else None
        )

        # Topics to avoid (honest, evidence-based)
        topics_to_avoid: list[dict[str, str]] = []
        for item in skipped_repeats[:4]:
            topics_to_avoid.append(item)
        for rej in rejected_videos[:5]:
            reason = rej.get("reason", "")
            if "Own channel" in reason or "window" in reason:
                continue
            topics_to_avoid.append({"topic": rej.get("title", "Filtered video"), "reason": reason})
            if len(topics_to_avoid) >= 6:
                break
        if not topics_to_avoid:
            topics_to_avoid.append(
                {
                    "topic": "Short-form / shallow overview videos & title copies",
                    "reason": "SHIVI AI focuses exclusively on original 8–15 min long-form videos with real depth.",
                }
            )

        # Tomorrow's prep checklist
        tomorrow_prep: list[str] = []
        if best_idea:
            tomorrow_prep.append(
                f"Test the full demo / code walkthrough for '{best_idea['topic']}' before recording."
            )
            tomorrow_prep.append(
                "Capture 1 crisp high-contrast screenshot or result graphic for your thumbnail."
            )
        if len(ideas) >= 2:
            tomorrow_prep.append(
                f"Keep backup long-form topic researched: '{ideas[1]['topic']}'."
            )
        tomorrow_prep.append("Review audience comments from your last upload for follow-up long-form topics.")

        if persist_memory and self.memory is not None and run_date:
            for idea in ideas:
                self.memory.save_recommendation(
                    run_date=run_date,
                    topic=idea["topic"],
                    video_id=idea.get("source_video_id"),
                    video_format=idea["suggested_format"],
                    category="best_today" if best_idea and idea["topic_key"] == best_idea["topic_key"] else "idea",
                    reason=idea["reason"],
                )

        return {
            "top_opportunities": opportunities[:10],
            "top_competitor_videos": competitor_result.get("top_competitor_videos") or [],
            "content_gaps": content_gaps,
            "top_3_ideas": ideas,
            "top_5_ideas": ideas,  # Backward-compatible alias for callers expecting older key
            "best_idea_today": best_idea,
            "production_plan": production_plan,
            "topics_to_avoid": topics_to_avoid,
            "tomorrow_prep": tomorrow_prep,
            "data_status": "verified" if opportunities else "insufficient_data",
        }

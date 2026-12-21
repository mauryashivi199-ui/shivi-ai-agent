"""Channel & niche analyzer for SHIVI AI.

Inspects the owner's YouTube channel, detects its niche (respecting manual
overrides), calculates verified performance baselines, records already-covered
topics in SQLite, and generates tailored search queries for 48h trend research.
"""

from __future__ import annotations

import logging
import re
from collections import Counter
from statistics import mean, median
from typing import Any

from config.settings import Settings
from src.memory_manager import MemoryManager
from src.youtube_research import YouTubeResearchClient

_STOP_WORDS = {
    "a", "an", "the", "and", "or", "but", "in", "on", "at", "to", "for", "of",
    "with", "by", "from", "is", "are", "was", "were", "be", "been", "being",
    "this", "that", "these", "those", "it", "its", "as", "how", "what", "why",
    "when", "where", "who", "your", "my", "our", "you", "me", "we", "they",
    "can", "will", "just", "all", "new", "best", "top", "full", "free", "part",
    "video", "shorts", "short", "youtube", "viral", "hindi", "hinglish", "english",
    "tutorial", "course", "tips", "tricks", "guide", "complete", "easy", "step",
    "hai", "kaise", "kya", "kare", "karein", "aur", "mein", "ka", "ki", "ke",
    "ko", "se", "par", "bhi", "nhi", "nahi", "ye", "wo", "ek", "apna", "apne",
}

_NICHE_CLUSTERS: dict[str, set[str]] = {
    "AI, Agents & Automation": {
        "ai", "agent", "agents", "chatgpt", "gemini", "claude", "llm", "gpt",
        "automation", "n8n", "prompt", "openai", "rag", "langchain", "ollama",
    },
    "Python & Software Development": {
        "python", "coding", "code", "programming", "developer", "fastapi",
        "django", "flask", "api", "git", "github", "backend", "frontend",
        "javascript", "react", "java", "sql", "sqlite", "dsa", "project",
    },
    "Cloud, DevOps & Linux": {
        "docker", "kubernetes", "aws", "azure", "gcp", "devops", "linux",
        "ubuntu", "wsl", "terraform", "jenkins", "cicd", "deploy", "deployment",
        "server", "cloud",
    },
    "Tech Careers, Students & Freshers": {
        "fresher", "freshers", "internship", "job", "jobs", "resume", "placement",
        "interview", "roadmap", "student", "students", "salary", "career", "portfolio",
    },
    "Tech News & Productivity Tools": {
        "tool", "tools", "app", "apps", "productivity", "update", "launch",
        "review", "comparison", "gadget", "laptop", "windows", "extension",
    },
}


def extract_keywords(texts: list[str], top_n: int = 12) -> list[str]:
    """Extract clean, high-signal recurring keywords from titles/descriptions/tags."""
    counts: Counter[str] = Counter()
    for text in texts:
        tokens = re.findall(r"[A-Za-z][A-Za-z0-9+#.-]{1,}", (text or "").lower())
        for token in tokens:
            cleaned = token.strip(".-")
            if len(cleaned) < 2 or cleaned in _STOP_WORDS or cleaned.isdigit():
                continue
            counts[cleaned] += 1
    return [word for word, _ in counts.most_common(top_n)]


def detect_niche(
    channel_title: str,
    channel_description: str,
    videos: list[dict[str, Any]],
    manual_override: str = "",
) -> tuple[str, str]:
    """Infer channel niche from text signals or honor manual_override.

    Returns (niche_label, source) where source is 'manual_override',
    'inferred_from_channel', or 'insufficient_data'.
    """
    if manual_override.strip():
        return manual_override.strip(), "manual_override"

    combined_texts = [channel_title, channel_description]
    for video in videos:
        combined_texts.append(video.get("title", ""))
        combined_texts.extend(video.get("tags") or [])

    tokens = set(re.findall(r"[a-z][a-z0-9+#]{1,}", " ".join(combined_texts).lower()))
    if not tokens:
        return "General Tech & Learning (Unconfirmed)", "insufficient_data"

    scores: list[tuple[int, str]] = []
    for niche_name, lexicon in _NICHE_CLUSTERS.items():
        overlap = len(tokens & lexicon)
        if overlap > 0:
            scores.append((overlap, niche_name))

    if not scores:
        return "General Tech & Creator Content (Low Signal)", "insufficient_data"

    scores.sort(reverse=True)
    top_niche = scores[0][1]
    if len(scores) >= 2 and scores[1][0] >= max(2, scores[0][0] - 1):
        top_niche = f"{scores[0][1]} + {scores[1][1]}"
    return top_niche, "inferred_from_channel"


def compute_channel_baseline(videos: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute honest baseline stats from recent owner videos."""
    views = [v["view_count"] for v in videos if v.get("view_count") is not None]
    vph = [v["views_per_hour"] for v in videos if v.get("views_per_hour") is not None]
    eng = [v["engagement_rate"] for v in videos if v.get("engagement_rate") is not None]

    sample_size = len(videos)
    if len(views) < 3:
        return {
            "status": "insufficient_data",
            "note": f"Only {len(views)} video(s) with view counts available; need at least 3 for a reliable baseline.",
            "sample_size": sample_size,
            "avg_views": round(mean(views), 1) if views else None,
            "median_views": round(median(views), 1) if views else None,
            "median_views_per_hour": round(median(vph), 2) if vph else None,
            "median_engagement_rate": round(median(eng), 5) if eng else None,
        }

    return {
        "status": "verified",
        "note": f"Computed from {len(views)} recent videos via YouTube Data API v3.",
        "sample_size": sample_size,
        "avg_views": round(mean(views), 1),
        "median_views": round(median(views), 1),
        "median_views_per_hour": round(median(vph), 2) if vph else None,
        "median_engagement_rate": round(median(eng), 5) if eng else None,
    }


def generate_research_queries(
    analysis: dict[str, Any],
    settings: Settings,
    max_queries: int = 5,
) -> list[str]:
    """Blend editable seed keywords with channel-derived keywords without bloat.

    Each query costs 100 units for search.list, so capping at max_queries=5
    keeps search cost to ~500 units/day (well inside the 10,000 free daily quota).
    """
    queries: list[str] = []
    seen: set[str] = set()

    def _add(q: str) -> None:
        cleaned = " ".join(q.split()).strip()
        key = cleaned.lower()
        if cleaned and key not in seen and len(queries) < max_queries:
            seen.add(key)
            queries.append(cleaned)

    # First prioritize top recurring keywords from the channel itself
    top_keywords = analysis.get("top_keywords") or []
    lang_hint = "Hindi" if "hindi" in settings.content_language.lower() else ""
    if len(top_keywords) >= 2:
        _add(f"{top_keywords[0]} {top_keywords[1]} {lang_hint}".strip())
    if top_keywords:
        _add(f"{top_keywords[0]} tutorial {lang_hint}".strip())

    # Fill remaining slots from editable config/niches.json seed keywords
    for seed in settings.seed_keywords:
        _add(seed)

    return queries


class ChannelAnalyzer:
    """Fetches, analyzes, and persists the owner's YouTube channel profile."""

    def __init__(
        self,
        settings: Settings,
        client: YouTubeResearchClient,
        memory: MemoryManager,
        logger: logging.Logger | None = None,
    ) -> None:
        self.settings = settings
        self.client = client
        self.memory = memory
        self.logger = logger or logging.getLogger("shivi_ai.channel")

    def analyze_owner_channel(self, max_videos: int = 25) -> dict[str, Any]:
        """Resolve owner channel, inspect recent uploads, persist niche & topics."""
        channel_url = self.settings.youtube_channel_url
        if not channel_url:
            raise ValueError("YOUTUBE_CHANNEL_URL is empty. Configure it in .env first.")

        channel = self.client.resolve_channel(channel_url)
        uploads_id = channel.get("uploads_playlist_id")
        recent_videos = (
            self.client.fetch_channel_recent_videos(uploads_id, max_results=max_videos)
            if uploads_id
            else []
        )

        niche, niche_source = detect_niche(
            channel_title=channel.get("title", ""),
            channel_description=channel.get("description", ""),
            videos=recent_videos,
            manual_override=self.settings.channel_niche,
        )
        baseline = compute_channel_baseline(recent_videos)

        keyword_inputs = [channel.get("title", ""), channel.get("description", "")]
        for video in recent_videos:
            keyword_inputs.append(video.get("title", ""))
            keyword_inputs.extend(video.get("tags") or [])
        top_keywords = extract_keywords(keyword_inputs, top_n=12)

        # Persist channel, own videos, and covered topics in SQLite
        self.memory.upsert_channel(
            channel,
            is_owner=True,
            detected_niche=niche,
            baseline=baseline,
        )
        if recent_videos:
            self.memory.upsert_videos(recent_videos, source="owner_channel")
            covered = [(v["title"], v["video_id"]) for v in recent_videos if v.get("title")]
            self.memory.add_covered_topics(covered, source="owner_channel")

        analysis = {
            "channel": channel,
            "detected_niche": niche,
            "niche_source": niche_source,
            "recent_video_count": len(recent_videos),
            "top_keywords": top_keywords,
            "baseline": baseline,
            "recent_videos": recent_videos,
        }
        analysis["research_queries"] = generate_research_queries(analysis, self.settings)

        self.logger.info(
            "Analyzed channel '%s' (%d recent videos) | niche='%s' (%s) | baseline=%s",
            channel.get("title", ""),
            len(recent_videos),
            niche,
            niche_source,
            baseline["status"],
        )
        return analysis

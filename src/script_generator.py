"""Complete LONG-FORM (8–15 min) Hindi/Hinglish strategy & script generator.

Uses AIBrain (Gemini free tier / local Ollama) when available and safely falls
back to a thorough structured template so reports NEVER crash or invent stats.
"""

from __future__ import annotations

import json
import re
from typing import Any

from config.settings import Settings
from src.ai_brain import AIBrain

_SYSTEM_PROMPT = (
    "You are SHIVI AI, a senior YouTube growth strategist and Hinglish scriptwriter "
    "for an Indian tech creator (channel: @shiviverse-r6o). "
    "Focus EXCLUSIVELY on YouTube LONG-FORM VIDEOS (8 to 15 minutes). "
    "NEVER suggest YouTube Shorts, Reels, or short-form videos. "
    "Write natural, engaging Hindi/Hinglish (easy for Indian students, freshers, and "
    "aspiring developers to follow). "
    "Be strictly honest: NEVER invent view counts, subscriber counts, dates, or URLs. "
    "Prioritize original content — never copy competitor titles or scripts."
)


def _extract_json_block(text: str) -> dict[str, Any] | None:
    """Best-effort extraction of a JSON object from an LLM response."""
    if not text:
        return None
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL | re.IGNORECASE)
    candidate = fenced.group(1) if fenced else text.strip()
    if not candidate.startswith("{"):
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start == -1 or end == -1 or end <= start:
            return None
        candidate = candidate[start : end + 1]
    try:
        parsed = json.loads(candidate)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


def _build_fallback_package(best_idea: dict[str, Any], settings: Settings) -> dict[str, Any]:
    """Structured long-form Hinglish content package when no LLM is available."""
    topic = best_idea.get("topic", "Long-Form Tech Guide")
    fmt = best_idea.get("suggested_format", f"Long-Form Deep Dive ({settings.target_script_min_minutes}–{settings.target_script_max_minutes} min)")
    source_url = best_idea.get("source_video_url", "")
    min_m = settings.target_script_min_minutes
    max_m = settings.target_script_max_minutes

    seo_titles = [
        f"{topic} | Complete Beginner Guide (Hinglish)",
        f"Master This Step-by-Step: {topic[:55]}",
        f"Zero-Cost Demo: {topic[:60]} (For Freshers & Students)",
    ]

    full_script = f"""[TARGET LENGTH: {min_m}–{max_m} MINUTES | LANGUAGE: {settings.content_language}]

[00:00 – 00:45] HOOK (First 10 sec critical)
"Agar aap student ho ya fresher developer, to {topic} ko ignore karna aapki sabse badi galti ho sakti hai.
Aaj ke is {min_m}–{max_m} minute ke video mein hum bilkul zero se, step-by-step live demo dekhenge — aur wo bhi ₹0 budget mein. Koi theory overload nahi, sirf practical cheezein jo aap aaj hi try kar sakte ho!"

[00:45 – 02:00] INTRODUCTION & ROADMAP
- Apna short intro do aur batao aaj ke video mein viewers kya exact result banayenge/seekhenge.
- Screen par final output ya roadmap bullet points dikhao.
- Ek relatable student/fresher problem mention karo ("Interviews ya real projects mein ye sabse zyada poocha jata hai...").

[02:00 – 05:00] CORE CONCEPT EXPLANATION (Simple Hinglish)
- Topic ko 3 simple parts mein todo: (1) Kya hai? (2) Kyun zaroori hai? (3) Real industry mein kaha use hota hai?
- Ek real-life Indian analogy use karo taaki complete beginners bhi connect kar sakein.
- Common misconception clear karo jo beginners aksar karte hain.

[05:00 – 09:30] DETAILED STEP-BY-STEP WALKTHROUGH / LIVE DEMO
- Step 1: Prerequisites & free setup (clearly mention free-tier limits).
- Step 2: Core implementation — har line/setting ko aasaan Hinglish mein explain karo.
- Step 3: Output test karo aur dikhao ki real error aaye to kaise debug karte hain.
- Tip: Terminal/code ko zoom-in karke rakho taaki mobile viewers clearly padh sakein.

[09:30 – 11:30] REAL EXAMPLES & COMMON MISTAKES
- Example 1: Student/college project mein ise kaise add karein.
- Example 2: Resume ya GitHub portfolio mein ise kaise highlight karein.
- 3 common mistakes batao jinse time waste hota hai aur unka quick fix.

[11:30 – 12:30] CONCLUSION & CALL TO ACTION
"Toh dosto, aaj humne dekha {topic} ka complete step-by-step process.
Agar aapko is video ka template/notes chahiye ya koi error aa raha hai, to niche comment mein likho — main reply karungi!
Next long-form video aap kis topic par chahte ho, ye bhi zaroor batana. Channel ko subscribe kar lo taaki practical tech guides miss na hon!"
"""

    return {
        "provider_used": "fallback",
        "topic": topic,
        "video_format": fmt,
        "seo_titles": seo_titles,
        "thumbnail_concept": {
            "headline_text": "3–4 BOLD WORDS (e.g., 'FREE FULL GUIDE')",
            "visual_layout": "Left side: your confident reaction/portrait; Right side: clean dark-mode screenshot or tool icon with arrow.",
            "colors": "High contrast dark background (#0F172A) with bright yellow (#FACC15) or cyan (#22D3EE) accent text.",
            "mobile_check": "Zoom out to 15% — text must still be readable in under 1 second.",
        },
        "opening_hook": (
            f"Agar aap student ya fresher ho, toh {topic} aapke next project aur resume ko next level par le ja sakta hai — "
            "aaj dekhte hain complete step-by-step live demo, bilkul free!"
        ),
        "video_structure": [
            "00:00–00:45 — High-retention Hook + show final result",
            "00:45–02:00 — Intro, problem statement & video roadmap",
            "02:00–05:00 — Core concept explained in simple Hinglish",
            "05:00–09:30 — Live step-by-step demo / walkthrough",
            "09:30–11:30 — Real-world examples + 3 mistakes to avoid",
            "11:30–12:30 — Summary, next steps & CTA",
        ],
        "full_script": full_script.strip(),
        "youtube_description": (
            f"Is complete Hinglish long-form guide mein hum step-by-step seekhenge: {topic}.\n\n"
            "Ye video specially students, freshers, aur aspiring developers ke liye banaya gaya hai "
            "jo bina paid tools ke real practical skills seekhna chahte hain.\n\n"
            "Chapters:\n"
            "00:00 Hook & Final Result\n"
            "00:45 Roadmap\n"
            "02:00 Core Concept\n"
            "05:00 Step-by-Step Demo\n"
            "09:30 Examples & Mistakes\n"
            "11:30 Conclusion & Next Steps\n\n"
            f"Reference trend inspiration (research only): {source_url}\n\n"
            "#AI #Python #TechHindi #Students #Freshers #LongForm"
        ),
        "keywords": [
            "hindi tech tutorial",
            "hinglish coding guide",
            "python project for freshers",
            "ai tools for students india",
            "step by step tutorial hindi",
            "free developer roadmap",
        ],
        "hashtags": ["#TechHindi", "#Hinglish", "#CodingForBeginners", "#AI", "#Freshers", "#Shiviverse"],
        "call_to_action": "Comment your biggest doubt or next topic request + subscribe for weekly deep-dive Hinglish guides.",
        "publishing_strategy": {
            "best_time_ist": "Estimate: 6:30 PM – 8:30 PM IST (adjust using YouTube Studio audience analytics)",
            "is_timing_estimate": True,
            "first_24h_checklist": [
                "Pin a question comment within 5 minutes of publishing.",
                "Add end-screen pointing to your most relevant existing long-form video.",
                "Reply thoughtfully to the first 10 comments to boost early engagement.",
            ],
        },
        "difficulty": best_idea.get("difficulty", "Beginner-to-Intermediate"),
        "estimated_effort": best_idea.get("estimated_effort", "4–6 hours total"),
    }


class ScriptGenerator:
    """Produces a complete 8–15 minute Hindi/Hinglish long-form content strategy."""

    def __init__(self, settings: Settings, brain: AIBrain) -> None:
        self.settings = settings
        self.brain = brain

    def generate_package(
        self,
        best_idea: dict[str, Any] | None,
        channel_analysis: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """Return a complete long-form production package for today's best idea."""
        if not best_idea:
            return None

        fallback = _build_fallback_package(best_idea, self.settings)
        if self.brain.active_provider == "fallback":
            return fallback

        niche = (channel_analysis or {}).get("detected_niche") or self.settings.channel_niche or "Tech, AI & Careers"
        prompt = f"""Create a COMPLETE, ORIGINAL YouTube LONG-FORM video content package (strictly {self.settings.target_script_min_minutes}–{self.settings.target_script_max_minutes} minutes, NO Shorts/Reels).

Channel Niche: {niche}
Target Audience: {self.settings.target_audience}
Language: {self.settings.content_language}
Target Region: {self.settings.target_region}
Selected Topic: {best_idea['topic']}
Format: {best_idea['suggested_format']}
Why It Matters: {best_idea['why_gaining_attention']}

Respond ONLY with valid JSON containing these exact keys:
{{
  "seo_titles": ["title 1", "title 2", "title 3"],
  "thumbnail_concept": {{
    "headline_text": "3-4 punchy words",
    "visual_layout": "clear visual design description",
    "colors": "specific high-contrast color palette",
    "mobile_check": "readability tip"
  }},
  "opening_hook": "powerful 5-10 second Hinglish hook",
  "video_structure": ["00:00-01:00 ...", "01:00-03:00 ...", "..."],
  "full_script": "Complete, natural, detailed Hindi/Hinglish spoken script for an {self.settings.target_script_min_minutes}-{self.settings.target_script_max_minutes} minute video including Hook, Introduction, Detailed Explanation, Real Examples, Mistakes to Avoid, and Conclusion with CTA. Do NOT invent statistics.",
  "youtube_description": "SEO-optimized description with chapter timestamps",
  "keywords": ["kw1", "kw2", "kw3", "kw4", "kw5", "kw6"],
  "hashtags": ["#tag1", "#tag2", "#tag3", "#tag4", "#tag5"],
  "call_to_action": "specific natural Hinglish CTA",
  "publishing_strategy": {{
    "best_time_ist": "Estimate: ...",
    "first_24h_checklist": ["step 1", "step 2", "step 3"]
  }}
}}"""

        raw_text, provider_used = self.brain.generate_text(
            prompt=prompt,
            system_instruction=_SYSTEM_PROMPT,
            temperature=0.7,
            max_output_tokens=6144,
        )
        parsed = _extract_json_block(raw_text or "")
        if not parsed:
            fallback["provider_used"] = "fallback"
            return fallback

        # Merge safely onto fallback keys so no required section is ever missing
        merged = {**fallback, "provider_used": provider_used}
        for key in (
            "seo_titles",
            "thumbnail_concept",
            "opening_hook",
            "video_structure",
            "full_script",
            "youtube_description",
            "keywords",
            "hashtags",
            "call_to_action",
        ):
            val = parsed.get(key)
            if val:
                merged[key] = val

        if isinstance(parsed.get("publishing_strategy"), dict):
            merged["publishing_strategy"] = {
                **fallback["publishing_strategy"],
                **parsed["publishing_strategy"],
                "is_timing_estimate": True,
            }
        return merged

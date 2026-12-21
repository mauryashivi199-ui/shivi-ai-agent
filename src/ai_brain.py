"""Provider-independent AI layer for SHIVI AI.

Supports:
- Google Gemini API free tier (REST, via requests — zero SDK bloat)
- Optional local Ollama server (http://localhost:11434)
- Safe deterministic fallback when no AI key / server is available

Never assumes a paid API is free, and never invents trending stats.
"""

from __future__ import annotations

import logging
import time
from typing import Any

import requests

from config.settings import Settings

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"


class AIBrainError(RuntimeError):
    """Raised when an AI provider call fails."""


class AIBrain:
    """Unified text-generation wrapper with automatic safe fallback."""

    def __init__(
        self,
        settings: Settings,
        session: requests.Session | None = None,
        logger: logging.Logger | None = None,
        max_retries: int = 2,
    ) -> None:
        self.settings = settings
        self.session = session or requests.Session()
        self.logger = logger or logging.getLogger("shivi_ai.brain")
        self.max_retries = max_retries

    @property
    def active_provider(self) -> str:
        """Return the provider that will actually be attempted."""
        if self.settings.ai_provider == "gemini" and self.settings.gemini_api_key:
            return "gemini"
        if self.settings.ai_provider == "ollama":
            return "ollama"
        return "fallback"

    def generate_text(
        self,
        prompt: str,
        system_instruction: str = "",
        temperature: float = 0.7,
        max_output_tokens: int = 4096,
    ) -> tuple[str | None, str]:
        """Generate text using the configured provider.

        Returns (generated_text_or_None, provider_used).
        If provider fails or is unconfigured, returns (None, "fallback") so
        callers can gracefully use a deterministic template without crashing.
        """
        provider = self.active_provider
        if provider == "fallback":
            self.logger.info("AI Brain running in deterministic fallback mode (no LLM configured).")
            return None, "fallback"

        try:
            if provider == "gemini":
                text = self._call_gemini(
                    prompt=prompt,
                    system_instruction=system_instruction,
                    temperature=temperature,
                    max_output_tokens=max_output_tokens,
                )
                return text, "gemini"
            if provider == "ollama":
                text = self._call_ollama(
                    prompt=prompt,
                    system_instruction=system_instruction,
                    temperature=temperature,
                )
                return text, "ollama"
        except AIBrainError as exc:
            self.logger.warning("AI provider '%s' failed, falling back to template: %s", provider, exc)

        return None, "fallback"

    def _call_gemini(
        self,
        prompt: str,
        system_instruction: str,
        temperature: float,
        max_output_tokens: int,
    ) -> str:
        model = self.settings.gemini_model
        url = f"{GEMINI_API_BASE}/{model}:generateContent"
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self.settings.gemini_api_key,
        }
        payload: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_output_tokens,
            },
        }
        if system_instruction:
            payload["systemInstruction"] = {"parts": [{"text": system_instruction}]}

        last_err: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                resp = self.session.post(url, headers=headers, json=payload, timeout=60)
            except requests.RequestException as exc:
                last_err = exc
                if attempt < self.max_retries:
                    time.sleep(1.5 * attempt)
                continue

            if resp.status_code == 200:
                data = resp.json()
                candidates = data.get("candidates") or []
                if not candidates:
                    raise AIBrainError("Gemini returned no candidates.")
                parts = candidates[0].get("content", {}).get("parts", [])
                text = "".join(str(p.get("text", "")) for p in parts).strip()
                if not text:
                    raise AIBrainError("Gemini returned empty text.")
                return text

            if resp.status_code in {429, 500, 502, 503, 504} and attempt < self.max_retries:
                time.sleep(2.0 * attempt)
                continue

            raise AIBrainError(f"Gemini HTTP {resp.status_code}: {resp.text[:300]}")

        raise AIBrainError(f"Gemini request failed after retries: {last_err}")

    def _call_ollama(self, prompt: str, system_instruction: str, temperature: float) -> str:
        url = f"{self.settings.ollama_base_url}/api/generate"
        full_prompt = f"{system_instruction}\n\n{prompt}".strip() if system_instruction else prompt
        payload = {
            "model": self.settings.ollama_model,
            "prompt": full_prompt,
            "stream": False,
            "options": {"temperature": temperature},
        }
        try:
            resp = self.session.post(url, json=payload, timeout=90)
        except requests.RequestException as exc:
            raise AIBrainError(f"Ollama unreachable at {url}: {exc}") from exc

        if resp.status_code != 200:
            raise AIBrainError(f"Ollama HTTP {resp.status_code}: {resp.text[:300]}")
        text = str(resp.json().get("response", "")).strip()
        if not text:
            raise AIBrainError("Ollama returned empty response.")
        return text

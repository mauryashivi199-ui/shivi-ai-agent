# SHIVI AI — Autonomous Long-Form YouTube Intelligence Agent

Personal **₹0-cost** Python AI agent for **Shivangi** (`@shiviverse-r6o`) that researches fast-growing **LONG-FORM** YouTube videos (last 48h, **no Shorts/Reels**), analyzes your channel niche and competitors, generates complete **8–15 minute Hindi/Hinglish scripts**, and emails a daily intelligence report every morning at **6:00 AM IST**.

## Build Status — All 6 Phases Complete!
- [x] **Phase 1**: Project structure, `.gitignore`, `.env.example`, `config/niches.json`, `config/settings.py`, logging, and config unit tests.
- [x] **Phase 2**: `memory_manager.py` (SQLite) + `youtube_research.py` + `channel_analyzer.py`.
- [x] **Phase 3**: `trend_detector.py` (long-form-only filter + multi-signal scoring) + `competitor_analyzer.py` + `content_idea_generator.py` (Top 3 long-video ideas + 1 best topic + production checklist).
- [x] **Phase 4**: `ai_brain.py` (Gemini free tier / optional Ollama / safe fallback) + `script_generator.py` (complete 8–15 min Hinglish script + 3 SEO titles + thumbnail + description + keywords/hashtags).
- [x] **Phase 5**: `email_reporter.py` (HTML + Gmail SMTP + honest failure alerts) + `scheduler.py` + `main.py` (duplicate-email guard & quota safety).
- [x] **Phase 6**: `.github/workflows/daily_report.yml` (`30 0 * * *` UTC = **06:00 AM IST**) + SQLite memory persistence + full test suite.

## Local Testing Commands
```powershell
cd shivi-ai
python -m unittest discover -s tests -v    # Run all unit tests
python -m src.main --dry-run               # Generate HTML preview in reports/
python -m src.main                         # Live run (requires keys in .env)
python -m src.scheduler                    # Local timed test runner
```

## GitHub Actions Deployment (`6:00 AM IST` Automated)
You have already added these 5 Repository Secrets in `mauryashivi199-ui/shivi-ai-agent`:
- `YOUTUBE_API_KEY`
- `GEMINI_API_KEY`
- `GMAIL_ADDRESS`
- `GMAIL_APP_PASSWORD`
- `OWNER_EMAIL`

Once pushed to GitHub:
1. Open your repo → **Actions** tab → **SHIVI AI Daily Long-Form Report (6:00 AM IST)**.
2. Click **Run workflow** once to test immediately and verify the email arrives in Gmail.
3. After that, it runs automatically every morning around **6:00 AM IST** (`30 0 * * *` UTC).

> **Note on free tiers & limits:**
> - **YouTube Data API v3**: 10,000 units/day free; SHIVI AI caps itself at 2,500 units/day soft budget (typical run uses ~500–600 units).
> - **GitHub Actions**: Unlimited minutes on public repos, 2,000 min/month free on private repos (~60 min/month used). Cron jobs may occasionally start 5–20 minutes after 00:30 UTC on busy hours.
> - **Security**: `.env` is strictly gitignored and never pushed to GitHub.

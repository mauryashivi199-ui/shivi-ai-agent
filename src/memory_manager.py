"""SQLite memory manager for SHIVI AI.

Persists researched videos, historical snapshots, channel baselines,
covered topics, past recommendations (with user feedback), daily run guards,
and daily YouTube API quota accounting.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class MemoryManager:
    """Lightweight SQLite persistence layer for SHIVI AI."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """Yield a SQLite connection that always commits/rolls back and closes cleanly."""
        conn = sqlite3.connect(self.db_path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def initialize(self) -> None:
        """Create database tables and indexes if they do not exist."""
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS channels (
                    channel_id TEXT PRIMARY KEY,
                    handle TEXT,
                    title TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    subscriber_count INTEGER,
                    video_count INTEGER,
                    view_count INTEGER,
                    uploads_playlist_id TEXT,
                    is_owner INTEGER NOT NULL DEFAULT 0,
                    detected_niche TEXT DEFAULT '',
                    baseline_json TEXT DEFAULT '{}',
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS videos (
                    video_id TEXT PRIMARY KEY,
                    channel_id TEXT NOT NULL,
                    channel_title TEXT NOT NULL,
                    title TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    tags_json TEXT DEFAULT '[]',
                    published_at TEXT NOT NULL,
                    duration_seconds INTEGER,
                    view_count INTEGER,
                    like_count INTEGER,
                    comment_count INTEGER,
                    views_per_hour REAL,
                    engagement_rate REAL,
                    is_short INTEGER,
                    url TEXT NOT NULL,
                    source TEXT NOT NULL DEFAULT 'research',
                    query_used TEXT DEFAULT '',
                    fetched_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS video_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    video_id TEXT NOT NULL,
                    view_count INTEGER,
                    like_count INTEGER,
                    comment_count INTEGER,
                    captured_at TEXT NOT NULL,
                    FOREIGN KEY (video_id) REFERENCES videos(video_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS covered_topics (
                    topic_key TEXT PRIMARY KEY,
                    label TEXT NOT NULL,
                    video_id TEXT,
                    source TEXT NOT NULL DEFAULT 'owner_channel',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS recommendations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_date TEXT NOT NULL,
                    video_id TEXT,
                    topic_key TEXT NOT NULL,
                    topic TEXT NOT NULL,
                    suggested_title TEXT DEFAULT '',
                    video_format TEXT DEFAULT '',
                    category TEXT DEFAULT 'idea',
                    status TEXT NOT NULL DEFAULT 'recommended',
                    reason TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS daily_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_date TEXT NOT NULL UNIQUE,
                    status TEXT NOT NULL,
                    email_sent INTEGER NOT NULL DEFAULT 0,
                    quota_used INTEGER NOT NULL DEFAULT 0,
                    error_summary TEXT DEFAULT '',
                    started_at TEXT NOT NULL,
                    finished_at TEXT
                );

                CREATE TABLE IF NOT EXISTS quota_usage (
                    run_date TEXT PRIMARY KEY,
                    units_used INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_videos_published_at ON videos(published_at);
                CREATE INDEX IF NOT EXISTS idx_videos_channel_id ON videos(channel_id);
                CREATE INDEX IF NOT EXISTS idx_recommendations_topic_key ON recommendations(topic_key);
                CREATE INDEX IF NOT EXISTS idx_recommendations_run_date ON recommendations(run_date);
                CREATE INDEX IF NOT EXISTS idx_snapshots_video_id ON video_snapshots(video_id);
                """
            )

    # --- Quota Accounting ---

    def get_quota_used(self, run_date: str) -> int:
        """Return YouTube API quota units already consumed on run_date."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT units_used FROM quota_usage WHERE run_date = ?",
                (run_date,),
            ).fetchone()
        return int(row["units_used"]) if row else 0

    def add_quota_usage(self, run_date: str, units: int) -> int:
        """Increment daily quota usage and return the updated total."""
        if units < 0:
            raise ValueError("Quota units cannot be negative.")
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO quota_usage (run_date, units_used, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(run_date) DO UPDATE SET
                    units_used = units_used + excluded.units_used,
                    updated_at = excluded.updated_at
                """,
                (run_date, units, now),
            )
            row = conn.execute(
                "SELECT units_used FROM quota_usage WHERE run_date = ?",
                (run_date,),
            ).fetchone()
        return int(row["units_used"])

    # --- Daily Run & Duplicate Email Guard ---

    def has_email_sent_for_date(self, run_date: str) -> bool:
        """Return True if a report email was already sent for run_date."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT email_sent FROM daily_runs WHERE run_date = ?",
                (run_date,),
            ).fetchone()
        return bool(row and row["email_sent"] == 1)

    def start_daily_run(self, run_date: str) -> None:
        """Record or reset the start of a run for run_date."""
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO daily_runs (run_date, status, email_sent, quota_used, error_summary, started_at, finished_at)
                VALUES (?, 'running', 0, 0, '', ?, NULL)
                ON CONFLICT(run_date) DO UPDATE SET
                    status = 'running',
                    error_summary = '',
                    started_at = excluded.started_at,
                    finished_at = NULL
                """,
                (run_date, now),
            )

    def finish_daily_run(
        self,
        run_date: str,
        status: str,
        email_sent: bool = False,
        quota_used: int = 0,
        error_summary: str = "",
    ) -> None:
        """Finalize run status and prevent duplicate sends once email_sent is True."""
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO daily_runs (run_date, status, email_sent, quota_used, error_summary, started_at, finished_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_date) DO UPDATE SET
                    status = excluded.status,
                    email_sent = CASE WHEN daily_runs.email_sent = 1 THEN 1 ELSE excluded.email_sent END,
                    quota_used = excluded.quota_used,
                    error_summary = excluded.error_summary,
                    finished_at = excluded.finished_at
                """,
                (run_date, status, int(email_sent), quota_used, error_summary, now, now),
            )

    def get_daily_run(self, run_date: str) -> dict[str, Any] | None:
        """Fetch daily run metadata for run_date."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM daily_runs WHERE run_date = ?",
                (run_date,),
            ).fetchone()
        return dict(row) if row else None

    # --- Channels ---

    def upsert_channel(
        self,
        channel: dict[str, Any],
        is_owner: bool = False,
        detected_niche: str = "",
        baseline: dict[str, Any] | None = None,
    ) -> None:
        """Insert or update a YouTube channel record."""
        now = utc_now_iso()
        baseline_json = json.dumps(baseline or {}, ensure_ascii=False)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO channels (
                    channel_id, handle, title, description,
                    subscriber_count, video_count, view_count,
                    uploads_playlist_id, is_owner, detected_niche,
                    baseline_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(channel_id) DO UPDATE SET
                    handle = excluded.handle,
                    title = excluded.title,
                    description = excluded.description,
                    subscriber_count = excluded.subscriber_count,
                    video_count = excluded.video_count,
                    view_count = excluded.view_count,
                    uploads_playlist_id = COALESCE(excluded.uploads_playlist_id, channels.uploads_playlist_id),
                    is_owner = CASE WHEN excluded.is_owner = 1 THEN 1 ELSE channels.is_owner END,
                    detected_niche = CASE WHEN excluded.detected_niche != '' THEN excluded.detected_niche ELSE channels.detected_niche END,
                    baseline_json = CASE WHEN excluded.baseline_json != '{}' THEN excluded.baseline_json ELSE channels.baseline_json END,
                    updated_at = excluded.updated_at
                """,
                (
                    channel["channel_id"],
                    channel.get("handle", ""),
                    channel.get("title", ""),
                    channel.get("description", ""),
                    channel.get("subscriber_count"),
                    channel.get("video_count"),
                    channel.get("view_count"),
                    channel.get("uploads_playlist_id"),
                    int(is_owner),
                    detected_niche,
                    baseline_json,
                    now,
                ),
            )

    def get_owner_channel(self) -> dict[str, Any] | None:
        """Return the stored owner channel profile, if analyzed."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM channels WHERE is_owner = 1 ORDER BY updated_at DESC LIMIT 1"
            ).fetchone()
        if not row:
            return None
        data = dict(row)
        data["baseline"] = json.loads(data.get("baseline_json") or "{}")
        return data

    def get_channel(self, channel_id: str) -> dict[str, Any] | None:
        """Fetch a single stored channel by channel_id."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM channels WHERE channel_id = ?",
                (channel_id,),
            ).fetchone()
        if not row:
            return None
        data = dict(row)
        data["baseline"] = json.loads(data.get("baseline_json") or "{}")
        return data

    # --- Videos & Snapshots ---

    def upsert_videos(
        self,
        videos: list[dict[str, Any]],
        source: str = "research",
        query_used: str = "",
        record_snapshot: bool = True,
    ) -> int:
        """Insert or update video records and optionally append metric snapshots."""
        if not videos:
            return 0
        now = utc_now_iso()
        with self._connect() as conn:
            for video in videos:
                tags_json = json.dumps(video.get("tags") or [], ensure_ascii=False)
                is_short_val = None if video.get("is_short") is None else int(bool(video["is_short"]))
                conn.execute(
                    """
                    INSERT INTO videos (
                        video_id, channel_id, channel_title, title, description,
                        tags_json, published_at, duration_seconds,
                        view_count, like_count, comment_count,
                        views_per_hour, engagement_rate, is_short,
                        url, source, query_used, fetched_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(video_id) DO UPDATE SET
                        channel_title = excluded.channel_title,
                        title = excluded.title,
                        description = excluded.description,
                        tags_json = excluded.tags_json,
                        duration_seconds = COALESCE(excluded.duration_seconds, videos.duration_seconds),
                        view_count = excluded.view_count,
                        like_count = excluded.like_count,
                        comment_count = excluded.comment_count,
                        views_per_hour = excluded.views_per_hour,
                        engagement_rate = excluded.engagement_rate,
                        is_short = COALESCE(excluded.is_short, videos.is_short),
                        url = excluded.url,
                        fetched_at = excluded.fetched_at
                    """,
                    (
                        video["video_id"],
                        video["channel_id"],
                        video.get("channel_title", ""),
                        video.get("title", ""),
                        video.get("description", ""),
                        tags_json,
                        video["published_at"],
                        video.get("duration_seconds"),
                        video.get("view_count"),
                        video.get("like_count"),
                        video.get("comment_count"),
                        video.get("views_per_hour"),
                        video.get("engagement_rate"),
                        is_short_val,
                        video.get("url", f"https://www.youtube.com/watch?v={video['video_id']}"),
                        source,
                        query_used or video.get("query_used", ""),
                        now,
                    ),
                )
                if record_snapshot:
                    conn.execute(
                        """
                        INSERT INTO video_snapshots (video_id, view_count, like_count, comment_count, captured_at)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (
                            video["video_id"],
                            video.get("view_count"),
                            video.get("like_count"),
                            video.get("comment_count"),
                            now,
                        ),
                    )
        return len(videos)

    def get_video_snapshots(self, video_id: str) -> list[dict[str, Any]]:
        """Return historical metric snapshots for a video ordered oldest-first."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT view_count, like_count, comment_count, captured_at
                FROM video_snapshots
                WHERE video_id = ?
                ORDER BY captured_at ASC, id ASC
                """,
                (video_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def get_recent_videos(self, source: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        """Fetch recently stored videos with parsed tags."""
        query = "SELECT * FROM videos"
        params: list[Any] = []
        if source:
            query += " WHERE source = ?"
            params.append(source)
        query += " ORDER BY published_at DESC LIMIT ?"
        params.append(limit)
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        results: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["tags"] = json.loads(item.get("tags_json") or "[]")
            item["is_short"] = None if item["is_short"] is None else bool(item["is_short"])
            results.append(item)
        return results

    # --- Covered Topics & Recommendations ---

    @staticmethod
    def normalize_topic_key(text: str) -> str:
        """Normalize a topic phrase into a stable deduplication key."""
        cleaned = "".join(ch.lower() if ch.isalnum() or ch.isspace() else " " for ch in text)
        return " ".join(cleaned.split())[:120]

    def add_covered_topics(
        self,
        topics: list[tuple[str, str | None]],
        source: str = "owner_channel",
    ) -> int:
        """Store topics already covered on the owner's channel."""
        if not topics:
            return 0
        now = utc_now_iso()
        added = 0
        with self._connect() as conn:
            for label, video_id in topics:
                key = self.normalize_topic_key(label)
                if not key:
                    continue
                cursor = conn.execute(
                    """
                    INSERT OR IGNORE INTO covered_topics (topic_key, label, video_id, source, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (key, label.strip(), video_id, source, now),
                )
                added += cursor.rowcount
        return added

    def get_covered_topic_keys(self) -> set[str]:
        """Return normalized keys of topics already covered on the channel."""
        with self._connect() as conn:
            rows = conn.execute("SELECT topic_key FROM covered_topics").fetchall()
        return {row["topic_key"] for row in rows}

    def save_recommendation(
        self,
        run_date: str,
        topic: str,
        category: str = "idea",
        video_id: str | None = None,
        suggested_title: str = "",
        video_format: str = "",
        reason: str = "",
        status: str = "recommended",
    ) -> int:
        """Persist a recommendation so future runs avoid repeating it."""
        now = utc_now_iso()
        topic_key = self.normalize_topic_key(topic)
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO recommendations (
                    run_date, video_id, topic_key, topic, suggested_title,
                    video_format, category, status, reason, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_date,
                    video_id,
                    topic_key,
                    topic.strip(),
                    suggested_title.strip(),
                    video_format.strip(),
                    category,
                    status,
                    reason.strip(),
                    now,
                ),
            )
            return int(cursor.lastrowid)

    def update_recommendation_status(self, recommendation_id: int, status: str) -> None:
        """Record owner feedback on a recommendation (selected, rejected, published)."""
        allowed = {"recommended", "selected", "rejected", "published"}
        if status not in allowed:
            raise ValueError(f"Invalid status {status!r}. Allowed: {sorted(allowed)}")
        with self._connect() as conn:
            conn.execute(
                "UPDATE recommendations SET status = ? WHERE id = ?",
                (status, recommendation_id),
            )

    def get_recent_recommendation_keys(self, days: int = 14) -> set[str]:
        """Return topic keys recommended within the last N days."""
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT DISTINCT topic_key FROM recommendations WHERE created_at >= ?",
                (cutoff,),
            ).fetchall()
        return {row["topic_key"] for row in rows}

    def get_feedback_topic_keys(self, status: str) -> set[str]:
        """Return topic keys matching a feedback status (e.g. 'selected' or 'rejected')."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT DISTINCT topic_key FROM recommendations WHERE status = ?",
                (status,),
            ).fetchall()
        return {row["topic_key"] for row in rows}

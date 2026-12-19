"""
Job history and characters stored in SQLite: a whole database in a single file (data/zuri.db).

SQLite ships with Python, needs no server and costs nothing, which makes it
perfect here. Trade-off: on a free Hugging Face Space the disk is wiped on
restart, so history is temporary there.
"""

import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id              TEXT PRIMARY KEY,
    status          TEXT NOT NULL,          -- queued | running | done | failed
    kind            TEXT NOT NULL DEFAULT 'video', -- video | image (an image edit)
    prompt          TEXT NOT NULL,
    provider        TEXT NOT NULL,
    image_filename  TEXT NOT NULL,
    video_filename  TEXT,
    edited_filename TEXT,                   -- the result of an image edit
    duration_seconds REAL NOT NULL DEFAULT 2.0,
    seed            INTEGER,                -- requested seed, then the seed actually used
    quality         TEXT,                   -- provider quality id (e.g. draft/best), if any
    progress        INTEGER,                -- 0-100 while running, if the provider reports it
    cost_usd        REAL,                   -- what the video cost, for paid providers
    error_code      TEXT,                   -- quota_exceeded | content_blocked | provider_error | internal_error
    error_message   TEXT,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_jobs_created_at ON jobs (created_at DESC);

-- See characters.py.
CREATE TABLE IF NOT EXISTS characters (
    id              TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    kind            TEXT NOT NULL,          -- original | person
    trigger_word    TEXT NOT NULL UNIQUE,   -- calls the character in prompts once it's trained
    consent         INTEGER NOT NULL DEFAULT 0, -- 1 = "this is me, or an adult who agreed"
    main_photo_id   TEXT,                   -- empty = the first photo
    created_at      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS character_photos (
    id              TEXT PRIMARY KEY,
    character_id    TEXT NOT NULL,
    filename        TEXT NOT NULL,
    shot            TEXT NOT NULL,          -- a shot id from characters.py
    note            TEXT NOT NULL DEFAULT '', -- clothes, place, light: goes into the caption
    width           INTEGER NOT NULL,
    height          INTEGER NOT NULL,
    created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_character_photos ON character_photos (character_id, created_at);
"""

# Columns added after the first release. A database created by an older version
# won't have them, so init_db() adds whichever are missing (a tiny "migration").
ADDED_COLUMNS = {
    "duration_seconds": "REAL NOT NULL DEFAULT 2.0",
    "seed": "INTEGER",
    "quality": "TEXT",
    "progress": "INTEGER",
    "cost_usd": "REAL",
    "kind": "TEXT NOT NULL DEFAULT 'video'",
    "edited_filename": "TEXT",
    "title": "TEXT",  # optional name the user gives a job in History
    "starred": "INTEGER NOT NULL DEFAULT 0",  # 1 = starred
    # When the user deleted it. The row stays (without its files) so spending totals stay right.
    "deleted_at": "TEXT",
    # Made from another job's result: upscale | smooth | extend, and which job it came from.
    # Also "replace" (Replace character), which has no parent: it's made from a scene video.
    "action": "TEXT",
    "parent_id": "TEXT",
    # Replace character: the scene clip (in uploads/) and swap | motion. image_filename is the character photo.
    "scene_filename": "TEXT",
    "replace_mode": "TEXT",
    # Reference to Video: the character photos it used (a JSON list of files in uploads/).
    "ref_filenames": "TEXT",
    "aspect": "TEXT",  # portrait (9:16) | portrait_3_4 | square | landscape (16:9)
}


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def connect(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Open a short-lived connection. Commits on success, rolls back on error."""
    conn = sqlite3.connect(db_path or settings.db_path)
    conn.row_factory = sqlite3.Row  # lets us read columns by name: row["status"]
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        conn.executescript(SCHEMA)
        existing = {row["name"] for row in conn.execute("PRAGMA table_info(jobs)")}
        for column, definition in ADDED_COLUMNS.items():
            if column not in existing:
                conn.execute(f"ALTER TABLE jobs ADD COLUMN {column} {definition}")
        # Jobs that were in progress when the server stopped will never finish.
        conn.execute(
            "UPDATE jobs SET status = 'failed', error_code = 'internal_error', "
            "error_message = 'The server restarted before this job finished. Please try again.', "
            "updated_at = ? WHERE status IN ('queued', 'running')",
            (now(),),
        )


def create_job(
    prompt: str,
    provider: str,
    image_filename: str,
    duration_seconds: float,
    seed: int | None = None,
    quality: str | None = None,
    job_id: str | None = None,
    kind: str = "video",
    action: str | None = None,
    parent_id: str | None = None,
    scene_filename: str | None = None,
    replace_mode: str | None = None,
    ref_filenames: str | None = None,
    aspect: str | None = None,
) -> dict[str, Any]:
    job_id = job_id or uuid.uuid4().hex
    created = now()
    with connect() as conn:
        conn.execute(
            "INSERT INTO jobs (id, status, kind, prompt, provider, image_filename, duration_seconds, seed, quality, "
            "action, parent_id, scene_filename, replace_mode, ref_filenames, aspect, created_at, updated_at) "
            "VALUES (?, 'queued', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                job_id, kind, prompt, provider, image_filename, duration_seconds, seed, quality,
                action, parent_id, scene_filename, replace_mode, ref_filenames, aspect, created, created,
            ),
        )
    return get_job(job_id)  # type: ignore[return-value]


def update_job(job_id: str, **fields: Any) -> None:
    # Only allow known columns, so a typo can't turn into bad SQL.
    allowed = {
        "status", "video_filename", "edited_filename", "error_code", "error_message", "seed", "progress", "cost_usd",
        "title", "starred", "deleted_at", "duration_seconds",
    }
    unknown = set(fields) - allowed
    if unknown:
        raise ValueError(f"Unknown job fields: {unknown}")
    fields["updated_at"] = now()
    assignments = ", ".join(f"{name} = ?" for name in fields)
    with connect() as conn:
        conn.execute(f"UPDATE jobs SET {assignments} WHERE id = ?", (*fields.values(), job_id))


def get_job(job_id: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return dict(row) if row else None


def list_jobs(
    limit: int = 50,
    kind: str | None = None,
    starred: bool | None = None,
    search: str | None = None,
    before: str | None = None,
) -> list[dict[str, Any]]:
    """History, newest first, without deleted jobs. `before` (a created_at) fetches the next page."""
    where = ["deleted_at IS NULL"]
    params: list[Any] = []
    if kind:
        where.append("kind = ?")
        params.append(kind)
    if starred is not None:
        where.append("starred = ?")
        params.append(1 if starred else 0)
    if search:
        # Match the prompt or the title, ignoring case. Escape LIKE's wildcards so "50%" finds "50%".
        pattern = "%" + search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where.append("(prompt LIKE ? ESCAPE '\\' OR COALESCE(title, '') LIKE ? ESCAPE '\\')")
        params += [pattern, pattern]
    if before:
        where.append("created_at < ?")
        params.append(before)
    sql = f"SELECT * FROM jobs WHERE {' AND '.join(where)} ORDER BY created_at DESC LIMIT ?"
    with connect() as conn:
        rows = conn.execute(sql, (*params, limit)).fetchall()
    return [dict(row) for row in rows]


def mark_deleted(job_id: str) -> None:
    update_job(job_id, deleted_at=now())

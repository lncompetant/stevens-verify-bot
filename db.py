"""SQLite storage for everything the C++ CSV doesn't own: settings, warnings, events, etc."""
from __future__ import annotations

import sqlite3
import time

import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    guild_id INTEGER NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL,
    PRIMARY KEY (guild_id, key)
);
CREATE TABLE IF NOT EXISTS warnings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, mod_id INTEGER NOT NULL,
    reason TEXT NOT NULL, created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_warnings_user ON warnings (guild_id, user_id);
CREATE TABLE IF NOT EXISTS banned_emails (
    guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, email TEXT NOT NULL, banned_at INTEGER NOT NULL,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS revoked (
    guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL, channel_id INTEGER NOT NULL, message_id INTEGER NOT NULL DEFAULT 0,
    title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', starts_at INTEGER NOT NULL,
    created_by INTEGER NOT NULL, reminded INTEGER NOT NULL DEFAULT 0, cancelled INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS rsvps (
    event_id INTEGER NOT NULL, user_id INTEGER NOT NULL, status TEXT NOT NULL,
    PRIMARY KEY (event_id, user_id)
);
CREATE TABLE IF NOT EXISTS role_menus (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL, channel_id INTEGER NOT NULL, message_id INTEGER NOT NULL DEFAULT 0,
    title TEXT NOT NULL, role_ids TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS announcements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL, channel_id INTEGER NOT NULL, content TEXT NOT NULL,
    role_id INTEGER, send_at INTEGER NOT NULL, sent INTEGER NOT NULL DEFAULT 0, created_by INTEGER NOT NULL
);
"""

# The bot runs on one event loop thread and these queries are tiny, so plain sqlite3 is fine.
_conn = sqlite3.connect(config.DB_PATH)
_conn.row_factory = sqlite3.Row
_conn.executescript(SCHEMA)
_conn.commit()


def _exec(sql: str, params: tuple = ()) -> sqlite3.Cursor:
    cur = _conn.execute(sql, params)
    _conn.commit()
    return cur


def _all(sql: str, params: tuple = ()) -> list[sqlite3.Row]:
    return _conn.execute(sql, params).fetchall()


def _one(sql: str, params: tuple = ()) -> sqlite3.Row | None:
    return _conn.execute(sql, params).fetchone()


# ---------- settings ----------
def get_setting(guild_id: int, key: str, default: str | None = None) -> str | None:
    row = _one("SELECT value FROM settings WHERE guild_id=? AND key=?", (guild_id, key))
    return row["value"] if row else default


def set_setting(guild_id: int, key: str, value) -> None:
    _exec(
        "INSERT INTO settings (guild_id, key, value) VALUES (?, ?, ?) "
        "ON CONFLICT (guild_id, key) DO UPDATE SET value=excluded.value",
        (guild_id, key, str(value)),
    )


def delete_setting(guild_id: int, key: str) -> None:
    _exec("DELETE FROM settings WHERE guild_id=? AND key=?", (guild_id, key))


# ---------- warnings ----------
def add_warning(guild_id: int, user_id: int, mod_id: int, reason: str) -> int:
    cur = _exec(
        "INSERT INTO warnings (guild_id, user_id, mod_id, reason, created_at) VALUES (?, ?, ?, ?, ?)",
        (guild_id, user_id, mod_id, reason, int(time.time())),
    )
    return cur.lastrowid


def get_warnings(guild_id: int, user_id: int, limit: int = 10) -> list[sqlite3.Row]:
    return _all(
        "SELECT * FROM warnings WHERE guild_id=? AND user_id=? ORDER BY id DESC LIMIT ?",
        (guild_id, user_id, limit),
    )


def count_warnings(guild_id: int, user_id: int) -> int:
    return _one("SELECT COUNT(*) AS n FROM warnings WHERE guild_id=? AND user_id=?", (guild_id, user_id))["n"]


def count_warnings_since(guild_id: int, since: int) -> int:
    return _one("SELECT COUNT(*) AS n FROM warnings WHERE guild_id=? AND created_at>=?", (guild_id, since))["n"]


def delete_warning(guild_id: int, warning_id: int) -> bool:
    return _exec("DELETE FROM warnings WHERE guild_id=? AND id=?", (guild_id, warning_id)).rowcount > 0


def clear_warnings(guild_id: int, user_id: int) -> int:
    return _exec("DELETE FROM warnings WHERE guild_id=? AND user_id=?", (guild_id, user_id)).rowcount


# ---------- ban-evasion: emails of banned members ----------
def add_banned_email(guild_id: int, user_id: int, email: str) -> None:
    _exec(
        "INSERT OR REPLACE INTO banned_emails (guild_id, user_id, email, banned_at) VALUES (?, ?, ?, ?)",
        (guild_id, user_id, email.lower(), int(time.time())),
    )


def is_email_banned(guild_id: int, email: str) -> bool:
    return _one("SELECT 1 FROM banned_emails WHERE guild_id=? AND email=?", (guild_id, email.lower())) is not None


def remove_banned_email(guild_id: int, user_id: int) -> None:
    _exec("DELETE FROM banned_emails WHERE guild_id=? AND user_id=?", (guild_id, user_id))


# ---------- revoked verification (must redo the email flow in that server) ----------
def add_revoked(guild_id: int, user_id: int) -> None:
    _exec("INSERT OR IGNORE INTO revoked (guild_id, user_id) VALUES (?, ?)", (guild_id, user_id))


def is_revoked(guild_id: int, user_id: int) -> bool:
    return _one("SELECT 1 FROM revoked WHERE guild_id=? AND user_id=?", (guild_id, user_id)) is not None


def clear_revoked(guild_id: int, user_id: int) -> None:
    _exec("DELETE FROM revoked WHERE guild_id=? AND user_id=?", (guild_id, user_id))


# ---------- events ----------
def create_event(guild_id: int, channel_id: int, title: str, description: str, starts_at: int, created_by: int) -> int:
    cur = _exec(
        "INSERT INTO events (guild_id, channel_id, title, description, starts_at, created_by) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (guild_id, channel_id, title, description, starts_at, created_by),
    )
    return cur.lastrowid


def set_event_message(event_id: int, message_id: int) -> None:
    _exec("UPDATE events SET message_id=? WHERE id=?", (message_id, event_id))


def get_event(event_id: int) -> sqlite3.Row | None:
    return _one("SELECT * FROM events WHERE id=?", (event_id,))


def upcoming_events(guild_id: int, limit: int = 10) -> list[sqlite3.Row]:
    return _all(
        "SELECT * FROM events WHERE guild_id=? AND cancelled=0 AND starts_at>=? ORDER BY starts_at LIMIT ?",
        (guild_id, int(time.time()), limit),
    )


def count_upcoming_events(guild_id: int) -> int:
    return _one(
        "SELECT COUNT(*) AS n FROM events WHERE guild_id=? AND cancelled=0 AND starts_at>=?",
        (guild_id, int(time.time())),
    )["n"]


def cancel_event(event_id: int) -> None:
    _exec("UPDATE events SET cancelled=1 WHERE id=?", (event_id,))


def events_due_reminder(now: int, horizon_seconds: int = 3600) -> list[sqlite3.Row]:
    return _all(
        "SELECT * FROM events WHERE cancelled=0 AND reminded=0 AND starts_at>? AND starts_at<=?",
        (now, now + horizon_seconds),
    )


def mark_reminded(event_id: int) -> None:
    _exec("UPDATE events SET reminded=1 WHERE id=?", (event_id,))


def get_rsvp(event_id: int, user_id: int) -> str | None:
    row = _one("SELECT status FROM rsvps WHERE event_id=? AND user_id=?", (event_id, user_id))
    return row["status"] if row else None


def set_rsvp(event_id: int, user_id: int, status: str) -> None:
    _exec("INSERT OR REPLACE INTO rsvps (event_id, user_id, status) VALUES (?, ?, ?)", (event_id, user_id, status))


def remove_rsvp(event_id: int, user_id: int) -> None:
    _exec("DELETE FROM rsvps WHERE event_id=? AND user_id=?", (event_id, user_id))


def rsvp_counts(event_id: int) -> dict[str, int]:
    counts = {"going": 0, "maybe": 0, "no": 0}
    for row in _all("SELECT status, COUNT(*) AS n FROM rsvps WHERE event_id=? GROUP BY status", (event_id,)):
        counts[row["status"]] = row["n"]
    return counts


def rsvp_list(event_id: int) -> list[sqlite3.Row]:
    return _all("SELECT user_id, status FROM rsvps WHERE event_id=? ORDER BY status, user_id", (event_id,))


# ---------- role menus ----------
def create_role_menu(guild_id: int, channel_id: int, title: str, role_ids: list[int]) -> int:
    cur = _exec(
        "INSERT INTO role_menus (guild_id, channel_id, title, role_ids) VALUES (?, ?, ?, ?)",
        (guild_id, channel_id, title, ",".join(str(r) for r in role_ids)),
    )
    return cur.lastrowid


def set_role_menu_message(menu_id: int, message_id: int) -> None:
    _exec("UPDATE role_menus SET message_id=? WHERE id=?", (message_id, menu_id))


def get_role_menu(menu_id: int) -> list[int]:
    row = _one("SELECT role_ids FROM role_menus WHERE id=?", (menu_id,))
    return [int(x) for x in row["role_ids"].split(",") if x] if row else []


# ---------- scheduled announcements ----------
def add_announcement(guild_id: int, channel_id: int, content: str, role_id: int | None, send_at: int, created_by: int) -> int:
    cur = _exec(
        "INSERT INTO announcements (guild_id, channel_id, content, role_id, send_at, created_by) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (guild_id, channel_id, content, role_id, send_at, created_by),
    )
    return cur.lastrowid


def list_announcements(guild_id: int) -> list[sqlite3.Row]:
    return _all("SELECT * FROM announcements WHERE guild_id=? AND sent=0 ORDER BY send_at LIMIT 20", (guild_id,))


def cancel_announcement(guild_id: int, announcement_id: int) -> bool:
    return _exec(
        "DELETE FROM announcements WHERE guild_id=? AND id=? AND sent=0", (guild_id, announcement_id)
    ).rowcount > 0


def due_announcements(now: int) -> list[sqlite3.Row]:
    return _all("SELECT * FROM announcements WHERE sent=0 AND send_at<=? ORDER BY send_at", (now,))


def mark_announcement_sent(announcement_id: int) -> None:
    _exec("UPDATE announcements SET sent=1 WHERE id=?", (announcement_id,))

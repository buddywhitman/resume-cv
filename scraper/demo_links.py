"""Read-only links that open the hiring-intelligence workspace without sign-in (beta only).

For showing the product to someone who has no account: us, or a prospect. A link carries what it
may show (one audience or all of them), the view it opens on (a `#intel/...` fragment with filters)
and, for a prepared demo, workspace settings such as a portfolio. Only the token's hash is stored.

WHAT IT CANNOT DO
-----------------
The visitor stays anonymous, so every write route already refuses them (`refuse_anonymous_write`):
no saved settings, memos, briefs, coverage requests or keys. Export is off. It never widens what
the public data shows. Links work only where APP_CHANNEL=beta, which holds no accounts.

    python scripts/maintenance/demo_link.py --label "Example University" --audience universities
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets

import organizations as orgs

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS demo_links (
    token_hash     TEXT PRIMARY KEY,
    label          TEXT NOT NULL,
    audience       TEXT,                       -- NULL: every workspace
    start_hash     TEXT NOT NULL DEFAULT '',
    settings       JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at     TIMESTAMPTZ NOT NULL,
    opened         INTEGER NOT NULL DEFAULT 0,
    last_opened_at TIMESTAMPTZ
);
"""

COOKIE = "demo_key"
TOKEN_PATH = re.compile(r"/demo/([A-Za-z0-9_-]{20,80})/?")     # longer than any page under /demo
MAX_DAYS = 90


def enabled() -> bool:
    return os.getenv("APP_CHANNEL", "") == "beta"


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create(conn, label: str, audience: str | None = None, start_hash: str = "", settings: dict | None = None,
           days: int = 30) -> str:
    """Store a link and return its token (shown once)."""
    audience = None if audience in (None, "", "all") else audience
    if audience and audience not in orgs.AUDIENCE_PERSONA:
        raise ValueError(f"audience must be one of {', '.join(orgs.AUDIENCE_PERSONA)} or all.")
    if start_hash and not start_hash.startswith("#intel/"):
        raise ValueError("The start view must begin with #intel/.")
    if not label.strip():
        raise ValueError("A label is required: the page shows who it was prepared for.")
    token = secrets.token_urlsafe(24)
    with conn.cursor() as cur:
        cur.execute(SCHEMA_SQL)
        cur.execute("INSERT INTO demo_links (token_hash, label, audience, start_hash, settings, expires_at) "
                    "VALUES (%s, %s, %s, %s, %s, NOW() + make_interval(days => %s))",
                    (_hash(token), label.strip()[:120], audience, start_hash[:2000], json.dumps(settings or {}),
                     max(1, min(int(days), MAX_DAYS))))
    conn.commit()
    return token


def lookup(conn, token: str, opening: bool = False) -> dict | None:
    """The live link for this token, or None. `opening` counts a visit."""
    if not enabled() or not token or len(token) > 200:
        return None
    sql = ("UPDATE demo_links SET opened = opened + 1, last_opened_at = NOW() "
           "WHERE token_hash = %s AND expires_at > NOW() RETURNING label, audience, start_hash, settings, token_hash"
           if opening else
           "SELECT label, audience, start_hash, settings, token_hash FROM demo_links "
           "WHERE token_hash = %s AND expires_at > NOW()")
    try:
        with conn.cursor() as cur:
            cur.execute(sql, (_hash(token),))
            row = cur.fetchone()
        conn.commit()
    except Exception:
        conn.rollback()
        return None
    if not row:
        return None
    return {"label": row[0], "audience": row[1], "start_hash": row[2], "settings": row[3] or {}, "id": row[4][:16]}


def entitlements(link: dict) -> dict:
    """The seat a demo visitor gets: a viewer of the link's audience (or of all), whole history."""
    return {"demo": link, "audience": link["audience"], "all_audiences": not link["audience"], "seat": True,
            "seat_role": "viewer", "intel_history_days": None}

"""One place to read and set whether a user gets a given category of email on a given channel.

Three channels: email, telegram, in_app. Two categories: digest (the scheduled job digest) and
campaign (announcements like the v1.0 release). Nothing here touches account, billing, auth or
security notices - those are not optional, and are not represented by a category here.

Email is governed by email_unsubscribe (it must work from a public, unauthenticated link, for
RFC 8058 and CAN-SPAM). Telegram and in-app are governed by the notification_prefs table below,
reachable only from the signed-in profile. All three answer through the same two functions,
so a caller (the digest runner, the campaign runner, the profile API) only has one check to make.

Everything defaults to enabled: a user who has never touched these settings gets every channel
they have configured (a connected Telegram chat, a known email), exactly as today.
"""
CHANNELS = ("email", "telegram", "in_app")
# role_alerts: the newest exact matches as they arrive (role_alerts.py), sent on Telegram.
# intel_alerts: watchlist hiring surges from the organisation workspace (intel_alerts.py).
# reminders: stale saved roles and applications to follow up (reminder_email.py), email only.
CATEGORIES = ("digest", "campaign", "role_alerts", "intel_alerts", "reminders")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS notification_prefs (
    clerk_id   TEXT NOT NULL,
    channel    TEXT NOT NULL,
    category   TEXT NOT NULL,
    enabled    BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (clerk_id, channel, category)
);
"""


def is_enabled(cur, clerk_id: str, channel: str, category: str, email: str = "") -> bool:
    """Whether this channel/category combination is on for this user. True unless they turned
    it off. `email` is required (and only used) when channel == "email"."""
    if channel not in CHANNELS or category not in CATEGORIES:
        return True
    if channel == "email":
        import email_unsubscribe
        return not email_unsubscribe.is_unsubscribed(cur, email, category)
    cur.execute(SCHEMA_SQL)
    cur.execute("SELECT enabled FROM notification_prefs WHERE clerk_id = %s AND channel = %s AND category = %s;",
                (clerk_id, channel, category))
    row = cur.fetchone()
    return True if row is None else bool(row[0])


def may_email(cur, clerk_id: str, category: str, email: str) -> bool:
    """Whether to send this person this kind of email now: they have not turned it off, and the
    address has not bounced or complained. Kept apart from is_enabled, which the settings page shows:
    a bounced address is not a choice they made."""
    if not email or not is_enabled(cur, clerk_id, "email", category, email=email):
        return False
    import email_alerts
    cur.execute("SELECT 1 FROM email_suppressions WHERE address_hash = %s AND removed_at IS NULL;",
                (email_alerts.address_hash(email),))
    return cur.fetchone() is None


def set_enabled(cur, clerk_id: str, channel: str, category: str, enabled: bool, email: str = "") -> None:
    if channel not in CHANNELS or category not in CATEGORIES:
        raise ValueError(f"unknown channel/category: {channel}/{category}")
    if channel == "email":
        import email_unsubscribe
        (email_unsubscribe.resubscribe if enabled else email_unsubscribe.unsubscribe)(cur, email, category)
        return
    cur.execute(SCHEMA_SQL)
    cur.execute("""
        INSERT INTO notification_prefs (clerk_id, channel, category, enabled, updated_at)
        VALUES (%s, %s, %s, %s, NOW())
        ON CONFLICT (clerk_id, channel, category) DO UPDATE SET enabled = EXCLUDED.enabled, updated_at = NOW();
    """, (clerk_id, channel, category, enabled))


def all_prefs(cur, clerk_id: str, email: str = "") -> dict:
    """{"email": {"digest": bool, "campaign": bool}, "telegram": {...}, "in_app": {...}}.

    Same answers as is_enabled() for every combination, in two reads instead of one per
    combination: 3 channels x 5 categories cost 30 statements per profile load (CI's query
    capture flagged it, tests/check_query_plans.py)."""
    import email_unsubscribe
    cur.execute(email_unsubscribe.SCHEMA_SQL)
    cur.execute("SELECT scope FROM email_unsubscribes WHERE email = %s;", ((email or "").strip().lower(),))
    unsubscribed = {r[0] for r in cur.fetchall()}
    cur.execute(SCHEMA_SQL)
    cur.execute("SELECT channel, category, enabled FROM notification_prefs WHERE clerk_id = %s;", (clerk_id,))
    stored = {(r[0], r[1]): bool(r[2]) for r in cur.fetchall()}
    out = {}
    for ch in CHANNELS:
        out[ch] = {}
        for cat in CATEGORIES:
            out[ch][cat] = (cat not in unsubscribed) if ch == "email" else stored.get((ch, cat), True)
    return out

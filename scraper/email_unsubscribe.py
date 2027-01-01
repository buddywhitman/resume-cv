"""One-click unsubscribe for marketing and digest email, separate from account, billing and
auth email, which never offer it (those are not marketing, and the user did not ask to stop
account activity by muting a newsletter).

SCOPES holds every kind that can be turned off. Opting out of "campaign" is forever, for every
future one, until the person signs up again; "digest" only turns off the email channel.

The link in every email carries a signed token, so unsubscribing needs no sign-in: a token
proves the click came from that email's own message, not a reused or scraped link. Tokens
embed no expiry, matching the one-click unsubscribe clients expect to work indefinitely.
RFC 8058's List-Unsubscribe-Post header is set so mail clients can do this without opening the
message at all.
"""
import hashlib
import hmac
import os

# scope -> what the page says will stop. A link whose scope is not here is refused.
SCOPES = {
    "campaign": "offers and announcements",
    "digest": "emails with roles for you",
    "reminders": "reminders about your tracker",
    "role_alerts": "new-role alert emails",
    "intel_alerts": "hiring surge alert emails",
    "jobs_page": "weekly emails from our jobs pages",      # hub_alerts.py: no account behind these two
    "jobs_never": "anything from our jobs pages",
}

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS email_unsubscribes (
    email      TEXT NOT NULL,
    scope      TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (email, scope)
);
"""


# Random per process when nothing is configured, never a constant in source: a known
# fallback would let anyone forge unsubscribe links.
_EPHEMERAL_SECRET = os.urandom(32)


def _secret() -> bytes:
    return os.getenv("EMAIL_UNSUB_SECRET", os.getenv("ADMIN_PASSWORD", "")).encode("utf-8") or _EPHEMERAL_SECRET


def token(email: str, scope: str) -> str:
    msg = f"{(email or '').strip().lower()}:{scope}".encode("utf-8")
    return hmac.new(_secret(), msg, hashlib.sha256).hexdigest()[:32]


def verify(email: str, scope: str, candidate: str) -> bool:
    return hmac.compare_digest(token(email, scope), str(candidate or ""))


def unsubscribe_url(base_url: str, email: str, scope: str) -> str:
    import urllib.parse
    q = urllib.parse.urlencode({"email": email, "scope": scope, "token": token(email, scope)})
    return f"{base_url.rstrip('/')}/unsubscribe?{q}"


def mail_headers(base_url: str, email: str, scope: str) -> dict:
    """List-Unsubscribe headers (RFC 2369 / RFC 8058). Resend passes custom headers through."""
    url = unsubscribe_url(base_url, email, scope)
    return {"List-Unsubscribe": f"<{url}>, <mailto:unsubscribe@guaqai.me?subject=unsubscribe-{scope}>",
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}


def is_unsubscribed(cur, email: str, scope: str) -> bool:
    cur.execute(SCHEMA_SQL)
    cur.execute("SELECT 1 FROM email_unsubscribes WHERE email = %s AND scope = %s;",
                ((email or "").strip().lower(), scope))
    return cur.fetchone() is not None


def unsubscribe(cur, email: str, scope: str) -> None:
    cur.execute(SCHEMA_SQL)
    cur.execute("INSERT INTO email_unsubscribes (email, scope) VALUES (%s, %s) "
                "ON CONFLICT (email, scope) DO NOTHING;", ((email or "").strip().lower(), scope))


def resubscribe(cur, email: str, scope: str) -> None:
    """Undo an unsubscribe. Only reachable from the signed-in profile, never from the public
    unsubscribe link, which only ever turns email off."""
    cur.execute(SCHEMA_SQL)
    cur.execute("DELETE FROM email_unsubscribes WHERE email = %s AND scope = %s;",
                ((email or "").strip().lower(), scope))

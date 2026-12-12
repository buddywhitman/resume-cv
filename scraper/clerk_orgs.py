"""Clerk Organizations, through Clerk's Backend API.

Clerk owns organisation membership and sends the invitation email. Our `organizations` and
`organization_members` tables mirror it, so the admin console and every access check stay
in one place. This module is the only code that writes to Clerk's organisation model.

Every call is a no-op that returns None when CLERK_SECRET_KEY is unset, so local development
and tests never reach Clerk. Callers must treat None as "not synced" and keep working locally.

Roles: our seat roles map onto Clerk's. Clerk's own roles are "org:admin" and "org:member";
our `org_admin` is the only one that needs to be admin in Clerk, and our local role remains
the source of truth for what a seat may do.
"""
import json
import logging
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Optional

log = logging.getLogger("job_scraper.clerk_orgs")

CLERK_SECRET_KEY = os.getenv("CLERK_SECRET_KEY", "")
API = "https://api.clerk.com/v1"
UA = "EmployedOrgSync/1.0 (+https://jobs.guaqai.me)"


def configured() -> bool:
    return bool(CLERK_SECRET_KEY)


def clerk_role(our_role: str) -> str:
    return "org:admin" if our_role == "org_admin" else "org:member"


def _call(method: str, path: str, body: Optional[dict] = None,
          quiet: tuple = ()) -> Optional[dict]:
    """`quiet` lists HTTP statuses the caller handles itself: they still raise ClerkError,
    but are logged at info rather than error so they do not page anyone."""
    if not CLERK_SECRET_KEY:
        return None
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        API + path, data=data, method=method,
        headers={"Authorization": f"Bearer {CLERK_SECRET_KEY}", "Content-Type": "application/json",
                 "User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:300]
        (log.info if e.code in quiet else log.error)(
            "clerk %s %s -> %s: %s", method, path, e.code, detail)
        raise ClerkError(e.code, detail) from e


class ClerkError(RuntimeError):
    def __init__(self, status: int, detail: str):
        super().__init__(f"Clerk returned {status}: {detail}")
        self.status = status


def create_organization(name: str, slug: str) -> Optional[str]:
    out = _call("POST", "/organizations", {"name": name, "slug": slug})
    return out.get("id") if out else None


def delete_organization(clerk_org_id: str) -> None:
    _call("DELETE", f"/organizations/{urllib.parse.quote(clerk_org_id, safe='')}")


def invite(clerk_org_id: str, email: str, our_role: str) -> Optional[str]:
    """Clerk emails the invitation. Returns the invitation id."""
    path = f"/organizations/{urllib.parse.quote(clerk_org_id, safe='')}/invitations"
    out = _call("POST", path, {"email_address": email, "role": clerk_role(our_role)})
    return out.get("id") if out else None


def revoke_invitation(clerk_org_id: str, invitation_id: str) -> None:
    """Revoke a pending invitation. If it is no longer pending, finish the job instead of
    failing: an accepted invitation became a membership (which we remove by the invited
    email), and a revoked or expired one needs nothing.

    Our mirror keeps the invitation id until the Clerk membership webhook links the seat, so
    removing a seat whose invite was accepted moments ago reached this path and Clerk
    answered 404 organization_invitation_not_pending (Sentry PYTHON-2N / PYTHON-5M), leaving
    the person a member in Clerk."""
    base = f"/organizations/{urllib.parse.quote(clerk_org_id, safe='')}"
    inv = f"{base}/invitations/{urllib.parse.quote(invitation_id, safe='')}"
    try:
        _call("POST", f"{inv}/revoke", {}, quiet=(404,))
        return
    except ClerkError as e:
        if e.status != 404 or "not_pending" not in str(e):
            raise
    found = _call("GET", inv) or {}
    if found.get("status") != "accepted" or not found.get("email_address"):
        return
    query = urllib.parse.urlencode({"email_address": found["email_address"]})
    members = _call("GET", f"{base}/memberships?{query}") or {}
    for m in members.get("data") or []:
        user_id = (m.get("public_user_data") or {}).get("user_id")
        if user_id:
            remove_member(clerk_org_id, user_id)


def add_member(clerk_org_id: str, clerk_user_id: str, our_role: str) -> Optional[str]:
    path = f"/organizations/{urllib.parse.quote(clerk_org_id, safe='')}/memberships"
    out = _call("POST", path, {"user_id": clerk_user_id, "role": clerk_role(our_role)})
    return out.get("id") if out else None


def remove_member(clerk_org_id: str, clerk_user_id: str) -> None:
    base = f"/organizations/{urllib.parse.quote(clerk_org_id, safe='')}"
    _call("DELETE", f"{base}/memberships/{urllib.parse.quote(clerk_user_id, safe='')}")

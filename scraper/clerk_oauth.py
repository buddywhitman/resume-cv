"""Read a signed-in user's own profile from the social provider they signed in with.

Clerk keeps the provider's OAuth access token for each connected account. We fetch it
server-side with the backend API (getUserOauthAccessToken), call the provider once, and
return only the fields we need. The token is never stored and never sent to the browser.

Providers live: github (oauth_github) and LinkedIn (oauth_linkedin_oidc). Google and Apple
stay off until their OAuth apps are approved.
"""
import json
import logging
import os
import urllib.error
import urllib.parse
import urllib.request

log = logging.getLogger("job_scraper.clerk_oauth")

CLERK_API = "https://api.clerk.com/v1"
TIMEOUT_S = 8
# Provider in Clerk's naming -> how we read its profile.
PROVIDERS = ("oauth_github", "oauth_linkedin_oidc", "oauth_google")


def _clerk_get(path: str):
    key = os.getenv("CLERK_SECRET_KEY", "")
    if not key:
        raise RuntimeError("CLERK_SECRET_KEY is not set")
    req = urllib.request.Request(CLERK_API + path, headers={"Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
        return json.loads(r.read().decode("utf-8"))


def get_provider_token(clerk_user_id: str, provider: str) -> str | None:
    """The user's current access token for one provider, or None if they never connected it."""
    path = f"/users/{urllib.parse.quote(clerk_user_id)}/oauth_access_tokens/{provider}"
    try:
        items = _clerk_get(path)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    if isinstance(items, dict):
        items = [items]
    for item in items or []:
        if item.get("token"):
            return item["token"]
    return None


def _get_json(url: str, token: str):
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}",
                                               "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
        return json.loads(r.read().decode("utf-8"))


def _read_github(token: str) -> dict:
    me = _get_json("https://api.github.com/user", token)
    return {"provider": "github", "name": me.get("name") or me.get("login") or "",
            "username": me.get("login") or "", "avatar_url": me.get("avatar_url") or "",
            "profile_url": me.get("html_url") or ""}


def _read_linkedin(token: str) -> dict:
    # OpenID Connect userinfo. The `email` claim is returned only when that scope was granted.
    me = _get_json("https://api.linkedin.com/v2/userinfo", token)
    return {"provider": "linkedin", "name": me.get("name") or "", "username": "",
            "avatar_url": me.get("picture") or "", "profile_url": ""}


def _read_google(token: str) -> dict:
    me = _get_json("https://www.googleapis.com/oauth2/v2/userinfo", token)
    return {"provider": "google", "name": me.get("name") or "",
            "username": me.get("email") or "",
            "avatar_url": me.get("picture") or "", "profile_url": ""}


READERS = {"oauth_github": _read_github, "oauth_linkedin_oidc": _read_linkedin, "oauth_google": _read_google}


def fetch_social_profile(clerk_user_id: str) -> dict | None:
    """The first connected provider's profile, or None. Errors are logged, never raised to the
    caller, so a provider outage cannot break the page that asked."""
    for provider in PROVIDERS:
        try:
            token = get_provider_token(clerk_user_id, provider)
            if not token:
                continue
            return READERS[provider](token)
        except Exception as e:  # provider down, token revoked, scope missing
            log.warning("social profile from %s failed for %s: %s", provider, clerk_user_id, e)
    return None

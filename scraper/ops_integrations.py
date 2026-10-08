"""Live Axiom, Sentry and PostHog numbers for the ops console, so nobody has to open those apps.

Each source is independent and degrades to an explicit "not configured" or "failed" section: a
missing key or a provider outage never breaks the console, and never shows a number that was not
read. Results are cached for CACHE_S seconds because the console is read by humans, not polled.

Needs (all optional, each enables its own source):
  AXIOM_TOKEN + AXIOM_DATASET                       already set; the token must be allowed to query
  SENTRY_AUTH_TOKEN + SENTRY_ORG + SENTRY_PROJECT   an auth token with project:read and event:read
  POSTHOG_PERSONAL_API_KEY + POSTHOG_PROJECT_ID     a personal key with query:read
"""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

CACHE_S = 60
_cache: dict = {}


def _http(url: str, token: str, body: dict | None = None, timeout: int = 20) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json",
                 "User-Agent": "employed-ops-console"})
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read())


def _section(source: str, title: str, columns: list, rows: list) -> dict:
    return {"source": source, "title": title, "columns": columns, "rows": rows}


def _problem(source: str, title: str, state: str, detail: str) -> dict:
    return {"source": source, "title": title, "state": state, "detail": detail}


def axiom_rows(result: dict) -> tuple[list, list]:
    """(column names, row-major rows) from Axiom's column-major tabular result."""
    table = (result.get("tables") or [{}])[0]
    names = [f["name"] for f in table.get("fields", [])]
    cols = table.get("columns", [])
    return names, [list(r) for r in zip(*cols)] if cols else []


AXIOM_QUERIES = [
    ("Errors in the last 24h", "kind == 'log' and level in ('ERROR','CRITICAL')",
     "| summarize count=count(), last=max(_time) by message=substring(message, 0, 140) | top 10 by count desc"),
    ("5xx responses by path", "kind == 'http' and toint(status) >= 500",
     "| summarize count=count() by path | top 10 by count desc"),
    ("HTTP status mix", "kind == 'http'",
     "| summarize count=count() by status | top 10 by count desc"),
    ("Product events", "kind == 'event'",
     "| summarize count=count(), users=dcount(distinct_id) by event | top 15 by count desc"),
    ("Feed size served (how many roles people saw)", "event == 'feed_served'",
     "| summarize feeds=count(), empty=countif(toint(match_total) == 0), under20=countif(toint(match_total) < 20), "
     "median_roles=percentile(toint(match_total), 50)"),
]


def axiom_sections(http=_http) -> list:
    token, dataset = os.getenv("AXIOM_TOKEN", ""), os.getenv("AXIOM_DATASET", "")
    if not (token and dataset):
        return [_problem("axiom", "Axiom", "not_configured", "Set AXIOM_TOKEN and AXIOM_DATASET.")]
    out = []
    for title, where, tail in AXIOM_QUERIES:
        apl = f"['{dataset}'] | where {where} {tail}"
        try:
            res = http("https://api.axiom.co/v1/datasets/_apl?format=tabular", token,
                       {"apl": apl, "startTime": "now-24h", "endTime": "now"})
            names, rows = axiom_rows(res)
            out.append(_section("axiom", title, names, rows))
        except urllib.error.HTTPError as e:
            out.append(_problem("axiom", title, "failed",
                                f"Axiom answered {e.code}. The token needs query permission on the dataset."))
        except Exception as e:
            out.append(_problem("axiom", title, "failed", str(e)[:160]))
    return out


def sentry_sections(http=_http) -> list:
    token, org, project = (os.getenv(k, "") for k in ("SENTRY_AUTH_TOKEN", "SENTRY_ORG", "SENTRY_PROJECT"))
    if not (token and org and project):
        return [_problem("sentry", "Sentry issues", "not_configured",
                         "Set SENTRY_AUTH_TOKEN, SENTRY_ORG and SENTRY_PROJECT (token scopes: project:read, event:read).")]
    q = urllib.parse.urlencode({"query": "is:unresolved", "statsPeriod": "24h", "limit": 15, "sort": "freq"})
    try:
        issues = http(f"https://sentry.io/api/0/projects/{org}/{project}/issues/?{q}", token)
    except Exception as e:
        return [_problem("sentry", "Sentry issues", "failed", str(e)[:160])]
    rows = [[i.get("shortId"), (i.get("title") or "")[:110], i.get("count"), i.get("userCount"),
             i.get("level"), (i.get("lastSeen") or "")[:16], i.get("permalink")] for i in issues]
    return [_section("sentry", "Unresolved issues, busiest first (24h)",
                     ["issue", "title", "events", "users", "level", "last seen", "link"], rows)]


POSTHOG_QUERIES = [
    ("Events in the last 24h", "SELECT event, count() AS events, count(DISTINCT person_id) AS people FROM events "
     "WHERE timestamp > now() - INTERVAL 1 DAY GROUP BY event ORDER BY events DESC LIMIT 15"),
    ("Top pages (24h)", "SELECT properties.$pathname AS path, count() AS views, count(DISTINCT person_id) AS people "
     "FROM events WHERE event = '$pageview' AND timestamp > now() - INTERVAL 1 DAY GROUP BY path ORDER BY views DESC LIMIT 10"),
    ("Signup to paid funnel (7d, people)", "SELECT event, count(DISTINCT person_id) AS people FROM events "
     "WHERE timestamp > now() - INTERVAL 7 DAY AND event IN ('$pageview', 'sign_up', 'onboarding_completed', "
     "'checkout_started', 'feed_served') GROUP BY event ORDER BY people DESC"),
]


def posthog_sections(http=_http) -> list:
    key, pid = os.getenv("POSTHOG_PERSONAL_API_KEY", ""), os.getenv("POSTHOG_PROJECT_ID", "")
    host = os.getenv("POSTHOG_HOST", "https://us.i.posthog.com").replace("i.posthog.com", "posthog.com")
    if not (key and pid):
        return [_problem("posthog", "PostHog", "not_configured",
                         "Set POSTHOG_PERSONAL_API_KEY (query:read) and POSTHOG_PROJECT_ID.")]
    out = []
    for title, hogql in POSTHOG_QUERIES:
        try:
            res = http(f"{host}/api/projects/{pid}/query/", key,
                       {"query": {"kind": "HogQLQuery", "query": hogql}})
            out.append(_section("posthog", title, res.get("columns", []), res.get("results", [])))
        except Exception as e:
            out.append(_problem("posthog", title, "failed", str(e)[:160]))
    return out


def collect(force: bool = False) -> dict:
    """Every source's sections, cached briefly. A source that fails is reported, not raised."""
    hit = _cache.get("all")
    if hit and not force and time.time() - hit[0] < CACHE_S:
        return hit[1]
    data = {"generated_at": int(time.time()),
            "sections": axiom_sections() + sentry_sections() + posthog_sections()}
    _cache["all"] = (time.time(), data)
    return data


def diagnose_role_telemetry(job: dict, http=_http) -> dict:
    """Fetches diagnostic telemetry for a specific role across Axiom, Sentry, and PostHog."""
    company = str(job.get("company") or "").strip()
    job_id = str(job.get("id") or job.get("job_id") or "").strip()
    target = str(job.get("target_id") or "").strip()
    clean_co = company.replace("'", "\\'").replace('"', '\\"')
    out = {"job_id": job_id, "company": company, "target_id": target, "sources": {}}

    # 1. Axiom Logs
    axiom_token, axiom_dataset = os.getenv("AXIOM_TOKEN", ""), os.getenv("AXIOM_DATASET", "")
    if axiom_token and axiom_dataset:
        co_filter = f"message contains '{clean_co}'" if clean_co else "true"
        id_filter = f" or message contains '{job_id}'" if job_id else ""
        apl = f"['{axiom_dataset}'] | where ({co_filter}{id_filter}) | summarize count=count(), last=max(_time) by message=substring(message, 0, 200) | top 10 by count desc"
        try:
            res = http("https://api.axiom.co/v1/datasets/_apl?format=tabular", axiom_token,
                       {"apl": apl, "startTime": "now-7d", "endTime": "now"})
            names, rows = axiom_rows(res)
            out["sources"]["axiom"] = {"status": "ok", "columns": names, "rows": rows}
        except Exception as e:
            out["sources"]["axiom"] = {"status": "error", "error": str(e)[:160]}
    else:
        out["sources"]["axiom"] = {"status": "not_configured", "note": "AXIOM_TOKEN or AXIOM_DATASET not set"}

    # 2. Sentry Issues
    s_tok, s_org, s_proj = (os.getenv(k, "") for k in ("SENTRY_AUTH_TOKEN", "SENTRY_ORG", "SENTRY_PROJECT"))
    if s_tok and s_org and s_proj:
        q_str = f"is:unresolved {company}" if company else "is:unresolved"
        q = urllib.parse.urlencode({"query": q_str, "statsPeriod": "7d", "limit": 10})
        try:
            issues = http(f"https://sentry.io/api/0/projects/{s_org}/{s_proj}/issues/?{q}", s_tok)
            rows = [[i.get("shortId"), (i.get("title") or "")[:110], i.get("count"), i.get("lastSeen"), i.get("permalink")] for i in issues]
            out["sources"]["sentry"] = {"status": "ok", "columns": ["issue", "title", "events", "lastSeen", "link"], "rows": rows}
        except Exception as e:
            out["sources"]["sentry"] = {"status": "error", "error": str(e)[:160]}
    else:
        out["sources"]["sentry"] = {"status": "not_configured", "note": "Sentry credentials not set"}

    # 3. PostHog Events
    ph_key, ph_pid = os.getenv("POSTHOG_PERSONAL_API_KEY", ""), os.getenv("POSTHOG_PROJECT_ID", "")
    ph_host = os.getenv("POSTHOG_HOST", "https://us.i.posthog.com").replace("i.posthog.com", "posthog.com")
    if ph_key and ph_pid:
        hogql = (f"SELECT timestamp, event, distinct_id, properties.$current_url AS url "
                 f"FROM events WHERE timestamp > now() - INTERVAL 7 DAY "
                 f"AND (properties.job_id = '{job_id}' OR properties.company = '{clean_co}') "
                 f"ORDER BY timestamp DESC LIMIT 15")
        try:
            res = http(f"{ph_host}/api/projects/{ph_pid}/query/", ph_key,
                       {"query": {"kind": "HogQLQuery", "query": hogql}})
            out["sources"]["posthog"] = {"status": "ok", "columns": res.get("columns", []), "rows": res.get("results", [])}
        except Exception as e:
            out["sources"]["posthog"] = {"status": "error", "error": str(e)[:160]}
    else:
        out["sources"]["posthog"] = {"status": "not_configured", "note": "PostHog credentials not set"}

    return out


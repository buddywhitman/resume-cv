"""Is this posting still open? The employer's own careers site is the source of truth.

Other job sites keep a role until a recruiter takes it down by hand. We take it down when the
employer does, so nobody spends a minute applying to a role that is already gone. Three layers,
cheapest first:

1. Board diff (scraper.py, every scrape): a board that scraped cleanly lists every open role,
   so a stored role it no longer lists is retired (purge_stale_target_listings,
   closed_reason='board_diff'). Covers most rows at no extra cost.
2. Sweep (this module): every active row whose board did NOT scrape cleanly recently
   (error, timeout, backoff, degraded, aggregator rows, boards we only read partly), and every
   row people are clicking, is checked one by one against the ATS's own API where it has one,
   else the posting page. Runs in GitHub Actions: fetch on GitHub-hosted runners, write on the
   edge node (.github/workflows/liveness-sweep.yml).
3. At the click (dashboard /go/<id> and /api/job/<id>/live): a cached check with a short
   timeout right before the redirect, so the last line of defence is the moment of applying.

What counts as closed is deliberately narrow (docs/liveness.md). The invariants:
  * 403, 429, 5xx, timeouts, DNS and robots refusals are NOT evidence: state 'unknown'.
    Throttling must never read as 200 dead employers (ARCHITECTURE.md invariants).
  * An ATS API's 404/410 for this posting id, or the page's own 404/410, closes at once.
  * A page that still answers 200 but says the role is filled/expired, or redirects from a
    posting URL to a listing page, is 'suspect' the first time and closed the second time it
    is seen, at least SUSPECT_GAP apart. Wording can be wrong once; twice is a pattern.
  * Closing is reversible: a later scrape that lists the role sets is_active again
    (touch_seen / the upsert clear closed_at).

CLI (dry run unless --apply, like every repo tool that writes):
    python liveness.py export --limit 20000 --out cand.jsonl          # DB read only
    python liveness.py probe --in cand.jsonl --out res.jsonl --shard 0/4  # network only
    python liveness.py apply --in res-*.jsonl [--apply]               # DB write only
    python liveness.py sweep --limit 2000 [--apply]                   # all three, in-process
"""
import argparse
import asyncio
import datetime as dt
import glob
import json
import os
import re
import sys
import time
from urllib.parse import urlsplit

import httpx

try:
    from crawl_policy import BOT_UA, RobotsDisallowed, request_hook
except Exception:  # pragma: no cover - crawl_policy is always shipped beside this file
    BOT_UA, RobotsDisallowed, request_hook = "EmployedBot/1.0", httpx.HTTPError, None

OPEN, CLOSED, SUSPECT, UNKNOWN = "open", "closed", "suspect", "unknown"
SUSPECT_GAP_H = 6
MAX_BODY = 300_000
TIMEOUT_S = 15.0
CLICK_TIMEOUT_S = 2.5
# One posting, end to end: API probe, page fetch, redirects and the crawl-delay waits the
# request hook adds. httpx's timeout is per read, so without this a slow host has no bound.
CHECK_CAP_S = 45.0
RECHECK_OPEN_H = 72          # an open row is checked again after this (sooner if clicked)
RECHECK_UNKNOWN_H = 12

# Wording employers' ATS pages use for a role that is gone. Narrow on purpose: phrases that
# only appear on a closed-posting page, never in a live posting's body.
CLOSED_TEXT_RE = re.compile(
    r"(?:this|the)\s+(?:job|position|posting|role|vacancy|opening|requisition)\s+(?:you\s+(?:are|were)\s+looking\s+for\s+)?"
    r"(?:is\s+no\s+longer\s+(?:available|open|active|accepting\s+applications)|has\s+(?:been\s+)?(?:filled|closed|expired|removed)"
    r"|(?:was|has\s+been)\s+(?:removed|taken\s+down|closed)|is\s+(?:closed|expired|not\s+available))"
    r"|no\s+longer\s+accepting\s+(?:applications|responses)"
    r"|(?:job|position|posting)\s+(?:has\s+)?expired"
    r"|sorry,?\s+(?:but\s+)?(?:this|the)\s+(?:job|position)\s+(?:is|has)"
    r"|the\s+job\s+you\s+(?:requested|are\s+trying\s+to\s+(?:view|apply))\s+(?:was\s+not\s+found|is\s+no\s+longer)"
    r"|diese\s+stelle\s+ist\s+(?:leider\s+)?nicht\s+mehr\s+(?:verfügbar|aktiv)|offre\s+(?:n'est\s+plus|expirée)"
    r"|esta\s+(?:oferta|vacante)\s+(?:ya\s+no\s+está|ha\s+expirado)",
    re.I)
# Signs a page IS a live posting: an apply control or a JSON-LD JobPosting with a future or
# absent validThrough. Used only to break ties when closed wording also appears.
APPLY_RE = re.compile(r"(?:apply\s+(?:now|for\s+this\s+(?:job|position|role))|submit\s+(?:your\s+)?application"
                      r"|\"@type\"\s*:\s*\"JobPosting\")", re.I)
VALID_THROUGH_RE = re.compile(r"\"validThrough\"\s*:\s*\"(\d{4}-\d{2}-\d{2})", re.I)
_JOB_ID_IN_PATH_RE = re.compile(r"/(?:jobs?|positions?|postings?|careers?/job|requisitions?|vacanc\w*|o)/[^/?#]*\d", re.I)
_JOB_ID_IN_QUERY_RE = re.compile(r"(?:gh_jid|jobid|job_id|jid|reqid|req_id|id|pid|requisitionid)=\w", re.I)


# --- ATS adapters: the vendor's own API for one posting ---------------------------------
def ats_probe(url: str):
    """(api_url, kind) for a posting whose ATS answers per-posting by API, else None."""
    p = urlsplit(url or "")
    host, path = p.netloc.lower(), p.path
    m = re.match(r"^/([^/]+)/jobs/(\d+)", path)
    if host in ("boards.greenhouse.io", "job-boards.greenhouse.io", "job-boards.eu.greenhouse.io") and m:
        return f"https://boards-api.greenhouse.io/v1/boards/{m.group(1)}/jobs/{m.group(2)}", "greenhouse"
    m = re.match(r"^/([^/]+)/([0-9a-f-]{36})", path)
    if host in ("jobs.lever.co", "jobs.eu.lever.co") and m:
        api = "api.eu.lever.co" if ".eu." in host else "api.lever.co"
        return f"https://{api}/v0/postings/{m.group(1)}/{m.group(2)}", "lever"
    m = re.match(r"^/([^/]+)/(\d{6,})", path)
    if host in ("jobs.smartrecruiters.com", "careers.smartrecruiters.com") and m:
        return f"https://api.smartrecruiters.com/v1/companies/{m.group(1)}/postings/{m.group(2)}", "smartrecruiters"
    m = re.match(r"^(?:/[a-z]{2}-[A-Z]{2})?/([^/]+)/job/(.+)$", path)
    if host.endswith(".myworkdayjobs.com") and m:
        tenant = host.split(".")[0]
        return f"https://{host}/wday/cxs/{tenant}/{m.group(1)}/job/{m.group(2)}", "workday"
    m = re.match(r"^/([^/]+)/([0-9a-f-]{36})", path)
    if host == "jobs.ashbyhq.com" and m:
        return None   # Ashby's per-posting page is a client app; board diff covers it
    return None


def classify_api(kind: str, status: int, body: str):
    """State from an ATS API answer about one posting."""
    if status in (404, 410):
        # Workday's CXS path is assembled from the public URL with the tenant read off the
        # host, which is right for almost every tenant but not provably all of them; a wrong
        # guess also answers 404. So Workday needs the second sighting the page rules need.
        if kind == "workday":
            return SUSPECT, "workday_api_404"
        return CLOSED, f"{kind}_api_{status}"
    if status == 200:
        if kind == "workday" and '"jobPostingInfo"' not in body:
            return SUSPECT, "workday_no_posting_info"
        if kind == "smartrecruiters" and re.search(r'"active"\s*:\s*false', body):
            return CLOSED, "smartrecruiters_inactive"
        return OPEN, f"{kind}_api_200"
    return UNKNOWN, f"{kind}_api_{status}"


def classify_page(url: str, status: int, final_url: str, body: str, today: dt.date | None = None):
    """State from the posting page itself."""
    if status in (404, 410):
        return CLOSED, f"http_{status}"
    if status != 200:
        return UNKNOWN, f"http_{status}"
    today = today or dt.date.today()
    m = VALID_THROUGH_RE.search(body or "")
    if m:
        try:
            if dt.date.fromisoformat(m.group(1)) < today - dt.timedelta(days=1):
                return SUSPECT, "valid_through_past"
        except ValueError:
            pass
    if re.match(r"https?://docs\.google\.com/forms/.*/closedform", final_url or ""):
        return CLOSED, "form_closed"            # where Google sends everyone once a form stops taking answers
    if CLOSED_TEXT_RE.search(body or ""):
        return SUSPECT, "closed_wording"
    if _redirected_to_listing(url, final_url):
        return SUSPECT, "redirected_to_listing"
    return OPEN, "page_200"


def _redirected_to_listing(url: str, final_url: str) -> bool:
    """A posting URL (with a job id) that landed on a URL without one: the careers home."""
    if not final_url or final_url.rstrip("/") == (url or "").rstrip("/"):
        return False
    had_id = bool(_JOB_ID_IN_PATH_RE.search(url) or _JOB_ID_IN_QUERY_RE.search(url))
    has_id = bool(_JOB_ID_IN_PATH_RE.search(final_url) or _JOB_ID_IN_QUERY_RE.search(final_url))
    return had_id and not has_id


def resolve(previous: dict | None, state: str, reason: str, now: float | None = None):
    """Final state given the last stored check: SUSPECT twice, SUSPECT_GAP_H apart, closes."""
    now = now or time.time()
    if state != SUSPECT:
        return state, reason
    if previous and previous.get("state") == SUSPECT:
        prev_t = previous.get("checked_ts") or 0
        if now - prev_t >= SUSPECT_GAP_H * 3600:
            return CLOSED, reason + "_confirmed"
    return SUSPECT, reason


# --- fetching ----------------------------------------------------------------------------
def _client(timeout: float) -> httpx.AsyncClient:
    hooks = {"request": [request_hook]} if request_hook else {}
    return httpx.AsyncClient(follow_redirects=True, timeout=timeout, event_hooks=hooks,
                             headers={"User-Agent": BOT_UA, "Accept": "text/html,application/json"},
                             limits=httpx.Limits(max_connections=64, max_keepalive_connections=16))


async def _get(client, url):
    async with client.stream("GET", url) as r:
        chunks, size = [], 0
        async for c in r.aiter_bytes():
            chunks.append(c)
            size += len(c)
            if size >= MAX_BODY:
                break
        body = b"".join(chunks).decode(r.encoding or "utf-8", "ignore")
        return r.status_code, str(r.url), body


async def check(client, url: str) -> dict:
    """One posting: {'state','reason','http_status'}. Never raises."""
    try:
        api = ats_probe(url)
        if api:
            status, _final, body = await _get(client, api[0])
            state, reason = classify_api(api[1], status, body)
            if state != UNKNOWN:
                return {"state": state, "reason": reason, "http_status": status}
        status, final, body = await _get(client, url)
        state, reason = classify_page(url, status, final, body)
        if state == SUSPECT and APPLY_RE.search(body) and reason == "closed_wording":
            # Both an apply control and closed wording: a careers page that lists "this
            # position has been filled" for a different role in a sidebar. Not evidence.
            state, reason = OPEN, "closed_wording_with_apply"
        return {"state": state, "reason": reason, "http_status": status}
    except RobotsDisallowed:
        return {"state": UNKNOWN, "reason": "robots_disallowed", "http_status": None}
    except (httpx.TimeoutException, asyncio.TimeoutError):
        return {"state": UNKNOWN, "reason": "timeout", "http_status": None}
    except Exception as e:  # DNS, TLS, protocol: not evidence of anything
        return {"state": UNKNOWN, "reason": type(e).__name__[:40], "http_status": None}


async def probe_many(rows: list, concurrency: int = 24, per_host: int = 2,
                     budget_s: "float | None" = None) -> list:
    """Check rows ({id, url, ...}) with a global and a per-host concurrency limit.

    `budget_s` is a wall-clock budget: once it has elapsed no new probe starts, and the rows
    that never got a turn are simply absent from the result (they stay due and are retried by
    the next sweep). Rows arrive priority-ordered (clicked first, never-checked next), and the
    semaphores are FIFO, so a short budget still covers the rows that matter most. Without a
    budget a runner timeout discards every result, so nothing is ever verified - the failure
    this guards against. The per-host slot is taken before the global one: the other way round,
    a run of rows from one host parks every global slot behind that host's limit.

    The budget also bounds probes already running: each check is cut at the deadline (and at
    CHECK_CAP_S). Checking the deadline only before a probe starts was not enough: the
    crawl-delay the request hook sleeps grows with a host's queue, so one probe begun just
    before the deadline could sleep past the runner timeout and lose every finished result.
    A probe cut by the budget is left out (it stays due); one cut by the cap is 'unknown'.
    """
    gate = asyncio.Semaphore(concurrency)
    hosts: dict[str, asyncio.Semaphore] = {}
    out = []
    deadline = None if budget_s is None else time.monotonic() + budget_s
    async with _client(TIMEOUT_S) as client:
        async def one(row):
            host = urlsplit(row["url"]).netloc.lower()
            hs = hosts.setdefault(host, asyncio.Semaphore(per_host))
            async with hs, gate:
                cap = CHECK_CAP_S
                if deadline is not None:
                    left = deadline - time.monotonic()
                    if left <= 0:
                        return
                    cap = min(cap, left)
                try:
                    res = await asyncio.wait_for(check(client, row["url"]), cap)
                except asyncio.TimeoutError:
                    if deadline is not None and time.monotonic() >= deadline - 0.01:
                        return
                    res = {"state": UNKNOWN, "reason": "timeout", "http_status": None}
            out.append({**row, **res, "checked_ts": time.time()})
        await asyncio.gather(*(one(r) for r in rows))
    return out


def check_now(url: str, timeout: float = CLICK_TIMEOUT_S) -> dict:
    """Synchronous single check for the click path. Bounded by `timeout` end to end."""
    async def run():
        async with _client(timeout) as client:
            return await asyncio.wait_for(check(client, url), timeout)
    try:
        return asyncio.run(run())
    except Exception:
        return {"state": UNKNOWN, "reason": "timeout", "http_status": None}


# --- database ----------------------------------------------------------------------------
CANDIDATES_SQL = """
WITH clicked AS (
    SELECT DISTINCT job_id FROM apply_events WHERE created_at > NOW() - INTERVAL '7 days' AND clerk_id IS NOT NULL
)
SELECT j.id, j.url, j.target_id, l.state, EXTRACT(EPOCH FROM l.checked_at)::bigint,
       (c.job_id IS NOT NULL) AS clicked
FROM jobs_now j
LEFT JOIN target_health h ON h.target_id = j.target_id
LEFT JOIN job_liveness l ON l.job_id = j.id
LEFT JOIN clicked c ON c.job_id = j.id
WHERE j.is_active
  AND (l.next_check_at IS NULL OR l.next_check_at <= NOW())
  AND (
        c.job_id IS NOT NULL                                     -- people are applying to it
     OR j.is_aggregator                                          -- no board diff covers it
     OR h.target_id IS NULL                                      -- no health row at all
     OR h.status IS DISTINCT FROM 'ok'                           -- error/timeout/degraded/empty
     OR h.last_ok_at IS NULL OR h.last_ok_at < NOW() - INTERVAL '26 hours'
     OR j.last_seen_at < NOW() - INTERVAL '26 hours'             -- not re-confirmed by any scan
  )
ORDER BY (c.job_id IS NOT NULL) DESC, (l.job_id IS NULL) DESC, l.checked_at NULLS FIRST, j.last_seen_at
LIMIT %s
"""


def export_candidates(conn, limit: int) -> list:
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass('apply_events'), to_regclass('job_liveness')")
        has_events, has_liveness = cur.fetchone()
        sql = CANDIDATES_SQL
        if not has_events:
            sql = sql.replace("SELECT DISTINCT job_id FROM apply_events WHERE created_at > NOW() - INTERVAL '7 days' AND clerk_id IS NOT NULL",
                              "SELECT NULL::bigint AS job_id WHERE FALSE")
        if not has_liveness:
            from db_schema import JOB_LIVENESS_SQL
            cur.execute(JOB_LIVENESS_SQL)
        cur.execute(sql, (limit,))
        return [{"id": r[0], "url": r[1], "target_id": r[2], "prev_state": r[3], "prev_ts": r[4],
                 "clicked": bool(r[5])} for r in cur.fetchall()]


def decide(results: list) -> list:
    """Attach the final state to each result, folding in the previous check."""
    out = []
    for r in results:
        prev = {"state": r.get("prev_state"), "checked_ts": r.get("prev_ts")} if r.get("prev_state") else None
        state, reason = resolve(prev, r["state"], r["reason"], r.get("checked_ts"))
        out.append({**r, "final": state, "final_reason": reason})
    return out


APPLY_SQL = """
INSERT INTO job_liveness (job_id, checked_at, state, http_status, reason, unknown_runs, next_check_at)
VALUES (%(id)s, to_timestamp(%(checked_ts)s), %(final)s, %(http_status)s, %(final_reason)s,
        %(unknown_runs)s, to_timestamp(%(checked_ts)s) + make_interval(hours => %(next_h)s))
ON CONFLICT (job_id) DO UPDATE SET
    checked_at = EXCLUDED.checked_at, state = EXCLUDED.state, http_status = EXCLUDED.http_status,
    reason = EXCLUDED.reason, next_check_at = EXCLUDED.next_check_at,
    unknown_runs = CASE WHEN EXCLUDED.state = 'unknown' THEN job_liveness.unknown_runs + 1 ELSE 0 END
"""


def next_check_hours(final: str, clicked: bool) -> int:
    if final == SUSPECT:
        return SUSPECT_GAP_H
    if final == UNKNOWN:
        return RECHECK_UNKNOWN_H
    return 24 if clicked else RECHECK_OPEN_H


def apply_results(conn, results: list, apply: bool) -> dict:
    decided = decide(results)
    stats = {s: 0 for s in (OPEN, CLOSED, SUSPECT, UNKNOWN)}
    for r in decided:
        stats[r["final"]] += 1
    closed = [r for r in decided if r["final"] == CLOSED]
    reasons: dict = {}
    for r in decided:
        key = f'{r["final"]}:{r["final_reason"]}'
        reasons[key] = reasons.get(key, 0) + 1
    stats["by_reason"] = dict(sorted(reasons.items(), key=lambda kv: -kv[1])[:20])
    stats["checked"] = len(decided)
    stats["clicked_rows"] = sum(1 for r in decided if r.get("clicked"))
    if apply:
        with conn.cursor() as cur:
            for r in decided:
                cur.execute(APPLY_SQL, {**r, "unknown_runs": 1 if r["final"] == UNKNOWN else 0,
                                        "next_h": next_check_hours(r["final"], r.get("clicked", False))})
            for r in closed:
                cur.execute("UPDATE jobs SET is_active = FALSE, closed_at = NOW(), closed_reason = %s "
                            "WHERE id = %s AND is_active", (r["final_reason"][:80], r["id"]))
        conn.commit()
    stats["sample_closed"] = [(r["id"], r["final_reason"], r["url"]) for r in closed[:10]]
    return stats


def record_click_check(conn, job_id: int, res: dict) -> bool:
    """Store a click-time check. Closes the row when the answer is definitive. True if closed."""
    final = res.get("state")
    if final == SUSPECT:      # wording alone is not enough at the click; leave it to the sweep
        final = UNKNOWN if res.get("reason") != "redirected_to_listing" else SUSPECT
    row = {"id": job_id, "checked_ts": time.time(), "final": final, "http_status": res.get("http_status"),
           "final_reason": "click_" + str(res.get("reason")), "unknown_runs": 0,
           "next_h": next_check_hours(final, True)}
    with conn.cursor() as cur:
        cur.execute(APPLY_SQL, row)
        if final == CLOSED:
            cur.execute("UPDATE jobs SET is_active = FALSE, closed_at = NOW(), closed_reason = %s "
                        "WHERE id = %s AND is_active", (row["final_reason"][:80], job_id))
    return final == CLOSED


# --- CLI ---------------------------------------------------------------------------------
def _read_jsonl(patterns) -> list:
    rows = []
    for pat in patterns:
        for path in sorted(glob.glob(pat)):
            with open(path) as f:
                rows.extend(json.loads(line) for line in f if line.strip())
    return rows


def _write_jsonl(path, rows):
    with open(path, "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")


def _connect():
    import psycopg2
    from dotenv import load_dotenv
    load_dotenv()
    return psycopg2.connect(os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts"))


def _log_run(conn, stats: dict, applied: bool) -> None:
    """One research-ledger entry per sweep (research/README.md): the raw material of the
    staleness measurement study. Counts and reasons only, no row content."""
    try:
        import research_ledger
        payload = {k: v for k, v in stats.items() if k != "sample_closed"}
        research_ledger.append("liveness_sweep", {**payload, "applied": bool(applied)}, conn=conn)
    except Exception:
        pass


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export"); e.add_argument("--limit", type=int, default=20000); e.add_argument("--out", required=True)
    p = sub.add_parser("probe"); p.add_argument("--in", dest="inp", required=True); p.add_argument("--out", required=True)
    p.add_argument("--shard", default="0/1"); p.add_argument("--concurrency", type=int, default=24)
    p.add_argument("--per-host", type=int, default=2)
    p.add_argument("--budget-seconds", type=float, default=None,
                   help="stop starting probes after this long and write what finished (exit 0)")
    a = sub.add_parser("apply"); a.add_argument("--in", dest="inp", nargs="+", required=True)
    a.add_argument("--apply", action="store_true")
    s = sub.add_parser("sweep"); s.add_argument("--limit", type=int, default=2000)
    s.add_argument("--concurrency", type=int, default=24); s.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)

    if args.cmd == "export":
        conn = _connect()
        rows = export_candidates(conn, args.limit)
        conn.commit()
        _write_jsonl(args.out, rows)
        print(f"exported {len(rows)} candidates -> {args.out}")
    elif args.cmd == "probe":
        i, n = (int(x) for x in args.shard.split("/"))
        rows = [r for r in _read_jsonl([args.inp]) if r["id"] % n == i]
        t0 = time.time()
        res = asyncio.run(probe_many(rows, args.concurrency, args.per_host, args.budget_seconds))
        _write_jsonl(args.out, res)
        by = {}
        for r in res:
            by[r["state"]] = by.get(r["state"], 0) + 1
        print(f"shard {i}/{n}: probed {len(res)} of {len(rows)} in {time.time() - t0:.0f}s {by} -> {args.out}")
    elif args.cmd == "apply":
        conn = _connect()
        stats = apply_results(conn, _read_jsonl(args.inp), args.apply)
        _log_run(conn, stats, args.apply)
        print(("APPLIED " if args.apply else "DRY RUN ") + json.dumps(stats, default=str))
    elif args.cmd == "sweep":
        conn = _connect()
        rows = export_candidates(conn, args.limit)
        conn.commit()
        res = asyncio.run(probe_many(rows, args.concurrency))
        stats = apply_results(conn, res, args.apply)
        _log_run(conn, stats, args.apply)
        print(("APPLIED " if args.apply else "DRY RUN ") + json.dumps(stats, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())

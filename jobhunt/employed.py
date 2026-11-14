#!/usr/bin/env python3
"""Employed (jobs.guaqai.me) as the primary feed: its catalogue already reads ~14K employer boards, so this
machine does not re-read a board Employed covers. Needs an API key in GUAQ_API_KEY (or injected by the
environment for jobs.guaqai.me); without one every function reports "unavailable" and callers fall back to
the direct board readers in discover.py.

    python jobhunt/employed.py status
    python jobhunt/employed.py pull [--since 2026-11-10] [--max-pages 4]     # incremental: only postings newer than the last pull
    python jobhunt/employed.py company "Sarvam AI"

`pull` runs the query plan in config.yaml → discovery.employed_queries, pages each query, and hands rows to the
tracker (score → read the posting → eligibility). The date of the last successful pull is kept on the state branch,
so a daily run only sees new postings.
"""
import argparse
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kb  # noqa: E402
import tracker  # noqa: E402

for _d in ("scraper", "vendor"):                      # resume-cv layout, or the standalone vault layout
    sys.path.insert(0, os.path.join(kb.ROOT, _d))
CURSOR = os.path.join(tracker.STATE, "employed_cursor.json")
_client = None
_ok = None


def client():
    global _client
    if _client is None:
        from guaq_client import Guaq as GuaqClient          # the product's own stdlib client (scraper/guaq_client.py)
        _client = GuaqClient(timeout=60)
    return _client


def available():
    """True when the API answers an authenticated call. Cached for the process."""
    global _ok
    if _ok is None:
        try:
            client().count(q="engineer", limit=1)
            _ok = True
        except Exception:
            _ok = False
    return _ok


def plan():
    d = (kb.config().get("discovery") or {}).get("employed_queries")
    if d:
        return d
    fams = ["inference", "machine learning", "forward deployed", "founding engineer", "research", "embedded", "firmware", "performance engineer",
            "kernel", "platform engineer", "full stack", "ai engineer", "agent"]
    out = []
    for rt in ("internship", "new_grad", "junior", "founding_engineer"):
        out.append({"location_scope": "india", "role_type": rt})
        out.append({"work_mode": "remote", "role_type": rt})
    out += [{"q": f, "yoe_max": 2} for f in fams]
    out += [{"employment_type": t} for t in ("fellowship", "contract", "new_grad_program")]
    return out


def pull(since=None, max_pages=4):
    if not available():
        return {"employed": "unavailable (no API key): the direct board readers are used instead"}
    last = json.load(open(CURSOR)) if os.path.exists(CURSOR) else {}
    since = since or last.get("since") or (dt.date.today() - dt.timedelta(days=10)).isoformat()
    seen, new, calls = set(), [], 0
    for q in plan():
        cursor = None
        for _ in range(max_pages):
            params = dict(q, posted_after=since, limit=50)
            if cursor:
                params["cursor"] = cursor
            try:
                r = client().jobs(**params)
            except Exception as e:
                new.append({"error": "%s on %s" % (str(e)[:80], q)})
                break
            calls += 1
            for row in r.get("jobs") or r.get("data") or []:
                if row.get("url") and row["url"] not in seen:
                    seen.add(row["url"])
                    jid, isnew = tracker.add(row, "employed")
                    if isnew:
                        new.append(jid)
            cursor = r.get("next_cursor")
            if not cursor or not r.get("has_more"):
                break
    os.makedirs(tracker.STATE, exist_ok=True)
    json.dump({"since": dt.date.today().isoformat(), "last_calls": calls}, open(CURSOR, "w"))
    tracker.apply_caps()
    ids = [x for x in new if isinstance(x, str)]
    jobs = [tracker.load(i) for i in ids if os.path.exists(tracker.path(i))]
    return {"employed": "ok", "since": since, "api_calls": calls, "rows_seen": len(seen), "new": len(ids),
            "queued": len([j for j in jobs if j["status"] in ("scored", "needs_check")]), "errors": [x for x in new if isinstance(x, dict)][:3]}


def company_rows(name):
    """Open roles Employed holds for one employer, or None when Employed is unavailable or does not know the employer."""
    if not available():
        return None
    try:
        r = client().jobs(company=name, limit=50)
    except Exception:
        return None
    return r.get("jobs") or r.get("data") or []


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["status", "pull", "company"])
    ap.add_argument("name", nargs="?")
    ap.add_argument("--since")
    ap.add_argument("--max-pages", type=int, default=4)
    a = ap.parse_args()
    if a.cmd == "status":
        print(json.dumps({"available": available(), "queries_in_plan": len(plan())}))
    elif a.cmd == "pull":
        print(json.dumps(pull(a.since, a.max_pages), ensure_ascii=False))
    else:
        rows = company_rows(a.name)
        print(json.dumps({"company": a.name, "roles": None if rows is None else len(rows)}))

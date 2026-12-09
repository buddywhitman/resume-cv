"""Act on coverage requests: find the public careers board of each requested employer.

`coverage_requests` used to be a list a person read. This is the worker that works it, on the
edge node's daily maintenance tick (ops/edge-node/bin/maintenance.sh), and it moves each request
through the stages the requester sees (coverage_requests.STAGES):

    queued -> searching -> found_board -> live        (or no_board, retried every RETRY_DAYS)

How a board is found, in order of trust:
  1. A website/domain was given: read the employer's OWN pages (homepage + careers-like links) for
     a link to an ATS we read (discover_site_boards.read_seed: robots.txt, 2 s gaps, EmployedBot UA).
     The board must then answer with live roles. This is evidence the board is theirs.
  2. Name only: slug probes (probe_employer_boards.probe) on the shared ATS hosts. A slug is the
     only identity evidence there, and a different company can own it, so a name-only hit is NOT
     written to targets.json. It is recorded as a candidate in `stage_detail` for a person (or the
     requester, by adding the website) to confirm. A mis-resolved employer costs more trust than a gap.
  3. Already covered: the name matches an employer with live roles in the index -> live at once.

Verified boards are added to targets.json as TEXT edits (targets_edit.apply_items,
which re-verifies each one first). The next scrape reads them; once roles are in the index the
request turns live with the role count.

    python coverage_worker.py                 # dry run: report what it would do
    python coverage_worker.py --apply --limit 40
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import re
import sys
from pathlib import Path

import coverage_requests as CR

log = logging.getLogger("job_scraper.coverage_worker")
SCRAPER = Path(__file__).resolve().parent


def target_id(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")


def live_roles(conn, name: str, target: str = None) -> int:
    """Active roles in the index for this employer (by target id, else exact company name)."""
    with conn.cursor() as cur:
        cur.execute("SET LOCAL statement_timeout = '20s'")
        if target:
            cur.execute("SELECT COUNT(*) FROM jobs WHERE target_id = %s AND is_active", (target,))
        else:
            cur.execute("SELECT COUNT(*) FROM jobs WHERE is_active AND lower(company) = lower(%s)", (name,))
        n = int(cur.fetchone()[0] or 0)
    conn.rollback()
    return n


_BAD_SUFFIX = (".local", ".localhost", ".internal", ".intranet", ".corp", ".lan", ".home", ".arpa", ".test",
               ".invalid", ".example")


def public_host(domain: str) -> bool:
    """True only for a name that resolves entirely to public internet addresses. The domain is
    user supplied and this server then fetches it, so loopback, private, link-local (cloud
    metadata) and other non-global addresses must never be reachable (SSRF). Redirects are not
    followed by the reader (follow_redirects=False), so checking the first hop is enough."""
    import ipaddress
    import socket
    d = (domain or "").strip().lower().rstrip(".")
    if not d or len(d) > 253 or d == "localhost" or d.endswith(_BAD_SUFFIX) or "." not in d:
        return False
    try:
        ipaddress.ip_address(d)
        return False                    # a bare IP is never an employer domain
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(d, 443, proto=socket.IPPROTO_TCP)
    except OSError:
        return False
    addrs = {i[4][0] for i in infos}
    return bool(addrs) and all(ipaddress.ip_address(a.split("%")[0]).is_global for a in addrs)


def find_by_domain(name: str, domain: str, workers: int = 1):
    """Verified targets.json entry read off the employer's own website, or (None, why)."""
    if not public_host(domain):
        return None, "the domain does not resolve to a public website"
    import discover_site_boards as D
    seed = {"name": name.title() if name.islower() else name, "url": "https://" + domain}
    out, stats = asyncio.run(D.main_async([seed], workers))
    if out:
        return out[0], "ok"
    why = next(iter(stats), "no-board-link")
    return None, {"already-configured": "already configured", "no-board-link": "no board link on the site",
                  "board-empty-or-dead": "board link found but it has no live roles",
                  "blocked": "the site blocks automated readers"}.get(why, why)


def find_by_name(name: str):
    """A candidate board by slug probing. Never written automatically (see module docstring)."""
    import probe_employer_boards as P
    res = P.probe(target_id(name))
    return res


def process(conn, item: dict, apply: bool, targets_path=None, log_fn=print) -> dict:
    name, domain, stage = item["name"], item.get("domain"), item.get("stage")
    out = {"name": name, "stage": stage, "detail": None, "target_id": item.get("target_id"), "roles": None}
    if stage in ("found_board", "reading"):
        n = live_roles(conn, name, item.get("target_id"))
        if n > 0:
            out.update(stage="live", roles=n, detail=f"{n} live roles in the index")
        else:
            out.update(stage="found_board", detail="Board added; waiting for the next scrape to read it")
        return out
    n = live_roles(conn, name)
    if n > 0:
        out.update(stage="live", roles=n, detail=f"Already covered: {n} live roles")
        return out
    if domain:
        entry, why = find_by_domain(name, domain)
        if entry:
            from targets_edit import apply_items
            entry["discovered_from"] = "coverage_request"
            done = apply_items([entry], apply, targets_path, default_source="coverage_request", log=log_fn)
            if done:
                out.update(stage="found_board", target_id=entry["id"], roles=done[entry["id"]],
                           detail=f"Board found on {domain}: {entry.get('ats')} with {done[entry['id']]} roles")
                return out
            why = "the board did not answer when re-checked"
        elif why == "already configured":
            tid = target_id(name)
            out.update(stage="found_board", target_id=tid, detail="Already configured; waiting for the next scrape")
            return out
        out.update(stage="no_board", detail=f"No public board found via {domain}: {why}")
        return out
    cand = find_by_name(name)
    if cand:
        out.update(stage="no_board", detail=(f"Possible {cand['kind'].replace('_api', '')} board '{cand['slug']}' "
                                             f"({cand['roles']} roles) matched by name only. Add the company website to confirm."))
    else:
        out.update(stage="no_board", detail="No public board found by name. Add the company website to find its careers page.")
    return out


def run(conn, limit: int = 40, apply: bool = False, targets_path=None, log_fn=print) -> dict:
    todo = CR.pending(conn, limit)
    stats = {}
    for item in todo:
        try:
            res = process(conn, item, apply, targets_path, log_fn)
        except Exception as e:   # one bad name must not stop the queue
            log.warning("coverage worker: %s failed: %s", item["name"], e)
            res = {"stage": "queued", "detail": f"error: {str(e)[:120]}", "target_id": None, "roles": None}
        stats[res["stage"]] = stats.get(res["stage"], 0) + 1
        log_fn(f"{item['name']:<30} {item.get('stage')} -> {res['stage']}  {res.get('detail') or ''}")
        if apply:
            CR.update_stage(conn, item["name_norm"], res["stage"], res.get("detail"), res.get("target_id"), res.get("roles"))
    return {"looked_at": len(todo), "by_stage": stats, "applied": apply}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--limit", type=int, default=40)
    a = ap.parse_args()
    import os
    import psycopg2
    conn = psycopg2.connect(os.getenv("DATABASE_URL"))
    print(run(conn, a.limit, a.apply))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

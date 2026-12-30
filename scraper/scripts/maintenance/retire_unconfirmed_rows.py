"""Retire active rows that no scan can ever confirm or retire (dry run by default).

Why this exists. The board diff (`purge_stale_target_listings`) retires a row only when its
own target scraped cleanly. Two kinds of row therefore sit `is_active` forever:

  orphan   the row's `target_id` is no longer in targets.json, so nothing scans that board
           any more (48.7k rows when this was written: renamed or pruned targets);
  failing  the target is still configured but has not scraped cleanly (error / timeout /
           empty / degraded, or no health row at all), so a missing posting proves nothing
           and the diff is withheld by design (usajobs, oracle, naukri, linkedin ...).

Neither is evidence the role is closed. Both are evidence that *we cannot know*, and an
unconfirmed row shown as a live opening is the worse error (see docs/liveness.md). So the
rule is the same one the board diff uses, extended to boards we have stopped reading: not
confirmed by any scan for N days -> hide it. It is reversible twice over: every `--apply`
writes an undo file (`--restore FILE`), and a later scrape of the row sets `is_active`
back to TRUE.

Rows the liveness sweep has verified `open` within the last 14 days are never touched.

Orphans split three ways. Most are rows filed under an old id of a board we still read
(Workday tenants renamed: `accenture-accenturecareers` is now `accenture`).

  orphan_duplicate  a current target confirmed a twin within COVERED_DAYS: same employer,
                    title and location, and at least as many fresh twins as orphans with that
                    key (a large employer posts ten "Analyst, Bengaluru" requisitions; one
                    fresh twin covers one of them, not ten). The orphan is a cross-board copy,
                    so hiding it loses nothing. The only category --apply retires by default.
  orphan            the employer is still read by a current target but this posting has no
                    twin. Not evidence of closure: the sampled run of 2026-12-08 probed 89 of
                    200 such rows still open (the new target may read a narrower facet).
  orphan_uncovered  no current target reads the employer at all; hiding these removes the
                    employer from the index, a coverage decision rather than a staleness one.

`failing` is reported but not retired by default either: the first sampled dry run
(2026-12-08) found 117 of 200 probed `failing` rows still open on the employer's site.

    python retire_unconfirmed_rows.py                       # report
    python retire_unconfirmed_rows.py --sample 300          # + probe a random sample per category
    python retire_unconfirmed_rows.py --apply               # retire (writes the undo file)
    python retire_unconfirmed_rows.py --restore FILE        # undo one --apply

Run it inside the worker (`docker exec -i job-scraper-worker python - ... < this file`) so it
reads the live targets.json and DATABASE_URL.
"""
import argparse
import asyncio
import json
import os
import random
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

# Run as a file in the repo, or piped to `python -` inside the worker, where __file__ is the
# string "<stdin>" (not absent), so the fallback is chosen by whether the file exists.
# (Python 3.10, the worker's version; newer versions leave it unset.)


def app_dir(file) -> Path:
    """scraper/ when run from the repo, /app when piped into the worker."""
    return Path(file).resolve().parents[2] if file and Path(file).is_file() else Path("/app")


APP = app_dir(globals().get("__file__"))
BAD_HEALTH = {"error", "timeout", "empty", "degraded"}
VERIFIED_OPEN_DAYS = 14
COVERED_DAYS = 3

ROWS_SQL = """
SELECT j.id, j.target_id, j.url, j.company, j.title, j.location,
       EXTRACT(EPOCH FROM (NOW() - j.last_seen_at)) / 86400.0,
       h.status, l.state,
       EXTRACT(EPOCH FROM (NOW() - l.checked_at)) / 86400.0
FROM jobs_now j
LEFT JOIN target_health h ON h.target_id = j.target_id
LEFT JOIN job_liveness l ON l.job_id = j.id
WHERE j.is_active AND j.last_seen_at < NOW() - make_interval(days => %s)
"""


def company_key(name) -> str:
    return " ".join(str(name or "").lower().split())


def twin_key(company, title, location) -> int:
    """One posting's identity across boards: folded employer, title and location."""
    return hash((company_key(company), company_key(title), company_key(location)))


def classify(row: dict, known_targets: set, orphan_days: float, failing_days: float,
             covered=None, twins=None):
    """'orphan_duplicate' | 'orphan' | 'orphan_uncovered' | 'failing' | None for one
    unconfirmed row. Pure: the whole policy. `covered` is the set of company_key()s and
    `twins` the set of twin_key()s a current target confirmed lately; None means "not
    computed" (no row is then called uncovered or a duplicate)."""
    if row.get("live_state") == "open" and (row.get("live_age_days") or 1e9) <= VERIFIED_OPEN_DAYS:
        return None                                   # verified live recently: never touched
    age = row["unconfirmed_days"]
    if row["target_id"] not in known_targets:
        if age < orphan_days:
            return None
        if twins is not None and twin_key(row.get("company"), row.get("title"),
                                          row.get("location")) in twins:
            return "orphan_duplicate"
        if covered is not None and company_key(row.get("company")) not in covered:
            return "orphan_uncovered"
        return "orphan"
    health = row.get("health")                        # None = target never produced a health row
    if (health is None or health in BAD_HEALTH) and age >= failing_days:
        return "failing"
    return None


def load_known_targets() -> set:
    for cand in (APP / "targets.json", Path("/app/targets.json"), Path("targets.json")):
        if cand.exists():
            data = json.loads(cand.read_text())
            data = data if isinstance(data, list) else data.get("targets", [])
            return {t["id"] for t in data if isinstance(t, dict) and t.get("id")}
    raise SystemExit("targets.json not found: refusing to guess which targets are orphaned")


def connect():
    import psycopg2
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except Exception:
        pass
    return psycopg2.connect(os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts"))


def fetch(conn, min_days: float) -> list:
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass('job_liveness')")
        if cur.fetchone()[0] is None:
            raise SystemExit("job_liveness missing: run the liveness sweep once first")
        cur.execute(ROWS_SQL, (int(min_days),))
        return [{"id": r[0], "target_id": r[1], "url": r[2], "company": r[3], "title": r[4],
                 "location": r[5], "unconfirmed_days": float(r[6] or 0), "health": r[7],
                 "live_state": r[8], "live_age_days": None if r[9] is None else float(r[9])}
                for r in cur.fetchall()]


def cap_duplicates(dups: list, twins: Counter):
    """Split orphan_duplicate rows into (kept, demoted): a twin key keeps its orphans only
    when current targets confirmed at least as many rows with that key. Pure."""
    by_key = defaultdict(list)
    for r in dups:
        by_key[twin_key(r.get("company"), r.get("title"), r.get("location"))].append(r)
    kept, demoted = [], []
    for k, rs in by_key.items():
        (kept if len(rs) <= twins.get(k, 0) else demoted).extend(rs)
    return kept, demoted


def confirmed_lately(conn, known_targets: set):
    """(employers, Counter of posting twin keys) a current target confirmed within
    COVERED_DAYS. Streamed with a named cursor: hundreds of thousands of rows, kept as hashes."""
    covered, twins = set(), Counter()
    with conn.cursor(name="retire_confirmed") as cur:
        cur.itersize = 20000
        cur.execute("SELECT target_id, company, title, location FROM jobs_now WHERE is_active "
                    "AND last_seen_at > NOW() - make_interval(days => %s)", (COVERED_DAYS,))
        for t, c, ti, lo in cur:
            if t in known_targets and company_key(c):
                covered.add(company_key(c))
                twins[twin_key(c, ti, lo)] += 1
    return covered, twins


def sample_probe(rows: list, n: int) -> Counter:
    sys.path.insert(0, str(APP))
    import liveness
    pick = random.sample(rows, min(n, len(rows)))
    res = asyncio.run(liveness.probe_many([{"id": r["id"], "url": r["url"]} for r in pick],
                                          concurrency=6, per_host=1, budget_s=240))
    return Counter(r["state"] for r in res)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--apply", action="store_true")
    g.add_argument("--restore", metavar="FILE")
    ap.add_argument("--orphan-days", type=float, default=14)
    ap.add_argument("--failing-days", type=float, default=21)
    ap.add_argument("--categories", default="orphan_duplicate",
                    help="what --apply retires: orphan_duplicate, orphan, orphan_uncovered, "
                         "failing (comma list)")
    ap.add_argument("--sample", type=int, default=0, help="probe N random rows per category (read-only)")
    ap.add_argument("--undo-dir", default=".")
    args = ap.parse_args(argv)
    conn = connect()

    if args.restore:
        ids = json.loads(Path(args.restore).read_text())["retired_ids"]
        with conn.cursor() as cur:
            for i in range(0, len(ids), 5000):
                cur.execute("UPDATE jobs SET is_active = TRUE, closed_at = NULL, closed_reason = NULL "
                            "WHERE id = ANY(%s) AND closed_reason LIKE 'unconfirmed_%%'", (ids[i:i + 5000],))
        conn.commit()
        print(f"restored {len(ids)} rows")
        return

    known = load_known_targets()
    rows = fetch(conn, min(args.orphan_days, args.failing_days))
    covered, twins = confirmed_lately(conn, known)
    wanted = set(args.categories.split(","))
    cats = defaultdict(list)
    for r in rows:
        c = classify(r, known, args.orphan_days, args.failing_days, covered, twins)
        if c:
            cats[c].append(r)
    cats["orphan_duplicate"], demoted = cap_duplicates(cats.get("orphan_duplicate", []), twins)
    cats["orphan"].extend(demoted)
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM jobs WHERE is_active")
        active = cur.fetchone()[0]

    print(f"active rows: {active:,}; targets.json ids: {len(known):,}; "
          f"employers confirmed in the last {COVERED_DAYS}d: {len(covered):,}")
    print(f"--apply retires: {', '.join(sorted(wanted))}")
    for c in ("orphan_duplicate", "orphan", "orphan_uncovered", "failing"):
        rs = cats.get(c, [])
        top = Counter(r["target_id"] for r in rs).most_common(12)
        print(f"\n## {c}: {len(rs):,} rows ({len(rs) / max(active, 1):.1%} of active) across "
              f"{len({r['target_id'] for r in rs}):,} targets")
        for t, n in top:
            print(f"  {n:>6,}  {t}")
        if args.sample and rs:
            print(f"  probe of {min(args.sample, len(rs))} random rows: {dict(sample_probe(rs, args.sample))}")

    if not args.apply:
        print("\n(dry run - pass --apply to retire; add --sample N first to see how many are still open)")
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    undo = Path(args.undo_dir) / f"unconfirmed_undo_{stamp}.json"
    cats = {c: rs for c, rs in cats.items() if c in wanted}
    all_ids = [r["id"] for rs in cats.values() for r in rs]
    undo.write_text(json.dumps({"retired_ids": all_ids}))
    with conn.cursor() as cur:
        for c, rs in cats.items():
            ids = [r["id"] for r in rs]
            for i in range(0, len(ids), 5000):
                cur.execute("UPDATE jobs SET is_active = FALSE, closed_at = NOW(), closed_reason = %s "
                            "WHERE id = ANY(%s) AND is_active", ("unconfirmed_" + c, ids[i:i + 5000]))
    conn.commit()
    print(f"\nretired {len(all_ids):,} rows; undo file {undo}")


if __name__ == "__main__":
    main()

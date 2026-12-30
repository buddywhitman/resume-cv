"""Writes the point-in-time market panel the investment-signal product is built on.

WHY THIS EXISTS
---------------
`jobs` holds one mutable row per posting. It can answer "what is open now"; it cannot
answer "what was Nvidia advertising on 12 August", because `last_seen_at` only advances
when the scraper actually revisits that target. Reconstructing a daily series from it
yields the shape of our crawler rather than of the labour market - measured on live data:

    Aug 23  46,658      Aug 29 171,191   <- "peak"
    Aug 25 106,542      Sep 02  18,568   <- "collapse"
    Aug 27 148,168      Sep 05  10,490

Nothing happened on 2 September. That is the tail of postings not yet re-crawled. A fund
trading that curve would be trading our scrape schedule.

So the panel is written once per day and never revised. Everything downstream - velocity,
acceleration, mix shift, expansion detection - reads `company_daily`, never `jobs`.

THE RULE THAT MAKES IT SELLABLE
-------------------------------
`observed = FALSE` ("we did not look") is a different fact from `open_roles = 0` ("we
looked, they had none"). Collapsing them manufactures hiring freezes, which is exactly
the event a fund would act on. Every consumer must respect that column; the helpers in
this module return it alongside the values so a caller cannot accidentally read a gap as
a zero.
"""
from __future__ import annotations

import json
import migrate
import logging
from datetime import date, timedelta
from typing import Optional

log = logging.getLogger("job_scraper.panel")

# How completely an employer's boards were read on a day.
#   complete  every board that carries the employer ended its latest read `ok`, or `empty` with
#             nothing left open on our side
#   partial   some board was read incompletely (`degraded`), or only some of the boards were read
#   failed    every board that was tried failed
#   not_read  no board was tried
# NULL is every day before the column existed: unknown, and it stays unknown.
# `observed` is true when at least one board was read completely. An attempt that failed is not
# an observation: `last_run_at` is stamped on errors too, and counting those turned a board that
# had been down for a week into "opened 0, closed 0", which reads as a hiring freeze.
READ_STATES = ("complete", "partial", "failed", "not_read")
# A close is the employer's when its board stopped listing the role (`board_diff`) or the posting
# itself said so (liveness.py). Rows that our own clean-ups hide are not closes.
OUR_CLOSE_REASONS = ("cleanup:%", "unconfirmed_%")
# A board the employer has not used for this long says nothing about today's read.
BOARD_MEMORY_DAYS = 45
# Share of the vendor's own count that must have been fetched for a read to be the whole board.
WHOLE_BOARD = 0.98
READS_KEEP_DAYS = 60      # every read is kept this long, then the best read of each board and day
STEP_URLS = 40            # pages asked about one overnight jump

_SNAPSHOT_SQL = """
WITH live AS (
    SELECT
        j.company,
        j.target_id,
        j.role_type,
        COALESCE(NULLIF(j.category_path, ''), 'unclassified') AS category_path,
        j.location_scope,
        j.location,
        j.tech_stack,
        j.scraped_at,
        j.last_seen_at,
        j.is_active,
        j.closed_at,
        j.closed_reason,
        j.visa_supported
    FROM jobs_now j
    WHERE j.company IS NOT NULL AND j.company <> ''
),
agg AS (
    SELECT
        company,
        COUNT(*) FILTER (WHERE is_active)                                   AS open_roles,
        COUNT(*) FILTER (WHERE scraped_at >= %(day_start)s)                 AS opened,
        COUNT(*) FILTER (WHERE NOT is_active
                           AND closed_at >= %(day_start)s
                           AND closed_at < %(day_start)s + 1
                           AND closed_reason IS NOT NULL
                           AND closed_reason NOT LIKE ALL(%(ours)s))        AS closed,
        PERCENTILE_CONT(0.5) WITHIN GROUP (
            ORDER BY EXTRACT(EPOCH FROM (%(as_of)s::timestamptz - scraped_at)) / 86400.0
        ) FILTER (WHERE is_active)                                          AS median_age_days
    FROM live
    GROUP BY company
),
ledger AS (
    -- The newest read of each board today, and what its last read before today was made with.
    SELECT h.target_id, t.capped, t.fetched, t.reported_total,
           (t.reader_hash IS NOT NULL AND e.reader_hash IS NOT NULL
            AND t.reader_hash <> e.reader_hash) AS reader_changed
    FROM target_health h
    JOIN LATERAL (SELECT * FROM target_reads r WHERE r.target_id = h.target_id AND r.run_at >= %(day_start)s
                  ORDER BY r.run_at DESC LIMIT 1) t ON TRUE
    LEFT JOIN LATERAL (SELECT reader_hash FROM target_reads r WHERE r.target_id = h.target_id
                       AND r.run_at < %(day_start)s AND r.reader_hash IS NOT NULL
                       ORDER BY r.run_at DESC LIMIT 1) e ON TRUE
),
boards AS (
    -- One row per employer and board that is still configured (target_health is pruned to the
    -- catalogue), with how today's latest read of it ended.
    SELECT b.company, b.open_here, b.seen, COALESCE(l.reader_changed, FALSE) AS reader_changed,
           CASE WHEN h.last_run_at < %(day_start)s OR h.last_run_at IS NULL THEN 'not_read'
                -- We stopped before the end of the board, whatever the reader reported.
                WHEN h.status = 'ok' AND (l.capped OR l.fetched < %(whole)s * l.reported_total) THEN 'partial'
                WHEN h.status = 'ok' THEN 'complete'
                WHEN h.status = 'empty' AND b.open_here = 0 THEN 'complete'
                -- An empty read retires nothing, so roles we still hold open contradict it.
                WHEN h.status IN ('empty', 'degraded') THEN 'partial'
                ELSE 'failed' END AS state
    FROM (SELECT company, target_id, COUNT(*) FILTER (WHERE is_active) AS open_here,
                 MAX(last_seen_at) AS seen
          FROM live WHERE target_id IS NOT NULL GROUP BY 1, 2) b
    JOIN target_health h USING (target_id)
    LEFT JOIN ledger l USING (target_id)
),
current_boards AS (
    -- The boards in use: any with an open role or one seen lately. An employer with neither is
    -- judged on whatever boards it has.
    SELECT * FROM (
        SELECT *, (open_here > 0 OR seen >= %(day_start)s::date - %(memory)s) AS in_use,
               BOOL_OR(open_here > 0 OR seen >= %(day_start)s::date - %(memory)s)
                   OVER (PARTITION BY company) AS any_in_use
        FROM boards) x
    WHERE in_use OR NOT any_in_use
),
reads AS (
    SELECT company,
           BOOL_OR(state = 'complete') AS observed,
           BOOL_OR(reader_changed) AS reader_changed,
           CASE WHEN BOOL_AND(state = 'complete') THEN 'complete'
                WHEN BOOL_AND(state = 'not_read') THEN 'not_read'
                WHEN BOOL_OR(state IN ('complete', 'partial')) THEN 'partial'
                ELSE 'failed' END AS read_state
    FROM current_boards GROUP BY company
),
fn AS (
    SELECT company, jsonb_object_agg(k, n) AS by_function FROM (
        SELECT company, split_part(category_path, '/', 1) AS k, COUNT(*) n
        FROM live WHERE is_active GROUP BY 1, 2
    ) t GROUP BY company
),
sen AS (
    SELECT company, jsonb_object_agg(k, n) AS by_seniority FROM (
        SELECT company, COALESCE(role_type, 'unclassified') AS k, COUNT(*) n
        FROM live WHERE is_active GROUP BY 1, 2
    ) t GROUP BY company
),
ctry AS (
    SELECT company, jsonb_object_agg(k, n) AS by_country FROM (
        SELECT company, COALESCE(NULLIF(location_scope, ''), 'unspecified') AS k, COUNT(*) n
        FROM live WHERE is_active GROUP BY 1, 2
    ) t GROUP BY company
),
city AS (
    -- Raw location text, trimmed to the first segment. Good enough to detect "a city
    -- that was never in this company's postings before", which is the expansion signal.
    SELECT company, jsonb_object_agg(k, n) AS by_city FROM (
        SELECT company, LOWER(TRIM(split_part(COALESCE(location, ''), ',', 1))) AS k, COUNT(*) n
        FROM live WHERE is_active AND COALESCE(location, '') <> '' GROUP BY 1, 2
    ) t GROUP BY company
),
-- Stated sponsorship only (the posting says yes / says no / says nothing). The inferred
-- likelihood is deliberately not snapshotted: a trend in our own inference is not a trend
-- in employer behaviour.
vis AS (
    SELECT company, jsonb_build_object(
               'stated_yes', COUNT(*) FILTER (WHERE visa_supported IS TRUE),
               'stated_no',  COUNT(*) FILTER (WHERE visa_supported IS FALSE),
               'unstated',   COUNT(*) FILTER (WHERE visa_supported IS NULL)) AS by_visa
    FROM live WHERE is_active GROUP BY company
),
cvis AS (
    SELECT company, jsonb_object_agg(k, n) AS by_country_visa FROM (
        SELECT company, COALESCE(NULLIF(location_scope, ''), 'unspecified') AS k, COUNT(*) n
        FROM live WHERE is_active AND visa_supported IS TRUE GROUP BY 1, 2
    ) t GROUP BY company
),
sk AS (
    SELECT company, jsonb_object_agg(k, n) AS by_skill FROM (
        SELECT company, skill AS k, COUNT(*) n
        FROM live, LATERAL unnest(COALESCE(tech_stack, ARRAY[]::text[])) AS skill
        WHERE is_active GROUP BY 1, 2
    ) t GROUP BY company
)
INSERT INTO company_daily (
    snapshot_date, company, open_roles, opened, closed,
    by_function, by_seniority, by_country, by_city, by_skill,
    by_visa, by_country_visa,
    median_age_days, observed, read_state, reader_changed
)
SELECT
    %(as_of)s::date, a.company, a.open_roles, a.opened, a.closed,
    fn.by_function, sen.by_seniority, ctry.by_country, city.by_city, sk.by_skill,
    vis.by_visa, cvis.by_country_visa,
    ROUND(a.median_age_days::numeric, 1),
    COALESCE(r.observed, FALSE), COALESCE(r.read_state, 'not_read'), COALESCE(r.reader_changed, FALSE)
FROM agg a
LEFT JOIN reads r ON r.company = a.company
LEFT JOIN fn   ON fn.company   = a.company
LEFT JOIN sen  ON sen.company  = a.company
LEFT JOIN ctry ON ctry.company = a.company
LEFT JOIN city ON city.company = a.company
LEFT JOIN sk   ON sk.company   = a.company
LEFT JOIN vis  ON vis.company  = a.company
LEFT JOIN cvis ON cvis.company = a.company
ON CONFLICT (snapshot_date, company) DO UPDATE SET
    open_roles      = EXCLUDED.open_roles,
    opened          = EXCLUDED.opened,
    closed          = EXCLUDED.closed,
    by_function     = EXCLUDED.by_function,
    by_seniority    = EXCLUDED.by_seniority,
    by_country      = EXCLUDED.by_country,
    by_city         = EXCLUDED.by_city,
    by_skill        = EXCLUDED.by_skill,
    by_visa         = EXCLUDED.by_visa,
    by_country_visa = EXCLUDED.by_country_visa,
    median_age_days = EXCLUDED.median_age_days,
    -- Once observed, always observed for that date: a later partial run must not
    -- downgrade a day we genuinely measured.
    observed        = company_daily.observed OR EXCLUDED.observed,
    -- The best read of the day stands, for the same reason.
    read_state      = CASE WHEN array_position(%(states)s::text[], EXCLUDED.read_state)
                                <= COALESCE(array_position(%(states)s::text[], company_daily.read_state), 99)
                           THEN EXCLUDED.read_state ELSE company_daily.read_state END,
    reader_changed  = COALESCE(company_daily.reader_changed, FALSE) OR EXCLUDED.reader_changed;
"""

_COVERAGE_SQL = """
INSERT INTO panel_coverage (
    snapshot_date, targets_total, targets_attempted, targets_ok,
    companies_observed, jobs_active, coverage_ratio, notes, read_states
)
VALUES (%(as_of)s::date, %(total)s, %(attempted)s, %(ok)s,
        %(companies)s, %(jobs_active)s, %(ratio)s, %(notes)s, %(states)s::jsonb)
ON CONFLICT (snapshot_date) DO UPDATE SET
    targets_total      = GREATEST(panel_coverage.targets_total, EXCLUDED.targets_total),
    targets_attempted  = GREATEST(panel_coverage.targets_attempted, EXCLUDED.targets_attempted),
    targets_ok         = GREATEST(panel_coverage.targets_ok, EXCLUDED.targets_ok),
    companies_observed = GREATEST(panel_coverage.companies_observed, EXCLUDED.companies_observed),
    jobs_active        = EXCLUDED.jobs_active,
    coverage_ratio     = GREATEST(panel_coverage.coverage_ratio, EXCLUDED.coverage_ratio),
    notes              = EXCLUDED.notes,
    read_states        = EXCLUDED.read_states;
"""


def write_daily_snapshot(conn, as_of: Optional[date] = None,
                         targets_total: int = 0, notes: str = "") -> dict:
    """Write today's panel row for every company. Idempotent within a day.

    Called at the end of a scrape, when the run has just refreshed `target_health` and
    `jobs` - so "what we believe right now" is as good as it gets for this date.
    """
    as_of = as_of or date.today()
    day_start = as_of  # DATE compares against timestamptz at midnight, which is what we want

    with conn.cursor() as cur:
        migrate.ensure_months(cur, as_of)
        cur.execute(_SNAPSHOT_SQL, {"as_of": as_of, "day_start": day_start, "memory": BOARD_MEMORY_DAYS,
                                    "ours": list(OUR_CLOSE_REASONS), "states": list(READ_STATES), "whole": WHOLE_BOARD})
        rows = cur.rowcount

        cur.execute("""
            SELECT COUNT(*) FILTER (WHERE last_run_at >= %(day_start)s),
                   COUNT(*) FILTER (WHERE last_run_at >= %(day_start)s AND status = 'ok'),
                   (SELECT COUNT(*) FROM jobs WHERE is_active)
            FROM target_health;
        """, {"day_start": day_start})
        attempted, ok, jobs_active = cur.fetchone()

        # The day as stored (the best of the day's reads), not this run's own answer.
        cur.execute("SELECT read_state, COUNT(*), COUNT(*) FILTER (WHERE observed) FROM company_daily "
                    "WHERE snapshot_date = %s GROUP BY 1;", (as_of,))
        by_state = cur.fetchall()
        companies = sum(r[2] for r in by_state)
        states = {r[0]: r[1] for r in by_state if r[0]}

        ratio = round(ok / targets_total, 4) if targets_total else None
        cur.execute(_COVERAGE_SQL, {
            "as_of": as_of, "total": targets_total, "attempted": attempted or 0,
            "ok": ok or 0, "companies": companies, "jobs_active": jobs_active or 0,
            "ratio": ratio, "notes": notes, "states": json.dumps(states, sort_keys=True),
        })

        steps = queue_steps(cur, as_of)
    if not getattr(conn, "autocommit", False):
        conn.commit()

    result = {"snapshot_date": str(as_of), "companies": rows, "observed": companies,
              "targets_attempted": attempted or 0, "targets_ok": ok or 0,
              "coverage_ratio": ratio, "read_states": states, "steps_queued": steps,
              "reads_rolled_up": roll_up_reads(conn, as_of)}
    log.info("Market panel: wrote %s company rows for %s (%s observed, coverage %s)",
             rows, as_of, companies, ratio)
    return result


def queue_steps(cur, as_of: date) -> int:
    """Employers whose count jumped since their last complete reading: held back until checked."""
    import hiring_signals as hs
    cur.execute("""
        SELECT c.company, p.open_roles, c.open_roles FROM company_daily c
        JOIN LATERAL (SELECT open_roles FROM company_daily x WHERE x.company = c.company AND x.observed
                        AND COALESCE(x.read_state, 'complete') = 'complete'
                        AND x.snapshot_date < c.snapshot_date AND x.snapshot_date >= c.snapshot_date - %s
                      ORDER BY x.snapshot_date DESC LIMIT 1) p ON TRUE
        WHERE c.snapshot_date = %s AND c.observed AND COALESCE(c.read_state, 'complete') = 'complete'
          AND ABS(c.open_roles - p.open_roles) >= %s;""", (hs.TOL_DAYS + 1, as_of, hs.STEP_MIN))
    rows = [(co, as_of, b, a) for co, b, a in cur.fetchall() if hs.is_step(b, a)]
    for r in rows:
        cur.execute("INSERT INTO panel_steps (company, snapshot_date, before_roles, after_roles) VALUES (%s, %s, %s, %s) "
                    "ON CONFLICT (company, snapshot_date) DO UPDATE SET before_roles = EXCLUDED.before_roles, "
                    "after_roles = EXCLUDED.after_roles WHERE panel_steps.status = 'checking';", r)
    return len(rows)


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% interval of a share: honest when only a few pages answered."""
    if not n:
        return 0.0, 1.0
    p, d = k / n, 1 + z * z / n
    mid, half = (p + z * z / (2 * n)) / d, z * ((p * (1 - p) + z * z / (4 * n)) / n) ** 0.5 / d
    return max(0.0, mid - half), min(1.0, mid + half)


def _rise_verdict(before: int, after: int, changed: bool, reported: tuple) -> str:
    """A rise cannot be checked page by page: open pages do not say when they opened. The vendor's own
    count can. If it already said about as many as we see now, the roles were there and we missed them."""
    if changed:
        return "ours"
    was, now = reported
    if not was or not now:
        return "checking"
    return "ours" if was >= 0.9 * after else "employer" if was <= 1.1 * before and now >= 0.9 * after else "checking"


def adjudicate_steps(conn, probe=None, days: int = 7, budget_s: float = 420) -> dict:
    """Decide overnight jumps. A fall: ask up to STEP_URLS of the pages that left whether they are
    gone. The employer's when the 95% lower bound of the gone share is over 70%, ours when the upper
    bound is under 30%. A rise: _rise_verdict. Anything else stays 'checking' and is tried again
    for `days` days. `probe(rows)` returns liveness.probe_many's rows; tests pass their own."""
    import asyncio
    import liveness
    if probe is None:
        def probe(rows):
            return asyncio.run(liveness.probe_many(rows, budget_s=budget_s))
    verdict, ask = {}, []
    with conn.cursor() as cur:
        cur.execute("SELECT s.company, s.snapshot_date, s.before_roles, s.after_roles, COALESCE(c.reader_changed, FALSE) "
                    "FROM panel_steps s LEFT JOIN company_daily c USING (company, snapshot_date) "
                    "WHERE s.status = 'checking' AND s.snapshot_date >= CURRENT_DATE - %s ORDER BY 2 DESC, 1;", (days,))
        steps = cur.fetchall()
        for i, (co, d, before, after, changed) in enumerate(steps):
            if after > before:
                cur.execute("""
                    SELECT SUM(e.reported_total), SUM(n.reported_total) FROM
                        (SELECT DISTINCT target_id FROM jobs WHERE company = %(co)s AND is_active AND target_id IS NOT NULL) b
                    LEFT JOIN LATERAL (SELECT reported_total FROM target_reads r WHERE r.target_id = b.target_id AND r.day < %(d)s
                                       ORDER BY run_at DESC LIMIT 1) e ON TRUE
                    LEFT JOIN LATERAL (SELECT reported_total FROM target_reads r WHERE r.target_id = b.target_id AND r.day = %(d)s
                                       ORDER BY run_at DESC LIMIT 1) n ON TRUE;""", {"co": co, "d": d})
                verdict[i] = (_rise_verdict(before, after, changed, cur.fetchone()), 0, 0)
                continue
            cur.execute("SELECT id, url FROM jobs WHERE company = %s AND url LIKE 'http%%' AND NOT is_active "
                        "AND closed_at >= %s AND closed_at < %s::date + 1 AND closed_reason = 'board_diff' "
                        "ORDER BY md5(id::text) LIMIT %s;", (co, d, d, STEP_URLS))
            ask += [{"id": r[0], "url": r[1], "step": i} for r in cur.fetchall()]
    conn.commit()               # nothing is held open while the pages are asked
    got: dict = {}
    for r in (probe(ask) if ask else []):
        if r["state"] in (liveness.OPEN, liveness.CLOSED):
            got.setdefault(r["step"], []).append(r["state"] == liveness.CLOSED)
    for i in range(len(steps)):
        if i not in verdict:
            seen = got.get(i, [])
            lo, hi = wilson(sum(seen), len(seen))
            verdict[i] = ("employer" if lo > 0.7 else "ours" if hi < 0.3 else "checking", len(seen), sum(seen))
    out = {"asked": len(ask), "employer": 0, "ours": 0, "checking": 0}
    with conn.cursor() as cur:
        for i, (co, d, *_rest) in enumerate(steps):
            status, n, k = verdict[i]
            out[status] += 1
            cur.execute("UPDATE panel_steps SET status = %s, checked = %s, confirmed = %s, "
                        "decided_at = CASE WHEN %s = 'checking' THEN NULL ELSE NOW() END WHERE company = %s AND snapshot_date = %s;",
                        (status, n, k, status, co, d))
            if status == "employer":        # the day now counts in every chain: stored results must follow
                cur.execute("UPDATE panel_versions SET version = nextval('panel_version_seq') WHERE snapshot_date = %s;", (d,))
    conn.commit()
    return out


def roll_up_reads(conn, as_of: Optional[date] = None, keep_days: int = READS_KEEP_DAYS) -> int:
    """Past `keep_days`, keep one read per board and day: the best one, the newest among equals."""
    as_of = as_of or date.today()
    with conn.cursor() as cur:
        cur.execute("""
            DELETE FROM target_reads t USING (
                SELECT target_id, run_at, ROW_NUMBER() OVER (PARTITION BY target_id, day ORDER BY
                       array_position(ARRAY['ok', 'empty', 'degraded'], status) NULLS LAST, run_at DESC) AS n
                FROM target_reads WHERE day < %s) k
            WHERE k.n > 1 AND t.target_id = k.target_id AND t.run_at = k.run_at;""", (as_of - timedelta(days=keep_days),))
        n = cur.rowcount
    if not getattr(conn, "autocommit", False):
        conn.commit()
    return n


def reads_recorded_since(conn) -> Optional[date]:
    """The first day whose reads were judged by READ_STATES. From that day `closed` counts every
    role an employer took down (before it, most were missed) and a failed read is a gap."""
    with conn.cursor() as cur:
        cur.execute("SELECT MIN(snapshot_date) FROM panel_coverage WHERE read_states IS NOT NULL;")
        return cur.fetchone()[0]


def company_series(conn, company: str, days: int = 180) -> list[dict]:
    """One company's panel, oldest first.

    Returns `observed` with every point on purpose. A caller that plots `open_roles`
    without checking it will draw a cliff every time a crawl was missed and call it a
    hiring freeze.
    """
    with conn.cursor() as cur:
        cur.execute("""
            SELECT snapshot_date, open_roles, opened, closed, median_age_days, observed, read_state,
                   by_function, by_seniority, by_country, by_city
            FROM company_daily
            WHERE company = %s AND snapshot_date >= %s
            ORDER BY snapshot_date;
        """, (company, date.today() - timedelta(days=days)))
        from signals import _jsonable
        cols = [d[0] for d in cur.description]
        return [{c: _jsonable(v) for c, v in zip(cols, r)} for r in cur.fetchall()]


def panel_health(conn, days: int = 30) -> list[dict]:
    """Per-day coverage, so a consumer can see which days are trustworthy."""
    with conn.cursor() as cur:
        cur.execute("""
            SELECT snapshot_date, targets_total, targets_attempted, targets_ok,
                   companies_observed, jobs_active, coverage_ratio, read_states
            FROM panel_coverage
            WHERE snapshot_date >= %s
            ORDER BY snapshot_date DESC;
        """, (date.today() - timedelta(days=days),))
        from signals import _jsonable
        cols = [d[0] for d in cur.description]
        return [{c: _jsonable(v) for c, v in zip(cols, r)} for r in cur.fetchall()]


if __name__ == "__main__":
    import os
    import sys
    import psycopg2
    c = psycopg2.connect(os.environ["DATABASE_URL"])
    if "--adjudicate" in sys.argv:
        print(json.dumps(adjudicate_steps(c)))
    c.close()

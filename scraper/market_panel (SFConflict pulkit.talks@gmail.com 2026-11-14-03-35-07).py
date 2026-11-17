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
import logging
from datetime import date, timedelta
from typing import Optional

log = logging.getLogger("job_scraper.panel")

# A company counts as observed on a date if at least one of its targets was scraped that
# day. Anything else is a gap, not a zero.
_SNAPSHOT_SQL = """
WITH observed_targets AS (
    -- Targets this run actually touched. target_health is rewritten every run, so
    -- "last_run_at today" is the honest definition of "we looked".
    SELECT target_id
    FROM target_health
    WHERE last_run_at >= %(day_start)s
),
live AS (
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
        j.visa_supported
    FROM jobs j
    WHERE j.company IS NOT NULL AND j.company <> ''
),
agg AS (
    SELECT
        company,
        COUNT(*) FILTER (WHERE is_active)                                   AS open_roles,
        COUNT(*) FILTER (WHERE scraped_at >= %(day_start)s)                 AS opened,
        COUNT(*) FILTER (WHERE NOT is_active
                           AND last_seen_at >= %(day_start)s)               AS closed,
        PERCENTILE_CONT(0.5) WITHIN GROUP (
            ORDER BY EXTRACT(EPOCH FROM (%(as_of)s::timestamptz - scraped_at)) / 86400.0
        ) FILTER (WHERE is_active)                                          AS median_age_days,
        BOOL_OR(target_id IN (SELECT target_id FROM observed_targets))      AS observed
    FROM live
    GROUP BY company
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
    median_age_days, observed
)
SELECT
    %(as_of)s::date, a.company, a.open_roles, a.opened, a.closed,
    fn.by_function, sen.by_seniority, ctry.by_country, city.by_city, sk.by_skill,
    vis.by_visa, cvis.by_country_visa,
    ROUND(a.median_age_days::numeric, 1),
    COALESCE(a.observed, FALSE)
FROM agg a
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
    observed        = company_daily.observed OR EXCLUDED.observed;
"""

_COVERAGE_SQL = """
INSERT INTO panel_coverage (
    snapshot_date, targets_total, targets_attempted, targets_ok,
    companies_observed, jobs_active, coverage_ratio, notes
)
VALUES (%(as_of)s::date, %(total)s, %(attempted)s, %(ok)s,
        %(companies)s, %(jobs_active)s, %(ratio)s, %(notes)s)
ON CONFLICT (snapshot_date) DO UPDATE SET
    targets_total      = GREATEST(panel_coverage.targets_total, EXCLUDED.targets_total),
    targets_attempted  = GREATEST(panel_coverage.targets_attempted, EXCLUDED.targets_attempted),
    targets_ok         = GREATEST(panel_coverage.targets_ok, EXCLUDED.targets_ok),
    companies_observed = GREATEST(panel_coverage.companies_observed, EXCLUDED.companies_observed),
    jobs_active        = EXCLUDED.jobs_active,
    coverage_ratio     = GREATEST(panel_coverage.coverage_ratio, EXCLUDED.coverage_ratio),
    notes              = EXCLUDED.notes;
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
        cur.execute(_SNAPSHOT_SQL, {"as_of": as_of, "day_start": day_start})
        rows = cur.rowcount

        cur.execute("""
            SELECT COUNT(*) FILTER (WHERE last_run_at >= %(day_start)s),
                   COUNT(*) FILTER (WHERE last_run_at >= %(day_start)s AND status = 'ok'),
                   (SELECT COUNT(*) FROM jobs WHERE is_active)
            FROM target_health;
        """, {"day_start": day_start})
        attempted, ok, jobs_active = cur.fetchone()

        cur.execute("SELECT COUNT(*) FROM company_daily WHERE snapshot_date = %s AND observed;",
                    (as_of,))
        companies = cur.fetchone()[0]

        ratio = round(ok / targets_total, 4) if targets_total else None
        cur.execute(_COVERAGE_SQL, {
            "as_of": as_of, "total": targets_total, "attempted": attempted or 0,
            "ok": ok or 0, "companies": companies, "jobs_active": jobs_active or 0,
            "ratio": ratio, "notes": notes,
        })

    if not getattr(conn, "autocommit", False):
        conn.commit()

    result = {"snapshot_date": str(as_of), "companies": rows, "observed": companies,
              "targets_attempted": attempted or 0, "targets_ok": ok or 0,
              "coverage_ratio": ratio}
    log.info("Market panel: wrote %s company rows for %s (%s observed, coverage %s)",
             rows, as_of, companies, ratio)
    return result


def company_series(conn, company: str, days: int = 180) -> list[dict]:
    """One company's panel, oldest first.

    Returns `observed` with every point on purpose. A caller that plots `open_roles`
    without checking it will draw a cliff every time a crawl was missed and call it a
    hiring freeze.
    """
    with conn.cursor() as cur:
        cur.execute("""
            SELECT snapshot_date, open_roles, opened, closed, median_age_days, observed,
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
                   companies_observed, jobs_active, coverage_ratio
            FROM panel_coverage
            WHERE snapshot_date >= %s
            ORDER BY snapshot_date DESC;
        """, (date.today() - timedelta(days=days),))
        from signals import _jsonable
        cols = [d[0] for d in cur.description]
        return [{c: _jsonable(v) for c, v in zip(cols, r)} for r in cur.fetchall()]

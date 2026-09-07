"""Investment-grade signals derived from the job corpus.

WHAT IS AND IS NOT MEASURABLE HERE
----------------------------------
Three different clocks live in this data and they support very different claims. Mixing
them is the fastest way to ship a number a fund would trade on and be wrong:

  * `scraped_at` / `last_seen_at` — OUR clock. When we saw a posting. Distorted by crawl
    coverage; see market_panel.py for why a series built on it traces the crawler.
  * `posted_at` — the EMPLOYER's clock, ~100% populated. Crawl-independent, so it gives a
    genuine flow measure ("roles posted in week W")... but only over a recent window.
  * `company_daily` — the written panel. Correct by construction, but only as deep as the
    day we started writing it.

THE SURVIVORSHIP TRAP, MEASURED
-------------------------------
`posted_at` reaches back years, and the monthly counts look like a catastrophic collapse:

    2026-08  371,204      2026-06   9,335      2025-04   104
    2026-07   46,510      2026-04   3,115

Nothing collapsed. We can only see old postings that were STILL OPEN when we began
crawling in late July, so the tail decays with age by construction. The true monthly
volume for 2025-04 is unknowable from this corpus — we sampled the survivors, not the
population. Any series over this must therefore be:

  * restricted to a recent window where survivorship is small (SURVIVORSHIP_SAFE_DAYS),
  * and labelled, so nobody downstream quietly extends it backwards.

`flow_window_days` is capped for exactly this reason, and every flow result carries
`survivorship_safe` so a consumer cannot silently plot the decaying tail.

Everything else in this module is CROSS-SECTIONAL — a statement about the corpus as it
stands right now, which needs no history at all and is fully valid today.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Optional

log = logging.getLogger("job_scraper.signals")

# Beyond this, the "postings created per week" series is dominated by the fact that older
# postings have had more time to close and vanish from our corpus, not by employer
# behaviour. Chosen against the measured decay above: July is already ~1/8 of August.
SURVIVORSHIP_SAFE_DAYS = 45

# posted_at is TEXT holding four different formats (ISO date, ISO datetime, epoch seconds,
# epoch millis). dashboard.parse_posted_at handles this in Python; in SQL we need the same
# tolerance or the flow series silently drops whole sources.
_POSTED_AT_TS = """
    CASE
      WHEN posted_at ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}'
        THEN to_timestamp(substring(posted_at from 1 for 10), 'YYYY-MM-DD')
      WHEN posted_at ~ '^[0-9]{13}$' THEN to_timestamp((posted_at)::bigint / 1000.0)
      WHEN posted_at ~ '^[0-9]{10}$' THEN to_timestamp((posted_at)::bigint)
      ELSE NULL
    END
"""


def _jsonable(v):
    """Postgres numerics arrive as Decimal, and json.dumps cannot serialise them.

    Caught by the workspace E2E, not by any unit test: every ROUND()/AVG()/PERCENTILE
    column in here comes back as Decimal, so /api/intel/company answered 500 for every
    company — the flagship drill-down, broken for all inputs. Converted once, here, rather
    than at each of the dozen call sites that would each have to remember.
    """
    if isinstance(v, Decimal):
        # float, not str: these are quantities a client will chart and compare.
        return float(v)
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    return v


def _rows(cur) -> list[dict]:
    cols = [d[0] for d in cur.description]
    return [{c: _jsonable(v) for c, v in zip(cols, r)} for r in cur.fetchall()]


# ---------------------------------------------------------------------------
# 1. Vendor / technology adoption — share of wallet, revealed by hiring.
# ---------------------------------------------------------------------------
def technology_adoption(conn, skills: Optional[list[str]] = None, limit: int = 25) -> list[dict]:
    """How many DISTINCT EMPLOYERS hire for each technology, not how many postings.

    Employer count is the honest denominator for an adoption question. Posting counts
    just re-measure company size — one hyperscaler running 4,000 reqs would otherwise
    outweigh 400 genuine adopters, which inverts the answer to "is this product winning
    accounts".
    """
    with conn.cursor() as cur:
        cur.execute(f"""
            SELECT skill,
                   COUNT(DISTINCT company) AS employers,
                   COUNT(*)                AS postings,
                   ROUND(100.0 * COUNT(DISTINCT company)
                         / NULLIF((SELECT COUNT(DISTINCT company) FROM jobs WHERE is_active), 0),
                         2) AS pct_of_employers
            FROM jobs, LATERAL unnest(COALESCE(tech_stack, ARRAY[]::text[])) AS skill
            WHERE is_active
              {"AND skill = ANY(%(skills)s)" if skills else ""}
            GROUP BY skill
            ORDER BY employers DESC
            LIMIT %(limit)s;
        """, {"skills": skills, "limit": limit})
        return _rows(cur)


def category_share(conn, category: str) -> dict:
    """Share of wallet WITHIN a category — the actual market-share claim.

    Denominator is employers who mention *any* vendor in the category, not all employers.
    "Snowflake is used by 4% of all employers" is a statement about how many companies run
    a warehouse at all; "Snowflake has 38% of employers who run one" is the competitive
    number, and it's the one that moves on a displacement.
    """
    from vendors import CATEGORY_MEMBERS
    members = CATEGORY_MEMBERS.get(category, [])
    if not members:
        return {"category": category, "vendors": [], "employers_in_category": 0}

    with conn.cursor() as cur:
        cur.execute("""
            SELECT COUNT(DISTINCT company) FROM jobs
            WHERE is_active AND tech_stack && %s::text[];
        """, (members,))
        denom = cur.fetchone()[0] or 0

        cur.execute("""
            SELECT skill, COUNT(DISTINCT company) AS employers
            FROM jobs, LATERAL unnest(COALESCE(tech_stack, ARRAY[]::text[])) AS skill
            WHERE is_active AND skill = ANY(%s)
            GROUP BY skill ORDER BY employers DESC;
        """, (members,))
        rows = _rows(cur)

    for r in rows:
        r["share_pct"] = round(100.0 * r["employers"] / denom, 1) if denom else None
    return {"category": category, "employers_in_category": denom, "vendors": rows}


def vendor_head_to_head(conn, vendors: list[str]) -> list[dict]:
    """Competing vendors side by side, plus the overlap.

    The overlap column is the interesting one for a diligence question: employers hiring
    for BOTH are evaluating or migrating, and a vendor whose users overwhelmingly also
    run a competitor is not as entrenched as its raw adoption count suggests.
    """
    out = technology_adoption(conn, skills=vendors, limit=len(vendors))
    by_skill = {r["skill"]: r for r in out}
    with conn.cursor() as cur:
        for a in vendors:
            for b in vendors:
                if a >= b:
                    continue
                cur.execute("""
                    SELECT COUNT(DISTINCT company) FROM jobs
                    WHERE is_active AND %s = ANY(tech_stack) AND %s = ANY(tech_stack);
                """, (a, b))
                both = cur.fetchone()[0]
                for s in (a, b):
                    if s in by_skill:
                        by_skill[s].setdefault("overlaps", {})[b if s == a else a] = both
    return list(by_skill.values())


# ---------------------------------------------------------------------------
# 2. Company profile — what a single employer's hiring says about them.
# ---------------------------------------------------------------------------
def company_profile(conn, company: str) -> dict:
    """Everything cross-sectional about one employer, from live postings only."""
    prof: dict = {"company": company}
    with conn.cursor() as cur:
        cur.execute("""
            SELECT COUNT(*) AS open_roles,
                   COUNT(DISTINCT COALESCE(NULLIF(location, ''), 'unspecified')) AS distinct_locations,
                   ROUND(AVG(EXTRACT(EPOCH FROM (NOW() - scraped_at)) / 86400.0)::numeric, 1) AS avg_days_open
            FROM jobs WHERE is_active AND company = %s;
        """, (company,))
        prof.update(_rows(cur)[0] if cur.rowcount else {})

        # Seniority pyramid. A company hiring mostly senior/lead is buying capability or
        # backfilling attrition; one hiring mostly junior/new-grad is scaling a known
        # playbook. Same headcount delta, opposite interpretations.
        cur.execute("""
            SELECT COALESCE(role_type, 'unclassified') AS seniority, COUNT(*) AS n
            FROM jobs WHERE is_active AND company = %s GROUP BY 1 ORDER BY n DESC;
        """, (company,))
        prof["seniority_mix"] = {r["seniority"]: r["n"] for r in _rows(cur)}

        cur.execute("""
            SELECT split_part(COALESCE(NULLIF(category_path, ''), 'unclassified'), '/', 1) AS function,
                   COUNT(*) AS n
            FROM jobs WHERE is_active AND company = %s GROUP BY 1 ORDER BY n DESC LIMIT 12;
        """, (company,))
        prof["function_mix"] = {r["function"]: r["n"] for r in _rows(cur)}

        cur.execute("""
            SELECT LOWER(TRIM(split_part(location, ',', 1))) AS city, COUNT(*) AS n
            FROM jobs WHERE is_active AND company = %s AND COALESCE(location,'') <> ''
            GROUP BY 1 ORDER BY n DESC LIMIT 15;
        """, (company,))
        prof["top_cities"] = {r["city"]: r["n"] for r in _rows(cur)}

        cur.execute("""
            SELECT skill, COUNT(*) AS n
            FROM jobs, LATERAL unnest(COALESCE(tech_stack, ARRAY[]::text[])) AS skill
            WHERE is_active AND company = %s GROUP BY 1 ORDER BY n DESC LIMIT 15;
        """, (company,))
        prof["tech_stack"] = {r["skill"]: r["n"] for r in _rows(cur)}

        # Hardest-to-fill: longest-open postings. A req open far longer than the
        # company's own median is a capability they cannot buy — a real bottleneck, and
        # often the most informative thing about where a business is stuck.
        cur.execute("""
            SELECT title, location,
                   ROUND(EXTRACT(EPOCH FROM (NOW() - scraped_at))::numeric / 86400.0, 0) AS days_open
            FROM jobs WHERE is_active AND company = %s
            ORDER BY scraped_at ASC LIMIT 10;
        """, (company,))
        prof["longest_open_roles"] = _rows(cur)
    return prof


# ---------------------------------------------------------------------------
# 3. Talent competition — who is fishing in the same pond.
# ---------------------------------------------------------------------------
def talent_competitors(conn, company: str, limit: int = 15) -> list[dict]:
    """Employers hiring for the same skills in the same cities.

    This is a competitor set derived from revealed behaviour rather than from an industry
    label — it surfaces the bank competing with a fintech for the same engineers, which
    a SIC/GICS classification never will.
    """
    with conn.cursor() as cur:
        cur.execute("""
            WITH me AS (
                SELECT DISTINCT skill, LOWER(TRIM(split_part(location, ',', 1))) AS city
                FROM jobs, LATERAL unnest(COALESCE(tech_stack, ARRAY[]::text[])) AS skill
                WHERE is_active AND company = %(company)s AND COALESCE(location,'') <> ''
            )
            SELECT j.company,
                   COUNT(DISTINCT (m.skill, m.city)) AS shared_skill_city_pairs,
                   COUNT(*) AS overlapping_postings
            FROM jobs j
            JOIN LATERAL unnest(COALESCE(j.tech_stack, ARRAY[]::text[])) AS s ON TRUE
            JOIN me m ON m.skill = s
                     AND m.city = LOWER(TRIM(split_part(j.location, ',', 1)))
            WHERE j.is_active AND j.company <> %(company)s
            GROUP BY j.company
            ORDER BY shared_skill_city_pairs DESC, overlapping_postings DESC
            LIMIT %(limit)s;
        """, {"company": company, "limit": limit})
        return _rows(cur)


# ---------------------------------------------------------------------------
# 4. Flow, on the employer's clock — survivorship-bounded.
# ---------------------------------------------------------------------------
def posting_flow(conn, company: Optional[str] = None, weeks: int = 6) -> dict:
    """Roles posted per week, from posted_at.

    Bounded at SURVIVORSHIP_SAFE_DAYS and labelled, because beyond that the decline is
    our sampling, not theirs — see the module docstring for the measured decay.
    """
    requested_days = weeks * 7
    capped = min(requested_days, SURVIVORSHIP_SAFE_DAYS)
    with conn.cursor() as cur:
        cur.execute(f"""
            SELECT date_trunc('week', ts)::date AS week, COUNT(*) AS posted
            FROM jobs, LATERAL (SELECT {_POSTED_AT_TS} AS ts) t
            WHERE ts IS NOT NULL
              AND ts >= NOW() - (%(days)s || ' days')::interval
              AND ts <= NOW()
              {"AND company = %(company)s" if company else ""}
            GROUP BY 1 ORDER BY 1;
        """, {"days": capped, "company": company})
        series = _rows(cur)
    return {
        "company": company,
        "series": series,
        "window_days": capped,
        "survivorship_safe": requested_days <= SURVIVORSHIP_SAFE_DAYS,
        "caveat": (
            "Counts roles by the employer's own posted_at. Only postings still live when "
            "we crawled are present, so windows beyond "
            f"{SURVIVORSHIP_SAFE_DAYS} days understate older weeks by construction and "
            "must not be read as a decline."
        ),
    }


# ---------------------------------------------------------------------------
# 5. Market-wide structure.
# ---------------------------------------------------------------------------
def market_overview(conn) -> dict:
    """Sector, geography and seniority structure of the whole live corpus."""
    out: dict = {}
    with conn.cursor() as cur:
        cur.execute("""
            SELECT split_part(COALESCE(NULLIF(category_path,''),'unclassified'),'/',1) AS function,
                   COUNT(*) AS postings, COUNT(DISTINCT company) AS employers
            FROM jobs WHERE is_active GROUP BY 1 ORDER BY postings DESC LIMIT 15;
        """)
        out["by_function"] = _rows(cur)

        cur.execute("""
            SELECT COALESCE(NULLIF(location_scope,''),'unspecified') AS market,
                   COUNT(*) AS postings, COUNT(DISTINCT company) AS employers
            FROM jobs WHERE is_active GROUP BY 1 ORDER BY postings DESC LIMIT 15;
        """)
        out["by_market"] = _rows(cur)

        # Defence/cleared exposure: a clearance requirement is a hard signal of government
        # revenue that no industry label captures.
        cur.execute("""
            SELECT COUNT(*) FILTER (WHERE clearance_req IS NOT NULL AND clearance_req <> 'none') AS cleared_roles,
                   COUNT(DISTINCT company) FILTER (WHERE clearance_req IS NOT NULL AND clearance_req <> 'none') AS cleared_employers
            FROM jobs WHERE is_active;
        """)
        out["clearance_exposure"] = _rows(cur)[0]

        cur.execute("""
            SELECT COALESCE(NULLIF(work_arrangement,''),'unspecified') AS mode, COUNT(*) AS postings
            FROM jobs WHERE is_active GROUP BY 1 ORDER BY postings DESC;
        """)
        out["work_arrangement"] = _rows(cur)
    return out

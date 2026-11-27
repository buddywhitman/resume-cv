"""Investment-grade signals derived from the job corpus.

WHAT IS AND IS NOT MEASURABLE HERE
----------------------------------
Three different clocks live in this data and they support very different claims. Mixing
them is the fastest way to ship a number a fund would trade on and be wrong:

  * `scraped_at` / `last_seen_at` - OUR clock. When we saw a posting. Distorted by crawl
    coverage; see market_panel.py for why a series built on it traces the crawler.
  * `posted_at` - the EMPLOYER's clock, ~100% populated. Crawl-independent, so it gives a
    genuine flow measure ("roles posted in week W")... but only over a recent window.
  * `company_daily` - the written panel. Correct by construction, but only as deep as the
    day we started writing it.

THE SURVIVORSHIP TRAP, MEASURED
-------------------------------
`posted_at` reaches back years, and the monthly counts look like a catastrophic collapse:

    2026-08  371,204      2026-06   9,335      2025-04   104
    2026-07   46,510      2026-04   3,115

Nothing collapsed. We can only see old postings that were STILL OPEN when we began
crawling in late July, so the tail decays with age by construction. The true monthly
volume for 2025-04 is unknowable from this corpus - we sampled the survivors, not the
population. Any series over this must therefore be:

  * restricted to a recent window where survivorship is small (SURVIVORSHIP_SAFE_DAYS),
  * and labelled, so nobody downstream quietly extends it backwards.

`flow_window_days` is capped for exactly this reason, and every flow result carries
`survivorship_safe` so a consumer cannot silently plot the decaying tail.

Everything else in this module is CROSS-SECTIONAL - a statement about the corpus as it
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
    company - the flagship drill-down, broken for all inputs. Converted once, here, rather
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
# 1. Vendor / technology adoption - share of wallet, revealed by hiring.
# ---------------------------------------------------------------------------
def technology_adoption(conn, skills: Optional[list[str]] = None, limit: int = 25) -> list[dict]:
    """How many DISTINCT EMPLOYERS hire for each technology, not how many postings.

    Employer count is the honest denominator for an adoption question. Posting counts
    just re-measure company size - one hyperscaler running 4,000 reqs would otherwise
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
    """Share of wallet WITHIN a category - the actual market-share claim.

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
# 2. Company profile - what a single employer's hiring says about them.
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
        # Counts do not compare across employers of different size: 40 engineering roles is
        # most of one company and a sliver of another. Shares of each employer's own open
        # roles are what a peer comparison needs (MCPJam analyst, 2026-10-14: "the first
        # comparison did not line up").
        total = prof.get("open_roles") or 0
        if total:
            prof["function_mix_pct"] = {k: round(100.0 * v / total, 1)
                                        for k, v in prof["function_mix"].items()}
            prof["seniority_mix_pct"] = {k: round(100.0 * v / total, 1)
                                         for k, v in prof["seniority_mix"].items()}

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
        # company's own median is a capability they cannot buy - a real bottleneck, and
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
# 3. Talent competition - who is fishing in the same pond.
# ---------------------------------------------------------------------------
def talent_competitors(conn, company: str, limit: int = 15) -> list[dict]:
    """Employers hiring for the same skills in the same cities.

    This is a competitor set derived from revealed behaviour rather than from an industry
    label - it surfaces the bank competing with a fintech for the same engineers, which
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
# 4. Flow, on the employer's clock - survivorship-bounded.
# ---------------------------------------------------------------------------
def posting_flow(conn, company: Optional[str] = None, weeks: int = 6) -> dict:
    """Roles posted per week, from posted_at.

    Bounded at SURVIVORSHIP_SAFE_DAYS and labelled, because beyond that the decline is
    our sampling, not theirs - see the module docstring for the measured decay.
    """
    requested_days = weeks * 7
    capped = min(requested_days, SURVIVORSHIP_SAFE_DAYS)
    with conn.cursor() as cur:
        cur.execute(f"""
            SELECT date_trunc('week', ts)::date AS week, COUNT(*) AS posted
            FROM jobs, LATERAL (SELECT {_POSTED_AT_TS} AS ts) t
            WHERE ts IS NOT NULL
              AND ts >= date_trunc('week', NOW() - (%(days)s || ' days')::interval) + interval '7 days'
              AND ts <= NOW()
              {"AND lower(company) = lower(%(company)s)" if company else ""}
            GROUP BY 1 ORDER BY 1;
        """, {"days": capped, "company": company})
        series = _rows(cur)
        suggestions: list = []
        if company and not series:
            # An empty series for a name that matches nothing reads as "no hiring"; say which
            # case it is and offer the closest stored spellings instead.
            cur.execute("""
                SELECT company, COUNT(*) AS n FROM jobs
                WHERE is_active AND company ILIKE %(pat)s
                GROUP BY company ORDER BY n DESC LIMIT 5;
            """, {"pat": "%" + company.strip() + "%"})
            suggestions = [r["company"] for r in _rows(cur)]
    out = {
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
    if company and not series:
        exact = any(s.strip().lower() == company.strip().lower() for s in suggestions)
        if exact:
            # The employer is in the index; it just has no postings carrying a posted date in
            # this window (many boards publish none), which is not the same as "not found".
            out["note"] = ("This employer has no postings with a stated posted date in the last "
                           f"{capped} days, so there is no weekly series to chart.")
        else:
            out["note"] = (
                "No postings with an employer-stated date in this window for that exact company "
                "name." + (" Closest stored names: " + ", ".join(suggestions) + "." if suggestions
                           else " No company with a similar name is in the index.")
            )
        out["closest_companies"] = suggestions
    return out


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

# ---------------------------------------------------------------------------
# 6. India. The primary B2B buyers are Indian quant shops, and their questions are
#    different from a US long-only's: who is bidding for the same engineers in
#    Bengaluru, and which multinational is scaling its India centre.
# ---------------------------------------------------------------------------

# Matching on location text, not on location_scope alone: 1.8% of rows are non-empty but
# unparsed, and the big Indian metros are unambiguous enough to catch by name. Bengaluru
# and Bangalore are the same city under two spellings and both are live in the corpus.
_INDIA_PRED = """(
    j.location_scope = 'india' OR j.location ILIKE '%%india%%'
 OR j.location ILIKE '%%bengaluru%%' OR j.location ILIKE '%%bangalore%%'
 OR j.location ILIKE '%%hyderabad%%' OR j.location ILIKE '%%pune%%'
 OR j.location ILIKE '%%chennai%%'   OR j.location ILIKE '%%gurugram%%'
 OR j.location ILIKE '%%gurgaon%%'   OR j.location ILIKE '%%noida%%'
 OR j.location ILIKE '%%mumbai%%'    OR j.location ILIKE '%%delhi%%'
 OR j.location ILIKE '%%kolkata%%'   OR j.location ILIKE '%%ahmedabad%%'
 OR j.location ILIKE '%%coimbatore%%' OR j.location ILIKE '%%kochi%%'
 OR j.location ILIKE '%%trivandrum%%' OR j.location ILIKE '%%indore%%'
 OR j.location ILIKE '%%jaipur%%'    OR j.location ILIKE '%%chandigarh%%'
)"""

_INDIA_CITY_CASE = """
    CASE
      WHEN j.location ILIKE '%%bengaluru%%' OR j.location ILIKE '%%bangalore%%' THEN 'Bengaluru'
      WHEN j.location ILIKE '%%hyderabad%%' THEN 'Hyderabad'
      WHEN j.location ILIKE '%%pune%%' THEN 'Pune'
      WHEN j.location ILIKE '%%chennai%%' THEN 'Chennai'
      WHEN j.location ILIKE '%%gurugram%%' OR j.location ILIKE '%%gurgaon%%'
        OR j.location ILIKE '%%noida%%' OR j.location ILIKE '%%delhi%%' THEN 'Delhi NCR'
      WHEN j.location ILIKE '%%mumbai%%' THEN 'Mumbai'
      WHEN j.location ILIKE '%%kolkata%%' THEN 'Kolkata'
      WHEN j.location ILIKE '%%ahmedabad%%' THEN 'Ahmedabad'
      WHEN j.location ILIKE '%%coimbatore%%' THEN 'Coimbatore'
      WHEN j.location ILIKE '%%kochi%%' OR j.location ILIKE '%%trivandrum%%' THEN 'Kerala'
      ELSE 'Other India'
    END
"""


def india_overview(conn) -> dict:
    """India hiring structure: cities, functions, and who is hiring most."""
    out: dict = {}
    with conn.cursor() as cur:
        cur.execute(f"""
            SELECT {_INDIA_CITY_CASE} AS city, COUNT(*) AS postings,
                   COUNT(DISTINCT j.company) AS employers
            FROM jobs j WHERE j.is_active AND {_INDIA_PRED}
            GROUP BY 1 ORDER BY postings DESC;
        """)
        out["by_city"] = _rows(cur)

        cur.execute(f"""
            SELECT split_part(COALESCE(NULLIF(j.category_path,''),'unclassified'),'/',1) AS function,
                   COUNT(*) AS postings, COUNT(DISTINCT j.company) AS employers
            FROM jobs j WHERE j.is_active AND {_INDIA_PRED}
            GROUP BY 1 ORDER BY postings DESC LIMIT 12;
        """)
        out["by_function"] = _rows(cur)

        cur.execute(f"""
            SELECT j.company, ce.ticker, COUNT(*) AS postings
            FROM jobs j
            LEFT JOIN company_entities ce ON ce.raw_company = j.company
            WHERE j.is_active AND {_INDIA_PRED}
            GROUP BY j.company, ce.ticker ORDER BY postings DESC LIMIT 25;
        """)
        out["top_employers"] = _rows(cur)
    return out


def gcc_intensity(conn, limit: int = 30) -> list[dict]:
    """India share of each employer's global hiring - the GCC expansion signal.

    A multinational scaling its India capability centre shows up here long before it
    shows up in a filing, and the SHARE matters more than the count: a company moving
    from 5% to 25% of its openings into India is relocating capability, which is a
    margin story. The absolute count alone just re-measures company size.

    Only employers with enough global postings to make a share meaningful - a company
    with four openings, three of them in Pune, is not evidence of anything.
    """
    with conn.cursor() as cur:
        cur.execute(f"""
            WITH totals AS (
                SELECT company, COUNT(*) AS global_postings FROM jobs
                WHERE is_active GROUP BY company
            ),
            ind AS (
                SELECT j.company, COUNT(*) AS india_postings
                FROM jobs j WHERE j.is_active AND {_INDIA_PRED}
                GROUP BY j.company
            )
            SELECT t.company, ce.ticker, t.global_postings, i.india_postings,
                   ROUND(100.0 * i.india_postings / NULLIF(t.global_postings,0), 1) AS india_share_pct
            FROM totals t
            JOIN ind i ON i.company = t.company
            LEFT JOIN company_entities ce ON ce.raw_company = t.company
            WHERE t.global_postings >= 50
            ORDER BY i.india_postings DESC
            LIMIT %s;
        """, (limit,))
        return _rows(cur)


# Firms that bid for the same engineers as a quant shop. Curated, because "is this a
# trading firm" is not inferable from a job posting - and a peer list with a wrong member
# is worse than a short one when it is used to benchmark comp and headcount.
QUANT_PEERS = [
    "jane street", "optiver", "imc trading", "jump trading", "tower research capital",
    "worldquant", "quadeye securities", "graviton research capital",
    "alphagrep securities", "de shaw", "squarepoint capital", "millennium management",
    "citadel securities", "citadel", "hudson river trading",
    "qube research & technologies", "dolat capital", "irage capital",
]


def quant_talent_market(conn, city: str = "", peers: Optional[list] = None) -> dict:
    """What the trading firms are hiring for, and where.

    This is the buyers' own market: an Indian quant shop's most immediate competitive
    question is who else is bidding for the same people, at what seniority, with what
    skills. Resolved through company_entities so 'Tower Research Capital India' and
    'Tower Research Capital' are one firm rather than two.
    """
    peers = peers or QUANT_PEERS
    # A single ILIKE on the raw string was wrong: "Bengaluru" and "Bangalore" are the
    # same city under two spellings and BOTH are live in this corpus, so filtering on one
    # returned almost nothing and read as "the quant firms are not hiring here". Reuses
    # taxonomy.CITY_ALIASES, which dashboard.py already treats as authoritative for
    # exactly this reason.
    city_clause = ""
    params: list = [peers]
    if city:
        try:
            from taxonomy import CITY_ALIASES
        except Exception:
            CITY_ALIASES = {}
        key = city.strip().lower()
        variants = None
        for canonical, alts in (CITY_ALIASES or {}).items():
            pool = [canonical.lower()] + [a.lower() for a in alts]
            if key in pool or any(key in p for p in pool):
                variants = pool
                break
        variants = variants or [key]
        city_clause = " AND (" + " OR ".join(["j.location ILIKE %s"] * len(variants)) + ")"
        params.extend(f"%{v}%" for v in variants)

    out: dict = {"peers_matched": [], "by_firm": [], "skills": [], "seniority": []}
    with conn.cursor() as cur:
        cur.execute(f"""
            SELECT ce.canonical AS firm, COUNT(*) AS postings,
                   COUNT(DISTINCT j.location) AS locations
            FROM jobs j
            JOIN company_entities ce ON ce.raw_company = j.company
            WHERE j.is_active AND ce.canonical = ANY(%s){city_clause}
            GROUP BY ce.canonical ORDER BY postings DESC;
        """, params)
        out["by_firm"] = _rows(cur)
        out["peers_matched"] = [r["firm"] for r in out["by_firm"]]

        cur.execute(f"""
            SELECT skill, COUNT(*) AS postings, COUNT(DISTINCT ce.canonical) AS firms
            FROM jobs j
            JOIN company_entities ce ON ce.raw_company = j.company,
                 LATERAL unnest(COALESCE(j.tech_stack, ARRAY[]::text[])) AS skill
            WHERE j.is_active AND ce.canonical = ANY(%s){city_clause}
            GROUP BY skill ORDER BY postings DESC LIMIT 20;
        """, params)
        out["skills"] = _rows(cur)

        cur.execute(f"""
            SELECT COALESCE(j.role_type,'unclassified') AS seniority, COUNT(*) AS postings
            FROM jobs j
            JOIN company_entities ce ON ce.raw_company = j.company
            WHERE j.is_active AND ce.canonical = ANY(%s){city_clause}
            GROUP BY 1 ORDER BY postings DESC;
        """, params)
        out["seniority"] = _rows(cur)
    return out


def it_services_headcount_proxy(conn) -> list[dict]:
    """Indian IT services, where posting volume is an unusually direct revenue proxy.

    For TCS/Infosys/Wipro/HCL/LTM headcount IS the product - revenue is billed people -
    so open positions track demand far more tightly than they do at a product company,
    where a role is an investment against a roadmap. Grouped by ticker so a firm's
    subsidiaries and regional arms count once.
    """
    tickers = ["TCS", "INFY", "WIPRO", "HCLTECH", "LTM", "TECHM", "MPHASIS",
               "COFORGE", "PERSISTENT", "BSOFT", "HEXT", "CYIENT", "ZENSARTECH"]
    with conn.cursor() as cur:
        cur.execute(f"""
            SELECT ce.ticker, ce.canonical, COUNT(*) AS open_roles,
                   COUNT(*) FILTER (WHERE {_INDIA_PRED}) AS india_roles,
                   ROUND(AVG(EXTRACT(EPOCH FROM (NOW() - j.scraped_at))/86400.0)::numeric,1) AS avg_days_open
            FROM jobs j
            JOIN company_entities ce ON ce.raw_company = j.company
            WHERE j.is_active AND ce.ticker = ANY(%s)
            GROUP BY ce.ticker, ce.canonical
            ORDER BY open_roles DESC;
        """, (tickers,))
        return _rows(cur)

# ---------------------------------------------------------------------------
# 7. Desk-side aggregates. Positioned against AlphaSense/Bloomberg as a supplement:
#    those carry filings, transcripts and sell-side notes - all of which are the
#    company TELLING you something, on the company's schedule. Hiring is observed
#    behaviour, published continuously, and it moves first because a firm must recruit
#    the capability a quarter or two before the revenue or the product ships.
#
#    Everything here aggregates to a TICKER (via company_entities), because a research
#    desk works in instruments, not employer strings.
# ---------------------------------------------------------------------------

def _symbol(text: str) -> str:
    """A typed ticker -> the stored symbol (entities.resolve_symbol): 'sie' -> 'SIE.DE'.
    An unknown or ambiguous one is passed through upper-cased and simply matches nothing."""
    try:
        import entities
    except ImportError:                      # imported as scraper.signals
        from scraper import entities
    return entities.resolve_symbol(text) or (text or "").strip().upper()


def sector_index(conn, tickers: list[str], label: str = "") -> dict:
    """A hiring index over a basket, aggregated by issuer.

    Deliberately reports breadth (how many constituents are hiring at all) alongside
    the total: a total dominated by one name is a single-stock story wearing a sector
    costume, and a desk needs to see which it is holding.
    """
    tickers = [_symbol(t) for t in tickers]
    with conn.cursor() as cur:
        cur.execute("""
            SELECT ce.ticker, ce.canonical,
                   COUNT(*) AS open_roles,
                   COUNT(*) FILTER (WHERE j.scraped_at >= NOW() - INTERVAL '7 days') AS added_7d,
                   ROUND(AVG(EXTRACT(EPOCH FROM (NOW() - j.scraped_at))/86400.0)::numeric,1) AS avg_days_open
            FROM jobs j
            JOIN company_entities ce ON ce.raw_company = j.company
            WHERE j.is_active AND ce.ticker = ANY(%s)
            GROUP BY ce.ticker, ce.canonical
            ORDER BY open_roles DESC;
        """, (tickers,))
        rows = _rows(cur)

    total = sum(r["open_roles"] for r in rows)
    top = rows[0]["open_roles"] if rows else 0
    return {
        "label": label or "basket",
        "requested": len(tickers),
        "constituents_with_postings": len(rows),
        "total_open_roles": total,
        # Concentration: 1.0 means the whole "index" is one company.
        "top_constituent_share": round(top / total, 3) if total else None,
        "constituents": rows,
        "coverage_warning": (
            None if len(rows) >= max(3, len(tickers) // 2)
            else f"only {len(rows)} of {len(tickers)} constituents have any postings in "
                 f"the index - treat this basket as unrepresentative, not as a decline"),
    }


def function_mix_shift(conn, ticker: str) -> dict:
    """Where an issuer is adding people, as shares of its own openings.

    The mix is the readable part. Sales-led hiring is a revenue push; engineering-led is
    a product cycle; a swing into operations usually means capacity or fulfilment. The
    headline count cannot separate any of those, and it is also the number most polluted
    by our own crawl coverage - shares are far more robust to that.
    """
    ticker = _symbol(ticker)
    with conn.cursor() as cur:
        cur.execute("""
            SELECT split_part(COALESCE(NULLIF(j.category_path,''),'unclassified'),'/',1) AS function,
                   COUNT(*) AS roles
            FROM jobs j
            JOIN company_entities ce ON ce.raw_company = j.company
            WHERE j.is_active AND ce.ticker = %s
            GROUP BY 1 ORDER BY roles DESC;
        """, (ticker,))
        rows = _rows(cur)
    total = sum(r["roles"] for r in rows) or 1
    for r in rows:
        r["share_pct"] = round(100.0 * r["roles"] / total, 1)
    return {"ticker": ticker, "total_open_roles": total, "functions": rows}


# Supply-chain layers, for the semiconductor read specifically. The cycle shows up at
# different layers at different times - EDA and equipment lead, fabs follow, and the
# fabless designers sit in between - so the LAYER a firm sits in is the interesting axis,
# not its market cap.
SEMI_LAYERS = {
    "eda_tools":    ["CDNS", "SNPS"],
    "equipment":    ["AMAT", "KLAC", "ASML.AS"],
    "foundry":      ["TSM"],
    "fabless":      ["NVDA", "AMD", "QCOM", "AVGO", "MRVL", "NXPI"],
    "idm_memory":   ["INTC", "MU", "TXN", "ADI", "IFX.DE", "6723.T"],
    "ip":           ["ARM"],
}


def semiconductor_cycle(conn) -> dict:
    """Semiconductor hiring by supply-chain layer.

    Reported per layer because an aggregate over the whole sector hides the thing worth
    knowing: equipment and EDA hiring turning while fabless is still flat is a different
    trade from all of them moving together.
    """
    out = {}
    for layer, tickers in SEMI_LAYERS.items():
        idx = sector_index(conn, tickers, label=layer)
        out[layer] = {
            "total_open_roles": idx["total_open_roles"],
            "constituents_with_postings": idx["constituents_with_postings"],
            "requested": idx["requested"],
            "constituents": {c["ticker"]: c["open_roles"] for c in idx["constituents"]},
            "coverage_warning": idx["coverage_warning"],
        }
    return out


# NSE baskets a Mumbai desk actually trades.
NSE_BASKETS = {
    "it_services": ["TCS", "INFY", "WIPRO", "HCLTECH", "LTM", "TECHM", "MPHASIS",
                    "COFORGE", "PERSISTENT", "BSOFT", "HEXT", "CYIENT"],
    "banks":       ["HDFCBANK", "ICICIBANK", "AXISBANK", "KOTAKBANK", "SBIN", "INDUSINDBK"],
    "auto":        ["TMPV", "TMCV", "M&M", "MARUTI", "BAJAJ-AUTO"],
    "pharma":      ["SUNPHARMA", "DRREDDY", "CIPLA", "DIVISLAB", "BIOCON"],
    "new_economy": ["ETERNAL", "PAYTM", "POLICYBZR", "NYKAA", "SWIGGY"],
    "psu_defence": ["HAL", "BEL", "BHEL", "SAIL", "IOC", "ONGC", "NTPC", "COALINDIA"],
}


def nse_baskets(conn) -> dict:
    """NSE sector baskets, each carrying its own coverage warning.

    The warning is not decoration. Indian IT services is the most obvious hiring trade on
    the NSE and our coverage of it is currently poor - TCS, Infosys and HCLTech run
    bespoke portals (iBegin/NextStep and their own career sites) that this pipeline cannot
    read, a gap CLAUDE.md already records as measured and unsolved. A desk must see that
    on the number, not discover it after trading on it.
    """
    return {name: sector_index(conn, tickers, label=name)
            for name, tickers in NSE_BASKETS.items()}

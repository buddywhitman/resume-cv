"""Dated, reproducible metrics for decks and data rooms (#227, #228). Read-only, aggregates only.

Every figure in a pitch asset must come from here or be labelled as a founder input. The
output is Markdown with the run time, so a number can always be traced to a query and a day.
No emails, names or per-user rows are ever printed.

    docker exec -i job-scraper-dashboard python - < scripts/audits/metrics_ledger.py
"""
import datetime as dt
import os

import psycopg2

import market_export as M

NOW = dt.datetime.now(dt.timezone.utc)
RO = "-c default_transaction_read_only=on -c statement_timeout=90000"
db = os.getenv("DATABASE_URL")
c = psycopg2.connect(db, options=RO)
c.autocommit = True


def one(sql, params=None, default=None):
    try:
        with c.cursor() as cur:
            cur.execute(sql, params or ())
            r = cur.fetchone()
            return r[0] if r else default
    except Exception as e:                      # one broken query must not hide the rest
        c.rollback() if not c.autocommit else None
        return f"unavailable ({type(e).__name__})"


def rows(sql, params=None):
    try:
        with c.cursor() as cur:
            cur.execute(sql, params or ())
            return cur.fetchall()
    except Exception as e:
        return [(f"unavailable ({type(e).__name__})", None)]


def fmt(v):
    return f"{v:,}" if isinstance(v, int) else str(v)


L = [f"# Metrics ledger", "", f"Generated {NOW:%Y-%m-%d %H:%M} UTC, read-only, aggregates only.", ""]


def section(title, items):
    L.append(f"## {title}")
    L.append("")
    L.append("| Metric | Value | Note |")
    L.append("|---|---|---|")
    for name, val, note in items:
        L.append(f"| {name} | {fmt(val)} | {note} |")
    L.append("")


# --- data ---------------------------------------------------------------------------------
live = one("SELECT count(*) FROM jobs WHERE is_active")
employers = one("SELECT count(DISTINCT company) FROM jobs WHERE is_active")
boards = one("SELECT count(DISTINCT target_id) FROM jobs WHERE is_active AND target_id IS NOT NULL")
catalog = one("SELECT count(*) FROM target_health")
healthy = one("SELECT count(*) FROM target_health WHERE status = 'ok'")
countries = one("SELECT count(DISTINCT location_scope) FROM jobs WHERE is_active AND location_scope <> ''")
total_rows = one("SELECT count(*) FROM jobs")
fresh24 = one("SELECT count(*) FROM jobs_now WHERE is_active AND last_seen_at >= NOW() - INTERVAL '24 hours'")
section("Data", [
    ("Live postings", live, "is_active rows"),
    ("Employers with a live posting", employers, "distinct company strings, not entities"),
    ("Careers boards with a live posting", boards, "distinct target_id"),
    ("Boards in the catalogue", catalog, "target_health rows"),
    ("Catalogue boards with status ok", healthy, "status = 'ok' at run time"),
    ("Location scopes with live postings", countries, "location_scope values"),
    ("Live postings seen in the last 24 h", fresh24, "last_seen_at; a freshness measure"),
    ("All postings ever stored", total_rows, "includes closed rows"),
])

# --- by method ----------------------------------------------------------------------------
by_method = rows("""SELECT h.scrape_method, count(DISTINCT h.target_id), count(*)
                    FROM jobs j JOIN target_health h ON h.target_id = j.target_id
                    WHERE j.is_active GROUP BY 1 ORDER BY 3 DESC LIMIT 12""")
L += ["## Live postings by source type", "", "| Source | Boards | Live postings |", "|---|---|---|"]
for m, b, n in by_method:
    L.append(f"| {m} | {fmt(b)} | {fmt(n)} |")
L.append("")

# --- panel and tickers --------------------------------------------------------------------
panel_days = one("SELECT count(DISTINCT snapshot_date) FROM company_daily")
panel_first = one("SELECT min(snapshot_date) FROM company_daily")
panel_last = one("SELECT max(snapshot_date) FROM company_daily WHERE observed")
tickers = one("SELECT count(DISTINCT upper(ticker)) FROM company_entities WHERE ticker IS NOT NULL")
mapped = one("""WITH a AS (SELECT company, count(*) n FROM jobs WHERE is_active GROUP BY 1)
                SELECT round(100.0 * sum(n) FILTER (WHERE e.ticker IS NOT NULL) / NULLIF(sum(n), 0), 1)
                FROM a LEFT JOIN company_entities e ON e.raw_company = a.company""")
entities = one("SELECT count(*) FROM company_entities")
section("Panel and tickers", [
    ("Panel snapshot days", panel_days, "company_daily distinct dates"),
    ("Panel first day", panel_first, "history depth is the main buyer concern"),
    ("Panel latest observed day", panel_last, ""),
    ("Distinct tickers mapped", tickers, "reviewed index constituents; 36 rejections enforced"),
    ("Share of live postings mapped to a ticker (%)", mapped, "by posting count"),
    ("Entity rows", entities, "company_entities"),
])

# --- users and revenue (aggregates only) ---------------------------------------------------
users = one("SELECT count(*) FROM users")
internal = one("SELECT count(*) FROM users WHERE lower(email) LIKE '%%@guaqai.me'")
first_user = one("SELECT min(created_at)::date FROM users")
s7 = one("SELECT count(*) FROM users WHERE created_at >= NOW() - INTERVAL '7 days'")
s30 = one("SELECT count(*) FROM users WHERE created_at >= NOW() - INTERVAL '30 days'")
tiers = rows("SELECT COALESCE(plan_tier, 'free'), count(*) FROM users GROUP BY 1 ORDER BY 2 DESC")
onboarded = one("SELECT count(*) FROM user_preferences WHERE onboarding_completed")
alerts_on = one("SELECT count(*) FROM email_alert_state WHERE enabled")
refs = one("SELECT count(*) FROM referrals")
refs_paid = one("SELECT count(*) FROM referrals WHERE converted_pro")
items = [
    ("Registered users", users, "all rows in users, includes staff and test accounts"),
    ("  of which @guaqai.me addresses", internal, "internal accounts, to subtract when quoting traction"),
    ("First signup", first_user, ""),
    ("Signups, last 7 days", s7, ""),
    ("Signups, last 30 days", s30, ""),
]
for t, n in tiers:
    items.append((f"Plan tier: {t}", n, "plan_tier"))
items += [
    ("Onboarding completed", onboarded, "user_preferences.onboarding_completed"),
    ("Email alerts enabled", alerts_on, ""),
    ("Referrals recorded", refs, ""),
    ("Referrals that converted to a paid plan", refs_paid, ""),
]
section("Users (aggregates; billing is the source of truth for revenue)", items)
L.append("Revenue, MRR and churn are NOT computed here: they must come from the billing "
         "provider's dashboard, because plan_tier is written only by its webhook and an "
         "export is the evidence a buyer or investor will ask for.")
L.append("")

# --- market-os export ---------------------------------------------------------------------
try:
    m = psycopg2.connect(M.marketos_url(db), options=RO)
    m.autocommit = True
    with m.cursor() as cur:
        cur.execute("SELECT count(*), count(DISTINCT symbol), count(DISTINCT asof_ts::date), "
                    "max(asof_ts)::date FROM marketos.features WHERE family = 'employed_hiring'")
        n, syms, days, last = cur.fetchone()
    section("Point-in-time export (marketos.features, family employed_hiring)", [
        ("Rows", n, "symbol x day"),
        ("Symbols", syms, "US and NSE tickers; other exchanges skipped"),
        ("Days", days, ""),
        ("Latest asof", last, ""),
    ])
except Exception as e:
    L += ["## Point-in-time export", "", f"unavailable ({type(e).__name__})", ""]

print("\n".join(L))

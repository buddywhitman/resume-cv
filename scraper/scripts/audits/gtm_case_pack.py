"""Per-ticker coverage report and worked cases for buyer material (#227). Read-only.

    docker exec -i job-scraper-dashboard python - < scripts/audits/gtm_case_pack.py > out.md

COVERAGE TIERS (deliberately coarse; a score with false precision would be the first thing a
buyer's analyst attacks)
  A  observed on at least 90% of the last 28 snapshot days, no coverage step or new board in
     that window, under 25% of roles from sources whose access terms are under review
  B  observed on at least 70% of days, at most one event, under 50% from sources under review
  C  anything else

"Sources under review" are the vendors in docs/gtm/ats-terms-review.md whose access is not yet
confirmed in writing (SmartRecruiters, Workday). The list is a parameter, not a verdict.
"""
import datetime as dt
import os

import psycopg2

import intel

RO = "-c default_transaction_read_only=on -c statement_timeout=120000"
UNDER_REVIEW = ("smartrecruiters_api", "workday_api")
TOP_FOR_EVENTS = 60
NOW = dt.datetime.now(dt.timezone.utc)
c = psycopg2.connect(os.getenv("DATABASE_URL"), options=RO)
c.autocommit = True

out = [f"# Coverage report and worked cases", "",
       f"Generated {NOW:%Y-%m-%d %H:%M} UTC. Read-only. Tiers are defined in the script header.", ""]

with c.cursor() as cur:
    cur.execute("""
        WITH m AS (SELECT upper(ticker) t, raw_company, canonical FROM company_entities
                   WHERE ticker IS NOT NULL)
        SELECT m.t, min(m.canonical), count(*) roles, count(DISTINCT j.target_id) boards,
               count(*) FILTER (WHERE h.scrape_method = ANY(%s)) restricted,
               max(j.last_seen_at)
        FROM jobs_now j JOIN m ON m.raw_company = j.company
        LEFT JOIN target_health h ON h.target_id = j.target_id
        WHERE j.is_active GROUP BY 1 HAVING count(*) >= 25 ORDER BY 3 DESC""", (list(UNDER_REVIEW),))
    base = cur.fetchall()
    cur.execute("""
        WITH m AS (SELECT upper(ticker) t, raw_company FROM company_entities WHERE ticker IS NOT NULL),
             d AS (SELECT DISTINCT snapshot_date FROM company_daily
                   WHERE snapshot_date >= CURRENT_DATE - 28 AND snapshot_date < CURRENT_DATE)
        SELECT m.t, avg(c.observed::int)
        FROM company_daily c JOIN m ON m.raw_company = c.company
        WHERE c.snapshot_date IN (SELECT snapshot_date FROM d) GROUP BY 1""")
    observed = {t: float(v) for t, v in cur.fetchall()}

rows = []
for i, (t, name, roles, boards, restricted, last_seen) in enumerate(base):
    events = None
    if i < TOP_FOR_EVENTS:
        try:
            ent = intel.resolve_entity(c, "T:" + t)
            ser = intel.series(c, ent["companies"], 28)["series"]
            events = sum(int(r.get("coverage_steps") or 0) + int(r.get("new_boards") or 0)
                         for r in ser)
        except Exception:
            events = None
    obs = observed.get(t)
    rest = restricted / roles if roles else 0
    if obs is not None and obs >= 0.9 and (events == 0) and rest < 0.25:
        tier = "A"
    elif obs is not None and obs >= 0.7 and (events is None or events <= 1) and rest < 0.5:
        tier = "B"
    else:
        tier = "C"
    hrs = round((NOW - last_seen).total_seconds() / 3600) if last_seen else None
    rows.append((t, name, roles, boards, round(rest * 100), obs, events, hrs, tier))

from collections import Counter
tc = Counter(r[-1] for r in rows)
out += ["## Summary", "", f"{len(rows)} tickers with at least 25 live roles: "
        f"A {tc['A']}, B {tc['B']}, C {tc['C']}.", "",
        "Events are counted only for the 60 largest tickers (blank elsewhere, which cannot "
        "earn tier A).", "",
        "| Ticker | Name | Live roles | Boards | % roles from sources under review | "
        "Observed (28d) | Events (28d) | Hours since last seen | Tier |",
        "|---|---|---|---|---|---|---|---|---|"]
for t, name, roles, boards, rest, obs, events, hrs, tier in rows[:100]:
    out.append(f"| {t} | {name} | {roles:,} | {boards} | {rest} | "
               f"{'' if obs is None else f'{obs:.2f}'} | {'' if events is None else events} | "
               f"{'' if hrs is None else hrs} | {tier} |")
out.append("")

# --- worked cases ---------------------------------------------------------------------------
def series_table(title, comps, days=40, dim=None, key=""):
    s = intel.series(c, comps, days, dim, key)["series"]
    out.append(f"### {title}")
    out.append("")
    out.append("| Date | Index | Level | Coverage steps | New boards | Tag steps |")
    out.append("|---|---|---|---|---|---|")
    for r in s[-25:]:
        out.append(f"| {r['d']} | {r['index']} | {r['level'] if r['level'] is not None else ''} | "
                   f"{r['coverage_steps']} | {r['new_boards']} | {r.get('tag_steps', 0)} |")
    out.append("")


out += ["## Worked cases", "",
        "Each case shows the series with the flags that apply. None is a prediction; price "
        "outcomes are deliberately absent.", ""]
for tk, label in (("NVDA", "Case 1: a read change that looks like a hiring collapse"),
                  ("JPM", "Case 2: a large, steady series with few events"),
                  ("MSFT", "Case 3: a feed that rotates (same-day closes)")):
    try:
        ent = intel.resolve_entity(c, "T:" + tk)
        out += [f"## {label}", ""]
        series_table(f"{tk} open roles, same-store index and flags", ent["companies"])
        lc = intel.lifecycle(c, ent["companies"], 90)
        out += [f"Lifecycle ({tk}, 90 days): median {lc['closed']['median_days_open']} days open, "
                f"{lc['closed']['n']:,} closed rows, "
                f"{(lc['closed']['share_closed_same_day'] or 0) * 100:.0f}% closed the same day, "
                f"repost rate {(lc['closed']['repost_rate'] or 0) * 100:.1f}%.", ""]
    except Exception as e:
        c.rollback()
        out += [f"## {label}", "", f"unavailable ({type(e).__name__})", ""]

try:
    out += ["## Case 4: a skill series and its tagging break", ""]
    r = intel.skill_momentum(c, ["databricks", "snowflake", "aws"], None, 40)
    out += [f"Tagging breaks: {', '.join(r['tagging_breaks']) or 'none'}; momentum measured "
            f"from {r['momentum_valid_from']}.", ""]
    for sk in r["skills"]:
        out += [f"- {sk['skill']}: share index {sk['share_index_now']} "
                f"(mention share {sk['mention_share_now']}%)"]
    out.append("")
except Exception as e:
    out += [f"unavailable ({type(e).__name__})", ""]

# --- cohorts ----------------------------------------------------------------------------------
with c.cursor() as cur:
    cur.execute("""
        SELECT date_trunc('week', u.created_at)::date wk, count(*) signups,
               count(*) FILTER (WHERE p.onboarding_completed) onboarded,
               count(*) FILTER (WHERE COALESCE(u.plan_tier, 'free') <> 'free') paid
        FROM users u LEFT JOIN user_preferences p ON p.user_id = u.id
        GROUP BY 1 ORDER BY 1""")
    coh = cur.fetchall()
out += ["## Signup cohorts (by signup week; activity retention needs event data)", "",
        "| Week of | Signups | Onboarded | Paid today |", "|---|---|---|---|"]
for wk, n, ob, paid in coh:
    out.append(f"| {wk} | {n} | {ob} | {paid} |")
out.append("")
print("\n".join(out))

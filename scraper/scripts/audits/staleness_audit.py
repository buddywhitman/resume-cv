"""Read-only audit: how stale is the active index, really, and how many rows are cross-board twins?

Why this exists. The admin console's freshness table buckets active rows by `scraped_at`, which is
set once when a row is first inserted and never moves (`touch_seen` and the upsert advance
`last_seen_at`). A role the employer's board still lists this morning therefore shows as "over 30
days". This script measures the three things that matter instead:

  1. age since a scrape last CONFIRMED the row (`last_seen_at`), next to the console's `scraped_at`;
  2. where the unconfirmed rows come from (which targets, which scrape method, which health status),
     and what the liveness sweep has concluded about them (`job_liveness`);
  3. the same role stored more than once across boards: an aggregator copy beside the employer's own
     careers-page row, and the same employer role under two targets.

It writes nothing. Run it inside the worker so it reads production:

    docker exec -i job-scraper-worker nice -n 15 python - < scripts/audits/staleness_audit.py

Prints Markdown, then a JSON block between `<<JSON` and `JSON>>` markers for the artifact.
"""
import json
import os
import sys

import psycopg2

DSN = os.getenv("DATABASE_URL")
if not DSN:
    sys.exit("DATABASE_URL is not set")

# Same normalisation on both sides of every twin comparison: letters and digits only, lower case.
NORM = "lower(regexp_replace({c}, '[^a-zA-Z0-9]+', '', 'g'))"
# The employer name with its legal suffix dropped, so "Acme Inc." on a job board meets "Acme" on the
# careers page.
COMPANY = NORM.format(c=("regexp_replace(lower(company), "
                         "'\\m(inc|llc|ltd|limited|corp|corporation|gmbh|plc|co|company|pvt|private|ag|sa|bv|lp)\\M\\.?', '', 'g')"))
TITLE = NORM.format(c="title")
LOCATION = NORM.format(c="COALESCE(location,'')")

conn = psycopg2.connect(DSN)
conn.set_session(readonly=True, autocommit=True)
cur = conn.cursor()
cur.execute("SET statement_timeout = '240s'")

out = {}
md = []


def q(sql, params=None):
    cur.execute(sql, params or ())
    return cur.fetchall()


def table(title, header, rows):
    md.append(f"\n### {title}\n")
    md.append("| " + " | ".join(header) + " |")
    md.append("|" + "|".join("---" for _ in header) + "|")
    for r in rows:
        md.append("| " + " | ".join("" if v is None else str(v) for v in r) + " |")


def bucket_sql(col):
    return (
        f"CASE WHEN {col} > NOW() - INTERVAL '1 day' THEN '1 under 1d'"
        f" WHEN {col} > NOW() - INTERVAL '3 days' THEN '2 1-3d'"
        f" WHEN {col} > NOW() - INTERVAL '7 days' THEN '3 3-7d'"
        f" WHEN {col} > NOW() - INTERVAL '14 days' THEN '4 7-14d'"
        f" WHEN {col} > NOW() - INTERVAL '30 days' THEN '5 14-30d'"
        f" ELSE '6 over 30d' END"
    )


active = q("SELECT COUNT(*) FROM jobs WHERE is_active")[0][0]
out["active"] = active
md.append(f"# Staleness audit\n\nActive rows: **{active:,}**")

# 1. what the console shows vs what is true
scraped = q(f"SELECT {bucket_sql('scraped_at')} b, COUNT(*) FROM jobs WHERE is_active GROUP BY 1 ORDER BY 1")
seen = q(f"SELECT {bucket_sql('last_seen_at')} b, COUNT(*) FROM jobs_now WHERE is_active GROUP BY 1 ORDER BY 1")
out["by_scraped_at"] = dict(scraped)
out["by_last_seen_at"] = dict(seen)
sd, ld = dict(scraped), dict(seen)
table("Age of active rows: console (scraped_at) vs confirmed (last_seen_at)",
      ["bucket", "scraped_at (console)", "last_seen_at (confirmed)"],
      [(b[2:], f"{sd.get(b, 0):,}", f"{ld.get(b, 0):,}") for b in sorted(set(sd) | set(ld))])

# 2. unconfirmed rows: aggregator or ATS, and what the sweep decided
split = q(
    f"SELECT COALESCE(is_aggregator,false), {bucket_sql('last_seen_at')} b, COUNT(*)"
    " FROM jobs_now WHERE is_active GROUP BY 1,2 ORDER BY 1,2")
out["by_aggregator_and_seen"] = [[a, b, n] for a, b, n in split]
table("Confirmed age, aggregator rows vs employer-board rows",
      ["aggregator", "last confirmed", "rows"], [(a, b[2:], f"{n:,}") for a, b, n in split])

unconf = q(
    "SELECT COUNT(*) FROM jobs_now j WHERE j.is_active AND j.last_seen_at < NOW() - INTERVAL '7 days'")[0][0]
out["unconfirmed_7d"] = unconf
md.append(f"\nActive and not confirmed for 7+ days: **{unconf:,}** ({unconf / max(active, 1):.1%})")

try:
    lv = q(
        "SELECT COALESCE(l.state,'never checked'), COALESCE(l.reason,''), COUNT(*)"
        " FROM jobs_now j LEFT JOIN job_liveness l ON l.job_id = j.id"
        " WHERE j.is_active AND j.last_seen_at < NOW() - INTERVAL '7 days'"
        " GROUP BY 1,2 ORDER BY 3 DESC LIMIT 25")
    out["liveness_of_unconfirmed"] = [[s, r, n] for s, r, n in lv]
    table("Unconfirmed 7d+ rows by liveness-sweep state", ["state", "reason", "rows"],
          [(s, r, f"{n:,}") for s, r, n in lv])
except Exception as e:  # table may not exist on an old schema
    md.append(f"\n(job_liveness unavailable: {e})")

by_target = q(
    "SELECT j.target_id, COALESCE(t.scrape_method,'?'), COALESCE(t.status,'never run'),"
    " COALESCE(t.consecutive_failures,0), to_char(t.last_run_at,'MM-DD HH24:MI'),"
    " COUNT(*) AS n, COALESCE(t.jobs_found,0)"
    " FROM jobs_now j LEFT JOIN target_health t ON t.target_id = j.target_id"
    " WHERE j.is_active AND j.last_seen_at < NOW() - INTERVAL '7 days'"
    " GROUP BY 1,2,3,4,5,7 ORDER BY n DESC LIMIT 30")
out["top_unconfirmed_targets"] = [list(map(str, r)) for r in by_target]
table("Top targets holding unconfirmed 7d+ rows",
      ["target", "method", "health", "fails", "last run", "unconfirmed rows", "jobs_found last run"],
      [(a, b, c, d, e, f"{n:,}", g) for a, b, c, d, e, n, g in by_target])

by_status = q(
    "SELECT COALESCE(t.status,'never run'), COALESCE(t.scrape_method,'?'), COUNT(*)"
    " FROM jobs_now j LEFT JOIN target_health t ON t.target_id = j.target_id"
    " WHERE j.is_active AND j.last_seen_at < NOW() - INTERVAL '7 days'"
    " GROUP BY 1,2 ORDER BY 3 DESC LIMIT 25")
out["unconfirmed_by_health_and_method"] = [[a, b, n] for a, b, n in by_status]
table("Unconfirmed 7d+ rows by target health and scrape method", ["health", "method", "rows"],
      [(a, b, f"{n:,}") for a, b, n in by_status])

closed = q(
    "SELECT COALESCE(closed_reason,'(none)'), COUNT(*) FROM jobs"
    " WHERE closed_at > NOW() - INTERVAL '30 days' GROUP BY 1 ORDER BY 2 DESC")
out["closed_last_30d"] = [[a, n] for a, n in closed]
table("Retired in the last 30 days", ["closed_reason", "rows"], [(a, f"{n:,}") for a, n in closed])

# 3. twins
agg_total = q("SELECT COUNT(*) FROM jobs WHERE is_active AND is_aggregator")[0][0]
out["aggregator_active"] = agg_total
md.append(f"\nActive aggregator rows: **{agg_total:,}** ({agg_total / max(active, 1):.1%})")

twin_sql = f"""
WITH k AS (
  SELECT id, target_id, COALESCE(is_aggregator,false) AS agg, {COMPANY} AS c, {TITLE} AS t,
         {LOCATION} AS l, last_seen_at
  FROM jobs_now WHERE is_active AND title IS NOT NULL AND company IS NOT NULL
), g AS (
  SELECT c, t{{sel}},
         COUNT(*) FILTER (WHERE agg) AS agg_rows,
         COUNT(*) FILTER (WHERE NOT agg) AS own_rows,
         COUNT(DISTINCT target_id) FILTER (WHERE NOT agg) AS own_targets
  FROM k GROUP BY c, t{{grp}}
)
SELECT {{select}} FROM g WHERE {{where}}
"""
for label, grp in (("title+company", ""), ("title+company+location", ", l")):
    n_agg = q(twin_sql.format(grp=grp, sel=grp, select="COALESCE(SUM(agg_rows),0)", where="agg_rows > 0 AND own_rows > 0"))[0][0]
    n_x = q(twin_sql.format(grp=grp, sel=grp, select="COALESCE(SUM(own_rows - 1),0)", where="own_targets > 1"))[0][0]
    n_in = q(twin_sql.format(grp=grp, sel=grp, select="COALESCE(SUM(own_rows - 1),0)", where="own_targets = 1 AND own_rows > 1"))[0][0]
    out[f"twins[{label}]"] = {"aggregator_copies_of_an_employer_row": int(n_agg),
                               "extra_rows_same_role_across_targets": int(n_x),
                               "extra_rows_same_role_within_one_target": int(n_in)}
    md.append(f"\n**Twins by {label}**: aggregator copies that also exist on an employer board: "
              f"**{int(n_agg):,}**; extra employer rows for one role across different targets: "
              f"**{int(n_x):,}**; extra rows within a single target: **{int(n_in):,}**")

samples = q(f"""
WITH k AS (
  SELECT id, company, title, url, location, target_id, COALESCE(is_aggregator,false) AS agg,
         last_seen_at, {COMPANY} AS c, {TITLE} AS t, {LOCATION} AS l
  FROM jobs_now WHERE is_active AND title IS NOT NULL AND company IS NOT NULL
), pairs AS (
  SELECT a.company, a.title, a.location, a.url AS aggregator_url, a.target_id AS agg_target,
         o.url AS employer_url, o.target_id AS own_target, a.last_seen_at AS agg_seen, o.last_seen_at AS own_seen
  FROM k a JOIN k o ON o.c = a.c AND o.t = a.t AND o.l = a.l AND NOT o.agg
  WHERE a.agg
)
SELECT * FROM pairs ORDER BY random() LIMIT 12
""")
out["twin_samples"] = [[str(v) for v in r] for r in samples]
table("Sample aggregator rows with an employer-board twin (probe these by hand)",
      ["company", "title", "location", "aggregator url", "agg target", "employer url", "employer target", "agg seen", "employer seen"],
      [(r[0][:28], r[1][:40], (r[2] or "")[:22], r[3][:70], r[4], r[5][:70], r[6],
        str(r[7])[:16], str(r[8])[:16]) for r in samples])

samp2 = q(
    "SELECT j.company, j.title, j.url, j.target_id, to_char(j.last_seen_at,'YYYY-MM-DD'),"
    " COALESCE(l.state,'never checked')"
    " FROM jobs_now j LEFT JOIN job_liveness l ON l.job_id = j.id"
    " WHERE j.is_active AND NOT COALESCE(j.is_aggregator,false)"
    " AND j.last_seen_at < NOW() - INTERVAL '14 days' ORDER BY random() LIMIT 15")
out["unconfirmed_samples"] = [[str(v) for v in r] for r in samp2]
table("Sample employer-board rows unconfirmed for 14+ days (probe these by hand)",
      ["company", "title", "url", "target", "last seen", "sweep"],
      [(r[0][:26], r[1][:38], r[2][:80], r[3], r[4], r[5]) for r in samp2])

print("\n".join(md))
print("\n<<JSON")
print(json.dumps(out, default=str))
print("JSON>>")

"""Re-attribute SmartRecruiters rows that were filed under the wrong employer.

What happened
-------------
SmartRecruiters served other companies' postings under a handful of boards
(optimus-prime, visteon, prodrive, segger, wandelbots). The scraper labelled each one
with the scraping target's name, and `discover_targets.py` then read those rows, saw
URLs for boards it did not know (jobs.smartrecruiters.com/GroupementMousquetaires/...)
and added each board under the row's company - "Optimus Prime". 102 boards went in like
that, and the 2026-10-11 scrape filed ~40,000 roles from Intermarche, Greene King, JYSK,
Inetum, Ramboll and others under five names. Both writers are fixed (the scraper drops
postings whose company identifier is not the board's; discovery takes the name from
the ATS). This repairs the rows those writers already produced.

The employer of a SmartRecruiters posting is a fact the URL carries: the company
identifier in jobs.smartrecruiters.com/<identifier>/<id>. The name for that identifier
comes from the catalogue when a target scrapes that board, else from SmartRecruiters
itself (the API's company.name, checked to belong to the same identifier). Nothing is
guessed: a row is relabelled only when its company disagrees with that name.

Two boards name no employer at all - "HR Dpt." and Jobs for Humanity, which posts for
unnamed partner employers. Their rows are retired instead: an unidentified employer is
worse than no row.

    python fix_cross_board_employers.py                 # report
    python fix_cross_board_employers.py --apply         # relabel + retire, writes an undo file
    python fix_cross_board_employers.py --apply --panel # also correct company_daily history
    python fix_cross_board_employers.py --undo FILE     # restore from an undo file

Idempotent: a second --apply changes nothing.
"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..")); from crawl_policy import BOT_UA  # noqa: E402,E401
import argparse
import concurrent.futures as cf
import gzip
import json
import os
import re
import sys
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import psycopg2
import psycopg2.extras
from dotenv import load_dotenv

HERE = Path(__file__).parent.parent.parent
UA = BOT_UA
SR_URL_RE = re.compile(r"^https?://jobs\.smartrecruiters\.com/([^/?#]+)/", re.I)
SR_API_RE = re.compile(r"api\.smartrecruiters\.com/v1/companies/([^/?#]+)", re.I)

# Boards whose postings do not name a real employer.
UNIDENTIFIED = {"hrdpt", "jobsforhumanity"}


def squash(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def names_agree(a, b):
    """Same employer written two ways ('Bosch India (RBEI)' / 'Bosch Group',
    'Domino's' / 'Dominos'). Only used to decide whether to LEAVE a row alone, never to
    merge two names, so a loose test errs towards changing nothing."""
    a, b = squash(a), squash(b)
    if not a or not b:
        return False
    return a in b or b in a or a[:5] == b[:5]


def sr_ident(target):
    if target.get("scrape_method") != "smartrecruiters_api":
        return None
    ident = target.get("smartrecruiters_id")
    if not ident:
        m = SR_API_RE.search(target.get("scrape_url") or "")
        ident = m.group(1) if m else target["id"]
    return ident.lower()


def sr_name(ident):
    """The company name SmartRecruiters reports for a board, or None."""
    req = urllib.request.Request(
        f"https://api.smartrecruiters.com/v1/companies/{ident}/postings?limit=1",
        headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            d = json.loads(r.read().decode("utf-8", "replace"))
    except Exception:
        return None
    content = d.get("content") or []
    if not content:
        return None
    company = content[0].get("company") or {}
    if (company.get("identifier") or "").lower() != ident:
        return None
    return (company.get("name") or "").strip() or None


def plan(conn, targets):
    """Every active SmartRecruiters row whose company is not its board's employer."""
    by_ident = {}
    for t in targets:
        i = sr_ident(t)
        if i and i not in by_ident:
            by_ident[i] = (t["name"], t["id"])
    own = {t["id"]: sr_ident(t) for t in targets}
    # Aggregator and careers-page targets (LinkedIn, a page linking out) name the
    # employer themselves; their rows keep their own target and are never retired here.
    non_sr = {tid for tid, ident in own.items() if ident is None}

    with conn.cursor() as cur:
        cur.execute("SELECT id, target_id, company, url FROM jobs "
                    "WHERE is_active AND url ~* '^https?://jobs\\.smartrecruiters\\.com/';")
        rows = cur.fetchall()

    groups = defaultdict(list)
    for rid, tid, company, url in rows:
        m = SR_URL_RE.match(url)
        if m:
            groups[m.group(1).lower()].append((rid, tid, company))

    unknown = [i for i in groups if i not in by_ident and i not in UNIDENTIFIED]
    with cf.ThreadPoolExecutor(6) as ex:
        api_names = dict(zip(unknown, ex.map(sr_name, unknown)))

    relabel, retire, unresolved = [], [], Counter()
    for ident, members in groups.items():
        if ident in UNIDENTIFIED:
            retire += [(rid, tid, company, ident) for rid, tid, company in members
                       if tid not in non_sr]
            continue
        if ident in by_ident:
            name, new_tid = by_ident[ident]
        else:
            name, new_tid = api_names.get(ident), None
        for rid, tid, company in members:
            # A row from the board's own target, or one that already agrees, stays put.
            if own.get(tid) == ident and company == name:
                continue
            if name is None:
                if own.get(tid) not in (None, ident):
                    unresolved[ident] += 1
                continue
            if names_agree(company, name) and own.get(tid) in (None, ident):
                continue
            relabel.append((rid, tid, company, name,
                            tid if tid in non_sr else (new_tid or tid)))
    return relabel, retire, unresolved, len(rows)


def apply_rows(conn, relabel, retire):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    undo_path = HERE / f"cross_board_undo_{stamp}.json.gz"
    undo = {"relabel": [{"id": r[0], "target_id": r[1], "company": r[2]} for r in relabel],
            "retire": [{"id": r[0]} for r in retire]}
    with gzip.open(undo_path, "wt", encoding="utf-8") as f:
        json.dump(undo, f)
    with conn.cursor() as cur:
        for i in range(0, len(relabel), 2000):
            chunk = relabel[i:i + 2000]
            psycopg2.extras.execute_values(cur, """
                UPDATE jobs SET company = v.company, target_id = v.tid
                FROM (VALUES %s) AS v(id, company, tid) WHERE jobs.id = v.id;
            """, [(r[0], r[3], r[4]) for r in chunk])
        if retire:
            cur.execute("UPDATE jobs SET is_active = FALSE, closed_at = NOW(), "
                        "closed_reason = 'cleanup:cross_board' WHERE id = ANY(%s) AND is_active;",
                        ([r[0] for r in retire],))
    conn.commit()
    return undo_path


def undo_rows(conn, path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        undo = json.load(f)
    with conn.cursor() as cur:
        psycopg2.extras.execute_values(cur, """
            UPDATE jobs SET company = v.company, target_id = v.tid
            FROM (VALUES %s) AS v(id, company, tid) WHERE jobs.id = v.id;
        """, [(r["id"], r["company"], r["target_id"]) for r in undo["relabel"]])
        cur.execute("UPDATE jobs SET is_active = TRUE WHERE id = ANY(%s);",
                    ([r["id"] for r in undo["retire"]],))
    conn.commit()
    print(f"restored {len(undo['relabel'])} labels and {len(undo['retire'])} retired rows")


# company_daily is a point-in-time aggregate, so it cannot be rebuilt for a past day from
# today's table. It can be corrected exactly where it matters: the moved rows are known,
# each contributed to its old label on every snapshot since it was scraped, and the
# expressions below are market_panel's own. Subtract them from the old label, add them to
# the new one. Function/skill keys use today's tags, so the 10-13/10-14 retags show up a
# day or two early for these rows only. Runs after the relabel: median ages are read from
# the rows that carry each label now.
_DIMS = {
    "by_function": "split_part(j.category_path, '/', 1)",
    "by_seniority": "COALESCE(j.role_type, 'unclassified')",
    "by_country": "COALESCE(NULLIF(j.location_scope, ''), 'unspecified')",
    "by_city": "LOWER(TRIM(split_part(COALESCE(j.location, ''), ',', 1)))",
}


def _dim_counts(cur, d, dim_expr, where_extra=""):
    cur.execute(f"""
        SELECT m.old_company, m.new_company, {dim_expr} AS k, COUNT(*)
        FROM jobs j JOIN moved m ON m.id = j.id
        WHERE j.scraped_at < (%(d)s::date + 1) {where_extra}
        GROUP BY 1, 2, 3;""", {"d": d})
    out = defaultdict(Counter)
    for old, new, k, n in cur.fetchall():
        if k is not None:
            out[(old, new)][k] += n
    return out


def _skill_counts(cur, d):
    cur.execute("""
        SELECT m.old_company, m.new_company, skill, COUNT(*)
        FROM jobs j JOIN moved m ON m.id = j.id,
             LATERAL unnest(COALESCE(j.tech_stack, ARRAY[]::text[])) AS skill
        WHERE j.scraped_at < (%(d)s::date + 1)
        GROUP BY 1, 2, 3;""", {"d": d})
    out = defaultdict(Counter)
    for old, new, k, n in cur.fetchall():
        out[(old, new)][k] += n
    return out


def _visa_counts(cur, d):
    cur.execute("""
        SELECT m.old_company, m.new_company,
               COUNT(*) FILTER (WHERE j.visa_supported IS TRUE),
               COUNT(*) FILTER (WHERE j.visa_supported IS FALSE),
               COUNT(*) FILTER (WHERE j.visa_supported IS NULL)
        FROM jobs j JOIN moved m ON m.id = j.id
        WHERE j.scraped_at < (%(d)s::date + 1)
        GROUP BY 1, 2;""", {"d": d})
    return {(o, n): Counter({"stated_yes": a, "stated_no": b, "unstated": c})
            for o, n, a, b, c in cur.fetchall()}


def _add(base, delta, sign):
    out = Counter({k: v for k, v in (base or {}).items()})
    for k, v in delta.items():
        out[k] += sign * v
    return {k: v for k, v in out.items() if v > 0}


def repair_panel(conn, relabel, retire):
    """Move the relabelled rows' contribution between labels on every affected day, and
    take retired rows out of their label's history."""
    moves = [(r[0], r[2], r[3]) for r in relabel] + [(r[0], r[2], None) for r in retire]
    if not moves:
        return 0
    with conn.cursor() as cur:
        cur.execute("CREATE TEMP TABLE moved (id BIGINT PRIMARY KEY, old_company TEXT, "
                    "new_company TEXT) ON COMMIT DROP;")
        psycopg2.extras.execute_values(cur, "INSERT INTO moved VALUES %s", moves)
        cur.execute("SELECT MIN(j.scraped_at)::date FROM jobs j JOIN moved m ON m.id = j.id;")
        first = cur.fetchone()[0]
        cur.execute("SELECT DISTINCT snapshot_date FROM company_daily "
                    "WHERE snapshot_date >= %s ORDER BY 1;", (first,))
        days = [r[0] for r in cur.fetchall()]
        touched = 0
        for d in days:
            cur.execute("""
                SELECT m.old_company, m.new_company, COUNT(*),
                       COUNT(*) FILTER (WHERE j.scraped_at >= %(d)s::date)
                FROM jobs j JOIN moved m ON m.id = j.id
                WHERE j.scraped_at < (%(d)s::date + 1) GROUP BY 1, 2;""", {"d": d})
            pairs = {(o, n): (c, op) for o, n, c, op in cur.fetchall()}
            if not pairs:
                continue
            dims = {k: _dim_counts(cur, d, expr) for k, expr in _DIMS.items()}
            dims["by_skill"] = _skill_counts(cur, d)
            dims["by_country_visa"] = _dim_counts(
                cur, d, _DIMS["by_country"], "AND j.visa_supported IS TRUE")
            visa = _visa_counts(cur, d)

            labels = {o for o, _ in pairs} | {n for _, n in pairs if n}
            cur.execute("""
                SELECT company, open_roles, opened, closed, by_function, by_seniority,
                       by_country, by_city, by_skill, by_visa, by_country_visa, observed
                FROM company_daily WHERE snapshot_date = %s AND company = ANY(%s);""",
                        (d, list(labels)))
            cols = ("open_roles", "opened", "closed", "by_function", "by_seniority",
                    "by_country", "by_city", "by_skill", "by_visa", "by_country_visa",
                    "observed")
            rows = {r[0]: dict(zip(cols, r[1:])) for r in cur.fetchall()}
            for (old, new), (count, opened) in pairs.items():
                for label, sign in ((old, -1), (new, 1)):
                    if label is None:
                        continue
                    row = rows.setdefault(label, {
                        "open_roles": 0, "opened": 0, "closed": 0,
                        "observed": rows.get(old, {}).get("observed", True)})
                    row["open_roles"] = max(0, row["open_roles"] + sign * count)
                    row["opened"] = max(0, row["opened"] + sign * opened)
                    for k in ("by_function", "by_seniority", "by_country", "by_city",
                              "by_skill", "by_country_visa"):
                        row[k] = _add(row.get(k), dims[k].get((old, new), Counter()), sign)
                    row["by_visa"] = _add(row.get("by_visa"), visa.get((old, new), Counter()),
                                          sign)
                    # A label's visa block keeps all three keys, as the snapshot writes it.
                    for vk in ("stated_yes", "stated_no", "unstated"):
                        row["by_visa"].setdefault(vk, 0)
            for label, row in rows.items():
                if row["open_roles"] <= 0 and row.get("opened", 0) <= 0 \
                        and row.get("closed", 0) <= 0:
                    cur.execute("DELETE FROM company_daily WHERE snapshot_date = %s "
                                "AND company = %s;", (d, label))
                    touched += 1
                    continue
                # Median age from the rows that carry this label now.
                cur.execute("""
                    SELECT PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY
                           EXTRACT(EPOCH FROM (%(d)s::timestamptz - scraped_at)) / 86400.0)
                    FROM jobs WHERE company = %(c)s AND is_active
                      AND scraped_at < (%(d)s::date + 1);""", {"d": d, "c": label})
                med = cur.fetchone()[0]
                cur.execute("""
                    INSERT INTO company_daily (snapshot_date, company, open_roles, opened,
                        closed, by_function, by_seniority, by_country, by_city, by_skill,
                        by_visa, by_country_visa, median_age_days, observed)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (snapshot_date, company) DO UPDATE SET
                        open_roles = EXCLUDED.open_roles, opened = EXCLUDED.opened,
                        by_function = EXCLUDED.by_function,
                        by_seniority = EXCLUDED.by_seniority,
                        by_country = EXCLUDED.by_country, by_city = EXCLUDED.by_city,
                        by_skill = EXCLUDED.by_skill, by_visa = EXCLUDED.by_visa,
                        by_country_visa = EXCLUDED.by_country_visa,
                        median_age_days = EXCLUDED.median_age_days;""",
                            (d, label, row["open_roles"], row.get("opened", 0),
                             row.get("closed", 0),
                             *(json.dumps(row.get(k) or {}) for k in (
                                 "by_function", "by_seniority", "by_country", "by_city",
                                 "by_skill", "by_visa", "by_country_visa")),
                             round(med, 1) if med is not None else None,
                             bool(row.get("observed", True))))
                touched += 1
    conn.commit()
    return touched


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--panel", action="store_true",
                    help="with --apply, also move the rows' history in company_daily")
    ap.add_argument("--undo", help="restore jobs rows from an undo file")
    ap.add_argument("--targets", default=str(HERE / "targets.json"))
    args = ap.parse_args()

    load_dotenv(HERE / ".env")
    conn = psycopg2.connect(os.environ["DATABASE_URL"], connect_timeout=10)
    if args.undo:
        undo_rows(conn, args.undo)
        return 0

    targets = json.loads(Path(args.targets).read_text(encoding="utf-8"))
    relabel, retire, unresolved, scanned = plan(conn, targets)
    print(f"scanned {scanned} active SmartRecruiters rows")
    print(f"relabel {len(relabel)} rows:")
    for (old, new), n in Counter((r[2], r[3]) for r in relabel).most_common(40):
        print(f"   {n:6}  {old!r:28} -> {new!r}")
    print(f"retire {len(retire)} rows from unidentified boards: "
          f"{dict(Counter(r[3] for r in retire))}")
    if unresolved:
        print(f"left alone, SmartRecruiters names no employer: {dict(unresolved)}")
    if not args.apply:
        print("\n(dry run - pass --apply to write)")
        return 0
    undo = apply_rows(conn, relabel, retire)
    print(f"undo file: {undo}")
    if args.panel:
        print(f"company_daily rows corrected: {repair_panel(conn, relabel, retire)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

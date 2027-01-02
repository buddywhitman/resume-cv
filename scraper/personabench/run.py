"""Run PersonaBench against a database (read-only).

    python -m personabench.run --dsn "$DATABASE_URL" --out bench_out/
    python -m personabench.run --dsn ... --baseline bench_out/prev.json --fail-on-regression

Builds the in-memory feed index from the database exactly as the dashboard does, asks the
engine for every persona's feed, and judges it:

  * the top 100 rows of each feed, row by row (oracle.judge, or a gold label when one exists);
  * a random sample of active rows, to estimate eligible recall (how much of what the persona
    may apply to the feed returns at all) without loading 540k rows into Python.

Writes report.json (every persona, every metric, the leak reasons) and report.md (the table a
person reads). Use a replica or snapshot, never the primary under load: building the index
reads every active row once.
"""
import argparse
import json
import os
import random
import sys
import time
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.environ.setdefault("SKIP_DB_POOL", "1")
os.environ.setdefault("TESTING", "1")

from personabench import grid as G, labels as L, metrics as M, oracle as O  # noqa: E402

ROW_COLS = ("id", "title", "company", "location", "role_type", "yoe_min", "education_req",
            "inferred_signals", "category_path", "location_scope", "location_scopes",
            "visa_supported", "visa_likelihood", "hires_globally", "work_arrangement", "tech_stack", "org_type",
            "posted_at", "requires_local_residence")
TOP = 100


def employer_scopes(conn) -> dict:
    """{company: [countries of its live roles]}, for the oracle's rule on remote roles that
    refuse sponsorship."""
    with conn.cursor() as cur:
        cur.execute("SELECT company, array_agg(DISTINCT LOWER(location_scope)) FROM jobs WHERE is_active"
                    " AND location_scope IS NOT NULL GROUP BY company")
        return {c: list(s or []) for c, s in cur.fetchall()}


def fetch_rows(conn, ids, companies: dict = None) -> dict:
    ids = sorted({int(i) for i in ids})
    out = {}
    with conn.cursor() as cur:
        for i in range(0, len(ids), 5000):
            cur.execute(f"SELECT {', '.join(ROW_COLS)} FROM jobs WHERE id = ANY(%s)", (ids[i:i + 5000],))
            for r in cur.fetchall():
                row = dict(zip(ROW_COLS, r))
                row["visa_likelihood"] = float(row["visa_likelihood"]) if row["visa_likelihood"] is not None else None
                if companies is not None:
                    row["employer_scopes"] = companies.get(row["company"], [])
                out[row["id"]] = row
    return out


def sample_ids(conn, n: int, seed: int) -> list:
    with conn.cursor() as cur:
        cur.execute("SELECT setseed(%s)", (seed / 1000.0,))
        cur.execute("SELECT COUNT(*) FROM jobs WHERE is_active")
        total = cur.fetchone()[0] or 1
        frac = min(1.0, 1.5 * n / total)
        cur.execute("SELECT id FROM jobs WHERE is_active AND random() < %s LIMIT %s", (frac, n))
        return [r[0] for r in cur.fetchall()]


def evaluate(persona_id: str, profile: dict, order_ids: list, rows: dict, sample: list, gold: dict,
             grade_version: str = "", copies: dict = None) -> dict:
    def verdict(jid):
        lab = gold.get((persona_id, jid))
        if lab is not None:
            return ("eligible" if lab.get("eligible") else "ineligible"), "gold"
        row = rows.get(jid)
        return O.judge(row, profile) if row else ("eligible", "missing")

    def grade_of(jid):
        lab = gold.get((persona_id, jid))
        if lab is not None and "grade" in lab:
            return int(lab["grade"])
        row = rows.get(jid)
        return O.grade(row, profile, grade_version) if row else 0

    top = order_ids[:TOP]
    judged = {jid: verdict(jid) for jid in top}
    inel = {jid for jid, (v, _) in judged.items() if v == "ineligible"}
    shown = set(order_ids)
    # The feed keeps one row per identical posting (same employer, title and place:
    # feed_index._drop_copies). A copy of a row it shows was not missed.
    copies = copies or {}
    shown_groups = {copies[j] for j in order_ids if j in copies}
    pool = [jid for jid in sample if verdict(jid)[0] == "eligible"]
    missed = [jid for jid in pool if jid not in shown and copies.get(jid, -1) not in shown_groups]
    grades = {jid: grade_of(jid) for jid in set(top) | set(pool)}
    m = {
        "feed_total": len(order_ids),
        "leak@50": M.leak_at_k(top, inel, 50),
        "recall": M.eligible_recall(order_ids + [j for j in pool if copies.get(j, -1) in shown_groups], set(pool)),
        "ndcg@20": M.ndcg_at_k(top, grades, 20, pool=list(set(top) | set(pool))),
        "inversions": M.inversions_per_100(top, grades, TOP),
        "leaks": [{"job_id": jid, "why": judged[jid][1], "title": (rows.get(jid) or {}).get("title")}
                  for jid in top[:50] if jid in inel][:10],
        "missed": [{"job_id": jid, "title": (rows.get(jid) or {}).get("title"),
                    "category": (rows.get(jid) or {}).get("category_path")} for jid in missed[:10]],
        "pool_sampled": len(pool),
    }
    m.update(diagnostics(profile, top[:20], rows))
    m["pass"] = M.passes(m)
    return m


def diagnostics(profile: dict, top20: list, rows: dict) -> dict:
    """Descriptive, not targets: what the first screen looks like. The proxy grade says nothing
    about recency, skills or variety, so a ranking change that moves these is reported, not scored.

    age_days_median   median age of the top 20 by the employer's date
    skill_share@20    share of the top 20 naming one of the persona's skills (tags or title)
    max_employer@20   most rows one employer holds in the top 20
    """
    import datetime
    import statistics
    today = datetime.date.today()
    ages, skilled, per = [], 0, {}
    skills = [str(s).lower() for s in (profile.get("skills") or []) if str(s).strip()]
    for jid in top20:
        row = rows.get(jid) or {}
        pa = row.get("posted_at")       # TEXT in db_schema.py (the employer's own date string)
        try:
            d = pa.date() if hasattr(pa, "date") else datetime.date.fromisoformat(str(pa)[:10])
            ages.append(max(0, (today - d).days))
        except (TypeError, ValueError):
            pass
        text = ((row.get("title") or "") + " " + " ".join(row.get("tech_stack") or [])).lower()
        skilled += any(s in text for s in skills)
        per[row.get("company")] = per.get(row.get("company"), 0) + 1
    return {"age_days_median": statistics.median(ages) if ages else None,
            "skill_share@20": (skilled / len(top20)) if (top20 and skills) else None,
            "max_employer@20": max(per.values()) if per else 0}


def to_markdown(report: dict) -> str:
    lines = ["# PersonaBench report", "",
             f"Run {report['started']} · {report['personas']} personas · index {report['index_rows']} rows · "
             f"recall sample {report['sample']} rows · gold labels {report['gold_labels']} · "
             f"proxy grade {report.get('grade_version', 'g1')}", "",
             "| metric | mean | worst cell | target |", "|---|---:|---:|---:|"]
    for k, t in M.TARGETS.items():
        lines.append(f"| {k} | {report['summary'][k]['mean']:.4f} | {report['summary'][k]['worst']:.4f} | {t} |")
    if report.get("summary_edges"):
        lines += ["", "## Edge personas (grid.EDGES; not in the means above)", "",
                  "| persona | leak@50 | recall | nDCG@20 | inversions | feed |", "|---|---:|---:|---:|---:|---:|"]
        for pid, m in sorted(report["results"].items()):
            if pid.startswith("edge:") and "error" not in m:
                lines.append(f"| {pid[5:]} | {m['leak@50']:.3f} | {m['recall']:.3f} | {m['ndcg@20']:.3f} | "
                             f"{m['inversions']:.1f} | {m['feed_total']} |")
    if report.get("diagnostics"):
        d = report["diagnostics"]
        lines += ["", "## First screen (descriptive, not targets)", "", "| measure | mean | highest |", "|---|---:|---:|"]
        for k, v in d.items():
            if v["mean"] is not None:
                lines.append(f"| {k} | {v['mean']:.2f} | {v['worst']:.2f} |")
    lines += ["", "## Worst cells", "", "| persona | leak@50 | recall | nDCG@20 | inversions | feed |",
              "|---|---:|---:|---:|---:|---:|"]
    worst = sorted(report["results"].items(),
                   key=lambda kv: (-kv[1].get("leak@50", 0), kv[1].get("recall", 1)))[:25]
    for pid, m in worst:
        if "error" in m:
            lines.append(f"| {pid} | error: {m['error'][:60]} | | | | |")
            continue
        lines.append(f"| {pid} | {m['leak@50']:.3f} | {m['recall']:.3f} | {m['ndcg@20']:.3f} | "
                     f"{m['inversions']:.1f} | {m['feed_total']} |")
    lines += ["", "## Most common leak reasons", ""]
    for why, n in report["leak_reasons"][:15]:
        lines.append(f"- {n} × {why}")
    return "\n".join(lines) + "\n"



def _default_dsn() -> str:
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except Exception:
        pass
    return os.environ.get("DATABASE_URL", "")


def _log_run(args, report: dict) -> None:
    """Append this run to the research ledger over a separate writable connection (the bench
    connection is read-only). A failure here never fails the benchmark."""
    try:
        import psycopg2
        import research_ledger
        payload = {"summary": report["summary"], "personas": report["personas"], "cells": report["cells"],
                   "cells_passing": report["cells_passing"], "index_rows": report["index_rows"],
                   "sample": report["sample"], "gold_labels": report["gold_labels"], "seed": args.seed,
                   "grade_version": report.get("grade_version"),
                   "only": args.only, "variants": not args.no_variants, "seconds": report["seconds"],
                   "leak_reasons": report["leak_reasons"][:10]}
        conn = None
        try:
            conn = psycopg2.connect(args.dsn, connect_timeout=10)
            conn.autocommit = True
        except Exception:
            conn = None
        research_ledger.append("personabench", payload, conn=conn)
        if conn is not None:
            conn.close()
    except Exception:
        pass


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dsn", default=_default_dsn())
    ap.add_argument("--out", default="bench_out")
    ap.add_argument("--sample", type=int, default=20000)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--only", default="", help="substring filter on persona ids")
    ap.add_argument("--no-variants", action="store_true")
    ap.add_argument("--no-edges", action="store_true", help="leave out grid.EDGES (reported in their own table)")
    ap.add_argument("--baseline", default="")
    ap.add_argument("--grade", default=O.GRADE_VERSION, choices=("g1", "g2"),
                    help="proxy interest grade where no gold label exists (oracle.grade)")
    ap.add_argument("--fail-on-regression", action="store_true")
    args = ap.parse_args(argv)

    import numpy as np
    import psycopg2
    import dashboard as d
    import feed_index as fi

    conn = psycopg2.connect(args.dsn)
    conn.set_session(readonly=True)
    t0 = time.time()
    ix = fi.FeedIndex.load_fast(conn, d.parse_posted_at, yield_s=0)
    conn.rollback()
    companies = d.feed_search.CompanyIndex(ix.v_company.values)
    eng = fi.Engine(d._CITY_VARIANTS, lambda: companies, field_domains=d._field_domains)
    personas = G.with_handwritten(G.build(include_variants=not args.no_variants))
    if not args.no_edges:
        personas = G.with_edges(personas)
    if args.only:
        personas = {k: v for k, v in personas.items() if args.only in k}
    gold = L.load()
    groups = ix.copy_groups()
    copies = {int(ix.id[i]): int(groups[i]) for i in np.flatnonzero(groups >= 0)}
    sample = sample_ids(conn, args.sample, args.seed)
    random.Random(args.seed).shuffle(sample)

    orders = {}
    for pid, spec in personas.items():
        try:
            r = eng.run(ix, spec["profile"], {})
            orders[pid] = [int(x) for x in ix.id[r.order]]
        except Exception as e:
            orders[pid] = e
    need = set(sample)
    for o in orders.values():
        if isinstance(o, list):
            need.update(o[:TOP])
    rows = fetch_rows(conn, need, employer_scopes(conn))

    results, reasons = {}, Counter()
    for pid, spec in personas.items():
        o = orders[pid]
        if isinstance(o, Exception):
            results[pid] = {"error": f"{type(o).__name__}: {o}"}
            continue
        m = evaluate(pid, spec["profile"], o, rows, sample, gold, args.grade, copies)
        results[pid] = m
        reasons.update(lk["why"] for lk in m["leaks"])

    ok = [m for pid, m in results.items() if "error" not in m and not pid.startswith("edge:")]
    edge_ok = [m for pid, m in results.items() if "error" not in m and pid.startswith("edge:")]
    by_cell = defaultdict(list)
    for pid, m in results.items():
        if "error" not in m:
            by_cell[":".join(pid.split(":")[:2])].append(m)
    summary = {}
    for k in M.TARGETS:
        vals = [m[k] for m in ok]
        worse_is_high = k in ("leak@50", "inversions")
        summary[k] = {"mean": sum(vals) / len(vals) if vals else 0.0,
                      "worst": (max(vals) if worse_is_high else min(vals)) if vals else 0.0}
    summary_edges = {k: {"mean": sum(m[k] for m in edge_ok) / len(edge_ok),
                         "worst": (max if k in ("leak@50", "inversions") else min)(m[k] for m in edge_ok)}
                     for k in M.TARGETS} if edge_ok else {}
    diag = {}
    for k in ("age_days_median", "skill_share@20", "max_employer@20"):
        vals = [m[k] for m in ok if m.get(k) is not None]
        diag[k] = {"mean": sum(vals) / len(vals) if vals else None, "worst": max(vals) if vals else None}
    report = {
        "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t0)), "seconds": round(time.time() - t0, 1),
        "index_rows": int(ix.n), "personas": len(personas), "sample": len(sample), "gold_labels": len(gold),
        "grade_version": args.grade,
        "summary": summary, "summary_edges": summary_edges, "diagnostics": diag, "cells_passing": sum(all(all(m["pass"].values()) for m in ms) for ms in by_cell.values()),
        "cells": len(by_cell), "leak_reasons": reasons.most_common(30), "results": results,
    }
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "report.json"), "w") as f:
        json.dump(report, f, indent=1, default=str)
    with open(os.path.join(args.out, "report.md"), "w") as f:
        f.write(to_markdown(report))
    print(to_markdown(report))
    _log_run(args, report)

    if args.baseline and os.path.exists(args.baseline):
        base_report = json.load(open(args.baseline))
        base = base_report["summary"]
        if base_report.get("grade_version", "g1") != args.grade:
            print(f"baseline used proxy grade {base_report.get('grade_version', 'g1')}, this run {args.grade}: "
                  "nDCG and inversions are not comparable")
        comparable = [k for k in M.TARGETS
                      if base_report.get("grade_version", "g1") == args.grade or k in ("leak@50", "recall")]
        regress = [k for k in comparable
                   if (summary[k]["mean"] > base[k]["mean"] + 1e-4 if k in ("leak@50", "inversions")
                       else summary[k]["mean"] < base[k]["mean"] - 1e-4)]
        print("regressions vs baseline:", regress or "none")
        if regress and args.fail_on_regression:
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

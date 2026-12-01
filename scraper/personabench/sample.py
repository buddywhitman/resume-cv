"""Export labelling packets for gold judgments.

    python -m personabench.sample --dsn "$DATABASE_URL" --out packets.jsonl --per-persona 40

For each persona: the top 25 of its feed, 10 rows the oracle calls eligible but the feed ranks
low or leaves out, and 5 the oracle calls ineligible. Each packet carries the persona in plain
words, the posting's title, company, location and description (from job_descriptions, cut to
4,000 characters) and the rubric version, so a person or an offline LLM can label it without
any other context. Labels go to personabench/labels/<date>-<by>.jsonl (see labels.py).
"""
import argparse
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.environ.setdefault("SKIP_DB_POOL", "1")
os.environ.setdefault("TESTING", "1")

from personabench import grid as G, oracle as O  # noqa: E402
from personabench.run import fetch_rows, sample_ids  # noqa: E402

RUBRIC_VERSION = "r1"


def describe(profile: dict) -> str:
    exp = profile.get("exp") or [0, 0]
    auth = ", ".join(f"{c}: {'/'.join(v)}" for c, v in (profile.get("work_auth") or {}).items())
    return (f"{'Student' if profile.get('education_status') == 'pursuing' else 'Graduate'} "
            f"({profile.get('education')}, studied {profile.get('field_of_study')}), "
            f"{exp[0]}-{exp[1]} years of experience. Wants: {', '.join(profile.get('categories') or [])}. "
            f"Places: {', '.join(profile.get('cities') or [])} / {', '.join(profile.get('location_countries') or [])}. "
            f"Work authorisation: {auth or 'not stated'}. Skills: {', '.join(profile.get('skills') or [])}. "
            f"Looking for: {', '.join(profile.get('employment_types') or [])}.")



def _default_dsn() -> str:
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except Exception:
        pass
    return os.environ.get("DATABASE_URL", "")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dsn", default=_default_dsn())
    ap.add_argument("--out", required=True)
    ap.add_argument("--only", default="")
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--week", default="", help="YYYY-Www: this week's rotating slice of personas "
                    "(15 personas x 40 packets = 600). Default: every persona matching --only")
    ap.add_argument("--per-run", type=int, default=15, help="personas in a weekly slice")
    ap.add_argument("--split", choices=("dev", "test", "all"), default="dev",
                    help="which side of the frozen persona split to draw from (default dev)")
    args = ap.parse_args(argv)

    import psycopg2
    import dashboard as d
    import feed_index as fi

    conn = psycopg2.connect(args.dsn)
    conn.set_session(readonly=True)
    ix = fi.FeedIndex.load_fast(conn, d.parse_posted_at, yield_s=0)
    conn.rollback()
    companies = d.feed_search.CompanyIndex(ix.v_company.values)
    eng = fi.Engine(d._CITY_VARIANTS, lambda: companies, field_domains=d._field_domains)
    personas = G.with_handwritten(G.build())
    if args.only:
        personas = {k: v for k, v in personas.items() if args.only in k}
    if args.split != "all":
        personas = {k: v for k, v in personas.items() if G.split_of(k) == args.split}
    if args.week:
        year, wk = args.week.split("-W")
        keep = G.week_slice(sorted(personas), int(year) * 53 + int(wk), args.per_run)
        personas = {k: personas[k] for k in keep}
    rnd = random.Random(args.seed)
    pool = sample_ids(conn, 5000, args.seed)
    picks = {}
    for pid, spec in personas.items():
        order = [int(x) for x in ix.id[eng.run(ix, spec["profile"], {}).order]]
        picks[pid] = (order[:25], order)
    rows = fetch_rows(conn, set(pool) | {j for top, _ in picks.values() for j in top})
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass('job_descriptions')")
        has_desc = cur.fetchone()[0] is not None
    n = 0
    with open(args.out, "w") as f:
        for pid, (top, order) in picks.items():
            prof = personas[pid]["profile"]
            shown = set(order[:200])
            elig_low = [j for j in pool if j in rows and O.judge(rows[j], prof)[0] == "eligible" and j not in shown]
            inel = [j for j in pool if j in rows and O.judge(rows[j], prof)[0] == "ineligible"]
            chosen = top + rnd.sample(elig_low, min(10, len(elig_low))) + rnd.sample(inel, min(5, len(inel)))
            descs = {}
            if has_desc and chosen:
                with conn.cursor() as cur:
                    cur.execute("SELECT j.id, LEFT(d.description, 4000) FROM jobs j JOIN job_descriptions d "
                                "ON d.fingerprint = j.fingerprint WHERE j.id = ANY(%s)", (chosen,))
                    descs = dict(cur.fetchall())
            for j in chosen:
                r = rows.get(j) or {}
                f.write(json.dumps({"persona": pid, "persona_text": describe(prof), "job_id": j,
                                    "title": r.get("title"), "company": r.get("company"),
                                    "location": r.get("location"), "description": descs.get(j, ""),
                                    "oracle": O.judge(r, prof)[0] if r else None,
                                    "rubric": RUBRIC_VERSION}) + "\n")
                n += 1
    print(f"wrote {n} packets for {len(picks)} personas -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

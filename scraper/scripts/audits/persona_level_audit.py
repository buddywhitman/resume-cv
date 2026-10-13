"""Level / eligibility audit per persona on a READ-ONLY snapshot (feed-eligibility accuracy).

For each persona it runs the in-memory engine over the whole snapshot and reports, over the rows
the person is allowed to see:

  * leaks: titles stating a level above the person (senior/staff/director/...) shown to someone
    still studying or under 3 years; intern / new-grad rows shown to a 5+ year profile;
  * misses: entry-level titles (intern, graduate, junior, trainee, fresher, associate ...)
    hidden from a student or new graduate, and senior titles hidden from a senior profile;
  * the size of the exact and similar sections and a sample of the similar section by band.

    python scripts/audits/persona_level_audit.py "dbname=feedbench user=postgres host=localhost" [--sample 25]
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
os.environ.setdefault("SKIP_DB_POOL", "1")
os.environ.setdefault("TESTING", "1")

import numpy as np  # noqa: E402
import psycopg2  # noqa: E402

import dashboard as d  # noqa: E402
import feed_index as fi  # noqa: E402
from tests.personas import PERSONAS  # noqa: E402

SENIOR_WORDS = fi.SENIOR_TITLE_RE
ENTRY_WORDS = re.compile(r"\b(intern|internship|graduate|junior|jr|trainee|fresher|entry[\s-]?level|new grad|"
                         r"apprentice|werkstudent|praktikum|stagiaire|associate software|engineer i)\b", re.I)


def title_mask(ix, rx):
    vocab = np.array([bool(rx.search(t)) for t in ix.v_title.values], dtype=bool)
    return vocab[ix.title]


def main(dsn, sample):
    conn = psycopg2.connect(dsn)
    conn.set_session(readonly=True)
    ix = fi.FeedIndex.load_fast(conn, d.parse_posted_at, yield_s=0)
    conn.rollback()
    cs = d.feed_search.CompanyIndex(ix.v_company.values[:])
    eng = fi.Engine(d._CITY_VARIANTS, lambda: cs, field_domains=d._field_domains)
    senior_t = title_mask(ix, SENIOR_WORDS)
    entry_t = title_mask(ix, ENTRY_WORDS)
    intern_t = ix.rt == ix.v_rt.codes.get("internship", -9)
    print(f"rows={ix.n} senior-titled={int(senior_t.sum())} entry-titled={int(entry_t.sum())}")
    for name, spec in PERSONAS.items():
        p = spec["profile"]
        r = eng.run(ix, p, {})
        rows = r.order
        studying = fi.still_studying(p)
        lo = (p.get("exp") or [0, 0])[0]
        print(f"\n== {name}: eligible={r.total} exact={r.exact_total} gated={r.gated}")
        if studying or (p.get("exp") or [0, 9])[1] <= 2:
            leak = senior_t[rows] & ~intern_t[rows]
            print(f"   senior-titled rows shown: {int(leak.sum())}")
            for i in rows[leak][:5]:
                print("     LEAK", ix.v_title.values[ix.title[i]], "|", ix.v_rt.values[ix.rt[i]])
        if lo >= 5:
            print(f"   internships shown: {int(intern_t[rows].sum())}; "
                  f"new_grad shown: {int((ix.rt[rows] == ix.v_rt.codes.get('new_grad', -9)).sum())}")
        if studying or lo == 0:
            import time
            elig, _route = eng.eligibility(ix, p, {}, time.time())
            miss = entry_t & ix.alive & ~elig
            print(f"   entry-titled rows excluded by eligibility (place ignored): {int(miss.sum())}")
            for i in np.flatnonzero(miss)[:: max(1, int(miss.sum()) // 8)][:8]:
                print("     MISS", ix.v_title.values[ix.title[i]][:70].encode("ascii", "replace").decode(),
                      "|", ix.v_rt.values[ix.rt[i]], "| yoe", int(ix.yoe[i]))
        sim = rows[~r.exact]
        if sample and len(sim):
            step = max(1, len(sim) // sample)
            print("   similar sample (every %dth):" % step)
            for i in sim[::step][:sample]:
                print("     ", ix.v_title.values[ix.title[i]][:70].encode("ascii", "replace").decode(), "|", ix.v_rt.values[ix.rt[i]],
                      "|", ix.v_cat.values[ix.cat[i]])
    return 0


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    smp = 25
    if "--sample" in sys.argv:
        smp = int(sys.argv[sys.argv.index("--sample") + 1])
        args = [a for a in args if a != str(smp)]
    sys.exit(main(args[0] if args else os.environ.get("DATABASE_URL", ""), smp))

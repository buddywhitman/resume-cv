"""How much room the description history takes, and how fast it answers, on a synthetic corpus shaped like production.

    python scripts/audits/jd_storage_bench.py --postings 300000 --days 30 --dsn "host=127.0.0.1 user=admin dbname=bench"

It needs `psql` and a scratch database (it drops and recreates its own tables there), and no Python database driver:
the edits are replayed here with description_store's own functions (encode, classify, digest) and loaded with COPY.
The corpus is jd_corpus_synth.py: made-up employers and postings, nothing real.

It measures, each as table + TOAST + indexes:
  current      job_descriptions alone, as today (the newest text of each posting)
  + history    jd_texts (each replaced text once, as its difference from the newer text where that is smaller) and
               jd_versions (one row per edit)
  + whole      the same history with every old text stored whole (DELTAS off), for comparison
  per-version  what a plain "one row per version with its full text" table would cost, the obvious alternative
  refresh      the write-ahead log and table growth of reading every posting again with no change, with the old upsert
               (rewrote every row) and the new one (writes nothing when nothing changed)
and times a posting's history and the last day's edits across all employers.

It also puts every recorded version back together from the stored rows, in memory, and checks each against the text
the posting really had: the storage format loses nothing.
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)

import description_store as ds  # noqa: E402
import jd_corpus_synth as synth  # noqa: E402

T0 = dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)


def psql(dsn: str, sql: str, data: str | None = None) -> str:
    cmd = ["psql", dsn, "-X", "-q", "-A", "-t", "-v", "ON_ERROR_STOP=1", "-c", sql]
    return subprocess.run(cmd, input=data, capture_output=True, text=True, check=True).stdout.strip()


def copy(dsn: str, table: str, cols: list, rows) -> None:
    buf = io.StringIO()
    for r in rows:
        buf.write("\t".join(_cell(v) for v in r) + "\n")
    psql(dsn, f"COPY {table} ({', '.join(cols)}) FROM STDIN", buf.getvalue())


def _cell(v) -> str:
    if v is None:
        return r"\N"
    if isinstance(v, bytes):
        return r"\\x" + v.hex()
    if isinstance(v, dt.datetime):
        return v.isoformat()
    return str(v).replace("\\", "\\\\").replace("\t", "\\t").replace("\n", "\\n").replace("\r", "\\r")


def size(dsn: str, *tables) -> int:
    return sum(int(psql(dsn, f"SELECT pg_total_relation_size('{t}')")) for t in tables)


def replay(postings: list, days: int, rate: float, deltas: bool) -> dict:
    """What description_store.store() would have written, day by day, kept in dicts."""
    ds.DELTAS = deltas
    current = {p["fingerprint"]: (p["text"], ds.digest(p["text"]), T0) for p in postings}
    jd_texts: dict = {}          # sha -> [base_sha, base_fp, body, chars, first_seen, moved_at]
    versions: list = []
    logged: set = set()
    truth: dict = {}             # sha -> text, every text any posting ever had
    for fp, (text, sha, _) in current.items():
        truth[sha] = text
    for day in range(1, days + 1):
        now = T0 + dt.timedelta(days=day, hours=6)
        for fp, new_text in synth.edit_day(postings, day, rate=rate, seed=day):
            new_text = ds.normalise(new_text)
            new_sha = ds.digest(new_text)
            old_text, old_sha, old_at = current[fp]
            truth[new_sha] = new_text
            if new_sha == old_sha:
                continue
            delta = ds.encode(old_text, new_text) if deltas else None
            prev = jd_texts.get(old_sha)
            first = min(prev[4], old_at) if prev else old_at
            jd_texts[old_sha] = [new_sha if delta else None, fp if delta else None, delta or old_text, len(old_text), first, now]
            c = ds.classify(old_text, new_text)
            if fp not in logged:
                versions.append((fp, old_at, old_sha, None, "first", 0, 0, 0, None, None))
                logged.add(fp)
            versions.append((fp, now, new_sha, old_sha, c["kind"], c["added"], c["removed"], c["chars_delta"],
                             json.dumps(c["changes"]) if c["changes"] else None, "refresh"))
            current[fp] = (new_text, new_sha, now)
    return {"current": current, "jd_texts": jd_texts, "versions": versions, "truth": truth}


def verify(state: dict) -> tuple:
    """Rebuild every old text the way description_store.text_of() does and compare it with the truth."""
    current, jd_texts, truth = state["current"], state["jd_texts"], state["truth"]

    def text_of(sha: str, seen=frozenset()):
        if sha in seen:
            return None
        row = jd_texts.get(sha)
        if row is None:
            return None
        base_sha, base_fp, body = row[0], row[1], row[2]
        if base_sha is None:
            return body
        base = current[base_fp][0] if base_fp in current and current[base_fp][1] == base_sha else None
        if base is None:
            base = text_of(base_sha, seen | {sha})
        return ds.decode(base, body) if base is not None else None

    ok = bad = 0
    for fp, seen_at, sha, prev, kind, *_ in state["versions"]:
        for s in (sha, prev):
            if s is None:
                continue
            got = current[fp][0] if current[fp][1] == s else text_of(s)
            if got == truth[s]:
                ok += 1
            else:
                bad += 1
    return ok, bad


def load(dsn: str, state: dict, postings_meta: dict, suffix: str) -> dict:
    import db_schema
    jd = f"job_descriptions{suffix}"
    ddl = db_schema.JOB_DESCRIPTIONS_SQL.replace("job_descriptions", jd).replace("jd_texts", f"jd_texts{suffix}") \
        .replace("jd_versions", f"jd_versions{suffix}").replace("idx_jd_", f"idx{suffix}_jd_")
    psql(dsn, f"DROP TABLE IF EXISTS {jd}, jd_texts{suffix}, jd_versions{suffix};" + ddl)
    copy(dsn, jd, ["fingerprint", "description", "desc_sha1", "chars", "source", "stored_at", "changed_at"],
         ((fp, t, s, len(t), "ingest", at, at) for fp, (t, s, at) in state["current"].items()))
    copy(dsn, f"jd_texts{suffix}", ["sha", "base_sha", "base_fp", "body", "chars", "first_seen", "moved_at"],
         ((bytes.fromhex(sha), bytes.fromhex(r[0]) if r[0] else None, r[1], r[2], r[3], r[4], r[5])
          for sha, r in state["jd_texts"].items()))
    copy(dsn, f"jd_versions{suffix}", ["fingerprint", "seen_at", "sha", "prev_sha", "kind", "lines_added", "lines_removed",
                                       "chars_delta", "changes", "source"],
         ((v[0], v[1], bytes.fromhex(v[2]), bytes.fromhex(v[3]) if v[3] else None, *v[4:]) for v in state["versions"]))
    psql(dsn, f"VACUUM ANALYZE {jd}, jd_texts{suffix}, jd_versions{suffix}")
    return {"current": size(dsn, jd), "jd_texts": size(dsn, f"jd_texts{suffix}"), "jd_versions": size(dsn, f"jd_versions{suffix}")}


def naive(dsn: str, state: dict) -> int:
    """One row per version with its whole text: the usual first design."""
    psql(dsn, "DROP TABLE IF EXISTS jd_naive; CREATE TABLE jd_naive (fingerprint TEXT, seen_at TIMESTAMPTZ, description TEXT, "
              "PRIMARY KEY (fingerprint, seen_at)); ALTER TABLE jd_naive ALTER COLUMN description SET COMPRESSION lz4;")
    truth = state["truth"]
    copy(dsn, "jd_naive", ["fingerprint", "seen_at", "description"],
         ((v[0], v[1], truth[v[2]]) for v in state["versions"]))
    psql(dsn, "VACUUM ANALYZE jd_naive")
    return size(dsn, "jd_naive")


OLD_UPSERT = """
INSERT INTO job_descriptions_a (fingerprint, description, desc_sha1, chars, source, evidence)
SELECT fingerprint, description, desc_sha1, chars, source, NULL FROM stage
ON CONFLICT (fingerprint) DO UPDATE SET
    description = EXCLUDED.description, desc_sha1 = EXCLUDED.desc_sha1, chars = EXCLUDED.chars, source = EXCLUDED.source,
    evidence = COALESCE(EXCLUDED.evidence, job_descriptions_a.evidence),
    changed_at = CASE WHEN job_descriptions_a.desc_sha1 IS DISTINCT FROM EXCLUDED.desc_sha1 THEN NOW()
                      ELSE job_descriptions_a.changed_at END,
    stored_at = NOW()
"""


def refresh_cost(dsn: str, sql: str) -> dict:
    """Read every posting again, nothing changed. WAL bytes and how much the table grew."""
    before = size(dsn, "job_descriptions_a")
    psql(dsn, "CHECKPOINT")
    lsn0 = psql(dsn, "SELECT pg_current_wal_lsn()")
    t = time.perf_counter()
    psql(dsn, sql)
    secs = time.perf_counter() - t
    lsn1 = psql(dsn, "SELECT pg_current_wal_lsn()")
    wal = int(psql(dsn, f"SELECT pg_wal_lsn_diff('{lsn1}', '{lsn0}')"))
    grown = size(dsn, "job_descriptions_a") - before
    return {"wal_mb": round(wal / 1e6, 1), "table_growth_mb": round(grown / 1e6, 1), "seconds": round(secs, 1)}


def timed(dsn: str, sql: str, runs: int = 30) -> float:
    """Median execution time in ms of a query, from EXPLAIN ANALYZE."""
    out = []
    for _ in range(runs):
        plan = psql(dsn, "EXPLAIN (ANALYZE, FORMAT JSON) " + sql)
        out.append(json.loads(plan)[0]["Execution Time"])
    out.sort()
    return round(out[len(out) // 2], 3)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--postings", type=int, default=100_000)
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--rate", type=float, default=0.02)
    ap.add_argument("--dsn", default=os.getenv("BENCH_DSN", "host=127.0.0.1 user=admin dbname=bench"))
    a = ap.parse_args(argv)
    mb = lambda b: round(b / 1e6, 1)  # noqa: E731
    report: dict = {"postings": a.postings, "days": a.days, "edit_rate_per_day": a.rate}
    t = time.perf_counter()
    postings = synth.corpus(a.postings, seed=0)
    meta = {p["fingerprint"]: p for p in postings}
    report["corpus"] = synth.stats(postings)
    import copy as _copy
    snapshot = _copy.deepcopy(postings)
    state = replay(postings, a.days, a.rate, deltas=True)
    report["replay_s"] = round(time.perf_counter() - t, 1)
    ok, bad = verify(state)
    report["rebuilt_versions"] = {"match": ok, "mismatch": bad}
    kinds: dict = {}
    for v in state["versions"]:
        kinds[v[4]] = kinds.get(v[4], 0) + 1
    report["versions_by_kind"] = kinds
    report["old_texts"] = len(state["jd_texts"])
    report["old_texts_as_difference"] = sum(1 for r in state["jd_texts"].values() if r[0])
    whole = replay(snapshot, a.days, a.rate, deltas=False)
    sizes = load(a.dsn, state, meta, "_d")
    sizes_whole = load(a.dsn, whole, meta, "_w")
    report["mb"] = {"current_texts": mb(sizes["current"]),
                    "history_with_differences": mb(sizes["jd_texts"] + sizes["jd_versions"]),
                    "  of which jd_texts": mb(sizes["jd_texts"]), "  of which jd_versions": mb(sizes["jd_versions"]),
                    "history_whole_texts": mb(sizes_whole["jd_texts"] + sizes_whole["jd_versions"]),
                    "one_row_per_version_full_text": mb(naive(a.dsn, state))}
    raw = sum(len(t.encode()) for t in state["truth"].values())
    report["mb"]["every_distinct_text_uncompressed"] = mb(raw)
    # Refresh: the same texts read again.
    psql(a.dsn, "DROP TABLE IF EXISTS job_descriptions_a, stage; CREATE TABLE job_descriptions_a (LIKE job_descriptions_d INCLUDING ALL);"
                "ALTER TABLE job_descriptions_a ALTER COLUMN description SET COMPRESSION lz4;"
                "INSERT INTO job_descriptions_a SELECT * FROM job_descriptions_d;"
                "CREATE UNLOGGED TABLE stage AS SELECT fingerprint, description, desc_sha1, chars, 'refresh'::text AS source FROM job_descriptions_d;"
                "UPDATE job_descriptions_a SET source = 'refresh'")
    psql(a.dsn, "VACUUM FULL ANALYZE job_descriptions_a")
    psql(a.dsn, "ANALYZE stage")
    report["refresh_all_unchanged"] = {"old_upsert": refresh_cost(a.dsn, OLD_UPSERT)}
    psql(a.dsn, "VACUUM FULL job_descriptions_a")
    new_sql = ds.UPSERT_SQL.replace("job_descriptions", "job_descriptions_a").replace(
        "VALUES %s", "SELECT fingerprint, description, desc_sha1, chars, source, NULL::jsonb FROM stage")
    report["refresh_all_unchanged"]["new_upsert"] = refresh_cost(a.dsn, new_sql)
    # Reads.
    fp_edited = next(v[0] for v in reversed(state["versions"]) if v[4] != "first")
    last_day = T0 + dt.timedelta(days=a.days)
    report["ms"] = {
        "a_posting_history": timed(a.dsn, f"SELECT seen_at, sha, kind FROM jd_versions_d WHERE fingerprint = '{fp_edited}' ORDER BY seen_at"),
        "an_old_text_by_sha": timed(a.dsn, "SELECT body, base_sha, base_fp FROM jd_texts_d WHERE sha = "
                                          f"'\\x{state['versions'][-1][3]}'"),
        "all_edits_last_day": timed(a.dsn, f"SELECT count(*), sum(lines_added) FROM jd_versions_d WHERE seen_at >= '{last_day.isoformat()}' "
                                          "AND kind <> 'first'", runs=15),
        "current_text_by_fingerprint": timed(a.dsn, f"SELECT description FROM job_descriptions_d WHERE fingerprint = '{fp_edited}'"),
    }
    print(json.dumps(report, indent=2, default=str))


if __name__ == "__main__":
    main()

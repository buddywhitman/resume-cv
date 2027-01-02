"""Compact, permanent copies of posting descriptions and the opted-in résumé texts.

WHY
---
`job_descriptions` holds one row per posting and overwrites it when the employer edits the text.
298k postings carry 252k distinct texts (25 Dec 2026), and nothing kept an earlier version or a
second copy. This writes:

  jd_text/date=YYYY-MM-DD/part-0.parquet      each distinct text once ever, keyed by desc_sha1
  jd_versions/date=YYYY-MM-DD/part-0.parquet  which posting carried which text from that day
  jd_edits/date=YYYY-MM-DD/part-0.parquet     the edits logged that day (`jd_versions`): what changed, how much
  resumes/snapshot.parquet                    `resume_corpus`, no account id, rewritten whole

A text replaced within a day never reached `job_descriptions` at a day's end; it is in `jd_texts`
(description_store.py) and goes into that day's jd_text file with the others.

Rows are sorted by employer, so an employer's repeated paragraphs sit next to each other and zstd
folds them together. A day is written once it is over (UTC) and never rewritten; the first run
walks every day since the table began. Joining the two on `desc_sha1` gives any posting's text
as of any day.

WHERE
-----
`CORPUS_DIR` (default scraper/corpus_store, gitignored). `maintenance.sh` copies it to the
external disk when that is mounted. With `R2_PRIVATE_BUCKET` and the R2 keys set it also goes to
that bucket. It is a different bucket from the datasets one on purpose: customers get read tokens
for that one, and this holds text about people.

Run: `python corpus_archive.py` (daily, ops/edge-node/bin/maintenance.sh). `--max-days N` bounds
one run.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import time
from pathlib import Path

import datasets

ROOT = Path(os.getenv("CORPUS_DIR") or Path(__file__).parent / "corpus_store")
BATCH = 2000                 # descriptions held in memory at once (about 16 MB)
ZSTD_LEVEL = 12

VERSIONS_SQL = """
SELECT d.fingerprint, d.desc_sha1, d.chars, d.source, d.changed_at,
       j.company, j.title, j.location, j.url, j.target_id
FROM job_descriptions d LEFT JOIN jobs j ON j.fingerprint = d.fingerprint
WHERE d.changed_at >= %(a)s AND d.changed_at < %(b)s
ORDER BY j.company NULLS LAST, j.title, d.fingerprint
"""


EDITS_SQL = """
SELECT v.fingerprint, encode(v.sha, 'hex') AS desc_sha1, encode(v.prev_sha, 'hex') AS prev_sha1, v.kind, v.seen_at,
       v.lines_added, v.lines_removed, v.chars_delta, v.changes::text AS changes, v.source, j.company, j.title
FROM jd_versions v LEFT JOIN jobs j ON j.fingerprint = v.fingerprint
WHERE v.seen_at >= %(a)s AND v.seen_at < %(b)s
ORDER BY j.company NULLS LAST, j.title, v.fingerprint, v.seen_at
"""


def _has_history(cur) -> bool:
    cur.execute("SELECT to_regclass('jd_versions') IS NOT NULL AND to_regclass('jd_texts') IS NOT NULL")
    return bool(cur.fetchone()[0])


def _part(root: Path, name: str, day: _dt.date) -> Path:
    return root / name / f"date={day.isoformat()}" / datasets.PART


def known_texts(root: Path) -> set:
    """Every desc_sha1 already archived, from the key column of the parts on disk."""
    import pyarrow.parquet as pq
    out: set = set()
    for p in sorted((root / "jd_text").glob("date=*/" + datasets.PART)):
        out.update(bytes.fromhex(v) for v in pq.ParquetFile(p).read(["desc_sha1"])["desc_sha1"].to_pylist())
    return out


def pending_days(conn, root: Path, today: _dt.date) -> list:
    with conn.cursor() as cur:
        cur.execute("SELECT DISTINCT (changed_at AT TIME ZONE 'UTC')::date FROM job_descriptions "
                    "WHERE changed_at < %s ORDER BY 1", (_dt.datetime.combine(today, _dt.time(), _dt.timezone.utc),))
        days = {r[0] for r in cur.fetchall()}
        if _has_history(cur):
            cur.execute("SELECT DISTINCT (moved_at AT TIME ZONE 'UTC')::date FROM jd_texts WHERE moved_at < %(t)s UNION "
                        "SELECT DISTINCT (seen_at AT TIME ZONE 'UTC')::date FROM jd_versions WHERE seen_at < %(t)s",
                        {"t": _dt.datetime.combine(today, _dt.time(), _dt.timezone.utc)})
            days |= {r[0] for r in cur.fetchall()}
    days = sorted(days)
    return [d for d in days if not _part(root, "jd_versions", d).exists()]


def archive_day(conn, day: _dt.date, known: set, root: Path = ROOT) -> dict:
    """Write one finished day. The versions file goes last: its presence means the day is done."""
    import pyarrow as pa
    import pyarrow.parquet as pq
    a = _dt.datetime.combine(day, _dt.time(), _dt.timezone.utc)
    with conn.cursor() as cur:
        cur.execute(VERSIONS_SQL, {"a": a, "b": a + _dt.timedelta(days=1)})
        cols = [c[0] for c in cur.description]
        rows = cur.fetchall()
    i_fp, i_sha = cols.index("fingerprint"), cols.index("desc_sha1")
    fresh, seen = [], set()
    for r in rows:
        key = bytes.fromhex(r[i_sha])
        if key not in known and key not in seen:
            seen.add(key)
            fresh.append((r[i_fp], r[i_sha]))
    schema = pa.schema([("desc_sha1", pa.string()), ("text", pa.large_string())])
    out = _part(root, "jd_text", day)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    written = 0
    with pq.ParquetWriter(tmp, schema, compression="zstd", compression_level=ZSTD_LEVEL,
                          use_dictionary=False) as w:
        for i in range(0, len(fresh), BATCH):
            chunk = fresh[i:i + BATCH]
            with conn.cursor() as cur:
                cur.execute("SELECT desc_sha1, description FROM job_descriptions WHERE fingerprint = ANY(%s)",
                            ([fp for fp, _ in chunk],))
                text = dict(cur.fetchall())
            # A posting edited between the two reads has a new sha; its new text belongs to today.
            have = [sha for _, sha in chunk if sha in text]
            if have:
                w.write_table(pa.table({"desc_sha1": have, "text": [text[s] for s in have]}, schema=schema))
                known.update(bytes.fromhex(s) for s in have)
                written += len(have)
        # The texts replaced during the day, put back together where they were stored as a difference.
        import description_store
        with conn.cursor() as cur:
            old, history = [], _has_history(cur)
            if history:
                cur.execute("SELECT sha FROM jd_texts WHERE moved_at >= %s AND moved_at < %s ORDER BY sha",
                            (a, a + _dt.timedelta(days=1)))
                old = [bytes(r[0]) for r in cur.fetchall() if bytes(r[0]) not in known]
            for i in range(0, len(old), BATCH):
                have = [(sha.hex(), t) for sha in old[i:i + BATCH] if (t := description_store.text_of(cur, sha)) is not None]
                if have:
                    w.write_table(pa.table({"desc_sha1": [h[0] for h in have], "text": [h[1] for h in have]}, schema=schema))
                    known.update(bytes.fromhex(h[0]) for h in have)
                    written += len(have)
            edits_cols, edits = [], []
            if history:
                cur.execute(EDITS_SQL, {"a": a, "b": a + _dt.timedelta(days=1)})
                edits_cols, edits = [c[0] for c in cur.description], cur.fetchall()
    os.replace(tmp, out)
    extra = 0
    if edits:
        edits_path = _part(root, "jd_edits", day)
        datasets._atomic_write(datasets._table(edits_cols, edits), edits_path)
        extra = edits_path.stat().st_size
    versions = _part(root, "jd_versions", day)
    datasets._atomic_write(datasets._table(cols, rows), versions)
    files = [out, versions] + ([_part(root, "jd_edits", day)] if edits else [])
    return {"day": day.isoformat(), "postings": len(rows), "new_texts": written, "edits": len(edits),
            "bytes": out.stat().st_size + versions.stat().st_size + extra, "files": files}


def snapshot_resumes(conn, root: Path = ROOT) -> tuple[Path, int]:
    """The whole table, without the account id. Rewritten every run so a deletion reaches it."""
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass('resume_corpus')")
        rows = []
        if cur.fetchone()[0]:
            cur.execute("SELECT body_sha1, format, body, parsed::text, removed::text, consent_version, "
                        "date_trunc('month', created_at)::date FROM resume_corpus ORDER BY body_sha1")
            rows = cur.fetchall()
    import pyarrow as pa
    names = ["body_sha1", "format", "body", "parsed", "removed", "consent_version"]
    table = pa.table({**{n: pa.array([r[i] for r in rows], pa.large_string()) for i, n in enumerate(names)},
                      "month": pa.array([r[6] for r in rows], pa.date32())})
    path = root / "resumes" / "snapshot.parquet"
    datasets._atomic_write(table, path)
    return path, len(rows)


def private_r2() -> dict | None:
    cfg, bucket = datasets.r2_config(any_bucket=True), os.getenv("R2_PRIVATE_BUCKET", "")
    if not cfg or not bucket or bucket == os.getenv("R2_BUCKET", ""):
        return None
    return {**cfg, "bucket": bucket, "prefix": "corpus"}


def run(conn, root: Path = ROOT, today: _dt.date | None = None, max_days: int = 0, cfg=None) -> dict:
    today = today or _dt.datetime.now(_dt.timezone.utc).date()
    days = pending_days(conn, root, today)
    if max_days:
        days = days[:max_days]
    known = known_texts(root) if days else set()
    files, done = [], []
    for d in days:
        t = time.time()
        r = archive_day(conn, d, known, root)
        files += r.pop("files")
        done.append(r)
        print(f"{r['day']}: {r['postings']} postings, {r['new_texts']} new texts, "
              f"{r['bytes'] / 1e6:.1f} MB, {time.time() - t:.0f}s", flush=True)
    snap, resumes = snapshot_resumes(conn, root)
    cfg = cfg if cfg is not None else private_r2()
    # Everything not known to be uploaded, so the first run after R2 is switched on sends it all.
    sent_log = root / "_uploaded.json"
    sent = set(json.loads(sent_log.read_text())) if cfg and sent_log.exists() else set()
    up = 0
    if cfg:
        parts = [p for p in sorted(root.glob("jd_*/date=*/" + datasets.PART))
                 if p.relative_to(root).as_posix() not in sent]
        up = datasets.mirror(parts + [snap], root, cfg)
        sent_log.write_text(json.dumps(sorted(sent | {p.relative_to(root).as_posix() for p in parts})))
    return {"days": done, "resumes": resumes, "uploaded": up}


def main(argv=None) -> None:
    import argparse

    import psycopg2
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--max-days", type=int, default=0)
    a = ap.parse_args(argv)
    conn = psycopg2.connect(os.environ["DATABASE_URL"], options="-c default_transaction_read_only=on")
    conn.autocommit = True
    print(json.dumps(run(conn, max_days=a.max_days)))


if __name__ == "__main__":
    main()

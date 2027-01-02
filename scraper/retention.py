"""Retention for security and abuse telemetry. Run daily from ops/edge-node/bin/maintenance.sh.

Raw IPs, device ids and user-agent strings are not kept indefinitely (privacy policy s.6):
  risk_ip_log            rows older than IP_LOG_DAYS (default 90) are deleted
  device_profiles        rows unseen for DEVICE_DAYS (default 180) are deleted
  user_preference_audit  client_ip / user_agent blanked after AUDIT_DAYS (default 90);
                         the snapshot rows stay (they are the user's own history)
  employer applicants    removed when their role has been closed longer than the role keeps them
                         (90 days unless the employer set another period; employer_pilot.purge)
Hashed denylist entries (risk_denylist) are untouched and expire on their own.

`--closed-roles` (after corpus_archive.py, same script) takes the weight off roles that closed long ago:
  job_descriptions       the text goes CLOSED_TEXT_DAYS after the role closed (default 60), and only when the archive file that
                         holds it is in the private bucket at its full size. No bucket, nothing goes.
  jd_versions, jd_texts  the role's earlier texts and its edit log go with it, when every one of those texts is in the archive
                         too (corpus_archive.py writes them); an old text another role's history still reads stays.
  job_liveness           the page checks of a role closed that long, or gone.
The `jobs` row stays: the hiring history is made of it. So does the text of a role that somebody applied to, saved or reported.
Without `--apply` it only counts.
"""
import os
from pathlib import Path
import sys

IP_LOG_DAYS = int(os.getenv("RETENTION_IP_LOG_DAYS", "90"))
DEVICE_DAYS = int(os.getenv("RETENTION_DEVICE_DAYS", "180"))
AUDIT_DAYS = int(os.getenv("RETENTION_AUDIT_DAYS", "90"))
CLOSED_TEXT_DAYS = int(os.getenv("RETENTION_CLOSED_TEXT_DAYS", "60"))


def purge(cur) -> dict:
    out = {}
    cur.execute("DELETE FROM risk_ip_log WHERE seen_at < NOW() - make_interval(days => %s);", (IP_LOG_DAYS,))
    out["risk_ip_log"] = cur.rowcount
    cur.execute("DELETE FROM device_profiles WHERE last_seen_at < NOW() - make_interval(days => %s);", (DEVICE_DAYS,))
    out["device_profiles"] = cur.rowcount
    cur.execute("""UPDATE user_preference_audit SET client_ip = NULL, user_agent = NULL
                   WHERE written_at < NOW() - make_interval(days => %s)
                     AND (client_ip IS NOT NULL OR user_agent IS NOT NULL);""", (AUDIT_DAYS,))
    out["user_preference_audit"] = cur.rowcount
    return out


def texts_in_bucket(root: Path, cfg: dict, fsys=None) -> set:
    """desc_sha1 of every text whose archive file is in the bucket at the size it has here."""
    import pyarrow.parquet as pq
    from pyarrow import fs
    import datasets
    fsys = fsys or fs.S3FileSystem(access_key=cfg["key"], secret_key=cfg["secret"], region="auto",
                                   endpoint_override="https://" + cfg["endpoint"], connect_timeout=30, request_timeout=120)
    there = {f.path: f.size for f in fsys.get_file_info(
        fs.FileSelector(f"{cfg['bucket']}/{cfg['prefix']}/jd_text", recursive=True, allow_not_found=True)) if f.is_file}
    out = set()
    for p in sorted((root / "jd_text").glob("date=*/" + datasets.PART)):
        if there.get(f"{cfg['bucket']}/{cfg['prefix']}/{p.relative_to(root).as_posix()}") == p.stat().st_size:
            out.update(pq.ParquetFile(p).read(["desc_sha1"])["desc_sha1"].to_pylist())
    return out


def closed_roles(conn, archived: set, apply: bool = False, batch: int = 2000) -> dict:
    """Drop the texts and page checks of roles that closed long ago, a few thousand at a time."""
    import dedupe_roles
    import description_store
    out = {"texts": 0, "texts_mb": 0.0, "texts_not_archived": 0, "checks": 0, "old_texts": 0}
    with conn.cursor() as cur:
        keep = dedupe_roles.personal_ids(cur)
        cur.execute("""SELECT d.fingerprint, d.desc_sha1, j.id, pg_column_size(d.*) FROM job_descriptions d JOIN jobs j ON j.fingerprint = d.fingerprint
                       WHERE NOT j.is_active AND j.closed_at < NOW() - make_interval(days => %s)""", (CLOSED_TEXT_DAYS,))
        texts = []
        for fp, sha, job, size in cur.fetchall():
            if job in keep:
                continue
            if sha not in archived:
                out["texts_not_archived"] += 1
                continue
            texts.append((fp, sha))
            out["texts_mb"] += size / 1e6
        cur.execute("""SELECT l.job_id FROM job_liveness l LEFT JOIN jobs j ON j.id = l.job_id
                       WHERE j.id IS NULL OR (NOT j.is_active AND j.closed_at < NOW() - make_interval(days => %s))""", (CLOSED_TEXT_DAYS,))
        checks = [r[0] for r in cur.fetchall()]
    conn.rollback()
    out["texts"], out["checks"], out["texts_mb"] = len(texts), len(checks), round(out["texts_mb"], 1)
    if not apply:
        return out
    out["texts"] = out["checks"] = 0
    with conn.cursor() as cur:
        for i in range(0, len(texts), batch):       # the role may have reopened, or its text changed, since it was read
            part = texts[i:i + batch]
            # An old text of another role may be written against one of these: it is stored whole first.
            description_store.materialize(cur, part)
            cur.execute("""DELETE FROM job_descriptions d USING jobs j, unnest(%s::text[], %s::text[]) AS t(fp, sha)
                           WHERE d.fingerprint = t.fp AND d.desc_sha1 = t.sha AND j.fingerprint = d.fingerprint AND NOT j.is_active
                           RETURNING d.fingerprint""",
                        ([p[0] for p in part], [p[1] for p in part]))
            gone = [r[0] for r in cur.fetchall()]
            out["texts"] += len(gone)
            out["old_texts"] += drop_history(cur, gone, archived)
            conn.commit()
        for i in range(0, len(checks), batch):
            cur.execute("DELETE FROM job_liveness l WHERE job_id = ANY(%s) AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.id = l.job_id AND j.is_active)",
                        (checks[i:i + batch],))
            out["checks"] += cur.rowcount
            conn.commit()
    return out


def drop_history(cur, fingerprints: list, archived: set) -> int:
    """The edit log and earlier texts of roles whose text just went. A role keeps them while any of its old texts is
    not yet in the bucket; an old text stays while another role's log or another old text still reads it."""
    if not fingerprints:
        return 0
    cur.execute("SELECT fingerprint, sha, prev_sha FROM jd_versions WHERE fingerprint = ANY(%s)", (fingerprints,))
    shas: dict = {}
    for fp, sha, prev in cur.fetchall():
        shas.setdefault(fp, set()).update(bytes(s).hex() for s in (sha, prev) if s is not None)
    done = [fp for fp, s in shas.items() if s <= archived]
    if not done:
        return 0
    cur.execute("DELETE FROM jd_versions WHERE fingerprint = ANY(%s) RETURNING sha, prev_sha", (done,))
    cands = list({bytes(s) for row in cur.fetchall() for s in row if s is not None})
    cur.execute("""DELETE FROM jd_texts t WHERE t.sha = ANY(%s)
                     AND NOT EXISTS (SELECT 1 FROM jd_versions v WHERE v.sha = t.sha OR v.prev_sha = t.sha)
                     AND NOT EXISTS (SELECT 1 FROM jd_texts o WHERE o.base_sha = t.sha)""", (cands,))
    return cur.rowcount


def main_closed(apply: bool) -> None:
    import psycopg2
    import corpus_archive
    cfg = corpus_archive.private_r2()
    if not cfg:
        print("no private bucket (R2_PRIVATE_BUCKET): the texts stay in the database")
    archived = texts_in_bucket(corpus_archive.ROOT, cfg) if cfg else set()
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        print({"applied": apply, "archived_texts": len(archived), **closed_roles(conn, archived, apply)})
    finally:
        conn.close()


if __name__ == "__main__":
    if "--closed-roles" in sys.argv:
        main_closed("--apply" in sys.argv)
        sys.exit(0)
    import psycopg2
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        with conn, conn.cursor() as cur:
            print(purge(cur))
        import employer_pilot
        with conn, conn.cursor() as cur:          # its own transaction: neither purge can undo the other
            print({"employer_applicants": employer_pilot.purge(cur)})
    finally:
        conn.close()
    sys.exit(0)

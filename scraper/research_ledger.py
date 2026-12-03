"""Append-only research ledger: every benchmark and sweep that could end up in a paper.

A number in a publication has to be reproducible from what produced it: which code, which data
snapshot, which runner, what configuration. Each PersonaBench run and liveness sweep appends one
entry here, stamped with a hash of the files that decide tags and ranking (so a result still
means something in a container that has no .git).

Written to two places, both best-effort (a logging failure never fails the job):
  * Postgres `research_ledger` (db_schema.RESEARCH_LEDGER_SQL), the source of truth;
  * a JSONL file when RESEARCH_LEDGER_FILE is set, or `relay/ledger.jsonl` when that folder exists.
`scripts/research/export_ledger.py` writes the table out as research/results/ledger-YYYY-MM.jsonl
for committing, so the history survives the database and can be cited.
"""
import datetime as dt
import hashlib
import json
import os
import platform
import socket
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Everything that decides what a posting is tagged as or how a feed is ordered.
TRACKED = ("hierarchical_tagger.py", "taxonomy.py", "inference.py", "sector_adapters.py",
           "feed_index.py", "feed_relax.py", "suitability_scorer.py", "liveness.py",
           "evidence/zones.py", "evidence/cues.py", "evidence/atoms.py", "evidence/reconcile.py",
           "evidence/variants.py", "evidence/boilerplate.py", "personabench/oracle.py",
           "personabench/grid.py", "personabench/metrics.py")


def code_hash() -> str:
    h = hashlib.sha1()
    for rel in TRACKED:
        p = HERE / rel
        h.update(rel.encode())
        h.update(p.read_bytes() if p.exists() else b"-")
    return h.hexdigest()[:12]


def runner_class() -> str:
    if os.environ.get("EMPLOYED_RUNNER"):
        return os.environ["EMPLOYED_RUNNER"]
    if os.environ.get("GITHUB_ACTIONS") == "true":
        return "github-hosted" if os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted" else "self-hosted"
    return socket.gethostname()[:40]


def entry(kind: str, payload: dict) -> dict:
    try:
        from evidence import VERSION as tagger
    except Exception:
        tagger = "unknown"
    return {
        "at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "kind": kind,
        "git_sha": os.environ.get("GITHUB_SHA") or os.environ.get("EMPLOYED_GIT_SHA") or "unknown",
        "code_hash": code_hash(),
        "tagger": tagger,
        "runner": runner_class(),
        "python": platform.python_version(),
        "payload": payload,
    }


def append(kind: str, payload: dict, conn=None, path: str | None = None) -> dict:
    """Record one run. Returns the entry. Never raises."""
    e = entry(kind, payload)
    line = json.dumps(e, default=str, sort_keys=True)
    if conn is not None:
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO research_ledger (kind, git_sha, code_hash, runner, payload) "
                            "VALUES (%s, %s, %s, %s, %s::jsonb)",
                            (kind, e["git_sha"], e["code_hash"], e["runner"], json.dumps(e, default=str)))
            try:
                conn.commit()
            except Exception:
                pass
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
    target = path or os.environ.get("RESEARCH_LEDGER_FILE") or (
        str(HERE / "relay" / "ledger.jsonl") if (HERE / "relay").is_dir() else "")
    if target:
        try:
            with open(target, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:
            pass
    return e

"""Description-text mentions for the concept tracker, market map and radar.

WHY
---
`labour_market.py` matched a keyword to a role by its skill tags (`tech_stack`) or a whole word in
its title. A keyword the tagger has no skill for (deepspeed, fsdp, megatron, horovod, nccl,
model parallelism, embeddings, openai api ...) was therefore invisible unless a title named it:
measured on prod 2026-12-06, every keyword of the "Distributed training" concept had 0 skill
tags and 3 title hits, so the concept tracker showed zero for every breakdown. The description
text is not in the FeedIndex (the hot row stays narrow); it lives in `job_descriptions`.

WHAT THIS DOES
--------------
`mentions(conn, ctx, kws)` finds, in ONE read-only SQL pass over the stored descriptions of live
postings, which postings name each keyword as a whole word or phrase, and keeps the answer as
numpy row arrays over the live index. Keywords are cached per index build, so a concept preset
costs one scan the first time and nothing afterwards; the whole thing is behind
`intel_cached` and `INTEL_SLOTS` like every other answer.

COVERAGE IS PARTIAL AND SAID SO. Only postings whose description we stored can be matched
(about 7% of live roles on prod 2026-12-06: 48k of 719k). `coverage()` reports the share and every
payload that uses description matches carries it, together with the per-route counts
(`skill`, `title`, `description`) so a reader sees how much of a number is read from text.
A description-only hit is never presented as a share of all roles.
"""
from __future__ import annotations

import re
import threading
import time
from typing import Iterable, Optional

import numpy as np

TTL = 24 * 3600                 # descriptions are stored once; a day-old scan is fine
MAX_TERMS_PER_SCAN = 120
# One request may trigger at most this many never-scanned terms; the rest stay matched on
# skill tags and titles until a later request scans them. Bounds what a caller can make the
# database do (custom concepts are free text).
MAX_NEW_TERMS_PER_CALL = 24
STATEMENT_TIMEOUT_MS = 45_000   # the whole scan of one call, not per chunk
_LOCK = threading.RLock()       # guards _STORE/_COV/_INFLIGHT only; never held across SQL
_SCAN_SLOT = threading.BoundedSemaphore(1)   # one description scan at a time, process-wide
_INFLIGHT: set = set()
# term -> (job ids ndarray, fetched_at). `terms_done` also holds terms with no hits.
_STORE: dict = {}
_COV = {"described_live": None, "live": None, "at": 0.0}
_INSTALLED = {"on": False}


def _pg_term(term: str) -> str:
    """One keyword as a PostgreSQL ARE alternative. Whole word/phrase, no letters or digits
    glued on either side (the boundary is applied around the whole alternation)."""
    t = re.sub(r"\s+", " ", term.lower().strip())
    return re.sub(r"([^a-z0-9 ])", r"\\\1", t).replace(" ", r"[ \-]")


def _pattern(terms: list) -> str:
    # longest first so "model serving" wins over a shorter term it contains
    alts = "|".join(_pg_term(t) for t in sorted(terms, key=len, reverse=True))
    return f"(?<![a-z0-9])({alts})(?![a-z0-9])"


def norm(term: str) -> str:
    return re.sub(r"[\s\-]+", " ", term.lower().strip())


def install(mentions: dict, described_live: Optional[int] = None, live: Optional[int] = None):
    """Seed the store (tests, or a warm-up job): {term: [job ids]}."""
    with _LOCK:
        now = time.time()
        for k, ids in mentions.items():
            _STORE[norm(k)] = (np.asarray(sorted(set(ids)), dtype=np.int64), now)
        _COV.update(described_live=described_live, live=live, at=now)
        _INSTALLED["on"] = True


def reset():
    with _LOCK:
        _STORE.clear()
        _COV.update(described_live=None, live=None, at=0.0)
        _INSTALLED["on"] = False


def coverage() -> dict:
    d, n = _COV["described_live"], _COV["live"]
    return {"described_live": d, "live": n,
            "share": round(d / n, 4) if d and n else None,
            "scanned_at": _COV["at"] or None}


def known(term: str) -> bool:
    e = _STORE.get(norm(term))
    return bool(e and time.time() - e[1] < TTL)


def rows_for(ctx, term: str) -> np.ndarray:
    """Live-index rows whose stored description names `term` (empty when not scanned)."""
    e = _STORE.get(norm(term))
    if not e or not len(e[0]):
        return np.zeros(0, dtype=np.int32)
    ids = ctx.ix.id
    pos = np.searchsorted(ids, e[0])
    pos[pos >= len(ids)] = 0
    ok = ids[pos] == e[0]
    return pos[ok].astype(np.int32)


def _scan(conn, terms: list) -> dict:
    """{term: [ids]} for the stored descriptions of live postings."""
    out = {t: [] for t in terms}
    if not terms:
        return out
    sql = """
        SELECT j.id, lower(x.m) AS m
        FROM jobs j
        JOIN job_descriptions d ON d.fingerprint = j.fingerprint
        CROSS JOIN LATERAL (SELECT DISTINCT (regexp_matches(lower(d.description), %s, 'g'))[1] AS m) x
        WHERE j.is_active"""
    want = {norm(t): t for t in terms}
    with conn.cursor() as cur:
        cur.execute("SET LOCAL statement_timeout = %s", (STATEMENT_TIMEOUT_MS,))
        cur.execute(sql, (_pattern(terms),))
        for jid, m in cur:
            t = want.get(norm(m))
            if t is not None:
                out[t].append(jid)
    return out


def _cover(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM jobs j JOIN job_descriptions d ON d.fingerprint = j.fingerprint "
                    "WHERE j.is_active AND NOT COALESCE(j.is_aggregator, FALSE)")
        described = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM jobs WHERE is_active AND NOT COALESCE(is_aggregator, FALSE)")
        live = cur.fetchone()[0]
    _COV.update(described_live=int(described), live=int(live), at=time.time())


def ensure(conn, terms: Iterable[str]) -> dict:
    """Make sure every term has been scanned (and is fresh). Never raises: a failed scan leaves
    the keyword matching its skill tags and title only, and the payload says so."""
    want = []
    for t in terms:
        n = norm(t)
        if len(n) >= 3 and n not in want and not known(n):
            want.append(n)
    if not want or conn is None:
        return coverage()
    with _LOCK:
        want = [t for t in want if not known(t) and t not in _INFLIGHT][:MAX_NEW_TERMS_PER_CALL]
        _INFLIGHT.update(want)
    try:
        # A second scan never queues behind the first: this request answers from skill tags
        # and titles (the payload's coverage says so) and a later one fills the gap.
        if want and _SCAN_SLOT.acquire(blocking=False):
            try:
                got = None
                try:
                    got = _scan(conn, want)
                    conn.commit()
                except Exception:
                    try:
                        conn.rollback()
                    except Exception:
                        pass
                if got is not None:
                    now = time.time()
                    with _LOCK:
                        for t, ids in got.items():
                            _STORE[norm(t)] = (np.asarray(sorted(set(ids)), dtype=np.int64), now)
            finally:
                _SCAN_SLOT.release()
    finally:
        with _LOCK:
            _INFLIGHT.difference_update(want)
    if _COV["described_live"] is None or time.time() - _COV["at"] > TTL:
        try:
            _cover(conn)
            conn.commit()
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
    return coverage()

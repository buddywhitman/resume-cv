"""Active learning: choose which postings a person should label next.

Gold labels are expensive, so label where the tagger is least sure rather than at random. Each row
is a dict with the posting's id, its `evidence.category` block (top-k, margin, basis) and optional
`epistemic` map. The pick is the smallest margins first, spread across categories so one noisy
branch does not eat the whole budget, with a slice of random rows kept for an unbiased audit.

    picked = choose(rows, n=60, audit_share=0.1, seed=7)
"""
import random
from collections import defaultdict


def _margin(r) -> float:
    return float(((r.get("evidence") or {}).get("category") or {}).get("margin", 0.0))


def _cat(r) -> str:
    top = ((r.get("evidence") or {}).get("category") or {}).get("top") or []
    return top[0][0].split("/")[0] if top else ""


def choose(rows, n: int = 60, audit_share: float = 0.1, seed: int = 0):
    rows = [r for r in rows if r.get("job_id") is not None]
    rng = random.Random(seed)
    n_audit = min(int(round(n * audit_share)), len(rows))
    audit = rng.sample(rows, n_audit) if n_audit else []
    taken = {r["job_id"] for r in audit}
    pool = defaultdict(list)
    for r in sorted((r for r in rows if r["job_id"] not in taken), key=_margin):
        pool[_cat(r)].append(r)
    picked = []
    # round-robin over categories, each already ordered most uncertain first
    while len(picked) < n - n_audit and any(pool.values()):
        for cat in sorted(pool, key=lambda c: _margin(pool[c][0]) if pool[c] else 1e9):
            if pool[cat] and len(picked) < n - n_audit:
                picked.append(pool[cat].pop(0))
    return [dict(r, reason="uncertain") for r in picked] + [dict(r, reason="audit") for r in audit]

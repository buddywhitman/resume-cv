"""Phase 4 groundwork: JobGraph propagation, offline.

A posting that does not state a field (work mode, visa, education...) often has siblings that do:
the same employer posting the same role for another city or team. JobGraph links such postings and
fills an unknown field from the siblings that *state* it, as a deduction with a confidence and the
evidence behind it. It never overwrites a stated value, never reads a deduced value as evidence
(no echo chambers), and returns proposals: applying them is a separate, PersonaBench-gated step.

    rows = [{"job_id": 1, "company": "Acme", "title": "Data Analyst", "fields": {"work_arrangement": "hybrid"},
             "epistemic": {"work_arrangement": "stated"}}, ...]
    proposals = propagate(rows, "work_arrangement")
    # {job_id: {"value": "hybrid", "confidence": 0.83, "support": [ids...]}}
"""
import re
from collections import defaultdict

_STOP = {"senior", "sr", "junior", "jr", "lead", "staff", "principal", "i", "ii", "iii", "iv", "the", "and",
         "of", "for", "-", "intern", "internship"}


def _tokens(title: str) -> frozenset:
    words = re.findall(r"[a-z0-9+#]+", (title or "").lower())
    return frozenset(w for w in words if w not in _STOP)


def _jaccard(a, b) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def build_graph(rows, min_sim: float = 0.6):
    """{job_id: [(neighbour_id, weight)]}: same employer, similar title. Blocking by employer keeps it
    linear in practice (comparisons only inside one company's postings)."""
    by_co = defaultdict(list)
    for r in rows:
        by_co[(r.get("company") or "").strip().lower()].append((r["job_id"], _tokens(r.get("title"))))
    g = defaultdict(list)
    for co, items in by_co.items():
        if not co:
            continue
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                w = _jaccard(items[i][1], items[j][1])
                if w >= min_sim:
                    g[items[i][0]].append((items[j][0], w))
                    g[items[j][0]].append((items[i][0], w))
    return g


def propagate(rows, field: str, min_sim: float = 0.6, min_support: int = 2, min_conf: float = 0.7):
    graph = build_graph(rows, min_sim)
    byid = {r["job_id"]: r for r in rows}

    def stated(r):
        return (r.get("epistemic") or {}).get(field) == "stated" and (r.get("fields") or {}).get(field) not in (None, "", "unspecified")

    out = {}
    for r in rows:
        if stated(r):
            continue
        votes, support = defaultdict(float), defaultdict(list)
        for nid, w in graph.get(r["job_id"], ()):
            n = byid[nid]
            if stated(n):                      # only stated siblings vote: a deduction never feeds another
                v = n["fields"][field]
                votes[v] += w
                support[v].append(nid)
        if not votes:
            continue
        best = max(votes, key=votes.get)
        conf = votes[best] / sum(votes.values())
        if len(support[best]) >= min_support and conf >= min_conf:
            out[r["job_id"]] = {"value": best, "confidence": round(conf, 3), "support": sorted(support[best])}
    return out

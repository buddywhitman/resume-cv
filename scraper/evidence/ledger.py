"""Phase 4 groundwork: the rule ledger.

Every tagging rule (a cue, a zone heading, a title phrase) gets a running record of how often it fired
and how often a gold label agreed. A rule whose precision's Wilson lower bound falls below a floor,
on enough evidence, is listed for retirement; one with too little evidence is left alone. This is
the "self-healing" half of phase 4: the nightly job proposes, a person (or PersonaBench) disposes.
Pure bookkeeping, no I/O; the nightly job persists `to_dict()`.
"""
import math


def wilson_lower(k: int, n: int, z: float = 1.96) -> float:
    if n == 0:
        return 0.0
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    m = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (c - m) / d


class Ledger:
    def __init__(self, data=None):
        self.data = {k: dict(v) for k, v in (data or {}).items()}

    def record(self, rule: str, correct: bool) -> None:
        e = self.data.setdefault(rule, {"fired": 0, "correct": 0})
        e["fired"] += 1
        e["correct"] += 1 if correct else 0

    def precision(self, rule: str):
        e = self.data.get(rule) or {"fired": 0, "correct": 0}
        return (e["correct"] / e["fired"] if e["fired"] else None), wilson_lower(e["correct"], e["fired"])

    def to_retire(self, floor: float = 0.8, min_n: int = 20):
        """Rules confidently worse than `floor`: their best-case precision (upper bound) is below it."""
        out = []
        for rule, e in self.data.items():
            n, k = e["fired"], e["correct"]
            if n < min_n:
                continue
            upper = 1 - wilson_lower(n - k, n)
            if upper < floor:
                out.append((rule, round(k / n, 3), n))
        return sorted(out, key=lambda x: x[1])

    def to_dict(self):
        return {k: dict(v) for k, v in self.data.items()}

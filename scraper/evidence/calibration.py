"""Calibration for the confidence scores the evidence pass stores.

Given (score, correct) pairs - a score from the trace (for example the category margin) and whether
a gold label agreed with the tag - this builds a reliability table and fits an isotonic map from
score to probability of being right (pool-adjacent-violators). The fitted map is a plain list of
(score, probability) steps: it is saved as JSON and applied as a lookup, so production stays
deterministic and never calls a model. Fitting happens offline, behind PersonaBench.

    pairs = [(margin, tag == gold), ...]
    cal = fit(pairs)
    cal.predict(12.5)          # probability a tag with this margin is right
    ece(pairs)                 # expected calibration error of the raw scores read as 0..1
"""
import json
from bisect import bisect_right


class Isotonic:
    def __init__(self, xs, ys):
        self.xs, self.ys = list(xs), list(ys)

    def predict(self, x: float) -> float:
        if not self.xs:
            return 0.5
        i = bisect_right(self.xs, x) - 1
        return self.ys[max(i, 0)]

    def to_json(self) -> str:
        return json.dumps({"xs": self.xs, "ys": self.ys})

    @classmethod
    def from_json(cls, s: str) -> "Isotonic":
        d = json.loads(s)
        return cls(d["xs"], d["ys"])


def fit(pairs) -> Isotonic:
    """Monotone non-decreasing probability of 'correct' against score."""
    agg = {}
    for x, y in pairs:
        c = agg.setdefault(float(x), [0.0, 0])      # equal scores are one point: pool them first
        c[0] += 1.0 if y else 0.0
        c[1] += 1
    # blocks of [sum, count, first x]; merge while the means decrease (pool adjacent violators)
    blocks = []
    for x in sorted(agg):
        blocks.append([agg[x][0], agg[x][1], x])
        while len(blocks) > 1 and blocks[-2][0] / blocks[-2][1] > blocks[-1][0] / blocks[-1][1]:
            s, n, _ = blocks.pop()
            blocks[-1][0] += s
            blocks[-1][1] += n
    return Isotonic([b[2] for b in blocks], [round(b[0] / b[1], 4) for b in blocks])


def reliability(pairs, bins: int = 10):
    """[(mean predicted, observed rate, n)] for scores that are already probabilities in 0..1."""
    rows = [[0.0, 0.0, 0] for _ in range(bins)]
    for p, y in pairs:
        i = min(int(max(min(p, 1.0), 0.0) * bins), bins - 1)
        rows[i][0] += p
        rows[i][1] += 1.0 if y else 0.0
        rows[i][2] += 1
    return [(r[0] / r[2], r[1] / r[2], r[2]) for r in rows if r[2]]


def ece(pairs, bins: int = 10) -> float:
    n = len(pairs)
    if not n:
        return 0.0
    return sum(abs(p - o) * c for p, o, c in reliability(pairs, bins)) / n


def brier(pairs) -> float:
    return sum((p - (1.0 if y else 0.0)) ** 2 for p, y in pairs) / len(pairs) if pairs else 0.0

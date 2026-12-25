"""Phase 3 groundwork: an additive (GAM-style) intent model trained offline on Apply clicks.

Why additive: every feature gets its own shape function, so the fitted model is a table a person can
read ("clicks rise with title match, flatten after 0.6") and a compiled lookup at serve time. No
model call, no opaque weights, deterministic.

Why IPS: a click at rank 1 says less about relevance than a click at rank 40, because few people
look at rank 40. Each example is weighted by 1 / P(examined | rank) so the model learns relevance,
not "what we already ranked first". `examination()` is the standard power-law position model; its
exponent has to be measured with a small randomised interleave before the weights mean anything
(`apply_events` stores the rank of each click but not impressions, so it cannot be recovered from
the log alone). Until that is run, treat the fit as a method under test, not a ranking change.

    examples = [{"x": {"title_match": 0.9, "fresh_days": 2}, "y": 1, "rank": 3}, ...]
    model = fit(examples, features=["title_match", "fresh_days"], eta=1.0)
    model.score({"title_match": 0.4, "fresh_days": 9})      # log-odds
    open("intent.json", "w").write(model.to_json())
"""
import json
import math
from bisect import bisect_right


def examination(rank: int, eta: float = 1.0) -> float:
    """P(a person looked at this position), 1 at rank 1, falling as a power law."""
    return 1.0 / (max(int(rank), 1) ** eta)


def ips_weight(rank: int, eta: float = 1.0, clip: float = 20.0) -> float:
    return min(1.0 / examination(rank, eta), clip)


class Additive:
    def __init__(self, bias, edges, shapes):
        self.bias, self.edges, self.shapes = bias, edges, shapes

    def _bin(self, f, v):
        return min(bisect_right(self.edges[f], v), len(self.shapes[f]) - 1)

    def score(self, x: dict) -> float:
        return self.bias + sum(self.shapes[f][self._bin(f, x.get(f, 0.0))] for f in self.shapes)

    def prob(self, x: dict) -> float:
        return 1.0 / (1.0 + math.exp(-self.score(x)))

    def shape(self, f):
        return list(zip([None] + self.edges[f], self.shapes[f]))

    def to_json(self) -> str:
        return json.dumps({"bias": self.bias, "edges": self.edges, "shapes": self.shapes})

    @classmethod
    def from_json(cls, s):
        d = json.loads(s)
        return cls(d["bias"], d["edges"], d["shapes"])


def _edges(values, bins):
    vs = sorted(values)
    if not vs:
        return []
    cuts = sorted({vs[min(len(vs) - 1, (len(vs) * i) // bins)] for i in range(1, bins)})
    return cuts


def fit(examples, features, bins: int = 8, rounds: int = 60, lr: float = 0.3,
        eta: float = 1.0, clip: float = 20.0, ridge: float = 1.0) -> Additive:
    """Cyclic gradient boosting of one-feature shape functions on the IPS-weighted logistic loss."""
    n = len(examples)
    if not n:
        return Additive(0.0, {f: [] for f in features}, {f: [0.0] for f in features})
    w = [ips_weight(e.get("rank", 1), eta, clip) for e in examples]
    y = [1.0 if e["y"] else 0.0 for e in examples]
    edges = {f: _edges([e["x"].get(f, 0.0) for e in examples], bins) for f in features}
    idx = {f: [min(bisect_right(edges[f], e["x"].get(f, 0.0)), len(edges[f])) for e in examples] for f in features}
    shapes = {f: [0.0] * (len(edges[f]) + 1) for f in features}
    sw = sum(w)
    p0 = min(max(sum(wi * yi for wi, yi in zip(w, y)) / sw, 1e-4), 1 - 1e-4)
    bias = math.log(p0 / (1 - p0))
    F = [bias] * n
    for _ in range(rounds):
        for f in features:
            g = [0.0] * len(shapes[f])
            h = [ridge] * len(shapes[f])
            for i in range(n):
                p = 1.0 / (1.0 + math.exp(-F[i]))
                b = idx[f][i]
                g[b] += w[i] * (y[i] - p)
                h[b] += w[i] * p * (1 - p)
            for b in range(len(g)):
                step = lr * g[b] / h[b]
                shapes[f][b] += step
            for i in range(n):
                F[i] += lr * g[idx[f][i]] / h[idx[f][i]]
    # centre each shape so the bias carries the base rate and shapes read as lifts
    for f in features:
        m = sum(shapes[f][idx[f][i]] * w[i] for i in range(n)) / sw
        shapes[f] = [round(s - m, 4) for s in shapes[f]]
        bias += m
    return Additive(round(bias, 4), edges, shapes)


def auc(scored) -> float:
    """scored: [(score, y)]. Probability a clicked row outranks an unclicked one."""
    pos = [s for s, y in scored if y]
    neg = [s for s, y in scored if not y]
    if not pos or not neg:
        return 0.5
    wins = sum((p > q) + 0.5 * (p == q) for p in pos for q in neg)
    return wins / (len(pos) * len(neg))

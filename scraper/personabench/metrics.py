"""PersonaBench metrics. Pure functions over lists; no numpy needed for these sizes.

leak_at_k(order, ineligible, k)            share of the top k the persona cannot apply to
eligible_recall(order, eligible_pool)      share of eligible rows the feed returns at all
ndcg_at_k(order, grades, k)                against the ideal ordering of the same grades
inversions_per_100(order, grades, k)       pairs in the top k ranked against their grade
ece(probs, labels, bins)                   expected calibration error of field probabilities
"""
import math


def leak_at_k(order: list, ineligible: set, k: int = 50) -> float:
    top = order[:k]
    return (sum(1 for x in top if x in ineligible) / len(top)) if top else 0.0


def eligible_recall(order: list, eligible_pool: set) -> float:
    if not eligible_pool:
        return 1.0
    shown = set(order)
    return len(eligible_pool & shown) / len(eligible_pool)


def dcg(gains: list) -> float:
    return sum((2 ** g - 1) / math.log2(i + 2) for i, g in enumerate(gains))


def ndcg_at_k(order: list, grades: dict, k: int = 20, pool=None) -> float:
    """nDCG of the first k of `order`. The ideal is the best k grades among `pool`
    (default: everything in `order`), so a feed that left out a grade-2 row is penalised."""
    got = [grades.get(x, 0) for x in order[:k]]
    pool_grades = sorted((grades.get(x, 0) for x in (pool if pool is not None else order)), reverse=True)[:k]
    ideal = dcg(pool_grades)
    return dcg(got) / ideal if ideal > 0 else 1.0


def inversions_per_100(order: list, grades: dict, k: int = 100) -> float:
    top = [grades.get(x, 0) for x in order[:k]]
    pairs = inv = 0
    for i in range(len(top)):
        for j in range(i + 1, len(top)):
            if top[i] != top[j]:
                pairs += 1
                inv += top[i] < top[j]
    return 100.0 * inv / pairs if pairs else 0.0


def ece(probs: list, labels: list, bins: int = 10) -> float:
    if not probs:
        return 0.0
    total, err = len(probs), 0.0
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        idx = [i for i, p in enumerate(probs) if lo <= p < hi or (b == bins - 1 and p == 1.0)]
        if idx:
            conf = sum(probs[i] for i in idx) / len(idx)
            acc = sum(1 for i in idx if labels[i]) / len(idx)
            err += len(idx) / total * abs(conf - acc)
    return err


TARGETS = {"leak@50": 0.002, "recall": 0.98, "ndcg@20": 0.85, "inversions": 3.0}


def passes(m: dict) -> dict:
    return {
        "leak@50": m["leak@50"] <= TARGETS["leak@50"],
        "recall": m["recall"] >= TARGETS["recall"],
        "ndcg@20": m["ndcg@20"] >= TARGETS["ndcg@20"],
        "inversions": m["inversions"] <= TARGETS["inversions"],
    }

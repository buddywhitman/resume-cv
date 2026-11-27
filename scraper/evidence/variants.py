"""Typo-tolerant rescue for titles no taxonomy phrase matched.

The category index is exact phrase lookup, so "Sofware Enginer Intern" matched nothing and the
posting sank to the bottom of every feed with no field. Rather than hand-adding misspellings,
each unknown title token of five or more letters is corrected to the vocabulary word within
edit distance 1 (2 for words of nine or more letters), and only if exactly one vocabulary word
is that close: an ambiguous correction is no correction. The corrected title is then
classified normally.

Only used when the plain classifier returned nothing, so it can never change a category the
exact matcher was sure of.
"""
import re
from functools import lru_cache

import taxonomy

try:
    from rapidfuzz.distance import Levenshtein as _Lev

    def _dist(a: str, b: str, k: int) -> int:
        return _Lev.distance(a, b, score_cutoff=k)
except Exception:  # rapidfuzz is in requirements.txt; a bounded pure-Python fallback
    def _dist(a: str, b: str, k: int) -> int:
        """Levenshtein distance, or k + 1 once it is known to exceed k."""
        if abs(len(a) - len(b)) > k:
            return k + 1
        prev = list(range(len(b) + 1))
        for i, ca in enumerate(a, 1):
            cur = [i] + [0] * len(b)
            for j, cb in enumerate(b, 1):
                cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb))
            if min(cur) > k:
                return k + 1
            prev = cur
        return prev[-1]

_TOKEN_RE = re.compile(r"[a-z]+")


@lru_cache(maxsize=1)
def _vocab() -> tuple[frozenset, dict]:
    words = set()
    for phrase in taxonomy._KW_INDEX:
        words.update(t for t in _TOKEN_RE.findall(phrase) if len(t) >= 5)
    by_len: dict[int, list[str]] = {}
    for w in words:
        by_len.setdefault(len(w), []).append(w)
    return frozenset(words), by_len


def correct_token(tok: str) -> str:
    words, by_len = _vocab()
    if len(tok) < 5 or tok in words:
        return tok
    k = 2 if len(tok) >= 9 else 1
    hits = []
    for n in range(len(tok) - k, len(tok) + k + 1):
        for w in by_len.get(n, ()):
            if _dist(tok, w, k) <= k:
                hits.append(w)
                if len(hits) > 1:
                    return tok
    return hits[0] if hits else tok


def correct_title(title: str) -> str:
    low = (title or "").lower()
    return _TOKEN_RE.sub(lambda m: correct_token(m.group(0)), low)


def rescue_category(title: str, description: str = "") -> str:
    """The category of the typo-corrected title, or "" if correction changes nothing."""
    fixed = correct_title(title)
    if fixed == (title or "").lower():
        return ""
    return taxonomy.classify_category(fixed, description)

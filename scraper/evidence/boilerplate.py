"""Employer-contrastive boilerplate.

A sentence an employer repeats in most of its postings (the mission blurb, the benefits block,
the EEO notice, "we partner with marketing and sales across 40 countries") says nothing about
any one job. Today the tagger handles each such text with its own patch (_strip_benefits,
reconcile_domain's footer rule, the description cap, two scan windows). This module replaces
them with one rule that adapts to each employer: hash every sentence, count in how many of the
employer's postings it appears, and treat a sentence present in at least SHARE of at least
MIN_POSTINGS postings as that employer's boilerplate.

Two ways to use it, both pure functions:
  * batch(texts)            one scrape of one board gives all its postings at once, so the
                            boilerplate can be found inside the batch with no database.
  * strip(text, hashes)     with a stored set (scripts/maintenance/build_boilerplate.py
                            writes one per employer from job_descriptions).
"""
import hashlib
import re
from collections import Counter

SHARE = 0.30
MIN_POSTINGS = 5
MIN_CHARS = 40

_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")
_NORM_RE = re.compile(r"[^a-z]+")


def sentences(text: str) -> list[str]:
    return [s.strip() for s in _SPLIT_RE.split(text or "") if len(s.strip()) >= MIN_CHARS]


def sentence_hash(s: str) -> str:
    """Stable across whitespace, case, punctuation and numbers (dates, counts, years)."""
    return hashlib.sha1(_NORM_RE.sub(" ", s.lower()).strip().encode()).hexdigest()[:16]


def batch(texts: list[str], share: float = SHARE, min_postings: int = MIN_POSTINGS) -> set[str]:
    """Boilerplate sentence hashes among one employer's postings."""
    if len(texts) < min_postings:
        return set()
    counts = Counter()
    for t in texts:
        counts.update({sentence_hash(s) for s in sentences(t)})
    floor = max(2, int(share * len(texts) + 0.999))
    return {h for h, c in counts.items() if c >= floor}


def strip(text: str, hashes: set[str]) -> str:
    """`text` without its boilerplate sentences, in their original order. The line breaks
    between the sentences it keeps stay, so zone headings ("Nice to have:") still work."""
    if not hashes or not text:
        return text or ""
    out, pos = [], 0
    for m in _SPLIT_RE.finditer(text + "\n"):
        piece = text[pos:m.start()]
        if not (len(piece.strip()) >= MIN_CHARS and sentence_hash(piece.strip()) in hashes):
            out.append(piece + m.group(0))
        pos = m.end()
    return "".join(out).strip()

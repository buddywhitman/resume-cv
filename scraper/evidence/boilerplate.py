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


# A skill is the employer's and not the job's when the sentence naming it is on at least this share of the board's job
# titles, across this many fields of work. "BLS required" on a board of nurses repeats too, in one field: it stays.
SKILL_SHARE = 0.40
SKILL_FIELDS = 3


def employer_sentences(postings) -> list[str]:
    """The sentences an employer puts in its postings whatever the job. `postings`: (title, category_path, text)."""
    by_title = {}
    for title, path, text in postings:
        if (text or "").strip():
            by_title.setdefault(_NORM_RE.sub(" ", (title or "").lower()).strip(), ((path or "").split("/")[0], text))
    if len(by_title) < MIN_POSTINGS:
        return []
    count, fields, said = Counter(), {}, {}
    for root, text in by_title.values():
        for h, s in {sentence_hash(s): s for s in sentences(text)}.items():
            count[h] += 1
            said[h] = s
            if root:
                fields.setdefault(h, set()).add(root)
    floor = max(3, SKILL_SHARE * len(by_title))
    return [said[h] for h, n in count.items() if n >= floor and len(fields.get(h, ())) >= SKILL_FIELDS]


def own_skills(postings, skills) -> list[list[str]]:
    """Each posting's `skills` without those only the employer's own sentences name ("where everyone can excel", "trade
    crypto, equities, derivatives" in every opening of one exchange). Same order as `postings`."""
    from hierarchical_tagger import extract_skills, names_skill
    theirs = employer_sentences(postings)
    blurb = set(extract_skills("\n".join(theirs).lower())) if theirs else set()
    if not blurb:
        return [list(s or []) for s in skills]
    hashes, out = {sentence_hash(s) for s in theirs}, []
    for (title, _path, text), have in zip(postings, skills):
        doubt = blurb.intersection(have or ()) if (text or "").strip() else ()
        own = f"{title or ''}\n{strip(text, hashes)}".lower() if doubt else ""
        out.append([s for s in have or [] if s not in doubt or names_skill(s, own)])
    return out

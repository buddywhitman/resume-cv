"""Write posting descriptions to `job_descriptions` (db_schema.JOB_DESCRIPTIONS_SQL).

One helper for every writer (scraper ingest, refresh_postings.py, backfill_descriptions.py),
so they cannot drift on normalisation or on when a row counts as changed.

    store(cur, [(fingerprint, description, source, evidence_dict_or_None), ...])

A row is rewritten only when its text changed (sha1 of the normalised text); `changed_at`
then records when the employer edited the posting, which is itself a signal (a posting whose
requirements were rewritten is worth re-tagging, and one rewritten weekly is probably being
re-posted to look fresh). Evidence is refreshed on every write since the tagger moves faster
than employers do.
"""
import hashlib
import html
import json
import re

import psycopg2.extras

MAX_CHARS = 60_000          # a posting longer than this is a page scrape, not a posting
_WS_RE = re.compile(r"[ \t\r\f\v]+")
_NL_RE = re.compile(r"\n\s*\n+")

UPSERT_SQL = """
INSERT INTO job_descriptions (fingerprint, description, desc_sha1, chars, source, evidence)
VALUES %s
ON CONFLICT (fingerprint) DO UPDATE SET
    description = EXCLUDED.description,
    desc_sha1   = EXCLUDED.desc_sha1,
    chars       = EXCLUDED.chars,
    source      = EXCLUDED.source,
    evidence    = COALESCE(EXCLUDED.evidence, job_descriptions.evidence),
    changed_at  = CASE WHEN job_descriptions.desc_sha1 IS DISTINCT FROM EXCLUDED.desc_sha1
                       THEN NOW() ELSE job_descriptions.changed_at END,
    stored_at   = NOW()
"""


_BLOCK_RE = re.compile(r"<\s*/?(?:br|p|li|ul|ol|div|h[1-6]|tr|table|section|article|header|footer|blockquote|dd|dt|hr)\b[^>]*>",
                       re.I)
_TAG_RE = re.compile(r"<(script|style)\b[^>]*>.*?</\1\s*>|</?[a-z][^>]*>|<!--.*?-->", re.S | re.I)


def is_markup(text: str) -> bool:
    return bool(text) and ("&lt;" in text or "</" in text or "&nbsp;" in text or "<br" in text)


def plain_text(raw: str) -> str:
    """A posting's markup as the lines a reader sees: one per paragraph and bullet.

    Greenhouse sends its HTML escaped a second time ("&lt;li&gt;5+&amp;nbsp;years"), so it is unescaped until real
    tags appear. Every tag rule reads words and sentences; in markup they misread about three postings in ten."""
    text = raw or ""
    for _ in range(2):
        if "&lt;" not in text:
            break
        text = html.unescape(text)
    text = html.unescape(_TAG_RE.sub(" ", _BLOCK_RE.sub("\n", text)))
    text = re.sub(r"[ \t\r\f\v\xa0\u200b]+", " ", text)
    return re.sub(r" ?\n\s*", "\n", text).strip()


def normalise(text: str) -> str:
    text = _WS_RE.sub(" ", text or "")
    text = _NL_RE.sub("\n", text)
    return text.strip()[:MAX_CHARS]


def digest(text: str) -> str:
    return hashlib.sha1(normalise(text).lower().encode("utf-8", "ignore")).hexdigest()


def rows_from_jobs(jobs, source: str = "ingest") -> list:
    """(fingerprint, text, source, evidence) for every posting that carries a description."""
    out = []
    for j in jobs:
        text = normalise(getattr(j, "description", "") or "")
        fp = getattr(j, "fingerprint", "")
        if fp and len(text) >= 40:
            out.append((fp, text, source, getattr(j, "evidence_trace", None) or None))
    return out


def store(cur, rows) -> int:
    """Upsert descriptions. Returns the number of rows sent."""
    values, seen = [], set()
    for fp, text, source, evidence in rows:
        text = normalise(text)
        if not fp or fp in seen or len(text) < 40:
            continue
        seen.add(fp)
        values.append((fp, text, digest(text), len(text), source,
                       json.dumps(evidence) if evidence else None))
    if values:
        psycopg2.extras.execute_values(cur, UPSERT_SQL, values, page_size=500)
    return len(values)


def rewrite(cur, fingerprint: str, text: str, evidence=None) -> None:
    """Replace a stored text with a more readable copy of itself. `changed_at` stays: the employer edited nothing."""
    text = normalise(text)
    cur.execute("UPDATE job_descriptions SET description = %s, desc_sha1 = %s, chars = %s,"
                " evidence = COALESCE(%s::jsonb, evidence), stored_at = NOW() WHERE fingerprint = %s",
                (text, digest(text), len(text), json.dumps(evidence) if evidence else None, fingerprint))

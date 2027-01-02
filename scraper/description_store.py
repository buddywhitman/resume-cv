"""Write posting descriptions to `job_descriptions` (db_schema.JOB_DESCRIPTIONS_SQL), and keep every earlier text.

One helper for every writer (scraper ingest, refresh_postings.py, backfill_descriptions.py),
so they cannot drift on normalisation or on when a row counts as changed.

    store(cur, [(fingerprint, description, source, evidence_dict_or_None), ...])

A row is rewritten only when something in it changed: its text (sha1 of the normalised text), its
source or its evidence. An unchanged posting read again costs a primary-key lookup, no write: the
refresh used to rewrite every text it read, and a rewritten text is a new compressed copy in TOAST
and in the write-ahead log. When only the evidence changed the text keeps its stored copy.

`changed_at` records when the employer edited the posting, which is itself a signal (a posting whose
requirements were rewritten is worth re-tagging, and one rewritten weekly is probably being re-posted
to look fresh).

VERSIONS (docs/corpus.md, "Versions in the database")
------------------------------------------------------
When the text changes, the old one moves to `jd_texts` and `jd_versions` gets a row saying when,
how much and what kind of change it was:

  first     the text the posting had before its first recorded edit (seen_at = when we first had it)
  format    the same words, laid out differently (markup, spacing)
  edit      under a third of the lines changed
  rewrite   more than that

`changes` names what moved among the few things a reader plans around: pay figures, years of
experience, remote/hybrid/on-site, sponsorship wording. They are what the text says, read by
pattern; nothing here passes for a fact about the role.

`jd_texts` holds each distinct old text once. Most edits touch a few lines, so the old text is stored
as the lines that differ from the text that replaced it (`base_sha`, found at posting `base_fp`):
a list of [start, end) line ranges to copy from the newer text and the old lines between them.
When that would not save at least MIN_SAVING of the text, it is stored whole. `text_of()` puts it
back together; `materialize()` stores it whole again before its newer text goes away.
"""
import datetime as _dt
import difflib
import hashlib
import html
import json
import re

MAX_CHARS = 60_000          # a posting longer than this is a page scrape, not a posting
HISTORY = True              # module switch for tests and the storage benchmark
DELTAS = True               # store an old text as its difference from the newer one where that is smaller
MIN_SAVING = 0.4            # ...by at least this share of the text
_WS_RE = re.compile(r"[ \t\r\f\v]+")
_NL_RE = re.compile(r"\n\s*\n+")

# The text is replaced only when it changed, so an evidence-only update leaves its TOAST copy where it is, and a
# row where nothing changed is not written at all (WHERE on the conflict branch).
UPSERT_SQL = """
INSERT INTO job_descriptions (fingerprint, description, desc_sha1, chars, source, evidence)
VALUES %s
ON CONFLICT (fingerprint) DO UPDATE SET
    description = CASE WHEN job_descriptions.desc_sha1 IS DISTINCT FROM EXCLUDED.desc_sha1
                       THEN EXCLUDED.description ELSE job_descriptions.description END,
    desc_sha1   = EXCLUDED.desc_sha1,
    chars       = EXCLUDED.chars,
    source      = EXCLUDED.source,
    evidence    = COALESCE(EXCLUDED.evidence, job_descriptions.evidence),
    changed_at  = CASE WHEN job_descriptions.desc_sha1 IS DISTINCT FROM EXCLUDED.desc_sha1
                       THEN NOW() ELSE job_descriptions.changed_at END,
    stored_at   = NOW()
WHERE job_descriptions.desc_sha1 IS DISTINCT FROM EXCLUDED.desc_sha1
   OR job_descriptions.source IS DISTINCT FROM EXCLUDED.source
   OR (EXCLUDED.evidence IS NOT NULL AND job_descriptions.evidence IS DISTINCT FROM EXCLUDED.evidence)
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


# ---------------------------------------------------------------------------------------------------------------------
# What an edit changed
# ---------------------------------------------------------------------------------------------------------------------

_MONEY = re.compile(r"(?:[$€£₹]|\b(?:usd|eur|gbp|inr|cad|aud|sgd|rs\.?))\s?\d[\d,]*(?:\.\d+)?\s?(?:k\b|lpa\b|lakhs?\b|cr\b|m\b)?"
                    r"|\b\d[\d,.]*\s?(?:lpa|lakhs?\s+(?:per\s+annum|p\.?a\.?)|ctc)\b", re.I)
_YEARS = re.compile(r"\b(\d{1,2})\s*\+?\s*(?:(?:-|–|to)\s*(\d{1,2})\s*\+?\s*)?years?\b", re.I)
_MODES = {"remote": re.compile(r"\bremote\b", re.I), "hybrid": re.compile(r"\bhybrid\b", re.I),
          "on_site": re.compile(r"\bon[\s-]?site\b|\bin[\s-]office\b", re.I)}
_SPONSOR = re.compile(r"\b(?:visa|sponsor\w*)\b", re.I)


def facts(text: str) -> dict:
    """The few things a reader plans around, as the text words them. Sets of strings."""
    t = text or ""
    return {
        "pay": {re.sub(r"\s+", "", m.group(0).lower()) for m in _MONEY.finditer(t)},
        "years": {m.group(0).lower().replace(" ", "") for m in _YEARS.finditer(t)},
        "work_mode": {k for k, rx in _MODES.items() if rx.search(t)},
        "sponsorship": {normalise(ln).lower()[:160] for ln in t.splitlines() if _SPONSOR.search(ln)},
    }


def _words(text: str) -> list:
    return re.findall(r"\w+", (text or "").lower())


def classify(old: str, new: str) -> dict:
    """kind, lines added and removed, and which planned-around facts moved."""
    a, b = old.split("\n"), new.split("\n")
    added = removed = 0
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op in ("replace", "delete"):
            removed += i2 - i1
        if op in ("replace", "insert"):
            added += j2 - j1
    if _words(old) == _words(new):
        kind = "format"
    else:
        kind = "edit" if max(added, removed) < max(len(a), len(b)) / 3 else "rewrite"
    fo, fn = facts(old), facts(new)
    moved = {k: [sorted(fo[k]), sorted(fn[k])] for k in fo if fo[k] != fn[k]}
    return {"kind": kind, "added": added, "removed": removed, "chars_delta": len(new) - len(old),
            "changes": moved or None}


# ---------------------------------------------------------------------------------------------------------------------
# Old texts as the difference from the newer one
# ---------------------------------------------------------------------------------------------------------------------

def encode(old: str, new: str) -> str | None:
    """`old` as JSON against `new`: [start, end] ranges of new's lines to copy and strings of old lines between them.
    None when storing it whole is about as small."""
    a, b = new.split("\n"), old.split("\n")
    ops: list = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            ops.append([i1, i2])
        elif j2 > j1:                           # replace or insert: the old lines themselves
            ops.append("\n".join(b[j1:j2]))
    out = json.dumps(ops, ensure_ascii=False, separators=(",", ":"))
    if len(out) > (1 - MIN_SAVING) * len(old) or decode(new, out) != old:
        return None
    return out


def decode(new: str, delta: str) -> str:
    a, lines = new.split("\n"), []
    for part in json.loads(delta):
        if isinstance(part, list):
            lines.extend(a[part[0]:part[1]])
        else:
            lines.extend(part.split("\n"))
    return "\n".join(lines)


def _execute_values(*a, **k):
    import psycopg2.extras          # here, so the pure functions above load without a database driver
    return psycopg2.extras.execute_values(*a, **k)


def _tuples(cur):
    """A cursor on the same connection (so the same transaction) that returns plain tuples. refresh_postings.py passes
    a RealDictCursor, and every read here indexes rows by position."""
    if type(cur).__name__ == "cursor" or not hasattr(cur, "connection"):
        return cur
    return cur.connection.cursor()


def _sha(hexdigest: str) -> bytes:
    return bytes.fromhex(hexdigest)


def _record(cur, changed: list, source_of: dict) -> None:
    """Move the texts being replaced to jd_texts and log the edits. `changed` is [(fingerprint, new_text, new_sha), ...]."""
    cur = _tuples(cur)
    fps = [c[0] for c in changed]
    cur.execute("SELECT fingerprint, description, desc_sha1, changed_at FROM job_descriptions"
                " WHERE fingerprint = ANY(%s) FOR UPDATE", (fps,))
    old = {r[0]: r[1:] for r in cur.fetchall()}
    cur.execute("SELECT DISTINCT fingerprint FROM jd_versions WHERE fingerprint = ANY(%s)", (fps,))
    logged = {r[0] for r in cur.fetchall()}
    # A text about to be replaced may be the base another old text was written against. It moves to jd_texts too,
    # so that one still resolves (text_of follows the chain); only a text that leaves for good is materialized.
    now = _dt.datetime.now(_dt.timezone.utc)
    texts, versions = {}, []
    for fp, new_text, new_sha in changed:
        if fp not in old or old[fp][1] == new_sha:
            continue
        old_text, old_sha, old_at = old[fp]
        delta = encode(old_text, new_text) if DELTAS else None
        # Copies of one role (several cities) share the text: one row, and one statement may not touch it twice.
        texts[old_sha] = (_sha(old_sha), _sha(new_sha) if delta else None, fp if delta else None,
                          delta or old_text, len(old_text), old_at, now)
        c = classify(old_text, new_text)
        if fp not in logged:
            versions.append((fp, old_at, _sha(old_sha), None, "first", 0, 0, 0, None, None))
        versions.append((fp, now, _sha(new_sha), _sha(old_sha), c["kind"], c["added"], c["removed"], c["chars_delta"],
                         json.dumps(c["changes"]) if c["changes"] else None, source_of.get(fp)))
    if texts:
        _execute_values(
            cur, "INSERT INTO jd_texts (sha, base_sha, base_fp, body, chars, first_seen, moved_at) VALUES %s"
                 # Seen again (a posting went back to it, or another one had it): point it at the text that replaced it
                 # now. That text is current, so it resolves, and no two old texts end up pointing at each other.
                 " ON CONFLICT (sha) DO UPDATE SET base_sha = EXCLUDED.base_sha, base_fp = EXCLUDED.base_fp,"
                 " body = EXCLUDED.body, moved_at = EXCLUDED.moved_at,"
                 " first_seen = LEAST(jd_texts.first_seen, EXCLUDED.first_seen)", list(texts.values()), page_size=200)
    if versions:
        _execute_values(
            cur, "INSERT INTO jd_versions (fingerprint, seen_at, sha, prev_sha, kind, lines_added, lines_removed,"
                 " chars_delta, changes, source) VALUES %s ON CONFLICT DO NOTHING", versions, page_size=500)


def materialize(cur, current: list) -> int:
    """Store whole every old text written against one of these (fingerprint, desc_sha1) current texts, before that
    text is replaced or deleted. Returns how many were rewritten."""
    cur = _tuples(cur)
    if not current:
        return 0
    cur.execute("""SELECT t.sha, t.body, d.description FROM jd_texts t
                   JOIN unnest(%s::text[], %s::bytea[]) AS c(fp, sha) ON t.base_fp = c.fp AND t.base_sha = c.sha
                   JOIN job_descriptions d ON d.fingerprint = c.fp""",
                ([c[0] for c in current], [_sha(c[1]) for c in current]))
    rows = [(bytes(sha), decode(base, body)) for sha, body, base in cur.fetchall()]
    for sha, text in rows:
        cur.execute("UPDATE jd_texts SET body = %s, base_sha = NULL, base_fp = NULL WHERE sha = %s", (text, sha))
    return len(rows)


def store(cur, rows) -> int:
    """Upsert descriptions, logging edits of known ones. Returns the number of rows sent."""
    cur = _tuples(cur)
    values, seen, sources = [], set(), {}
    for fp, text, source, evidence in rows:
        text = normalise(text)
        if not fp or fp in seen or len(text) < 40:
            continue
        seen.add(fp)
        sources[fp] = source
        values.append((fp, text, digest(text), len(text), source,
                       json.dumps(evidence) if evidence else None))
    if not values:
        return 0
    if HISTORY:
        cur.execute("SELECT fingerprint, desc_sha1 FROM job_descriptions WHERE fingerprint = ANY(%s)", ([v[0] for v in values],))
        known = dict(cur.fetchall())
        changed = [(v[0], v[1], v[2]) for v in values if v[0] in known and known[v[0]] != v[2]]
        if changed:
            _record(cur, changed, sources)
    _execute_values(cur, UPSERT_SQL, values, page_size=500)
    return len(values)


def rewrite(cur, fingerprint: str, text: str, evidence=None) -> None:
    """Replace a stored text with a more readable copy of itself. `changed_at` stays: the employer edited nothing, so no
    version is logged, but an old text written against the one being replaced is first stored whole."""
    cur = _tuples(cur)
    text = normalise(text)
    if HISTORY:
        cur.execute("SELECT desc_sha1, description, changed_at FROM job_descriptions WHERE fingerprint = %s", (fingerprint,))
        row = cur.fetchone()
        if row and row[0] != digest(text):
            materialize(cur, [(fingerprint, row[0])])
            # The copy as it was stored stays readable by its sha, whole: it may be a version in the log.
            cur.execute("INSERT INTO jd_texts (sha, body, chars, first_seen) VALUES (%s, %s, %s, %s) ON CONFLICT (sha) DO NOTHING",
                        (_sha(row[0]), row[1], len(row[1]), row[2]))
    cur.execute("UPDATE job_descriptions SET description = %s, desc_sha1 = %s, chars = %s,"
                " evidence = COALESCE(%s::jsonb, evidence), stored_at = NOW() WHERE fingerprint = %s",
                (text, digest(text), len(text), json.dumps(evidence) if evidence else None, fingerprint))


# ---------------------------------------------------------------------------------------------------------------------
# Reading the history
# ---------------------------------------------------------------------------------------------------------------------

def text_of(cur, sha: bytes, _seen: frozenset = frozenset()) -> str | None:
    """An old text by its sha, put back together from its newer text when it was stored as a difference. None when
    it is not held (deleted with its role) or its chain is broken."""
    cur = _tuples(cur)
    sha = bytes(sha)
    if sha in _seen or len(_seen) > 400:
        return None
    cur.execute("SELECT body, base_sha, base_fp FROM jd_texts WHERE sha = %s", (sha,))
    row = cur.fetchone()
    if row is None:
        return None
    body, base_sha, base_fp = row
    if base_sha is None:
        return body
    base = None
    if base_fp:
        cur.execute("SELECT description FROM job_descriptions WHERE fingerprint = %s AND desc_sha1 = %s",
                    (base_fp, bytes(base_sha).hex()))
        hit = cur.fetchone()
        base = hit[0] if hit else None
    if base is None:
        base = text_of(cur, base_sha, _seen | {sha})
    return decode(base, body) if base is not None else None


def history(cur, fingerprint: str, with_text: bool = True) -> list:
    """A posting's texts, oldest first: seen_at, kind, lines added and removed, what moved, and the text."""
    cur = _tuples(cur)
    cur.execute("""SELECT seen_at, sha, kind, lines_added, lines_removed, chars_delta, changes, source
                   FROM jd_versions WHERE fingerprint = %s ORDER BY seen_at, kind <> 'first'""", (fingerprint,))
    out = [{"seen_at": r[0], "sha": bytes(r[1]).hex(), "kind": r[2], "lines_added": r[3], "lines_removed": r[4],
            "chars_delta": r[5], "changes": r[6], "source": r[7]} for r in cur.fetchall()]
    cur.execute("SELECT description, desc_sha1, changed_at FROM job_descriptions WHERE fingerprint = %s", (fingerprint,))
    now = cur.fetchone()
    if now and (not out or out[-1]["sha"] != now[1]):
        # No edit logged yet, or the current copy was only made readable (rewrite): the current text closes the list.
        out.append({"seen_at": now[2], "sha": now[1], "kind": "first" if not out else "format", "lines_added": 0,
                    "lines_removed": 0, "chars_delta": 0, "changes": None, "source": None})
    if with_text:
        for v in out:
            v["text"] = now[0] if now and v["sha"] == now[1] else text_of(cur, bytes.fromhex(v["sha"]))
    return out


CHANGES_SQL = """
SELECT v.seen_at, v.kind, v.lines_added, v.lines_removed, v.chars_delta, v.changes,
       j.id, j.company, j.title, j.location
FROM jd_versions v JOIN jobs j ON j.fingerprint = v.fingerprint
WHERE v.seen_at >= %(since)s AND v.kind <> 'first'
  AND (%(company)s::text IS NULL OR j.company = %(company)s)
  AND (NOT %(substantive)s OR v.kind <> 'format')
ORDER BY v.seen_at DESC
LIMIT %(limit)s
"""


def changes(cur, since, company: str | None = None, substantive: bool = True, limit: int = 500) -> list:
    """Edits employers made to their postings since a time, newest first (for an employer when `company` is given)."""
    cur = _tuples(cur)
    cur.execute(CHANGES_SQL, {"since": since, "company": company, "substantive": substantive, "limit": limit})
    cols = ["seen_at", "kind", "lines_added", "lines_removed", "chars_delta", "changes", "job_id", "company", "title", "location"]
    return [dict(zip(cols, r)) for r in cur.fetchall()]

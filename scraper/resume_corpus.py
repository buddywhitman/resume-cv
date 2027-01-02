"""The résumé text a person chose to leave with us, with who they are taken out.

WHAT IS KEPT
------------
Text only, never the file, and only when the upload came from a screen that showed the current
privacy notice (`CONSENT_VERSION`; `keep()` refuses any other). One copy per account: a new upload
replaces the last. `scrub()` removes
the name, email, phone, links and handles, postal address, date of birth, family names, other
people's names, ID numbers and the references section. It uses fixed rules, no model.

FAIL CLOSED
-----------
`scrub()` returns None when it cannot tell which words are the person's name, or when a second
look still finds an identifier. Nothing is stored then. Losing a sample costs us little; keeping
someone's name in a "nameless" copy would break the promise on the box.

The result is de-identified, not anonymous: employers, colleges and dates stay, because reading
those is what the parser has to get right. So it is treated as personal data. The row carries the
account id only so that its owner can see it, export it and delete it (`account_deletion`,
`data_export`); the archive copy (`corpus_archive.py`) carries no id and is rewritten whole every
day, so a deletion reaches it within a day.
"""
from __future__ import annotations

import hashlib
import json
import re

# The privacy notice that tells people a nameless copy is kept. The upload screen sends the version
# it showed; `keep()` stores nothing for any other, and records this one on the row. It must equal
# dashboard.PRIVACY_NOTICE_VERSION (tests/test_resume_safety.py checks): a new notice without a new
# value here stops copies (fails closed) rather than filing them under words nobody read.
# Rows stored before 25 Dec 2026 carry "resume-copy-2026-12", the tick box of that time.
CONSENT_VERSION = "privacy-2026-12-25"
MAX_CHARS = 60_000
MIN_CHARS = 200              # shorter than this is a scan with no text layer, not a résumé

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS resume_corpus (
    clerk_id        TEXT PRIMARY KEY,
    body            TEXT NOT NULL,
    body_sha1       TEXT NOT NULL,
    format          TEXT NOT NULL DEFAULT '',
    parsed          JSONB NOT NULL DEFAULT '{}'::jsonb,
    removed         JSONB NOT NULL DEFAULT '{}'::jsonb,
    consent_version TEXT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""

_EMAIL = re.compile(r"[\w.+'-]+\s?(?:@|\(at\)|\[at\]|\s+at\s+(?=[\w-]+\s?(?:\.|\(dot\)|\[dot\]|\sdot\s)))\s?"
                    r"[\w-]+(?:\s?(?:\.|\(dot\)|\[dot\]|\sdot\s)\s?[\w-]+)+", re.I)
_URL = re.compile(r"(?:https?://|www\.)\S+|\b(?:[a-z0-9-]+\.)+"
                  r"(?:com|in|io|dev|me|org|net|co|ai|app|edu|uk|de|xyz|tech|page|site|info|ca|au|sg)"
                  r"(?:/[^\s|,;)]*)", re.I)
_HANDLE = re.compile(r"\b(linked\s?in|git\s?hub|git\s?lab|kaggle|leet\s?code|code\s?chef|codeforces|"
                     r"hacker\s?rank|medium|twitter|instagram|facebook|skype|telegram|whats\s?app|behance|"
                     r"dribbble|orcid|portfolio|website)\b(\s*(?:id|profile|handle)?\s*[:\-–/@]\s*)(\S+)", re.I)
_AT_HANDLE = re.compile(r"(?<![\w.])@[A-Za-z0-9_.]{3,}")
_PHONE = re.compile(r"(?<![\w.])\(?\+?\d[\d\s().\-–]{7,}\d(?!\w)")
_DATE_SPAN = re.compile(r"^\(?(?:\d{1,2}[/.\-]){0,2}(?:19|20)\d{2}\)?\s*[-–.]?\s*"
                        r"\(?(?:(?:\d{1,2}[/.\-]){0,2}(?:19|20)?\d{2})?\)?$")
_LONG_NO = re.compile(r"\b(?=[A-Z0-9/-]*\d{4})[A-Z0-9]*(?:[/-]?\d){7,}[A-Z0-9]*\b", re.I)
_PAN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
_FULL_DATE = re.compile(r"\b\d{1,2}(?:st|nd|rd|th)?([\s/.\-]+)((?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)"
                        r"[a-z]*|\d{1,2})[\s/.,\-]+((?:19|20)\d{2})\b", re.I)
_POSTCODE = re.compile(r"\b\d{3}\s?\d{3}\b|\b[A-Z]{2}\s\d{5}(?:-\d{4})?\b|\b[A-Z]{1,2}\d[A-Z\d]?\s\d[A-Z]{2}\b")
_STREET = re.compile(r"\b(?:flat|house|h\.?\s?no|door|plot|block|sector|street|st\.|road|rd\.|avenue|ave|lane|"
                     r"nagar|colony|society|apartments?|apt|floor|near|opp(?:osite)?|dist(?:rict)?|taluka?|"
                     r"village|vill|post|p\.?o\.?|tehsil|mohalla|layout|cross|enclave)\b", re.I)
_LABEL = re.compile(
    r"^\W*(date\s+of\s+birth|d\.?\s?o\.?\s?b\.?|birth\s*(?:date|place)|place\s+of\s+birth|age|gender|sex|"
    r"marital\s+status|nationality|citizenship|religion|caste|blood\s+group|"
    r"(?:father|mother|husband|wife|spouse|guardian|parent)(?:['’]?s)?(?:\s+name|\s+occupation)?|"
    r"(?:permanent|present|current|residential|correspondence|mailing|home|local)?\s*address|"
    r"passport(?:\s+(?:no|number|details))?|pan(?:\s+(?:no|number|card))?|aadh?aa?r(?:\s+\w+)?|"
    r"driving\s+licen[cs]e(?:\s+\w+)?|voter\s+id|(?:full\s+)?name|contact(?:\s+(?:no|number|details))?|"
    r"(?:mobile|phone|telephone|tel|cell)(?:\s+(?:no|number))?|e-?mail(?:\s+id)?|"
    r"(?:roll|enrol?lment|registration|reg|student|employee)\s*(?:no|number|id)|"
    r"signature|place|declaration)\.?\s*(?:[:=]|[-–]\s|\s{2,}|$)", re.I)
_REFERENCES = re.compile(r"^\W*(?:references?|referees?|professional\s+references?)\W*$", re.I)
_PERSON = re.compile(r"\b(Dr|Prof(?:essor)?|Mr|Mrs|Ms|Shri|Smt|Er|Sir)\b\.?\s+"
                     r"((?:[A-Z][\w'’]*\.?[ \t]*){1,4})")
_SECTION = re.compile(
    r"^\W*(?:(?:career|professional|work|personal|technical|academic|key|core)\s+)?"
    r"(?:objective|summary|profile|about(?:\s+me)?|education|qualifications?|experience|employment|skills?|"
    r"projects?|internships?|certifications?|achievements?|awards?|publications?|languages?|interests?|"
    r"hobbies|activities|details|training|courses?|coursework|work\s+history|expertise|strengths?|"
    r"declaration|references?)\b.{0,30}$", re.I)
# A heading or a job title in the first lines is not a name. Any of these words rules a line out.
_NOT_NAME = set("""resume résumé cv curriculum vitae bio biodata data page profile portfolio summary objective
engineer engineering developer designer manager analyst scientist consultant intern trainee student graduate
architect lead director officer executive associate assistant specialist teacher professor nurse doctor
accountant writer editor marketing sales finance software hardware mechanical electrical civil computer science
technology bachelor master masters degree btech mtech mba bca mca bsc msc phd university college institute school
india street road nagar mobile phone email address linkedin github contact education experience skills projects
product business operations human resources senior junior full stack frontend backend web cloud machine learning
artificial intelligence research the and of for in to with a an at by llc ltd inc pvt limited technologies
bengaluru bangalore mumbai delhi hyderabad chennai pune kolkata gurgaon gurugram noida london new york""".split())
_HEADER_LINES = 14


def _words(line: str) -> list[str]:
    return re.findall(r"[^\W\d_][\w'’\-]*\.?|[^\W\d_]\.", line)


def _name_line(line: str) -> list[str]:
    """The name tokens when this line reads as a person's name, else []."""
    line = re.split(r"[|•·,(]|\s[-–—]\s|\s{3,}|\t", line.strip())[0].strip(" -–:*#")
    line = re.sub(r"^(?:name|full name)\s*[:\-]\s*", "", line, flags=re.I)
    line = _PERSON.sub(lambda m: m.group(2), line)
    if not line or re.search(r"[\d@/\\:;=&]", line):
        return []
    words = _words(line)
    if not 1 <= len(words) <= 5 or len(line) > 60:
        return []
    low = [w.lower().strip(".") for w in words]
    if any(len(w) > 1 and w in _NOT_NAME for w in low) or not all(w[0].isupper() for w in words):
        return []
    if not any(len(w) >= 3 for w in low):
        return []
    return low


def _name_tokens(text: str, account_name: str, email: str, filename: str) -> set[str]:
    """Every word to treat as this person's name; empty when we cannot be sure we have it."""
    lines = [ln for ln in text.splitlines() if ln.strip()][:_HEADER_LINES]
    head = "\n".join(lines).lower()
    found: set[str] = set()
    account = {w.lower().strip(".") for w in _words(account_name or "")}
    in_header = {w for w in account - _NOT_NAME if len(w) >= 3 and re.search(rf"\b{re.escape(w)}\b", head)}
    if in_header:
        found |= account
        # "Mechanical Engineer Priya Sharma" for an account called Priya: her surname is the
        # capitalised word beside it.
        for ln in lines:
            words = [w.strip(".") for w in _words(ln)]
            for i, w in enumerate(words):
                if w.lower() in in_header:
                    for step in (-1, 1):
                        j = i + step
                        while 0 <= j < len(words) and words[j][0].isupper() and words[j].lower() not in _NOT_NAME:
                            found.add(words[j].lower())
                            j += step
    for i, ln in enumerate(lines[:6]):
        toks = _name_line(ln)
        # One lone word is a name only at the very top or when the account agrees.
        if toks and (len(toks) >= 2 or i == 0 or set(toks) & account):
            found |= set(toks)
            break
    if not found:
        return set()
    # The mailbox and the file name usually repeat the name; pick up a part the header hid.
    addresses = [email or ""] + _EMAIL.findall(text)[:3]
    hints = " ".join(a.split("@")[0] for a in addresses) + " " + re.sub(r"\.\w+$", "", filename or "")
    for part in re.findall(r"[^\W\d_]{4,}", hints.lower()):
        if part not in _NOT_NAME and re.search(rf"\b{re.escape(part)}\b", head):
            found.add(part)
    # "GROSS" in the header is "Groß" further down.
    return {t for t in found if t} | {t.replace("ss", "ß") for t in found if "ss" in t}


def _is_phone(s: str) -> bool:
    digits = re.sub(r"\D", "", s)
    if not 9 <= len(digits) <= 16:
        return False
    return not _DATE_SPAN.match(s.strip())


def scrub(text: str, account_name: str = "", email: str = "", filename: str = "") -> tuple[str, dict] | None:
    """(clean text, how many of each thing was removed), or None when it is not safe to keep."""
    text = re.sub(r"[ \t\r\f\v\u00a0]+", " ", (text or "").replace("\x00", "")).strip()[:MAX_CHARS]
    if len(text) < MIN_CHARS:
        return None
    names = _name_tokens(text, account_name, email, filename)
    if not names:
        return None
    removed: dict[str, int] = {}

    def swap(kind, token, keep=None):
        def f(m):
            if keep and not keep(m.group(0)):
                return m.group(0)
            removed[kind] = removed.get(kind, 0) + 1
            return token
        return f

    out, header, in_refs, blank_label = [], True, False, False
    seen = 0
    for line in text.splitlines():
        s = line.strip()
        if not s:
            out.append("")
            continue
        seen += 1
        if _REFERENCES.match(s):
            in_refs, blank_label = True, False
            removed["references"] = removed.get("references", 0) + 1
            continue
        if _SECTION.match(s) and len(s) < 48:
            header = in_refs = blank_label = False
            out.append(s)
            continue
        if in_refs:
            continue
        label = _LABEL.match(s)
        if label:
            removed["personal_details"] = removed.get("personal_details", 0) + 1
            # "Address" alone on its line: the value is on the next one.
            blank_label = not s[label.end():].strip()
            continue
        if blank_label:
            blank_label = False
            continue
        if header and seen <= _HEADER_LINES and (_POSTCODE.search(s) or len(_STREET.findall(s)) >= 2):
            removed["address"] = removed.get("address", 0) + 1
            continue
        s = _EMAIL.sub(swap("email", "[EMAIL]"), s)
        s = _URL.sub(swap("link", "[LINK]"), s)
        s = _HANDLE.sub(lambda m: (removed.__setitem__("link", removed.get("link", 0) + 1)
                                   or f"{m.group(1)}{m.group(2)}[LINK]") if "[LINK]" not in m.group(3)
                        else m.group(0), s)
        s = _AT_HANDLE.sub(swap("link", "[LINK]"), s)
        s = _PHONE.sub(swap("phone", "[PHONE]", _is_phone), s)
        s = _PAN.sub(swap("id_number", "[ID]"), s)
        s = _LONG_NO.sub(swap("id_number", "[ID]", lambda v: not _DATE_SPAN.match(v)), s)
        s = _FULL_DATE.sub(lambda m: f"{m.group(2)}{'/' if m.group(2).isdigit() else ' '}{m.group(3)}", s)
        s = _PERSON.sub(swap("other_person", "[PERSON] "), s)
        if _STREET.search(s) and _POSTCODE.search(s):
            removed["address"] = removed.get("address", 0) + 1
            continue
        out.append(s)
    clean = "\n".join(out)
    long_names = sorted((n for n in names if len(n) >= 2), key=len, reverse=True)
    pat = re.compile(r"(?<![^\W_])(?:" + "|".join(map(re.escape, long_names)) + r")(?:['’]s)?(?![^\W_])", re.I)
    clean = pat.sub(swap("name", "[NAME]"), clean)
    clean = re.sub(r"(?:\[NAME\][ .]*(?:[A-Z]\.?[ ]+(?=\[NAME\]))?){2,}", "[NAME] ", clean)
    clean = re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+\n", "\n", clean)).strip()
    if _leaks(clean, names) or len(clean) < MIN_CHARS // 2:
        return None
    return clean, removed


def _leaks(clean: str, names: set[str]) -> bool:
    """A second look with looser patterns than the ones that did the removing."""
    if "@" in clean or re.search(r"https?://|www\.|linkedin\.com|github\.com", clean, re.I):
        return True
    if any(_is_phone(m.group(0)) for m in re.finditer(r"\+?\d[\d ().\-]{8,}\d", clean)):
        return True
    squashed = re.sub(r"[^a-z]", "", clean.lower())
    return any(len(n) >= 6 and n.isascii() and n in squashed for n in names)


# ---------------------------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------------------------

_PARSED_KEYS = ("skills", "categories", "leadership_track", "education", "education_status",
                "field_of_study", "grad_year", "grad_month", "stage", "exp", "inferred")


def keep(cur, clerk_id: str, text: str, fields: dict, filename: str = "", *, notice: str) -> bool:
    """Scrub and store. False when the scrubber would not vouch for it (nothing is stored, and an
    earlier copy goes too: the person replaced that résumé).

    `notice` is the privacy-notice version the person's screen showed. Anything but the current
    one stores nothing and leaves an earlier copy as it was: that copy had its own notice, and
    this request never agreed to anything. The check lives here, not only in the caller, so a
    second caller cannot forget it."""
    if notice != CONSENT_VERSION:
        return False
    cur.execute("SELECT name, email FROM users WHERE clerk_id = %s;", (clerk_id,))
    row = cur.fetchone() or ("", "")
    done = scrub(text, row[0] or "", row[1] or "", filename)
    if not done:
        remove(cur, clerk_id)
        return False
    body, removed = done
    parsed = {k: fields[k] for k in _PARSED_KEYS if k in (fields or {})}
    cur.execute("""
        INSERT INTO resume_corpus (clerk_id, body, body_sha1, format, parsed, removed, consent_version)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (clerk_id) DO UPDATE SET body = EXCLUDED.body, body_sha1 = EXCLUDED.body_sha1,
            format = EXCLUDED.format, parsed = EXCLUDED.parsed, removed = EXCLUDED.removed,
            consent_version = EXCLUDED.consent_version, created_at = NOW();
    """, (clerk_id, body, hashlib.sha1(body.encode("utf-8", "ignore")).hexdigest(),
          (filename.rsplit(".", 1)[-1].lower() if "." in filename else "")[:8],
          json.dumps(parsed), json.dumps(removed), CONSENT_VERSION))
    return True


# ---------------------------------------------------------------------------------------------
# The scoring copy (users.resume_text)
# ---------------------------------------------------------------------------------------------
# Not the nameless copy above: the whole résumé text the feed scores against, written only by
# POST /api/user/profile. Its rules sit here so every rule about storing résumé text is in one file.

RESUME_TEXT_MAX = 50_000     # scored on every feed request, so bounded


def profile_resume_text(body: dict) -> str | None:
    """What POST /api/user/profile writes to users.resume_text: the new text, or None to keep the
    stored one.

    Absent, null, empty or blank all keep it. The route used to turn an absent field into '', and
    `COALESCE(EXCLUDED.resume_text, users.resume_text)` never keeps anything over '' (it is not
    NULL), so every profile sync without a résumé wiped the one on file. No client sends the field
    today (the web app never POSTs this route; the API, CLI and plugins update the profile through
    /api/user/onboarding), so nothing relies on a blank meaning "delete": deleting the account
    removes it (account_deletion.delete_data)."""
    raw = body.get("resume_text") if isinstance(body, dict) else None
    if raw is None:
        return None
    # Postgres TEXT refuses NUL; the read side strips them already (dashboard._strip_nuls).
    text = str(raw).replace("\x00", "")[:RESUME_TEXT_MAX]
    return text if text.strip() else None


def view(cur, clerk_id: str) -> dict:
    """What the profile page shows: whether there is a copy, since when, and its exact text."""
    cur.execute("SELECT body, created_at FROM resume_corpus WHERE clerk_id = %s;", (clerk_id,))
    row = cur.fetchone()
    return {"kept": bool(row), "since": row[1].date().isoformat() if row else None,
            "text": row[0] if row else ""}


def remove(cur, clerk_id: str) -> None:
    cur.execute("DELETE FROM resume_corpus WHERE clerk_id = %s;", (clerk_id,))

"""Resume → onboarding pre-fill. Regex + dictionary matching only, no AI/LLM - see
docs/resume_import_feasibility.md for the scoping this implements.

Two stages, same split scraper.py/hierarchical_tagger.py already use for jobs:
  1. extract_text_from_*()  - get flat text out of whatever the user handed us.
  2. parse_profile_fields() - the regex/dictionary layer, reusing taxonomy.py's and
     suitability_scorer.py's existing classifiers rather than reimplementing them.

Confidence is deliberately uneven across fields (see the docstring on each field in
parse_profile_fields) - the caller must treat every value here as a PRE-FILL, never as
a silent answer: the onboarding wizard still shows each step, just pre-answered, with
an edit affordance. Same rule inference.py already follows for visa-sponsorship
guesses: a deduction must never pass for a fact.
"""
import functools
import io
import json
import re
import zipfile
import csv
from datetime import datetime
from urllib.parse import urlparse, parse_qs, urlencode, urlunparse
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

import taxonomy
import work_history
from suitability_scorer import extract_resume_skills


def _now() -> tuple[int, int]:
    """(year, month), read every time: a server started in December still says December in January."""
    d = datetime.now()
    return d.year, d.month


# A resume .docx/.zip is a handful of KB of real text; a zip bomb claims to hold much
# more. `ZipInfo.file_size` is a fast first check, but it is metadata the archive itself
# declares - an attacker can set it low while the entry's actual compressed stream
# inflates to far more, and zipfile.read() decompresses to EOF regardless of what the
# header claims. _read_entry_capped() below is the real enforcement: it counts ACTUAL
# decompressed bytes as they stream out and aborts mid-read the moment the cap is
# crossed, so nothing here trusts the declared size to be honest.
_MAX_UNCOMPRESSED_BYTES = 25 * 1024 * 1024


def _safe_zip(data: bytes) -> zipfile.ZipFile:
    z = zipfile.ZipFile(io.BytesIO(data))
    total = sum(i.file_size for i in z.infolist())
    if total > _MAX_UNCOMPRESSED_BYTES:
        raise ValueError("That file is too large to be a resume.")
    return z


def _read_entry_capped(z: zipfile.ZipFile, name: str,
                        max_bytes: int = _MAX_UNCOMPRESSED_BYTES) -> bytes:
    """Reads one zip entry in chunks, enforcing max_bytes against bytes actually
    produced by the decompressor - not the entry's own (attacker-controlled) declared
    size. This is the real zip-bomb defense; _safe_zip's upfront check is only a cheap
    fast path on top of it."""
    chunks, total = [], 0
    with z.open(name) as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise ValueError("That file is too large to be a resume.")
            chunks.append(chunk)
    return b"".join(chunks)


# ---------------------------------------------------------------------------
# STAGE 1 - TEXT EXTRACTION
# ---------------------------------------------------------------------------

# A resume is practically never more than a handful of pages. Nothing bounded this
# before - the 15MB upload cap bounds bytes on the wire, not pages or the CPU time
# pypdf spends walking each page's content stream, so a crafted PDF well under that
# byte limit could still carry an unreasonable page count and burn CPU on every one of
# them. Capped at parse time, not the byte level, because that's the actual resource.
_MAX_PDF_PAGES = 20


def extract_text_from_pdf(data: bytes) -> str:
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(data))
    pages = reader.pages[:_MAX_PDF_PAGES]
    text = "\n".join(page.extract_text() or "" for page in pages)
    # A resume exported from Canva/Figma, photographed, or scanned has no text layer at
    # all - pypdf returns a handful of stray characters and everything downstream then
    # "finds nothing", which reads to the user as our parser being broken rather than
    # their file being an image. Say which it is. (Measured: one such file in the local
    # corpus yields 3 characters.)
    if len(re.sub(r"\s", "", text)) < 40:
        raise ValueError(
            "That PDF has no text in it - it looks like a scan or an image export. "
            "Try the original DOCX/LaTeX, or re-export the PDF with selectable text.")
    return text


def extract_text_from_docx(data: bytes) -> str:
    """A .docx is a zip of XML - stdlib zipfile + ElementTree, plus defusedxml for the
    XXE guard (see the import below). Imported here, not at module level, so a
    deployment that hot-swapped this file's code without also installing the new pip
    dependency loses only the DOCX path, not the whole process - dashboard.py's
    top-level `import resume_parser` must never be able to crash-loop the entire app
    over one optional feature's dependency. This is exactly what happened once already:
    a top-level `from defusedxml import ...` took the production container down
    entirely with ModuleNotFoundError until this was made lazy, same as pypdf already
    was for the PDF path below.
    """
    from defusedxml import ElementTree as ET  # untrusted, user-uploaded XML - not stdlib's ET
    with _safe_zip(data) as z:
        xml_bytes = _read_entry_capped(z, "word/document.xml")
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    root = ET.fromstring(xml_bytes)
    # Each <w:p> (paragraph) becomes one line; text runs inside it join with no
    # separator, which is how Word itself splits a sentence across <w:r> runs.
    lines = []
    for para in root.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p"):
        text = "".join(t.text or "" for t in para.iter(f"{{{ns['w']}}}t"))
        if text:
            lines.append(text)
    return "\n".join(lines)


# Strips LaTeX commands/comments/math to leave literal text behind. Brittle by
# nature - resume LaTeX classes (moderncv, altacv, deedy, hand-rolled) format entries
# very differently - but "good enough for keyword/skill matching" is the honest bar
# here, not "perfectly reconstructs sections". Prefer a compiled PDF of the same
# resume when one is available (see docs/resume_import_feasibility.md).
_TEX_COMMENT_RE = re.compile(r"(?<!\\)%.*")
_TEX_CMD_WITH_ARG_RE = re.compile(r"\\[a-zA-Z]+\*?(\[[^\]]*\])?\{([^{}]*)\}")
_TEX_BARE_CMD_RE = re.compile(r"\\[a-zA-Z]+\*?")
_TEX_ESCAPE_RE = re.compile(r"\\([&%$#_{}])")


def extract_text_from_tex(data: bytes) -> str:
    text = data.decode("utf-8", errors="replace")
    text = _TEX_COMMENT_RE.sub("", text)
    # Repeatedly unwrap \command{...} -> "..." so nested macros (\textbf{\large Name})
    # still surface their innermost literal text after a few passes.
    for _ in range(4):
        text = _TEX_CMD_WITH_ARG_RE.sub(r"\2", text)
    text = _TEX_BARE_CMD_RE.sub(" ", text)
    # Escaped literals survive both regexes above (they aren't \[a-zA-Z] commands).
    # Leaving them escaped makes the text diverge from the compiled PDF's - "Electrical
    # \& Electronics" stopped matching the field-of-study pattern the PDF matched.
    text = _TEX_ESCAPE_RE.sub(r"\1", text)
    text = text.replace("{", " ").replace("}", " ")
    return text


_LINKEDIN_FILES = ("profile.csv", "positions.csv", "education.csv", "skills.csv", "certifications.csv")


def _linkedin_tables(data: bytes) -> dict[str, list[dict]]:
    """{file: rows} of the CSVs we read, in _LINKEDIN_FILES order whatever the zip's own."""
    got = {}
    with _safe_zip(data) as z:
        for name in z.namelist():
            base = name.rsplit("/", 1)[-1].lower()
            if base not in _LINKEDIN_FILES:
                continue
            # Capped read BEFORE csv parsing touches a single byte - csv.reader over a
            # live TextIOWrapper on the decompressor (the previous shape here) reads to
            # EOF with no size check at all, which is the exact cap this function name
            # promises and the zip's own declared file_size cannot be trusted to honor.
            raw = _read_entry_capped(z, name)
            rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig", errors="replace"))))
            if rows:
                header = [h.strip() for h in rows[0]]
                got.setdefault(base, []).extend(dict(zip(header, (c.strip() for c in r))) for r in rows[1:])
    return {k: got[k] for k in _LINKEDIN_FILES if k in got}


def extract_text_from_linkedin_zip(data: bytes) -> str:
    """LinkedIn's own "Get a copy of your data" export - a zip of CSVs the member
    downloaded themselves. NOT a scrape of anyone's profile page (see
    docs/resume_import_feasibility.md for why that path is explicitly out of scope:
    ToS, fragility, no member consent to a byte we didn't have already).

    Under headings, so a certificate's dates are not read as a job. The jobs themselves come whole from structured_history.
    """
    heads = {"positions.csv": "EXPERIENCE", "education.csv": "EDUCATION", "skills.csv": "SKILLS", "certifications.csv": "CERTIFICATIONS"}
    parts = []
    for base, rows in _linkedin_tables(data).items():
        if base in heads:
            parts.append(heads[base])
        for cells in rows:
            # LinkedIn keeps the two ends of an engagement in separate columns, so
            # flattening the row verbatim yields "Jan 2019 Jan 2024" - two bare years
            # with nothing between them, which _DATE_RANGE_RE rightly refuses to read
            # as a range (any two adjacent years in prose would become one). Rejoin
            # them with the separator the rest of the parser expects; this is the one
            # format where the dates are structured enough to be certain about.
            started, finished = cells.pop("Started On", ""), cells.pop("Finished On", "")
            if base == "positions.csv" and cells.get("Title"):
                head = " | ".join(v for v in (cells.pop("Title"), cells.pop("Company Name", "")) if v)
                parts.append(head + (f" | {started} - {finished or 'Present'}" if started else ""))
                parts.extend(v for v in cells.values() if v)
                parts.append("")
            elif base == "certifications.csv":          # issued and expired: dates of a paper, not of work
                parts.append(", ".join(v for v in (cells.get("Name"), cells.get("Authority")) if v))
            else:
                line = " ".join(v for v in cells.values() if v)
                parts.append(line + (f" {started} - {finished or 'Present'}" if started else ""))
    return "\n".join(parts)


def _month_year(said: str) -> str:
    """"Jan 2022", "2022-01-04" or "2022" as YYYY-MM or YYYY; "" when it is no date."""
    said = (said or "").strip()
    m = re.match(r"(?:([A-Za-z]{3})[a-z]*\.?,?\s+)?((?:19|20)\d\d)(?:-(0[1-9]|1[0-2]))?(?!\d)", said)
    if not m:
        return ""
    month = _MONTH_NUM.get((m[1] or "").lower()) or int(m[3] or 0)
    return f"{m[2]}-{month:02d}" if month else m[2]


def structured_history(data: bytes, filename: str) -> list[dict] | None:
    """The jobs of a file that keeps title, employer and dates in fields of their own (a LinkedIn export, a JSON Resume), or
    None for any other. Read from flattened text, "Staff Nurse - ICU" at "Apollo Hospitals, Chennai" became a nurse at "ICU"."""
    ext = (filename or "").rsplit(".", 1)[-1].lower()
    if ext == "zip":
        rows = [(r.get("Title"), r.get("Company Name"), r.get("Started On"), r.get("Finished On"))
                for r in _linkedin_tables(data).get("positions.csv", [])]
    elif ext == "json":
        work = json.loads(data.decode("utf-8-sig", errors="replace")).get("work")
        rows = [(r.get("position"), r.get("name") or r.get("company"), r.get("startDate"), r.get("endDate"))
                for r in (work if isinstance(work, list) else []) if isinstance(r, dict)]
    else:
        return None
    return work_history.clean([{"title": t, "employer": e, "start": _month_year(a if isinstance(a, str) else ""),
                                "end": _month_year(b if isinstance(b, str) else "")} for t, e, a, b in rows if isinstance(t, str)])


def fetch_google_doc_text(url: str) -> str:
    """Only works for a doc shared as "Anyone with the link can view" - a private doc
    needs real OAuth, which is out of scope here (see docs/resume_import_feasibility.md).
    Raises ValueError with a message safe to show the user on any other outcome.
    """
    m = re.search(r"/document/d/([a-zA-Z0-9_-]+)", url or "")
    if not m:
        raise ValueError("That doesn't look like a Google Docs document link.")
    export_url = f"https://docs.google.com/document/d/{m.group(1)}/export?format=txt"
    req = Request(export_url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urlopen(req, timeout=10) as resp:
            if resp.status != 200:
                raise ValueError("Could not read that document.")
            return resp.read().decode("utf-8", errors="replace")
    except Exception:
        raise ValueError(
            "Could not read that document - make sure it's shared as "
            '"Anyone with the link can view".')


# Hosts a résumé link may be read from, and every host a redirect from them may land on.
# Fixed on purpose: fetching whatever URL someone pastes is a server-side request forgery
# hole (the server would fetch internal addresses on request).
_LINK_HOSTS = ("docs.google.com", "drive.google.com", "dropbox.com", "www.dropbox.com")
_REDIRECT_SUFFIXES = (".google.com", ".googleusercontent.com", ".dropbox.com",
                      ".dropboxusercontent.com")


class _AllowlistRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        host = (urlparse(newurl).hostname or "").lower()
        if urlparse(newurl).scheme != "https" or not ("." + host).endswith(_REDIRECT_SUFFIXES):
            raise ValueError("Could not read that link - download the file and upload it instead.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _fetch_capped(url: str, limit: int) -> tuple:
    """(bytes, content_type) from an allowlisted https URL, at most `limit` bytes."""
    opener = build_opener(_AllowlistRedirects())
    req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with opener.open(req, timeout=12) as resp:
        if resp.status != 200:
            raise ValueError("Could not read that link.")
        data = resp.read(limit + 1)
        if len(data) > limit:
            raise ValueError("That file is too large - resumes should be under 15MB.")
        return data, (resp.headers.get("Content-Type") or "").lower()


def link_kind(url: str) -> str:
    """Which kind of résumé link this is: gdoc, gdrive, dropbox, linkedin or other.
    Also the category logged and tracked for a failed import (never the URL itself)."""
    u = urlparse((url or "").strip())
    host = (u.hostname or "").lower()
    if host == "docs.google.com" and re.search(r"/document/(?:u/\d+/)?d/", u.path):
        return "gdoc"
    if host == "drive.google.com":
        return "gdrive"
    if host in ("dropbox.com", "www.dropbox.com"):
        return "dropbox"
    if host.endswith("linkedin.com"):
        return "linkedin"
    return "other"


_NOT_SHARED = ('Could not read that file - make sure it is shared as '
               '"Anyone with the link can view", or download it and upload it here.')


def fetch_resume_link_text(url: str) -> str:
    """Text of a résumé behind a pasted link (BL-06). Google Docs (any /document/.../d/
    form), Google Drive file links to a PDF or DOCX, and Dropbox share links. A LinkedIn
    profile URL and any other site get a message saying what to do instead. Raises
    ValueError with a sentence safe to show the person.

    Before this only `docs.google.com/document/d/` links worked; a Drive link to a PDF,
    the `/document/u/0/d/` form Google shows signed-in users, a Dropbox link or a
    LinkedIn URL all answered 400 "doesn't look like a Google Docs document link"
    (71 of them in the two weeks to 15 Dec 2026)."""
    url = (url or "").strip()
    kind = link_kind(url)
    if kind == "linkedin":
        raise ValueError("LinkedIn profiles can't be read from a link. On LinkedIn, open your "
                         "profile, choose More > Save to PDF, and upload that file here.")
    if kind == "other" or urlparse(url).scheme not in ("https", "http"):
        raise ValueError("We can read Google Docs, Google Drive and Dropbox links. For anything "
                         "else, download your résumé and upload the file.")
    if kind == "gdoc":
        m = re.search(r"/document/(?:u/\d+/)?d/([a-zA-Z0-9_-]+)", url)
        try:
            data, _ = _fetch_capped(f"https://docs.google.com/document/d/{m.group(1)}/export?format=txt",
                                    _MAX_UPLOAD_BYTES)
        except ValueError:
            raise
        except Exception:
            raise ValueError(_NOT_SHARED)
        text = data.decode("utf-8", errors="replace")
        if text.lstrip().lower().startswith(("<!doctype html", "<html")):
            raise ValueError(_NOT_SHARED)
        return text
    if kind == "gdrive":
        u = urlparse(url)
        m = re.search(r"/file/(?:u/\d+/)?d/([a-zA-Z0-9_-]+)", u.path)
        fid = m.group(1) if m else (parse_qs(u.query).get("id") or [""])[0]
        if not re.fullmatch(r"[a-zA-Z0-9_-]{10,}", fid or ""):
            raise ValueError("That Google Drive link doesn't point to a file. Open the file in "
                             "Drive, choose Share > Copy link, and paste that.")
        fetch_url = f"https://drive.google.com/uc?export=download&id={fid}"
    else:   # dropbox
        u = urlparse(url)
        q = parse_qs(u.query)
        q["dl"] = ["1"]
        fetch_url = urlunparse(("https", "www.dropbox.com", u.path, "", urlencode(q, doseq=True), ""))
    try:
        data, ctype = _fetch_capped(fetch_url, _MAX_UPLOAD_BYTES)
    except ValueError:
        raise
    except Exception:
        raise ValueError(_NOT_SHARED)
    if data[:4] == b"%PDF":
        return extract_text(data, "resume.pdf")
    if data[:2] == b"PK":
        return extract_text(data, "resume.docx")
    if "text/plain" in ctype:
        return data.decode("utf-8", errors="replace")
    # An HTML page: Drive's sign-in or "can't scan for viruses" page, or Dropbox's preview.
    raise ValueError(_NOT_SHARED)


# ---------------------------------------------------------------------------
# Skills as people write them: "Excel, Power BI, Word", one per line, or "CRM (Salesforce)". extract_resume_skills
# looks a phrase up between two spaces, so a comma after it hid it: of the 1,819 skills in our list, 1,313 were not
# read from a comma-separated line (2027-01-02).
# ---------------------------------------------------------------------------
_ITEM_SPLIT = re.compile(r"\s*[,;|•·●▪/\t()\[\]]\s*|\s{3,}|\s+[-–—]\s+|\s+and\s+|\s*&\s+")
_SKILLS_HEAD = re.compile(r"^\W*(?:(?:technical|key|core|professional|soft|relevant|other|it|computer|clinical|design)\s+(?:and\s+\w+\s+)?)?"
                          r"(?:skills?|competenc\w+|tools?|technologies|expertise|proficienc\w+|tech stack)\b[^.]{0,30}$", re.I)
_ANY_HEAD = re.compile(r"^\W*(?:(?:work|professional|relevant)\s+)?(?:experience|employment|education|academic\w*|projects?|awards?|honou?rs|"
                       r"publications?|references?|summary|profile|objective|volunteer\w*|certifications?|achievements?|languages?|"
                       r"interests?|hobbies|activities)\b[^.,|]{0,25}$", re.I)
_PASTIMES = re.compile(r"^\W*(?:(?:personal|other)\s+)?(?:interests?|hobbies|languages?|extra[- ]?curricular\w*)\b", re.I)
# One of these in a list means our entry for the product it names.
_PRODUCTS = {"salesforce": "Salesforce CRM", "hubspot": "HubSpot CRM", "golang": "Go", "ms excel": "Excel",
             "microsoft excel": "Excel", "machine learning (ml)": "Machine learning"}


@functools.lru_cache(maxsize=1)
def _skill_names():
    """({lowercase spelling: label}, pattern for phrases, pattern for names with their own capitals)."""
    labels = [s for _id, _name, items in taxonomy.SKILL_AREAS for s in items]
    have = set(labels)
    names = {}
    for s in labels:
        names.setdefault(s.lower(), s)
    for k, s in _PRODUCTS.items():
        if s in have:
            names.setdefault(k, s)
    for s in labels:                                   # "X (A, B)" is also written X, A or B
        m = re.match(r"^([^(]+?)\s*\(([^)]+)\)$", s)
        if m:
            names.setdefault(m[1].lower(), s)
            for part in re.split(r"[,/]\s*", m[2]):
                if len(part) > 2 and (part.isupper() or (len(part) > 4 and part[0].isupper())):
                    names.setdefault(part.lower(), s)
    def alt(words):
        return "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True))
    phrases = re.compile(r"(?<![\w+#.-])(?:" + alt(k for k in names if " " in k and len(k) > 5) + r")(?![\w+#])", re.I)
    branded = re.compile(r"(?<![\w+#.-])(?:" + alt(s for s in labels if " " not in s and len(s) > 3
                                                  and sum(c.isupper() for c in s) > 1) + r")(?![\w+#])")
    return names, phrases, branded


def listed_skills(text: str) -> set[str]:
    """Our labels for the skills a résumé names: a phrase or a name with its own capitals ("GraphQL") anywhere, and
    an ordinary word ("Statistics", "R") only as an item of a list of skills."""
    names, phrases, branded = _skill_names()
    out, in_skills, pastime = set(), False, False
    for line in re.split(r"[\r\n]+", text or ""):
        if _SKILLS_HEAD.match(line) and ":" not in line.rstrip(" :"):
            in_skills, pastime = True, False
            continue
        if _ANY_HEAD.match(line) and line.strip(" .-*•").lower() not in names:    # "Project management" is a skill
            in_skills, pastime = False, bool(_PASTIMES.match(line))
            continue
        if pastime or _PASTIMES.match(line):
            continue
        flat = re.sub(r"[ \t]+", " ", line)
        found = {names[m.group(0).lower()] for m in phrases.finditer(flat)}
        found |= {names[m.group(0).lower()] for m in branded.finditer(flat)}
        head, colon, rest = line.partition(":")
        body = rest if colon and len(head) < 40 else line
        items = {names[i] for i in (x.strip(" .-*–—•").lower() for x in _ITEM_SPLIT.split(body)) if i in names}
        items = {i for i in items if len(i) > 2 or len(items | found) > 1}
        if in_skills or len(items | found) > 1 or (colon and _SKILLS_HEAD.match(head)):
            found |= items
        out |= found
    return out


def _said(ym: str) -> str:
    return f"{_MONTH_ABBR[int(ym[5:7]) - 1]} {ym[:4]}" if len(ym) == 7 else ym


_MONTH_ABBR = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def extract_text_from_json_resume(data: bytes) -> str:
    """A JSON Resume file (jsonresume.org/schema), laid out as the lines the rest of the parser reads. Email, phone,
    address and profile links are left out; a section of the wrong type is skipped."""
    try:
        d = json.loads(data.decode("utf-8-sig", errors="replace"))
    except json.JSONDecodeError as e:        # a ValueError, so extract_text would show its wording to the person
        raise ValueError("That JSON file looks damaged. Export it again, or upload a PDF or DOCX.") from e
    if not isinstance(d, dict) or not any(d.get(k) for k in ("basics", "work", "education", "skills")):
        raise ValueError("That JSON file is not a JSON Resume. Upload a PDF or DOCX instead.")

    def s(v):
        return re.sub(r"\s+", " ", v).strip() if isinstance(v, str) else ""

    def rows(key):
        v = d.get(key)
        return [r for r in v if isinstance(r, dict)] if isinstance(v, list) else []

    def texts(v):
        return [t for t in map(s, v) if t] if isinstance(v, list) else []

    def date(v):
        m = re.match(r"((?:19|20)\d\d)(?:-(0[1-9]|1[0-2]))?", s(v))
        return "" if not m else (_MONTH_ABBR[int(m[2]) - 1] + " " if m[2] else "") + m[1]

    def dated(r, *parts):
        start, end = date(r.get("startDate")), date(r.get("endDate"))
        span = f"{start} - {end or 'Present'}" if start else end
        return " | ".join(p for p in (*parts, span) if p)

    basics = d.get("basics") if isinstance(d.get("basics"), dict) else {}
    place = basics.get("location") if isinstance(basics.get("location"), dict) else {}
    out = [s(basics.get("name")), s(basics.get("label")), ", ".join(t for t in (s(place.get("city")), s(place.get("region"))) if t),
           s(basics.get("summary"))]
    work = rows("work")
    if work:
        out.append("EXPERIENCE")
    for r in work:
        out += [dated(r, s(r.get("position")), s(r.get("name")) or s(r.get("company"))), s(r.get("summary"))]
        out += ["- " + t for t in texts(r.get("highlights"))] + [""]
    if rows("education"):
        out.append("EDUCATION")
    for r in rows("education"):
        degree = " in ".join(t for t in (s(r.get("studyType")), s(r.get("area"))) if t)
        out.append(dated(r, degree, s(r.get("institution"))))
    if rows("projects"):
        out.append("PROJECTS")
    for r in rows("projects"):
        out += [" ".join([s(r.get("name")), s(r.get("description")), *texts(r.get("keywords"))])]
    if rows("skills"):
        out.append("SKILLS")
    for r in rows("skills"):
        out.append(", ".join(t for t in (s(r.get("name")), *texts(r.get("keywords"))) if t))
    if rows("certificates"):
        out.append("CERTIFICATIONS")
    out += [s(r.get("name")) for r in rows("certificates")]
    return "\n".join(out)


_EXT_EXTRACTORS = {
    "pdf": extract_text_from_pdf,
    "docx": extract_text_from_docx,
    "tex": extract_text_from_tex,
    "json": extract_text_from_json_resume,
    "txt": lambda data: data.decode("utf-8", errors="replace"),
}


_MAX_UPLOAD_BYTES = 15 * 1024 * 1024


def extract_text(data: bytes, filename: str) -> str:
    if len(data) > _MAX_UPLOAD_BYTES:
        raise ValueError("That file is too large - resumes should be under 15MB.")
    ext = (filename.rsplit(".", 1)[-1] if "." in filename else "").lower()
    if ext == "zip":
        fn = extract_text_from_linkedin_zip
    else:
        fn = _EXT_EXTRACTORS.get(ext)
        if not fn:
            raise ValueError(f"Unsupported file type: .{ext}")
    try:
        return fn(data)
    except ValueError:
        # Already a sentence written for the person who uploaded the file.
        raise
    except Exception as e:
        # pypdf's PdfStreamError, zipfile.BadZipFile, a zlib error on a truncated deflate
        # stream - every one of them means "this upload is damaged", which is the
        # uploader's problem to fix and not a server fault. Without this they reached
        # /api/onboarding/import-resume's bare `except Exception`, which logs at ERROR:
        # a real user in India hit pypdf "Stream has ended unexpectedly" on 2026-09-21
        # and got both a Sentry alert nobody can action and "Could not read that resume",
        # which does not say the file was the problem or what to do about it.
        raise ValueError(
            "That file looks damaged - only part of it seems to have arrived. Upload it "
            "again, or export a fresh copy as PDF or DOCX.") from e


# ---------------------------------------------------------------------------
# STAGE 2 - FIELD EXTRACTION (regex + the platform's existing dictionaries)
# ---------------------------------------------------------------------------

# Degree detection, highest level first.
#
# Every pattern here is compiled WITHOUT re.I. Case-insensitivity is opted into per
# alternative with `(?i:...)`, because the two-letter abbreviations are the whole reason
# this needed rewriting: under a blanket re.I, `\bm\.?s\.?\b` matched the "ms" in
# "reducing TTFB by 380 ms" and `\bm\.?e\.?\b` matched the ordinary word "me" - which
# promoted a second-year B.Tech student to a master's degree holder, and with that to the
# wrong graduation year, the wrong stage and a fabricated experience band. Measured
# against the local resume corpus, six of nine files were misreported as "masters".
#
# So a bare two-letter abbreviation is only accepted in the two shapes that are actually
# unambiguous, both case-sensitive: dotted ("M.S.", "B.E."), or uppercase sitting in
# degree position - immediately followed by the "in"/","/"(" that a degree line always
# has ("MS in Data Science", "BE, Mechanical"). Everything longer and unambiguous
# ("B.Tech", "MBA", "MBBS") stays case-insensitive.
def _degree_re(ci: list[str], cs: list[str] = ()) -> re.Pattern:
    alts = [r"(?i:" + "|".join(ci) + r")"] + list(cs)
    return re.compile("|".join(alts), re.X)


# "MS"/"BE"/"MA" etc. - uppercase only, and only where a degree line would put them.
_IN_DEGREE_POSITION = r"(?= \s* (?: in\b | , | \( ) )"

_DEGREE_RE = [
    (_degree_re([
        r"\b ph \.? \s? d \b",
        r"\b doctora (?: te | l ) \b",
        r"\b doctor \s+ of \s+ (?: philosophy | medicine | science | law | education ) \b",
        r"\b d \.? phil \b",
        r"\b dr \.? -? ing \b",
        r"\b (?: dottorato | doctorado | doutorado ) \b",
        r"\b juris \s+ doctor \b",
        r"\b habilitation \b",
    ], [
        r"\b M\.D\. (?![A-Za-z])",
        r"\b J\.D\. (?![A-Za-z])",
    ]), "phd"),

    (_degree_re([
        r"\b master (?: ['’] s | s )? \s+ (?: of | in ) \b",
        r"\b master ['’] s \b",
        r"\b masters (?= \s* (?: of\b | in\b | degree\b | [,(–—|-] | (?:19|20)\d\d | $ ))",
        r"\b m \.? tech \b", r"\b m \.? sc \b", r"\b m \.? eng \b",
        r"\b m \.? phil \b", r"\b m \.? com \b",
        r"\b mba \b", r"\b m \.? b \.? a \.", r"\b mca \b", r"\b msw \b",
        r"\b pgdm \b", r"\b pgdba \b",
        r"\b post \s? graduate \s+ diploma \b", r"\b p \.? g \.? \s* diploma \b",
        r"\b magister \b", r"\b ma [îi] trise \b",
        r"\b laurea \s+ magistrale \b", r"\b mestrado \b",
        r"\b maestr [íi] a \b", r"\b diplom [\s-]? ing \b",
    ], [
        # LL.M must keep its dot: bare "LLM" is a large language model on every second
        # AI resume in this corpus, not a Master of Laws.
        r"\b LL\.M \b",
        r"\b M\.Arch \b", r"\b M\.Des \b", r"\b MArch \b",
        r"\b (?: M\.S | M\.E | M\.A ) \.? (?![A-Za-z])",
        r"\b (?: MS | ME | MA | MFA | MPH ) " + _IN_DEGREE_POSITION,
    ]), "masters"),

    (_degree_re([
        r"\b bachelor (?: ['’] s | s )? \s+ (?: of | in ) \b",
        r"\b bachelor ['’] s \b",
        r"\b bachelors \b",
        r"\b b \.? tech \b", r"\b b \.? sc \b", r"\b b \.? eng \b",
        r"\b b \.? com \b", r"\b b \.? pharm \b", r"\b b \.? ed \b",
        r"\b b \.? arch \b", r"\b b \.? des \b", r"\b b \.? v \.? sc \b",
        r"\b bca \b", r"\b bba \b", r"\b bbm \b",
        r"\b mbbs \b", r"\b bds \b", r"\b bams \b", r"\b bhms \b",
        r"\b ll \.? b \b",
        r"\b undergraduate \s+ (?: degree | programme | program ) \b",
        r"\b (?: licenciatura | licenciado | bacharelado ) \b",
        r"\b laurea \s+ triennale \b",
        r"\b honou?rs \s+ degree \b",
    ], [
        r"\b (?: B\.S | B\.E | B\.A ) \.? (?![A-Za-z])",
        r"\b (?: BS | BE | BA | BFA ) " + _IN_DEGREE_POSITION,
    ]), "bachelors"),

    (_degree_re([
        # "High school diploma" is high_school, not a polytechnic diploma - and
        # "postgraduate diploma" already matched masters two rungs up.
        r"(?<! school \s) (?<! secondary \s) (?<! higher \s) \b diploma \b",
        r"\b associate ['’]? s? \s+ degree \b",
        r"\b polytechnic \b", r"\b foundation \s+ degree \b",
        r"\b a \.? a \.? s \.? \s+ degree \b",
    ], [
        r"\b (?: HND | ITI ) \b",
    ]), "diploma"),

    (_degree_re([
        r"\b high \s+ school \b", r"\b secondary \s+ school \b",
        r"\b (?: senior | higher ) \s+ secondary \b",
        r"\b class \s+ (?: xii | 12 ) \b", r"\b 12th \b",
        r"\b a [\s-]? levels? \b", r"\b abitur \b",
        r"\b baccalaur [ée] at \b", r"\b matriculation \b",
        r"\b pre [\s-]? university \b",
    ], [
        r"\b (?: HSC | CBSE | ICSE | GED | PUC ) \b",
    ]), "high_school"),
]

# A degree's graduation year is read off the SAME LINE (or the one right after it, for
# a layout that puts dates on their own line) - not a raw character window, which was
# tried first and swallowed a whole separate EXPERIENCE section on a resume where the
# EDUCATION entry happened to sit within a few dozen characters of it.
_YEAR_RE = re.compile(r"\b(19|20)\d{2}\b")
_EXPECTED_RE = re.compile(r"\bexpected\b|\banticipated\b", re.I)

# Work-experience date ranges: "Jan 2021 - Present", "2019-2023", "06/2020 – 08/2022",
# "Jun 2017 - Dec 2019" (a month name before the end year is optional and ignored).
_DATE_RANGE_RE = re.compile(
    r"(?P<start>(?:19|20)\d{2})\s*(?:-|–|-|to)\s*(?:[A-Za-z]{3,9}\.?\s+)?"
    r"(?P<end>(?:19|20)\d{2}|present|current)", re.I)


def _line_and_next(text: str, pos: int, after: int = 2) -> str:
    """The line containing `pos`, plus the following `after` lines - covers "degree, year"
    on one line, a layout that puts the date range on its own line underneath, and (most
    common in practice) institution name on one line and the date range on the next -
    two lines down from the degree itself. Kept small and bounded (not a raw character
    window) so it still can't swallow a whole separate EXPERIENCE section on a resume
    where that section happens to sit within a few dozen characters of it."""
    lines = text.split("\n")
    offset = 0
    for i, line in enumerate(lines):
        if offset + len(line) >= pos:
            return "\n".join(lines[i:i + 1 + after])
        offset += len(line) + 1
    return text[pos:pos + 80]


_MONTHS = ["january", "february", "march", "april", "may", "june", "july",
           "august", "september", "october", "november", "december"]
_MONTH_NUM = {m[:3]: i + 1 for i, m in enumerate(_MONTHS)}
_MONTH_BEFORE_YEAR_RE = re.compile(
    r"\b(" + "|".join(m[:3] for m in _MONTHS) + r")[a-z]*\.?,?\s+((?:19|20)\d{2})\b", re.I)
_NUMERIC_MONTH_YEAR_RE = re.compile(r"\b(0?[1-9]|1[0-2])[/.-]((?:19|20)\d{2})\b")
_RANGE_STARTS_HERE_RE = re.compile(
    r"\s*(?:-|–|-|to)\s*(?:[A-Za-z]{3,9}\.?\s+)?(?:(?:19|20)\d{2}|present|current)\b", re.I)


# A course is not a degree: "Full Stack Data Science Masters, PW Skills" and "Certified Scrum
# Master" read as a master's, and pushed freshers into postgraduate roles.
_COURSE_LINE_RE = re.compile(
    r"certif|\bcourses?\b|boot\s?camp|udemy|coursera|\bupgrad\b|simplilearn|pw skills|physics wallah|"
    r"ineuron|great learning|\bscaler\b|nanodegree|master\s?class|scrum master|toastmasters|"
    r"\b(?:data science|full[- ]stack|analytics|artificial intelligence|ai) masters\b", re.I)
_EDU_HEADING_RE = re.compile(r"^\W*(?:education(?:al qualifications?)?|academics?(?: background| details| qualifications?)?|"
                             r"academic record|qualifications)\W*$", re.I)
_OTHER_HEADING_RE = re.compile(r"^\W*(?:(?:work |professional )?experience|employment|internships?|projects?|"
                               r"(?:technical )?skills|certifications?|courses?|achievements|awards|publications|"
                               r"summary|objective|interests|positions? of responsibility|activities|languages)\b[\w &]{0,20}:?\s*$", re.I)
_STUDYING_RE = re.compile(r"\b(?:pursuing|currently enrolled|ongoing|final[- ]year|pre[- ]final|semester)\b|"
                          r"(?:19|20)\d{2}\s*(?:-|–|—|to)\s*(?:[A-Za-z]{3,9}\.?\s+)?(?:present|current|till date)", re.I)
# A line that is only a date range: the degree's own dates, not the job that follows it.
_DATES_ONLY_RE = re.compile(r"^\W*(?:(?:" + "jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec" + r")[a-z]*\.?\s*)?(?:19|20)\d{2}\s*"
                            r"(?:-|–|—|to)\s*(?:present|current|till date)\W*$", re.I)


_SCHOOL_RE = re.compile(r"\bclass\b|\bschool\b|\b(?:x|xii|10th|12th|ssc|hsc|cbse|icse)\b", re.I)


def _says_still_studying(window: str) -> bool:
    lines = window.split("\n")
    own = lines[:1] + [ln for ln in lines[1:2] if _DATES_ONLY_RE.match(ln)]
    return any(_STUDYING_RE.search(ln) for ln in own)


def _education_section(text: str) -> str:
    """The lines under an Education heading, or "" when the resume has none."""
    out, inside = [], False
    for line in text.split("\n"):
        if _EDU_HEADING_RE.match(line):
            inside = True
        elif inside and _OTHER_HEADING_RE.match(line):
            inside = False
        elif inside:
            out.append(line)
    return "\n".join(out)


def _degree_hit(pattern, text: str):
    """The first match of `pattern` that is not on a course or certificate line."""
    for m in pattern.finditer(text):
        start = text.rfind("\n", 0, m.start()) + 1
        end = text.find("\n", m.end())
        if not _COURSE_LINE_RE.search(text[start:end if end > -1 else len(text)]):
            return m
    return None


def _guess_education(text: str) -> tuple[str, int | None, bool, str]:
    """(level, grad_year, still_studying, window) from the highest degree mentioned.

    _DEGREE_RE is ordered highest-first, so the first level that matches at all wins - a
    resume naming both a bachelor's and a master's should report the master's. The window
    is returned so the caller can read field-of-study and graduation month off the same
    few lines rather than re-finding the degree.
    """
    # The Education section first: a degree named anywhere else (a mentor's, a programme
    # taught, a course) only counts when that section names none.
    section = _education_section(text)
    for source in ([section, text] if section else [text]):
        for pattern, level in _DEGREE_RE:
            m = _degree_hit(pattern, source)
            if not m:
                continue
            window = _line_and_next(source, m.start(), 1 if source is section else 2)
            if source is section and not _YEAR_RE.search(window):
                # Degree, college, dates, one to a line - unless the third line is the next qualification.
                third = _line_and_next(source, m.start(), 2).split("\n")[2:]
                if third and not _SCHOOL_RE.search(third[0]) and not any(rx.search(third[0]) for rx, _ in _DEGREE_RE):
                    window += "\n" + third[0]
            years = [int(y.group()) for y in _YEAR_RE.finditer(window)]
            grad_year = max(years) if years else None
            year, month = _now()
            still_studying = _says_still_studying(window)
            if grad_year is not None and grad_year < year:
                # "2023 - Present" says when it started, not when it ends. "Expected 2026", read in 2027, has happened.
                if still_studying:
                    grad_year = None
            elif grad_year == year:
                ends = _guess_grad_month(window, grad_year)
                still_studying = ends > month if ends else still_studying or bool(_EXPECTED_RE.search(window))
            else:
                still_studying = still_studying or grad_year is not None or bool(_EXPECTED_RE.search(window))
            return level, grad_year, still_studying, window
    return "", None, False, ""


def _guess_grad_month(window: str, grad_year: int | None) -> int | None:
    """The month sitting next to the graduation year - "July 2027", "05/2026". Only
    accepted when it is that exact year's month, so a degree's *start* date can't be
    reported as the graduation date."""
    if not grad_year:
        return None
    for rx, to_num in ((_MONTH_BEFORE_YEAR_RE, lambda g: _MONTH_NUM.get(g.lower()[:3])),
                       (_NUMERIC_MONTH_YEAR_RE, lambda g: int(g))):
        for m in rx.finditer(window):
            if int(m.group(2)) != grad_year:
                continue
            # Skip a date that OPENS a range - "Jan 2022 - Present" on the line under a
            # 2022 degree is when the first job started, not when the degree finished.
            # A range's closing date ("… – July 2027 (Expected)") is exactly what we want.
            if _RANGE_STARTS_HERE_RE.match(window, m.end()):
                continue
            return to_num(m.group(1))
    return None


# Field of study -> the taxonomy.FIELDS_OF_STUDY leaf key the onboarding cascade uses.
# Ordered most-specific-first, because the first hit wins: "Electronics and
# Communication" has to be tested before "Electrical", "Biomedical Engineering" before
# "Biology", and "Computer Applications" before "Computer Science".
_FOS_PATTERNS = [
    ("library_sci", r"library (?:and information )?science|\bb\.?lib\b|\bm\.?lib\b|\bmlis\b"),
    ("comp_apps", r"computer applications?|\bb\.?c\.?a\b|\bm\.?c\.?a\b"),
    # EE first: "Electrical and Electronics Engineering" ends in "electronics
    # engineering", which would otherwise be claimed by ece.
    ("ee", r"electrical (?:and|&|,) electronics|electrical engineering|\be\.?e\.?e\b"
           r"|power systems? engineering"),
    ("ece", r"electronics? (?:and|&|,) ?(?:tele)?communications?|\be\.?c\.?e\b"
            r"|electronics? (?:and|&) telecomm|\be&?tc\b|electronics engineering"),
    ("biotech_eng", r"biotechnolog|biomedical engineering|bioengineering|biomedical eng"),
    ("cs", r"computer science|\bc\.?s\.?e\b|software engineering|information technology"
           r"|computer engineering|informatics|information science"),
    ("mech", r"mechanical engineering|automobile engineering|automotive engineering"
             r"|thermal engineering"),
    ("civil", r"civil engineering|structural engineering|construction engineering"),
    ("chem_eng", r"chemical engineering|petrochemical engineering|process engineering"),
    ("aero", r"aerospace|aeronautic|astronautic|avionics"),
    ("industrial", r"industrial engineering|production engineering|manufacturing engineering"
                   r"|industrial (?:and|&) production"),
    ("mat_sci", r"materials? science|metallurg|materials? engineering|polymer science"),
    ("mining", r"mining engineering|petroleum engineering|mineral engineering"),
    ("marine", r"marine engineering|naval architecture|ocean engineering"),
    ("agri_eng", r"agricultur\w* engineering|agricultural (?:and|&) food"),
    ("horticulture", r"horticultur|floricultur|pomolog|viticultur"),
    ("forestry", r"\bforestry\b|wildlife (?:science|biology|management)|silvicultur"),
    ("fisheries", r"\bfisher(?:y|ies)\b|aquacultur"),
    ("animal_sci", r"animal (?:science|husbandry)|dairy (?:science|technology)|poultry science"),
    ("food_sci", r"food (?:science|technology|processing)"),
    ("env_mgmt", r"environmental management|sustainability (?:studies|management|science)|natural resource"),
    ("agronomy", r"agronom|\bagricultur|soil science|plant (?:pathology|breeding|protection)|entomolog"),
    ("mbbs", r"\bmbbs\b|doctor of medicine|\bm\.?b\.?b\.?s\b"),
    ("dental", r"\bdentistry\b|\bb\.?d\.?s\b|dental surgery"),
    ("nursing", r"\bnursing\b|midwifery"),
    ("pharmacy", r"\bpharmac(?:y|eutic)|b\.?pharm|m\.?pharm"),
    ("public_health", r"public health|\bmph\b|epidemiolog"),
    ("veterinary", r"veterinar|\bb\.?v\.?sc\b"),
    ("ayush", r"ayurved|homoeopath|homeopath|\bunani\b|\bsiddha\b|\bbams\b|\bbhms\b"),
    ("allied", r"physiotherap|occupational therapy|radiograph|optometry|allied health"),
    ("statistics", r"\bstatistics?\b|data science|biostatistic|actuarial science"),
    ("maths", r"mathematic|applied math|\bmaths\b"),
    ("physics", r"\bphysics\b|astrophysic"),
    ("astronomy", r"\bastronomy\b"),
    ("chemistry", r"\bchemistry\b|biochemistry"),
    ("ocean_atmos", r"oceanograph|meteorolog|atmospheric science"),
    ("geology", r"\bgeolog|geophysic"),
    ("earth", r"environmental science|earth science"),
    ("biology", r"\bbiolog|life sciences?|microbiolog|zoolog|botan|genetics|biotech\b"),
    ("architecture", r"architecture|\bb\.?arch\b|\bm\.?arch\b|urban planning"),
    ("design", r"\b(?:product|industrial|graphic|interaction|ux|ui|communication) design"
               r"|\bb\.?des\b|\bm\.?des\b|design (?:engineering|thinking)"),
    ("fashion", r"fashion (?:design|technology)|apparel design|textile design"),
    ("fine_arts", r"fine arts?|\bb\.?f\.?a\b|visual arts|sculptur|painting"),
    ("film_media", r"journalis|mass communication|film (?:studies|making)|cinematograph"
                   r"|media studies|broadcast"),
    ("performing", r"performing arts|\bmusic\b|\btheatre\b|\bdance\b|dramatics"),
    ("literature", r"\bliterature\b|english honou?rs|linguistics|\bphilolog"),
    ("history", r"\bhistory\b|archaeolog"),
    ("philosophy", r"\bphilosophy\b(?!\s*\))|\bethics\b"),
    ("psychology", r"psycholog"),
    ("sociology", r"sociolog|anthropolog"),
    ("polsci", r"political science|international relations|\bpol\.? ?sci\b"),
    ("public_policy", r"public policy|public administration|\bmpa\b|governance studies"),
    ("social_work", r"social work|\bmsw\b"),
    ("geography", r"\bgeography\b|geospatial|geoinformatics"),
    ("llb", r"\bll\.? ?[bm]\b|\bjuris doctor\b|\blaw\b(?! enforcement)|legal studies"),
    ("corporate_law", r"corporate law|business law"),
    ("ip_law", r"intellectual property|patent law"),
    ("criminology", r"criminolog|criminal justice"),
    ("criminal_law", r"criminal law"),
    ("company_sec", r"company secretar|\bicsi\b"),
    ("finance", r"\bfinance\b|financial (?:management|engineering)|\bcfa\b|chartered accountan"
                r"|\bc\.?a\b(?= *(?:inter|final))|accountancy|accounting"),
    ("marketing", r"\bmarketing\b|advertising|brand management"),
    ("hr", r"human resources?|\bhrm\b|industrial relations|organisational behaviour"),
    ("operations", r"operations management|supply chain|logistics management"),
    ("economics", r"\beconomics?\b|econometric"),
    ("commerce", r"\bcommerce\b|\bb\.?com\b|\bm\.?com\b"),
    ("entrepreneurship", r"entrepreneur"),
    ("hospitality_mgmt", r"hotel management|hospitality (?:management|studies)|tourism"),
    ("management", r"business administration|\bmba\b|\bpgdm\b|\bmanagement studies\b"
                   r"|general management"),
    ("early_childhood", r"early childhood|montessori|nursery teacher"),
    ("sports_ed", r"physical education|sports? science|\bb\.?p\.?ed\b|kinesiolog"),
    ("theology", r"theolog|divinity|religious studies"),
    ("bed", r"\bb\.?ed\b|\bm\.?ed\b|teacher (?:training|education)|pedagog"),
    ("special_ed", r"special education|inclusive education"),
    ("elementary_ed", r"elementary education|primary education|\bd\.?el\.?ed\b"),
    ("edtech_fos", r"educational technology|instructional design"),
    ("iti_electrical", r"\biti\b[^\n]{0,30}electric|electrician trade|wireman"),
    ("iti_mech", r"\biti\b[^\n]{0,30}(?:fitter|machinist|turner)|fitter trade"),
    ("iti_auto", r"\biti\b[^\n]{0,30}(?:mechanic|automobile)|automotive trade"),
    ("culinary", r"culinary|\bchef\b|patisserie|bakery (?:and|&) confectioner"),
    ("beauty", r"cosmetolog|beauty (?:and|&) wellness|\bbeautician\b"),
    ("aviation_voc", r"aviation|cabin crew|ground handling|aircraft maintenance"),
    ("maritime_voc", r"maritime|seafaring|nautical science|merchant navy"),
]
_FOS_RE = [(leaf, re.compile(p, re.I)) for leaf, p in _FOS_PATTERNS]
_FOS_VALID = {leaf for _g, _l, leaves in taxonomy.FIELDS_OF_STUDY for leaf, _lbl in leaves}
assert {leaf for leaf, _ in _FOS_PATTERNS} <= _FOS_VALID, (
    "field-of-study keys must exist in taxonomy.FIELDS_OF_STUDY: "
    f"{ {leaf for leaf, _ in _FOS_PATTERNS} - _FOS_VALID }")


def _guess_field_of_study(window: str) -> str:
    """The FIELDS_OF_STUDY leaf named on the degree's own lines - and nowhere else.

    Deliberately scoped to the degree window rather than the whole resume: "computer
    vision" in a skills list or "finance" in a project title is not what someone
    studied, and a wrong single-select here is worse than an empty one (the wizard just
    asks). Newlines are flattened first because a long degree title wraps mid-phrase
    ("Electrical, Electronics and Communications\\nEngineering").
    """
    flat = re.sub(r"\s+", " ", window or "")
    for leaf, rx in _FOS_RE:
        if rx.search(flat):
            return leaf
    return ""


# The onboarding location cascade's city vocabulary, as regexes. Values are the
# lowercased CITIES_BY_COUNTRY names (exactly what `city:<value>` keys carry), matched
# through taxonomy.CITY_ALIASES so "Bombay" and "Bengaluru" both land on the right chip.
#
# Word-bounded, not substring: these alias lists were written for ILIKE against a short
# scraped `location` field, and turned loose on a whole resume as substrings they fired
# constantly - "ncr" inside an ordinary word put Delhi on nearly every file in the local
# corpus. Aliases shorter than three characters ("la ", "dc") are dropped outright; no
# word boundary saves those from prose.
def _city_matchers() -> list[tuple[str, str, re.Pattern]]:
    out = []
    for scope, cities in taxonomy.CITIES_BY_COUNTRY.items():
        for city in cities:
            key = city.lower()
            aliases = [a for a in taxonomy.CITY_ALIASES.get(key, [key]) if len(a.strip()) >= 3]
            if not aliases:
                continue
            rx = re.compile(r"\b(?:" + "|".join(re.escape(a.strip()) for a in aliases) + r")\b",
                            re.I)
            out.append((key, scope, rx))
    return out


_CITY_MATCHERS = _city_matchers()


def _guess_places(text: str) -> tuple[list[str], list[str]]:
    """(cities, country_codes) - cities in the exact spelling the location cascade's
    `city:` keys use, and the countries they imply, as the country CODES the onboarding
    payload is validated against ("in", not "india")."""
    cities, scopes = [], []
    for key, scope, rx in _CITY_MATCHERS:
        if rx.search(text):
            cities.append(key)
            if scope not in scopes:
                scopes.append(scope)
    codes = [taxonomy.SCOPE_TO_COUNTRY.get(s, s) for s in scopes]
    return cities, [c for c in codes if c in taxonomy.COUNTRY_TO_SCOPE]


# A dated range with optional months on either end: "Jan 2021 - Present", "06/2020 - 08/2022",
# "2019-2023". Where a month is missing, mid-year is assumed on both ends so that "2019-2021"
# still reads as two years rather than three (Jan-to-Dec) or one (Dec-to-Jan).
_MON_NAME = "|".join(_MONTHS + [m[:3] for m in _MONTHS] + ["sept"])
_SPAN_RE = re.compile(
    r"(?:(?P<sm>" + _MON_NAME + r")\.?,?\s+|(?P<sn>0?[1-9]|1[0-2])[/.](?=(?:19|20)\d{2}))?"
    r"(?P<sy>(?:19|20)\d{2})\s*(?:-|–|—|to|until)\s*"
    r"(?:(?P<em>" + _MON_NAME + r")\.?,?\s+|(?P<en>0?[1-9]|1[0-2])[/.](?=(?:19|20)\d{2}))?"
    r"(?P<ey>(?:19|20)\d{2}|present|current|now|ongoing|till\s+date)", re.I)


def _month_of(name, num, default: int) -> int:
    if name:
        return _MONTH_NUM.get(name.lower()[:3], default)
    if num:
        return int(num)
    return default


def _dated_spans(text: str, internships: bool = True) -> tuple[list[tuple[int, int, bool]], bool]:
    """([(start_month_index, end_month_index, is_open_ended)], has_present) for every dated
    range that is not a degree's own date line. A month index is year*12 + month-1."""
    hits, has_present = dated_span_hits(text, internships)
    return [h[1:] for h in hits], has_present


def dated_span_hits(text: str, internships: bool = True) -> tuple[list[tuple[int, int, int, bool]], bool]:
    """_dated_spans with each range's position in the text first."""
    degree_lines = set()
    for pattern, _level in _DEGREE_RE:
        for m in pattern.finditer(text):
            degree_lines.add(_line_and_next(text, m.start()))
    year, month = _now()
    now = year * 12 + month - 1
    spans, has_present = [], False
    for m in _SPAN_RE.finditer(text):
        if _line_and_next(text, m.start()) in degree_lines:
            continue
        if not internships:
            # The dated line and the one above it (a title often sits over its dates).
            above = [ln for ln in text[:m.start()].split("\n") if ln.strip()][-2:]
            line_end = text.find("\n", m.end())
            here = text[text.rfind("\n", 0, m.start()) + 1:line_end if line_end > -1 else len(text)]
            prev = above[-2] if len(above) > 1 and above[-1] in here else (above[-1] if above else "")
            if _INTERN_RE.search(here) or (not _SPAN_RE.search(prev) and _INTERN_RE.search(prev)):
                continue
        start = int(m.group("sy")) * 12 + _month_of(m.group("sm"), m.group("sn"), 6) - 1
        end_raw = m.group("ey").lower()
        open_ended = not end_raw[0].isdigit()
        if open_ended:
            has_present = True
            end = now
        else:
            end = int(end_raw) * 12 + _month_of(m.group("em"), m.group("en"), 6) - 1
        if 0 <= end - start <= 40 * 12:
            spans.append((m.start(), start, end, open_ended))
    return spans, has_present


_INTERN_RE = re.compile(r"\b(?:intern|interns|internship|trainee|apprentice|apprenticeship)\b", re.I)


def _guess_experience_years(text: str) -> tuple[float, bool]:
    """(years_of_experience, has_present_role) from dated ranges, excluding ranges that
    sit on a degree's own line (best-effort - see _line_and_next).

    Overlapping ranges are MERGED, not summed: two concurrent summer internships and a
    part-time role in the same year are one year of experience, and summing them handed
    a second-year student a three-year band - which then moved them off entry-level
    roles entirely. Merging can only ever shrink the number, which is the safe direction
    for a value this becomes a hard-ish filter. Only dated work is added up, so years
    spent on a postgraduate degree, a gap year, or time between jobs never count (a
    master's after four years of work is four years of experience, not six). Months are
    used when the resume gives them, so "Nov 2019 - Feb 2021" is 15 months rather than the
    two years a bare year subtraction reports."""
    spans, has_present = _dated_spans(text, internships=False)
    total, cursor = 0, None
    for start, end, _open in sorted(spans):
        start = max(start, cursor) if cursor is not None else start
        if end > start:
            total += end - start
        cursor = max(cursor if cursor is not None else end, end)
    return total / 12.0, has_present


# When a degree usually ends, by the country it is studied in (the academic calendar, not
# a guess about the person): Indian and American degrees end in May-June, British and
# most European ones in June-July, Australian and southern-hemisphere ones in November-
# December. Used only to fill a month the resume leaves out, and always editable.
_GRAD_MONTH_BY_COUNTRY = {
    "in": 5, "us": 5, "ca": 4, "uk": 7, "gb": 7, "ie": 6, "de": 7, "fr": 6, "nl": 7,
    "es": 6, "it": 7, "se": 6, "ch": 7, "sg": 5, "ae": 6, "au": 11, "nz": 11, "za": 12,
    "br": 12, "ar": 12, "cl": 12, "jp": 3, "kr": 2, "cn": 6, "hk": 6,
}


def _infer_grad_month(grad_year: int, countries: list[str], text: str) -> int:
    """A graduation month when the resume names only the year. The country's academic
    calendar sets it; an internship or job that starts inside the graduation year can only
    start after the degree is over, so a start before the calendar month pulls it earlier
    (a May graduate with an April start is read as April)."""
    month = _GRAD_MONTH_BY_COUNTRY.get(countries[0], 6) if countries else 6
    spans, _ = _dated_spans(text)
    for start, _end, _open in spans:
        if start // 12 == grad_year and (start % 12) + 1 < month:
            month = (start % 12) + 1
    return month


# Work authorisation is a legal fact, so it is only ever GUESSED, from the two kinds of
# evidence a CV honestly gives: an explicit statement ("authorised to work in the UK",
# "US citizen"), or a whole career spent in one country with nothing suggesting a move.
# It is returned as `work_auth_guess`, never as `work_auth`, and the confirm screen shows
# it as a row the person can change. A need for sponsorship cancels the guess outright.
_NEEDS_SPONSORSHIP_RE = re.compile(
    r"\b(?:require[sd]?|need[s]?|seeking|looking\s+for)\s+(?:a\s+)?(?:visa\s+)?sponsorship\b"
    r"|\b(?:open|willing)\s+to\s+relocat\w*\b|\bwork\s+(?:permit|visa)\s+(?:required|needed)\b", re.I)
_AUTH_STATEMENT_RE = re.compile(
    r"\b(?i:(?:authori[sz]ed|eligible|entitled|permitted|right)\s+to\s+work\s+(?:in|within)\s+"
    r"(?:the\s+)?)(?P<c1>[A-Za-z][A-Za-z .]{1,30}?)(?=\s*(?:[.,;)\n]|without|with|and\b|$))"
    r"|\b(?P<c2>[A-Z][A-Za-z.]{1,20}(?:\s[A-Z][a-z]+)?)\s+(?i:citizen(?:ship)?|passport\s+holder)\b"
    r"|\b(?i:citizen(?:ship)?\s+(?:of|:)\s*(?:the\s+)?)(?P<c3>[A-Z][A-Za-z.]{1,20}(?:\s[A-Z][a-z]+)?)")
_COUNTRY_WORDS = {"usa": "us", "u.s.": "us", "u.s": "us", "us": "us", "united states": "us",
                  "america": "us", "american": "us", "uk": "uk", "u.k.": "uk",
                  "united kingdom": "uk", "britain": "uk", "british": "uk", "indian": "in",
                  "canadian": "ca", "australian": "au", "german": "de", "french": "fr",
                  "singaporean": "sg", "irish": "ie", "emirati": "ae", "uae": "ae"}


def _country_code(word: str):
    w = re.sub(r"\s+", " ", word.strip().lower()).strip(".")
    if w in _COUNTRY_WORDS:
        return _COUNTRY_WORDS[w]
    for code, name in taxonomy.COUNTRY_NAME.items():
        if name.lower() == w:
            return code if code in taxonomy.COUNTRY_TO_SCOPE else None
    return None


def _guess_work_auth(text: str, countries: list[str], has_dated_work: bool) -> dict:
    """{country_code: ["authorised"]} when the CV supports it, else {}."""
    if _NEEDS_SPONSORSHIP_RE.search(text):
        return {}
    said = []
    for m in _AUTH_STATEMENT_RE.finditer(text):
        code = _country_code(m.group("c1") or m.group("c2") or m.group("c3") or "")
        if code and code not in said:
            said.append(code)
    if said:
        return {c: ["authorised"] for c in said}
    # Everything the CV places is in one country, and there is dated work or study there.
    if len(countries) == 1 and has_dated_work:
        return {countries[0]: ["authorised"]}
    return {}


# What a person's work says about what they studied, for the CV that names no degree field.
# Only fields where the work itself is the usual proof; the licence-gated ones (medicine,
# law, nursing, pharmacy) are never inferred, because a wrong one here is a false claim of
# a qualification, and those gates are strict.
_FOS_FROM_CATEGORY = [
    ("engineering/software", "cs"), ("engineering/infra", "cs"), ("engineering/security", "cs"),
    ("engineering/it_support", "cs"), ("data_ai", "cs"), ("engineering/hardware", "ece"),
    ("engineering/core_eng/mechanical", "mech"), ("engineering/core_eng/civil", "civil"),
    ("finance", "finance"), ("business/marketing", "marketing"), ("people", "hr"),
    ("operations/supply_chain", "operations"),
]


def _infer_field_from_work(categories: list[str]) -> str:
    for cat in categories or []:
        for prefix, leaf in _FOS_FROM_CATEGORY:
            if cat == prefix or cat.startswith(prefix + "/"):
                return leaf
    return ""


def parse_profile_fields(text: str, history: list[dict] | None = None) -> dict:
    """Best-effort onboarding pre-fill from resume text. Every key is optional in the
    result - a field this can't confidently answer is simply absent, and the caller
    (the onboarding wizard) must keep asking for it rather than assume a default.
    `history`: the jobs, where the file states them in fields (structured_history).
    """
    text = text or ""
    out: dict = {}

    # skills - reuses the exact dictionary/matcher already scoring live job matches. The
    # dictionary is lowercase; the picker matches by exact text, so each skill is returned in
    # the onboarding list's own spelling ("java" -> "Java") or the answer sat unticked next
    # to a "Java" of its own.
    skills = sorted(({taxonomy.skill_label(s) for s in extract_resume_skills(text)} | listed_skills(text)) - {""},
                    key=str.lower)
    if skills:
        out["skills"] = skills

    # categories - reuses the same keyword-phrase classifier that tags every scraped
    # job posting. classify_category expects (title, description); resume text has no
    # separate "title", so it all goes in as description.
    category = taxonomy.classify_category("", text)
    if category:
        # The best match plus the family around it, the way a person picks by hand: an NLP
        # résumé ticks AI / ML (so computer vision, MLE and AI infra come too) and NLP. The
        # lone leaf left Shashank's feed holding NLP titles only. The leaf stays in the
        # list so it still ranks first (taxonomy.category_affinity).
        out["categories"] = taxonomy.widen_leaves([category])

    # leadership_track - same IC-vs-manager signal used for job titles.
    leadership = taxonomy.classify_leadership("", text)
    if leadership:
        out["leadership_track"] = leadership

    # education + field_of_study + grad date + stage. All read off the ONE degree window
    # _guess_education located, so a "finance" in a project title or a stray year in an
    # employment line can't leak into an academic answer.
    level, grad_year, still_studying, window = _guess_education(text)
    if level:
        out["education"] = level
        # Only meaningful once a level is known, and only ever the two values the wizard
        # itself offers. Note this deliberately does NOT narrow what the feed shows: a
        # final-year student still sees roles that ask for a completed degree (see
        # dashboard.education_reqs_allowed and the wizard's own hint saying so).
        out["education_status"] = "pursuing" if still_studying else "completed"
        field = _guess_field_of_study(window)
        if field:
            out["field_of_study"] = field
    cities, countries = _guess_places(text)
    inferred = []
    if grad_year:
        out["grad_year"] = grad_year
        month = _guess_grad_month(window, grad_year)
        if not month and still_studying:
            # A student's month is worth having (it decides when new-grad roles open up),
            # and the year alone leaves it blank: fall back to the academic calendar.
            month = _infer_grad_month(grad_year, countries, text)
            inferred.append("grad_month")
        if month:
            out["grad_month"] = month

    # Jobs stated in fields give the years too, so a year range in a description or a certificate adds nothing.
    dated = "\n\n".join(f"{r['title']}\n{_said(r['start'])} - {_said(r['end']) or 'Present'}" for r in history or [] if r["start"])
    exp_years, has_present = _guess_experience_years(dated or text)
    if still_studying:
        # No experience band for a student: it is hidden in the wizard, and a summer
        # internship must not move anyone off entry-level roles.
        out["stage"] = "in_college"
    elif has_present or exp_years >= 1.5:
        out["stage"] = "professional"
        out["exp"] = [max(0, round(exp_years) - 1), round(exp_years) + 1]
    elif level in ("bachelors", "masters", "phd", "diploma") and grad_year and \
            _now()[0] - 2 <= grad_year <= _now()[0]:
        # Finished a degree in the last couple of years and has at most some internships
        # behind them: "graduated, looking for my first job", the third stage card.
        out["stage"] = "professional"
        out["exp"] = [0, 1]
        inferred.append("stage")

    # A degree that names no subject: the work usually says what it was.
    if level and "field_of_study" not in out:
        guess = _infer_field_from_work(out.get("categories", []))
        if guess:
            out["field_of_study"] = guess
            inferred.append("field_of_study")

    # cities + the countries they imply. A resume says where someone HAS been, not where
    # they want to work, so these only pre-fill the location step.
    history = work_history.parse(text) if history is None else history
    if history:
        out["work_history"] = history
    if cities:
        out["cities"] = cities
    if countries:
        out["location_countries"] = countries

    # Work authorisation is a legal fact, so it is never written as `work_auth`: it comes
    # back as a guess the confirm screen shows as its own editable row (see
    # _guess_work_auth for the only evidence it accepts).
    spans, _ = _dated_spans(text)
    auth = _guess_work_auth(text, countries, bool(spans) or bool(level))
    if auth:
        out["work_auth_guess"] = auth
    if inferred:
        out["inferred"] = inferred

    return out


def demo():
    sample = """
    Jane Doe
    B.Tech, Computer Science, IIT Bombay, 2018 - 2022
    Software Engineer, Acme Corp, Bengaluru, Jan 2022 - Present
    Skills: Python, React, PostgreSQL, Docker
    """
    fields = parse_profile_fields(sample)
    assert fields.get("education") == "bachelors", fields
    assert fields.get("education_status") == "completed", fields
    assert fields.get("field_of_study") == "cs", fields
    assert fields.get("stage") == "professional", fields
    assert "Python" in fields.get("skills", []), fields
    assert fields.get("categories"), fields
    # "IIT Bombay" legitimately also surfaces Mumbai (taxonomy.CITY_ALIASES lists
    # "bombay" under it) alongside the Bengaluru work location - both are real signal.
    # Values are the cascade's own keys (lowercase), not display names.
    assert set(fields.get("cities", [])) == {"bengaluru", "mumbai"}, fields
    assert fields.get("location_countries") == ["in"], fields
    # "Jan 2022 - Present" is a job's start date, not a graduation month. The 2022
    # grad year is real; a month must not be lifted off the range that follows it.
    assert "grad_month" not in fields, fields

    # Degree line, institution line, THEN the date range two lines down - the shape
    # that motivated widening _line_and_next's window past "current line + 1".
    next_year = _now()[0] + 1
    grad_sample = f"""
    Education
    Bachelor of Technology in Electrical and Electronics Engineering
    Some University
    Expected {next_year}
    """
    grad_fields = parse_profile_fields(grad_sample)
    assert grad_fields.get("education") == "bachelors", grad_fields
    assert grad_fields.get("education_status") == "pursuing", grad_fields
    assert grad_fields.get("field_of_study") == "ee", grad_fields
    assert grad_fields.get("grad_year") == next_year, grad_fields
    assert grad_fields.get("stage") == "in_college", grad_fields

    month_fields = parse_profile_fields(
        "Education\nM.S. in Statistics, Columbia University, May 2026\n")
    assert month_fields.get("education") == "masters", month_fields
    assert month_fields.get("grad_month") == 5, month_fields

    # Two-letter degree abbreviations under a blanket re.I used to fire on ordinary
    # prose - "380 ms" read as an M.S., which then dragged grad_year/stage/exp with it.
    noise = parse_profile_fields(
        "Cut p99 latency from 380 ms to 90 ms in 2021. Let me be clear: we shipped it.")
    assert "education" not in noise, noise
    assert "grad_year" not in noise, noise

    tex_sample = extract_text_from_tex(
        b"\\section{Skills}\\textbf{Python}, \\emph{React}, Docker, PostgreSQL")
    assert "Python" in tex_sample and "Docker" in tex_sample, tex_sample

    # A .tex must classify the same as the PDF it compiles to; escaped literals
    # used to make "Electrical \& Electronics" read as ece instead of ee.
    tex_degree = extract_text_from_tex(
        b"\\textbf{Bachelor of Technology in Electrical \\& Electronics Engineering}")
    assert parse_profile_fields(tex_degree).get("field_of_study") == "ee", tex_degree

    print("resume_parser: all self-checks passed")


if __name__ == "__main__":
    demo()

"""Resume → onboarding pre-fill. Regex + dictionary matching only, no AI/LLM — see
docs/resume_import_feasibility.md for the scoping this implements.

Two stages, same split scraper.py/hierarchical_tagger.py already use for jobs:
  1. extract_text_from_*()  — get flat text out of whatever the user handed us.
  2. parse_profile_fields() — the regex/dictionary layer, reusing taxonomy.py's and
     suitability_scorer.py's existing classifiers rather than reimplementing them.

Confidence is deliberately uneven across fields (see the docstring on each field in
parse_profile_fields) — the caller must treat every value here as a PRE-FILL, never as
a silent answer: the onboarding wizard still shows each step, just pre-answered, with
an edit affordance. Same rule inference.py already follows for visa-sponsorship
guesses: a deduction must never pass for a fact.
"""
import io
import re
import zipfile
import csv
from datetime import datetime
from urllib.request import Request, urlopen

import taxonomy
from suitability_scorer import extract_resume_skills

CURRENT_YEAR = datetime.now().year

# A resume .docx/.zip is a handful of KB of real text; a zip bomb claims to hold much
# more. `ZipInfo.file_size` is a fast first check, but it is metadata the archive itself
# declares — an attacker can set it low while the entry's actual compressed stream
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
    produced by the decompressor — not the entry's own (attacker-controlled) declared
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
# STAGE 1 — TEXT EXTRACTION
# ---------------------------------------------------------------------------

# A resume is practically never more than a handful of pages. Nothing bounded this
# before — the 15MB upload cap bounds bytes on the wire, not pages or the CPU time
# pypdf spends walking each page's content stream, so a crafted PDF well under that
# byte limit could still carry an unreasonable page count and burn CPU on every one of
# them. Capped at parse time, not the byte level, because that's the actual resource.
_MAX_PDF_PAGES = 20


def extract_text_from_pdf(data: bytes) -> str:
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(data))
    pages = reader.pages[:_MAX_PDF_PAGES]
    return "\n".join(page.extract_text() or "" for page in pages)


def extract_text_from_docx(data: bytes) -> str:
    """A .docx is a zip of XML — stdlib zipfile + ElementTree, plus defusedxml for the
    XXE guard (see the import below). Imported here, not at module level, so a
    deployment that hot-swapped this file's code without also installing the new pip
    dependency loses only the DOCX path, not the whole process — dashboard.py's
    top-level `import resume_parser` must never be able to crash-loop the entire app
    over one optional feature's dependency. This is exactly what happened once already:
    a top-level `from defusedxml import ...` took the production container down
    entirely with ModuleNotFoundError until this was made lazy, same as pypdf already
    was for the PDF path below.
    """
    from defusedxml import ElementTree as ET  # untrusted, user-uploaded XML — not stdlib's ET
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
# nature — resume LaTeX classes (moderncv, altacv, deedy, hand-rolled) format entries
# very differently — but "good enough for keyword/skill matching" is the honest bar
# here, not "perfectly reconstructs sections". Prefer a compiled PDF of the same
# resume when one is available (see docs/resume_import_feasibility.md).
_TEX_COMMENT_RE = re.compile(r"(?<!\\)%.*")
_TEX_CMD_WITH_ARG_RE = re.compile(r"\\[a-zA-Z]+\*?(\[[^\]]*\])?\{([^{}]*)\}")
_TEX_BARE_CMD_RE = re.compile(r"\\[a-zA-Z]+\*?")


def extract_text_from_tex(data: bytes) -> str:
    text = data.decode("utf-8", errors="replace")
    text = _TEX_COMMENT_RE.sub("", text)
    # Repeatedly unwrap \command{...} -> "..." so nested macros (\textbf{\large Name})
    # still surface their innermost literal text after a few passes.
    for _ in range(4):
        text = _TEX_CMD_WITH_ARG_RE.sub(r"\2", text)
    text = _TEX_BARE_CMD_RE.sub(" ", text)
    text = text.replace("{", " ").replace("}", " ")
    return text


def extract_text_from_linkedin_zip(data: bytes) -> str:
    """LinkedIn's own "Get a copy of your data" export — a zip of CSVs the member
    downloaded themselves. NOT a scrape of anyone's profile page (see
    docs/resume_import_feasibility.md for why that path is explicitly out of scope:
    ToS, fragility, no member consent to a byte we didn't have already).
    """
    parts = []
    with _safe_zip(data) as z:
        for name in z.namelist():
            base = name.rsplit("/", 1)[-1].lower()
            if base not in ("positions.csv", "education.csv", "skills.csv", "profile.csv"):
                continue
            # Capped read BEFORE csv parsing touches a single byte — csv.reader over a
            # live TextIOWrapper on the decompressor (the previous shape here) reads to
            # EOF with no size check at all, which is the exact cap this function name
            # promises and the zip's own declared file_size cannot be trusted to honor.
            raw = _read_entry_capped(z, name)
            reader = csv.reader(io.StringIO(raw.decode("utf-8-sig", errors="replace")))
            rows = list(reader)
            if not rows:
                continue
            header = [h.strip() for h in rows[0]]
            for row in rows[1:]:
                cells = dict(zip(header, row))
                parts.append(" ".join(v for v in cells.values() if v))
    return "\n".join(parts)


def fetch_google_doc_text(url: str) -> str:
    """Only works for a doc shared as "Anyone with the link can view" — a private doc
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
            "Could not read that document — make sure it's shared as "
            '"Anyone with the link can view".')


_EXT_EXTRACTORS = {
    "pdf": extract_text_from_pdf,
    "docx": extract_text_from_docx,
    "tex": extract_text_from_tex,
    "txt": lambda data: data.decode("utf-8", errors="replace"),
}


_MAX_UPLOAD_BYTES = 15 * 1024 * 1024


def extract_text(data: bytes, filename: str) -> str:
    if len(data) > _MAX_UPLOAD_BYTES:
        raise ValueError("That file is too large — resumes should be under 15MB.")
    ext = (filename.rsplit(".", 1)[-1] if "." in filename else "").lower()
    if ext == "zip":
        return extract_text_from_linkedin_zip(data)
    fn = _EXT_EXTRACTORS.get(ext)
    if not fn:
        raise ValueError(f"Unsupported file type: .{ext}")
    return fn(data)


# ---------------------------------------------------------------------------
# STAGE 2 — FIELD EXTRACTION (regex + the platform's existing dictionaries)
# ---------------------------------------------------------------------------

_DEGREE_PATTERNS = [
    (r"\bph\.?d\b|\bdoctorate\b", "phd"),
    (r"\bm\.?tech\b|\bm\.?e\.?\b|\bm\.?s\.?\b|\bmaster'?s?\b|\bmba\b|\bm\.?b\.?a\.?\b", "masters"),
    (r"\bb\.?tech\b|\bb\.?e\.?\b|\bb\.?s\.?\b|\bbachelor'?s?\b|\bb\.?sc\b", "bachelors"),
    (r"\bdiploma\b|\bassociate'?s? degree\b", "diploma"),
    (r"\bhigh school\b|\bsecondary school\b|\b12th\b|\bhsc\b", "high_school"),
]
_DEGREE_RE = [(re.compile(p, re.I), level) for p, level in _DEGREE_PATTERNS]

# A degree's graduation year is read off the SAME LINE (or the one right after it, for
# a layout that puts dates on their own line) — not a raw character window, which was
# tried first and swallowed a whole separate EXPERIENCE section on a resume where the
# EDUCATION entry happened to sit within a few dozen characters of it.
_YEAR_RE = re.compile(r"\b(19|20)\d{2}\b")
_EXPECTED_RE = re.compile(r"\bexpected\b|\banticipated\b", re.I)

# Work-experience date ranges: "Jan 2021 - Present", "2019-2023", "06/2020 – 08/2022",
# "Jun 2017 - Dec 2019" (a month name before the end year is optional and ignored).
_DATE_RANGE_RE = re.compile(
    r"(?P<start>(?:19|20)\d{2})\s*(?:-|–|—|to)\s*(?:[A-Za-z]{3,9}\.?\s+)?"
    r"(?P<end>(?:19|20)\d{2}|present|current)", re.I)


def _line_and_next(text: str, pos: int) -> str:
    """The line containing `pos`, plus the following line — covers both "degree, year"
    on one line and a layout that puts the date range on its own line underneath."""
    lines = text.split("\n")
    offset = 0
    for i, line in enumerate(lines):
        if offset + len(line) >= pos:
            return "\n".join(lines[i:i + 2])
        offset += len(line) + 1
    return text[pos:pos + 80]


def _guess_education(text: str) -> tuple[str, int | None, bool]:
    """(level, grad_year, still_studying) from the highest degree mentioned.
    _DEGREE_PATTERNS is ordered highest-first, so the first match wins — a resume
    naming both a bachelor's and a master's should report the master's."""
    for pattern, level in _DEGREE_RE:
        m = pattern.search(text)
        if not m:
            continue
        window = _line_and_next(text, m.start())
        years = [int(y.group()) for y in _YEAR_RE.finditer(window)]
        still_studying = bool(_EXPECTED_RE.search(window)) or (
            years and max(years) > CURRENT_YEAR)
        grad_year = max(years) if years else None
        return level, grad_year, still_studying
    return "", None, False


def _guess_experience_years(text: str) -> tuple[float, bool]:
    """(years_of_experience, has_present_role) summed from date ranges, excluding
    ranges that sit on a degree's own line (best-effort — see _line_and_next)."""
    degree_lines = set()
    for pattern, _level in _DEGREE_RE:
        for m in pattern.finditer(text):
            degree_lines.add(_line_and_next(text, m.start()))

    total, has_present = 0.0, False
    for m in _DATE_RANGE_RE.finditer(text):
        line = _line_and_next(text, m.start())
        if line in degree_lines:
            continue
        start = int(m.group("start"))
        end_raw = m.group("end").lower()
        end = CURRENT_YEAR if end_raw in ("present", "current") else int(end_raw)
        if end_raw in ("present", "current"):
            has_present = True
        if 0 <= end - start <= 40:
            total += end - start
    return total, has_present


def parse_profile_fields(text: str) -> dict:
    """Best-effort onboarding pre-fill from resume text. Every key is optional in the
    result — a field this can't confidently answer is simply absent, and the caller
    (the onboarding wizard) must keep asking for it rather than assume a default.
    """
    text = text or ""
    out: dict = {}

    # skills — reuses the exact dictionary/matcher already scoring live job matches.
    skills = sorted(extract_resume_skills(text))
    if skills:
        out["skills"] = skills

    # categories — reuses the same keyword-phrase classifier that tags every scraped
    # job posting. classify_category expects (title, description); resume text has no
    # separate "title", so it all goes in as description.
    category = taxonomy.classify_category("", text)
    if category:
        # Just the leaf: the wizard's category cascade treats `selected` as the exact
        # paths a person clicked, and a single click never produces its own ancestors —
        # matching that shape rather than inventing a multi-path selection nobody made.
        out["categories"] = [category]

    # leadership_track — same IC-vs-manager signal used for job titles.
    leadership = taxonomy.classify_leadership("", text)
    if leadership:
        out["leadership_track"] = leadership

    # education + grad_year + stage
    level, grad_year, still_studying = _guess_education(text)
    if level:
        out["education"] = level
    if grad_year:
        out["grad_year"] = grad_year

    exp_years, has_present = _guess_experience_years(text)
    if still_studying:
        out["stage"] = "in_college"
    elif has_present or exp_years >= 1:
        out["stage"] = "professional"
        out["exp"] = [max(0, round(exp_years) - 1), round(exp_years) + 1]

    return out


def demo():
    sample = """
    Jane Doe
    B.Tech, Computer Science, IIT Bombay, 2018 - 2022
    Software Engineer, Acme Corp, Jan 2022 - Present
    Skills: Python, React, PostgreSQL, Docker
    """
    fields = parse_profile_fields(sample)
    assert fields.get("education") == "bachelors", fields
    assert fields.get("stage") == "professional", fields
    assert "python" in fields.get("skills", []), fields
    assert fields.get("categories"), fields

    tex_sample = extract_text_from_tex(
        b"\\section{Skills}\\textbf{Python}, \\emph{React}, Docker, PostgreSQL")
    assert "Python" in tex_sample and "Docker" in tex_sample, tex_sample

    print("resume_parser: all self-checks passed")


if __name__ == "__main__":
    demo()

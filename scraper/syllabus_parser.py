"""Brochure / course plan / syllabus -> structured programmes (no LLM, no OCR).

    extract_document_text(bytes, filename) -> (text, info)
    parse_document(text, filename)         -> {"programmes": [...], "document": {...}, ...}

What it finds, and how:
  * Programmes: heading lines that open with a degree ("B.Tech in Computer Science (AI & ML)",
    "MBA - Marketing", "Bachelor of Pharmacy"). Everything up to the next heading belongs to
    it, so one brochure can carry many programmes, each with its own taught set.
  * Courses: "CSE 1101 Data Structures 4" / "BTCS201 - Operating Systems (3-0-2) 4" rows, and
    bullet or numbered course titles under a Semester / Year / Courses heading. Credits and the
    semester are kept when stated; nothing is guessed.
  * Taught skills: hierarchical_tagger.extract_skills on the programme's text, i.e. the SAME
    vocabulary and matcher the postings are tagged with, so every skill found here has a demand
    figure. Each skill keeps the course titles that name it. Anything taught with no skill
    key is returned as a topic and gets no demand number.
  * The nearest catalogue programmes (programmes.py), with a score. Catalogue skills the
    document does not mention are offered as suggestions, labelled as such; they are never
    merged into the extracted result unless the user adds them.
The result is a PRE-FILL: the workspace shows it for the user to confirm or edit.
"""
from __future__ import annotations

import io
import re
from typing import Optional

import programmes as catalogue
import resume_parser

MAX_BYTES = 15 * 1024 * 1024
MAX_PAGES = 150
MAX_CHARS = 700_000
MAX_PROGRAMMES = 40
MAX_COURSES = 400
CHUNK = 12_000
_PDF_MAGIC, _ZIP_MAGIC = b"%PDF", b"PK\x03\x04"

# ------------------------------------------------------------------ text extraction


def _clean(text: str) -> str:
    text = text.replace("\x00", " ").replace("­", "")
    text = re.sub(r"[\x01-\x08\x0b\x0e-\x1f]", " ", text)
    text = re.sub(r"[ \t ]+", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def extract_document_text(data: bytes, filename: str) -> tuple[str, dict]:
    """Plain text and {"kind", "pages", "truncated"} from a PDF, DOCX or text upload."""
    if not data:
        raise ValueError("The file is empty.")
    if len(data) > MAX_BYTES:
        raise ValueError("That file is too large. Upload a file under 15 MB (split a long prospectus by school).")
    ext = (filename.rsplit(".", 1)[-1] if "." in filename else "").lower()
    head = data[:8]
    if ext in ("txt", "md", "text", "csv", "tsv") and (head.startswith(_PDF_MAGIC) or head.startswith(_ZIP_MAGIC)):
        raise ValueError("That file is not plain text.")
    if head.startswith(_PDF_MAGIC) or ext == "pdf":
        if not head.startswith(_PDF_MAGIC):
            raise ValueError("That file is named .pdf but is not a PDF.")
        return _pdf(data)
    if ext == "docx" or (head.startswith(_ZIP_MAGIC) and ext in ("", "docx")):
        try:
            text = resume_parser.extract_text_from_docx(data)
        except ValueError:
            raise
        except Exception as e:      # damaged zip / xml
            raise ValueError("That Word file looks damaged. Export it again as DOCX or PDF.") from e
        return _finish(text, {"kind": "docx", "pages": None})
    if ext in ("txt", "md", "text", "csv", "tsv"):
        if head.startswith(_PDF_MAGIC) or head.startswith(_ZIP_MAGIC):
            raise ValueError("That file is not plain text.")
        return _finish(data.decode("utf-8", errors="replace"), {"kind": "text", "pages": None})
    raise ValueError("Unsupported file type. Upload a PDF, DOCX or TXT file.")


def _pdf(data: bytes) -> tuple[str, dict]:
    from pypdf import PdfReader
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                if not reader.decrypt(""):
                    raise ValueError("That PDF is password protected. Remove the password and upload it again.")
            except ValueError:
                raise
            except Exception:
                raise ValueError("That PDF is password protected. Remove the password and upload it again.")
        total = len(reader.pages)
        parts, chars = [], 0
        for page in reader.pages[:MAX_PAGES]:
            t = page.extract_text() or ""
            parts.append(t)
            chars += len(t)
            if chars > MAX_CHARS:
                break
    except ValueError:
        raise
    except Exception as e:
        raise ValueError("That PDF looks damaged or unreadable. Export it again with selectable text.") from e
    text = "\n".join(parts)
    if len(re.sub(r"\s", "", text)) < 60:
        raise ValueError("That PDF has no text layer (a scan or an image export). Upload the original "
                         "DOCX or a PDF with selectable text; we do not read images.")
    info = {"kind": "pdf", "pages": total, "pages_read": min(total, len(parts)),
            "truncated": total > len(parts) or chars > MAX_CHARS}
    return _finish(text, info)


def _finish(text: str, info: dict) -> tuple[str, dict]:
    text = _clean(text)
    if len(text) > MAX_CHARS:
        text, info["truncated"] = text[:MAX_CHARS], True
    info.setdefault("truncated", False)
    if len(text) < 40:
        raise ValueError("No readable text was found in that file.")
    info["chars"] = len(text)
    return text, info


# ------------------------------------------------------------------ programme headings
# Degree tokens. Two- and three-letter abbreviations are matched case-sensitively and only in
# degree position (resume_parser documents the "ms"/"me" trap); long forms ignore case.
_UG = r"B\.?\s?Tech|B\.?\s?E\.?|B\.?\s?Sc\.?|B\.?\s?Com\.?|B\.?\s?A\.?|BBA|BCA|BFA|BHM|BPT|BOT|BDS|MBBS|B\.?\s?Pharm\.?|B\.?\s?Des\.?|B\.?\s?Arch\.?|B\.?\s?Ed\.?|B\.?\s?Plan\.?|LL\.?\s?B|B\.?\s?Optom|BSW|BVSc|Pharm\.?\s?D|Bachelor"
_PG = r"M\.?\s?Tech|M\.?\s?E\.?|M\.?\s?Sc\.?|M\.?\s?Com\.?|M\.?\s?A\.?|MBA|PGDM|MCA|MFA|MHA|MPH|MPT|MOT|MDS|MD|MS|DM|MCh|M\.?\s?Pharm\.?|M\.?\s?Des\.?|M\.?\s?Arch\.?|M\.?\s?Ed\.?|M\.?\s?Plan\.?|LL\.?\s?M|M\.?\s?Phil|MSW|M\.?\s?Optom|Master|Executive MBA"
_PHD = r"Ph\.?\s?D\.?|Psy\.?\s?D\.?|D\.?\s?Phil|Doctor of Philosophy|Doctorate"
_DIP = r"PG\s*Diploma|PGD|Post[\s-]*Graduate\s+Diploma|Advanced\s+Diploma|Professional\s+Diploma|Diploma|Fellowship|GNM"
_CERT = r"Certificate|PG\s*Certificate"
_HEAD = re.compile(
    r"^\W{0,3}(?:(?:programme|program|course|degree|major)\s*(?:name)?\s*[:\-–]\s*)?(?:\d{1,2}[.)]\s*)?"
    r"(?P<deg>(?:(?:" + _PHD + r"|" + _DIP + r"|" + _CERT + r"|" + _UG + r"|" + _PG + r")))"
    r"(?![A-Za-z])\s*(?P<rest>.*)$")
_INTEGRATED = re.compile(r"\b(?:integrated|dual degree|\+)\b", re.I)
_YEARS = re.compile(r"(\d+(?:\.\d)?)\s*[- ]?\s*(?:years?|yrs?|yr)\b|\b(\d{1,2})\s*semesters?\b", re.I)
_SEM = re.compile(r"^\W*(?:semester|sem|term|trimester)\s*[-:.]?\s*(\d{1,2}|[ivx]{1,4})\b|^\W*(?:year)\s*[-:.]?\s*(\d)\b|"
                  r"^\W*(first|second|third|fourth|fifth|sixth|seventh|eighth)\s+(?:semester|year)\b", re.I)
_COURSE_CTX = re.compile(r"\b(courses?|subjects?|modules?|curriculum|syllabus|semester|sem\b|core|electives?|papers?|units?)\b", re.I)
_CODE_ROW = re.compile(
    r"^\W{0,3}(?P<code>[A-Z]{2,6}\s?-?\s?\d{3,5}[A-Z]?|\d{2}[A-Z]{2,5}\d{2,4})\s*[-–:.|]?\s+"
    r"(?P<title>[A-Za-z][A-Za-z0-9 &/,'()+.:\-–]{3,100}?)"
    r"(?:\s+\(?\d\s*[-–]\s*\d\s*[-–]\s*\d(?:\s*[-–]\s*\d)?\)?)?"
    r"(?:\s+(?P<cr>\d{1,2}(?:\.\d)?))?\s*(?:\|.*)?$")
_BULLET = re.compile(r"^\s*(?:[-*•▪◦●■]|\d{1,2}[.)]|[a-z][.)])\s+(?P<title>[A-Z][A-Za-z0-9 &/,'()+.:\-–]{3,90}?)\s*(?:\((?P<cr>\d{1,2}(?:\.\d)?)\s*(?:credits?|cr)?\)|\s+(?P<cr2>\d{1,2}(?:\.\d)?\s*credits?))?\s*$")
_CREDIT_LINE = re.compile(r"^(?P<title>[A-Z][A-Za-z0-9 &/,'()+.:\-–]{3,90}?)\s*[-–:|]\s*(?P<cr>\d{1,2}(?:\.\d)?)\s*(?:credits?|cr)\b", re.I)
_NOT_COURSE = re.compile(r"\b(eligibility|admission|fees?|scholarship|placement|contact|email|phone|www\.|http|address|"
                         r"duration|apply|campus|ranking|accredit|syllabus for|page \d|total credits|semester \w+ total)\b", re.I)

_LEVEL_OF = [
    (re.compile(_PHD, re.I), "doctoral"),
    (re.compile(r"^(?:" + _CERT + r")", re.I), "certificate"),
    (re.compile(r"^(?:" + _DIP + r")", re.I), "diploma"),
]
_PG_RE = re.compile(r"^(?:" + _PG + r")$")
_UG_RE = re.compile(r"^(?:" + _UG + r")$")
_ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7, "viii": 8, "ix": 9, "x": 10}
_ORD = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8}
_CASE_SENSITIVE = {"BE", "ME", "MA", "MS", "MD", "DM", "BA", "MCh", "BOT", "BPT", "MPT", "MOT", "MDS", "BDS", "MHA", "MPH"}


def _degree_level(deg: str) -> Optional[str]:
    d = re.sub(r"\s+", " ", deg.strip())
    for rx, lv in _LEVEL_OF:
        if rx.match(d):
            return lv
    compact = re.sub(r"[\s.]", "", d)
    if re.match(r"(?i)^(b(tech|sc|com|a|ba|ca|fa|hm|pt|ot|ds|bs|pharm|des|arch|ed|plan|optom|sw|vsc|e)|mbbs|llb|pharmd|bachelor)", compact):
        return "ug"
    if re.match(r"(?i)^(m(tech|sc|com|a|ba|ca|fa|ha|ph|pt|ot|ds|d|s|pharm|des|arch|ed|plan|phil|sw|optom|e|aster)|pgdm|llm|dm|mch|executivemba)", compact):
        return "pg"
    return None


def _heading(line: str) -> Optional[dict]:
    s = line.strip()
    if not (3 <= len(s) <= 150) or _CODE_ROW.match(s):
        return None
    m = _HEAD.match(s)
    if not m:
        return None
    deg_raw = m.group("deg")
    deg = re.sub(r"\s+", " ", deg_raw).strip()
    if re.sub(r"[\s.]", "", deg).upper() in {x.upper() for x in _CASE_SENSITIVE} and not deg_raw.isupper() and deg not in ("MCh",):
        return None
    rest = m.group("rest").strip(" \t:-–—|")
    # a sentence ("Master the basics of ...", "Bachelor degree holders may apply") is not a heading
    if re.match(r"(?i)^(the|of|degree|holders?|students?|candidates?|who|will|is|are|and|from|at|as)\b", rest) and not re.match(r"(?i)^of\s+[A-Z]", m.group("rest").strip()):
        return None
    if re.match(r"\d", rest) or re.search(r"\b(?:is|are|was|were|will|can|may|should|used|has|have)\b", rest):
        return None
    if len(rest.split()) > 16 or rest.endswith("."):
        return None
    if deg.lower() in ("bachelor", "master") and not re.match(r"(?i)^(?:of|in)\s+", rest):
        return None
    level = _degree_level(deg)
    if not level:
        return None
    field = re.sub(r"(?i)^(?:of|in)\s+", "", rest)
    of_form = bool(re.match(r"(?i)^of\s+", rest))
    years = None
    ym = _YEARS.search(s)
    if ym:
        years = float(ym.group(1)) if ym.group(1) else float(ym.group(2)) / 2
    field = re.sub(r"\(\s*\)", "", _YEARS.sub("", field)).strip()
    spec = ""
    pm = re.search(r"\(([^()]{3,80})\)\s*$", field)
    if pm:
        spec, field = pm.group(1).strip(), field[:pm.start()].strip()
    sm = re.search(r"(?i)\b(?:with\s+)?specialis(?:ation|ing)\s*(?:in|:)?\s*(.+)$", field)
    if sm:
        spec, field = sm.group(1).strip(" ()"), field[:sm.start()].strip(" -–,")
    if not spec and " - " in field:
        field, _, spec = field.partition(" - ")
    if not spec and of_form and re.search(r"\sin\s", field):
        field, _, spec = re.split(r"\s+in\s+", field, maxsplit=1)[0], "", re.split(r"\s+in\s+", field, maxsplit=1)[1]
    field = field.strip(" ,-–():")
    spec = re.sub(r"(?i)^(?:specialis(?:ation|ing)\s*(?:in|:)?)\s*", "", spec).strip(" ,-–():")
    return {"degree": deg, "level": level, "field": field, "specialisation": spec, "years": years,
            "integrated": bool(_INTEGRATED.search(s)), "title": s, "of_form": of_form}


def _roman_or_int(tok: str) -> Optional[int]:
    tok = tok.lower()
    return int(tok) if tok.isdigit() else _ROMAN.get(tok)


def _semester(line: str) -> Optional[int]:
    m = _SEM.match(line.strip())
    if not m:
        return None
    if m.group(1):
        return _roman_or_int(m.group(1))
    if m.group(2):
        return (int(m.group(2)) - 1) * 2 + 1          # year n starts at semester 2n-1
    return _ORD.get(m.group(3).lower())


# ------------------------------------------------------------------ courses and skills
def _course_from(line: str, in_ctx: bool) -> Optional[dict]:
    s = line.strip()
    if not s or len(s) > 140 or _NOT_COURSE.search(s):
        return None
    m = _CODE_ROW.match(s)
    if m:
        title = m.group("title").strip(" .-–:")
        if len(title.split()) >= 1 and not re.fullmatch(r"[\d\s-]+", title):
            return {"code": re.sub(r"\s+", "", m.group("code")), "title": title, "credits": _num(m.group("cr"))}
    m = _CREDIT_LINE.match(s)
    if m:
        return {"code": "", "title": m.group("title").strip(" .-–:"), "credits": _num(m.group("cr"))}
    if in_ctx:
        m = _BULLET.match(s)
        if m and len(m.group("title").split()) <= 12:
            return {"code": "", "title": m.group("title").strip(" .-–:"), "credits": _num(m.group("cr") or m.group("cr2"))}
    return None


def _num(v) -> Optional[float]:
    try:
        n = float(re.sub(r"[^\d.]", "", v)) if v else None
    except ValueError:
        return None
    return n if n is not None and 0 < n <= 40 else None


def _tag(text: str) -> list:
    import hierarchical_tagger
    return hierarchical_tagger.extract_skills(text.lower())


def tag_skills(text: str, courses: list) -> tuple[list, list]:
    """([{skill, label, mentions, courses}], [topic]) for one programme's text and courses."""
    import taxonomy
    found: dict = {}
    for i in range(0, len(text), CHUNK):
        for k in set(_tag(text[i:i + CHUNK])):
            found.setdefault(k, {"mentions": 0, "courses": []})["mentions"] += 1
    topics = []
    for c in courses:
        ks = set(_tag(c["title"]))
        c["skills"] = sorted(ks)
        for k in ks:
            e = found.setdefault(k, {"mentions": 0, "courses": []})
            e["mentions"] += 1
            if len(e["courses"]) < 4 and c["title"] not in e["courses"]:
                e["courses"].append(c["title"])
        if not ks and c["title"] not in topics:
            topics.append(c["title"])
    out = [{"skill": k, "label": taxonomy.skill_label(k), "mentions": v["mentions"], "courses": v["courses"]}
           for k, v in found.items()]
    out.sort(key=lambda r: (-len(r["courses"]), -r["mentions"], r["skill"]))
    return out, topics[:80]


def _concepts(skills: list, text: str) -> list:
    import labour_market
    have = {s["skill"] for s in skills}
    low = text.lower()
    out = []
    for cid, name, _group, kws in labour_market.CONCEPTS:
        hit = [k for k in kws if k in have or re.search(r"(?<![\w])" + re.escape(k) + r"(?![\w])", low)]
        if hit:
            out.append({"id": cid, "name": name, "hits": hit[:8]})
    return sorted(out, key=lambda c: -len(c["hits"]))


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60] or "programme"


def _segments(lines: list) -> list:
    """[(heading dict | None, [lines])]: text before the first heading is its own (None) segment."""
    segs, cur_h, cur = [], None, []
    for ln in lines:
        h = _heading(ln)
        if h and _is_real_heading(h, cur):
            segs.append((cur_h, cur))
            cur_h, cur = h, []
        else:
            cur.append(ln)
    segs.append((cur_h, cur))
    return segs


def _is_real_heading(h: dict, prev_lines: list) -> bool:
    # A heading needs a field name (or a bare "MBA"/"Ph.D" style degree) to be a programme.
    if h["field"]:
        return len(h["field"]) >= 3
    return re.fullmatch(r"(?i)MBA|PGDM|MCA|BCA|BBA|MBBS|BDS|LL\.?B|LL\.?M|Ph\.?D\.?|B\.?\s?Tech|M\.?\s?Tech", h["degree"]) is not None


def parse_document(text: str, filename: str = "", info: Optional[dict] = None) -> dict:
    lines = text.splitlines()
    warnings = []
    segs = [(h, ls) for h, ls in _segments(lines)]
    named = [(h, ls) for h, ls in segs if h]
    pre = [ls for h, ls in segs if not h]
    out, seen = [], {}
    if not named:
        name = _guess_title(lines) or re.sub(r"[_\-]+", " ", filename.rsplit(".", 1)[0]).strip() or "Uploaded document"
        named = [({"degree": "", "level": None, "field": name, "specialisation": "", "years": None, "integrated": False,
                   "title": name}, lines)]
        warnings.append("No programme heading (for example 'B.Tech in Computer Science') was found, so the whole "
                        "document is treated as one programme. Rename it, or split the file by programme.")
    preface = "\n".join(pre[0]) if pre and len(named) == 1 and segs and segs[0][0] is None else ""
    for h, ls in named[:MAX_PROGRAMMES * 3]:
        body = "\n".join(ls)
        if preface and len(named) == 1:
            body = preface + "\n" + body
        key = (h["degree"].lower(), h["field"].lower(), h["specialisation"].lower())
        if key in seen:                       # the same programme named twice: merge its text
            seen[key]["_text"] += "\n" + body
            seen[key]["_lines"] += ls
            continue
        rec = {"h": h, "_text": body, "_lines": list(ls)}
        seen[key] = rec
        out.append(rec)
    if len(out) > MAX_PROGRAMMES:
        warnings.append(f"Only the first {MAX_PROGRAMMES} programmes are kept.")
        out = out[:MAX_PROGRAMMES]
    progs = []
    for rec in out:
        progs.append(_build_programme(rec, filename))
    # headings with no content at all are table-of-contents lines; drop them when others have content
    if len(progs) > 1:
        rich = [p for p in progs if p["skills"] or p["courses"]]
        if rich and len(rich) < len(progs):
            dropped = len(progs) - len(rich)
            progs = rich
            warnings.append(f"{dropped} programme heading(s) with no courses or skills (likely a contents list) were left out.")
    if not any(p["skills"] for p in progs):
        warnings.append("No skills from our vocabulary were found. The file may list course titles only; add the "
                        "skills each course teaches, or pick a programme from the catalogue.")
    return {"document": dict(info or {}, filename=filename), "programmes": progs, "warnings": warnings,
            "method": "Headings, course rows and skills are read by pattern matching and the same skill dictionary the postings "
                      "use. No AI model and no image reading. Review before use: a heading can be missed and a course "
                      "title can contain a skill word without teaching it."}


def _guess_title(lines: list) -> str:
    for ln in lines[:25]:
        s = ln.strip()
        if 6 <= len(s) <= 90 and re.search(r"[A-Za-z]{4}", s) and not _NOT_COURSE.search(s):
            return s
    return ""


def _build_programme(rec: dict, filename: str) -> dict:
    h, lines, text = rec["h"], rec["_lines"], rec["_text"]
    courses, sem, in_ctx, seen = [], None, False, set()
    for ln in lines:
        sm = _semester(ln)
        if sm:
            sem, in_ctx = sm, True
            continue
        if _COURSE_CTX.search(ln) and len(ln) < 60 and not _CODE_ROW.match(ln.strip()):
            in_ctx = True
        c = _course_from(ln, in_ctx)
        if c:
            k = (c["code"], c["title"].lower())
            if k in seen:
                continue
            seen.add(k)
            c["semester"] = sem
            courses.append(c)
            if len(courses) >= MAX_COURSES:
                break
    skills, topics = tag_skills(text, courses)
    joiner = " of " if h.get("of_form") else " "
    name_for_match = (h["degree"] + joiner + h["field"]).strip() if h["field"] else h["degree"]
    if h["specialisation"]:
        name_for_match += " (" + h["specialisation"] + ")"
    # match on the field first: a specialisation in brackets must not outvote the programme itself
    matches = (h["field"] and catalogue.best_match(h["field"], h["level"] or "")) or         catalogue.best_match(" ".join(x for x in (h["field"], h["specialisation"]) if x) or name_for_match, h["level"] or "")
    have = {s["skill"] for s in skills}
    sugg = []
    if matches:
        p = catalogue.get(matches[0]["id"])
        if p:
            sugg = [k for k in catalogue.skills_of(p, h["specialisation"]) if k not in have][:30]
    name = (name_for_match or h["title"]).strip()
    return {
        "key": _slug(name), "name": name, "degree": h["degree"], "level": h["level"], "field": h["field"],
        "specialisation": h["specialisation"], "years": h["years"], "integrated": h["integrated"],
        "courses": courses, "course_count": len(courses),
        "semesters": sorted({c["semester"] for c in courses if c["semester"]}),
        "credits_total": round(sum(c["credits"] or 0 for c in courses), 1) or None,
        "skills": skills, "topics": topics, "concepts": _concepts(skills, text),
        "match": matches,
        "functions": (catalogue.get(matches[0]["id"]) or {}).get("functions", []) if matches else [],
        "suggested_skills": sugg, "text_chars": len(text),
        "source": "document",
    }

"""The jobs a person has had: read from a résumé, edited by them, and used to order their feed (#49, #77).

One entry is {title, employer, start, end, category}. `start` and `end` are "YYYY-MM", or "YYYY" when that is all they said ("" end = still there).
`category` is always worked out here from the title, never taken from a client. Nothing is invented: an
employer or a date the résumé does not state stays blank, and a dated line with no job title is dropped.

The history only orders roles inside what the person already asked for. It never admits or removes one.
"""
from __future__ import annotations

import datetime
import os
import re

import taxonomy
from role_identity import norm_company

MAX_ROLES = 20
# Together no more than one matched skill (8) and less than one step of field depth (12).
CATEGORY_POINTS, EMPLOYER_POINTS = 6, 2
ENABLED = os.environ.get("WORK_HISTORY_SCORING", "true").strip().lower() not in ("0", "false", "no", "off")   # the history is kept either way
FULL_MONTHS = 12          # a year in a field earns all of CATEGORY_POINTS; a summer earns half

_YM = re.compile(r"^(19|20)\d{2}(-(0[1-9]|1[0-2]))?$")
_SPLIT = re.compile(r"\s*[|•·–—]\s*|\s+-\s+|\t+|\s{3,}|\s+@\s+|\s+at\s+(?=[A-Z0-9])|,\s+")
# Section headings that end a list of jobs, and the lines under them that carry dates but are not jobs.
_NOT_WORK = re.compile(r"^\W*(?:education|academic|projects?|personal projects|certifications?|licen[cs]es|awards?|honou?rs|publications?|"
                       r"volunteer\w*|extra[- ]?curricular|languages?|interests|courses?|coursework|achievements?|positions? of responsibility)\b"
                       r"[^.]{0,30}$", re.I)
_WORK = re.compile(r"^\W*(?:(?:work|professional|relevant|industry)\s+)?(?:experience|employment|work history|career history|internships?)\b[^.]{0,30}$", re.I)
_BULLET = re.compile(r"^\s*(?:[-*•▪◦‣●–]|\d+[.)])\s")
_PLACE_TAIL = re.compile(r"^(?:remote|hybrid|on-?site|full[- ]?time|part[- ]?time|contract|internship|freelance)$", re.I)


_PLACES = {c.lower() for cs in taxonomy.CITIES_BY_COUNTRY.values() for c in cs} | {
    n.lower() for n in taxonomy.COUNTRY_NAME.values()} | {"usa", "uk", "uae", "u.s.", "u.k.", "us"}
# Nouns that name a job in a title but are as often part of an employer's name ("Tech Mahindra", "Baker Hughes").
_NOUNS = (taxonomy._ROLE_NOUNS - {"tech", "baker", "host", "rep", "anchor", "barber"}) | {
    "intern", "trainee", "apprentice", "lead", "head", "founder", "cofounder", "president", "principal", "chief", "owner", "trader",
    "banker", "volunteer", "cto", "ceo", "cfo", "coo", "vp", "sde", "sdet", "swe", "fellow", "tutor", "instructor", "scholar"}
_LEVELS = {"i", "ii", "iii", "iv", "v", "senior", "sr", "junior", "jr", "staff", "principal", "lead", "vice", "deputy", "general",
           "assistant", "associate", "head", "chief", "global", "regional"}


def _words(s: str) -> list[str]:
    return re.findall(r"[a-zà-ÿ]+", s.lower())


def _names_a_job(s: str) -> bool:
    return any(t in _NOUNS for t in _words(s))


def _ends_as_a_job(s: str) -> bool:
    """The last word that is not a level names a job: "Software Engineer II", not "Partner Group Holdings"."""
    w = [t for t in _words(re.sub(r"\(.*?\)", " ", s)) if t not in {"i", "ii", "iii", "iv", "v", "l"}]
    return bool(w) and w[-1] in _NOUNS


def _ym(index: int) -> str:
    return f"{index // 12}-{index % 12 + 1:02d}"


def _is_place(s: str) -> bool:
    low = s.strip().lower()
    return bool(_PLACE_TAIL.match(low)) or low in _PLACES


_STATE_TAIL = re.compile(r"(?:^|(?<=[|•·–—\t])|(?<=\s{2})|(?<=\)\s))\s*[A-Z][A-Za-z .'-]{2,30},\s+[A-Z]{2}\b\.?\s*$")


def _pieces(line: str) -> list[str]:
    bare_line = line.rstrip()
    cut = _STATE_TAIL.sub("", bare_line)      # "  Mountain View, CA" at the end of a line is a place
    parts = re.split(f"({_SPLIT.pattern})", cut if cut.strip() else bare_line)
    out, sep = [], ""
    for i, part in enumerate(parts):
        if i % 2:
            sep = part or ""
            continue
        bare = part.strip(" \t:;,[]")
        if not bare:
            continue
        # "Manager, Product Marketing": a bare level before a comma is half a title, not a whole one.
        if out and sep.strip() == "," and all(w in taxonomy._GENERIC_ROLES | _LEVELS | {"president", "of"} for w in _words(out[-1])) \
                and taxonomy.classify_category(bare, ""):
            out[-1] += ", " + bare
        elif sep.strip() in ("@", "at"):
            out.append("@" + bare)            # the one separator that says what follows is the employer
        else:
            out.append(bare)
    return out


def _could_employ(p: str) -> bool:
    """Reads like a name: short, mostly capitalised, not a job and not a sentence."""
    w = [x for x in p.split() if x.lower() not in {"of", "and", "the", "for", "&", "de", "in"}]
    return (0 < len(w) <= 7 and len(p) > 2 and not p.endswith(".") and not _ends_as_a_job(p)
            and sum(x[0].isupper() or x[0].isdigit() for x in w) * 2 > len(w))


def _title_and_employer(lines: list[str]) -> tuple[str, str]:
    """`lines`: the dated line, then its neighbours, nearest first. The title is the piece that names a job. The
    employer is beside it on the same line, or else the nearest line that reads like a name."""
    rows = [[p for p in _pieces(ln) if 2 <= len(p) <= 90 and not _is_place(p.lstrip("@"))] for ln in lines]
    jobs = [(r, i) for r, row in enumerate(rows) for i, p in enumerate(row)
            if p[0] != "@" and len(p.split()) <= 9 and _names_a_job(p) and not p.endswith(".")]
    if not jobs:
        return "", ""
    r, i = next((at for at in jobs if _ends_as_a_job(rows[at[0]][at[1]])), jobs[0])
    title, row = rows[r][i], rows[r]
    named = next((p[1:] for p in row[i + 1:] if p[0] == "@"), "")
    beside = row[i + 1:i + 2] + row[max(0, i - 1):i]
    others = [x[0] for k, x in enumerate(rows) if k != r and x]
    return title, named or next((p for p in beside + others if _could_employ(p)), "")


def parse(text: str) -> list[dict]:
    """The dated jobs in a résumé's text, newest first."""
    from resume_parser import _SPAN_RE, dated_span_hits
    text = text or ""
    lines, starts, at = text.split("\n"), [], 0
    section, in_section = "", []
    for ln in lines:
        starts.append(at)
        at += len(ln) + 1
        if _WORK.match(ln) and not _SPAN_RE.search(ln):
            section = "work"
        elif _NOT_WORK.match(ln) and not _SPAN_RE.search(ln):
            section = "other"
        in_section.append(section)
    out, seen = [], set()
    for pos, start, end, open_ended in dated_span_hits(text)[0]:
        n = max(i for i, s in enumerate(starts) if s <= pos)
        if in_section[n] == "other":
            continue
        here = re.sub(r"\(\s*[,-]?\s*\)", " ", _SPAN_RE.sub(" ", lines[n]))

        # Title and employer sit on the dated line, or on the lines just over it, or under it. A line with its
        # own dates, a heading or a bullet belongs to another job, and ends the search in that direction.
        def near(step, most):
            got = []
            for i in range(n + step, n + step * 4, step):
                if not 0 <= i < len(lines) or len(got) == most:
                    break
                x = lines[i]
                if not x.strip():
                    if got:
                        break
                    continue
                if _SPAN_RE.search(x) or _WORK.match(x) or _NOT_WORK.match(x) or _BULLET.match(x):
                    break
                got.append(x)
            return got
        above = near(-1, 2)
        title, employer = _title_and_employer([here] + above[:1] + near(1, 1) + above[1:])
        if not title:
            continue
        said = _SPAN_RE.match(text, pos)
        row = {"title": title, "employer": employer,
               "start": _ym(start)[:7 if said["sm"] or said["sn"] else 4],
               "end": "" if open_ended else _ym(end)[:7 if said["em"] or said["en"] else 4]}
        key = (title.lower(), employer.lower(), row["start"])
        if key not in seen:
            seen.add(key)
            out.append(row)
    return clean(out)


def clean(rows) -> list[dict]:
    """Rows from a client or the parser, made safe to store: known keys, short text, real months, newest first."""
    out = []
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict):
            continue
        title = re.sub(r"\s+", " ", str(r.get("title") or "")).strip()[:120]
        if not title:
            continue
        start, end = (v if _YM.match(v) else "" for v in (str(r.get(k) or "") for k in ("start", "end")))
        n = min(len(start), len(end))
        if end[:n] < start[:n]:
            start, end = end, start
        out.append({"title": title, "employer": re.sub(r"\s+", " ", str(r.get("employer") or "")).strip()[:120],
                    "start": start, "end": end, "category": taxonomy.classify_category(title, "") or ""})
    out.sort(key=lambda r: (r["end"] or "9999", r["start"]), reverse=True)
    return out[:MAX_ROLES]


def _months(r: dict) -> int:
    if not r.get("start"):
        return 0
    today = datetime.date.today()
    a, b = ((int(v[:4]) * 12 + int(v[5:7] or 6)) if v else today.year * 12 + today.month for v in (r["start"], r.get("end") or ""))
    return max(0, b - a) + 1


def field_points(rows) -> dict[str, int]:
    """{category path: points} for every field the person has worked in, by months spent there. A role with no
    dates counts as the least: it happened, and nothing says for how long. "engineering" alone says too little
    about the work to lift every kind of engineering, so a top-level category earns nothing."""
    if not ENABLED:
        return {}
    months: dict[str, int] = {}
    for r in rows if isinstance(rows, list) else []:
        cat = r.get("category") if isinstance(r, dict) else ""
        if isinstance(cat, str) and "/" in cat:
            months[cat] = months.get(cat, 0) + _months(r)
    out = {c: CATEGORY_POINTS if m >= FULL_MONTHS else CATEGORY_POINTS // 2 for c, m in months.items()}
    # Work next to it counts half: a security architect's years count for the rest of security, an intensive care nurse's for nursing.
    for c, p in list(out.items()):
        near = "/".join(c.split("/")[:2])
        out[near] = max(out.get(near, 0), p // 2)
    return out


def employers(rows) -> set[str]:
    """The employers in the history, as the index spells them (role_identity.norm_company)."""
    return set() if not ENABLED else {n for r in (rows if isinstance(rows, list) else []) if isinstance(r, dict) and r.get("employer")
            for n in (norm_company(str(r["employer"])),) if n}


def points(rows, category: str, company: str) -> int:
    """What the history adds to one role, 0 to CATEGORY_POINTS + EMPLOYER_POINTS."""
    if not rows:
        return 0
    got = max((p for c, p in field_points(rows).items() if category == c or (category or "").startswith(c + "/")), default=0)
    # A past employer alone is no reason: someone who left it does not want its sales jobs for having written its software.
    return got + (EMPLOYER_POINTS if got and company and norm_company(company) in employers(rows) else 0)


def worked_here(rows, category: str, company: str) -> dict | None:
    """Why a card was lifted, repeating only what the history says: {"at": employer} or {"as": title}."""
    rows = [r for r in (rows if isinstance(rows, list) and ENABLED else []) if isinstance(r, dict)]
    if not points(rows, category, company):             # not lifted, so there is nothing to explain
        return None
    here = norm_company(company) if company else ""
    for r in rows:
        if here and r.get("employer") and norm_company(str(r["employer"])) == here:
            return {"at": r["employer"]}
    depth = len((category or "").split("/"))
    for n in range(depth, 1, -1):                       # the closest work they have done: the same job before the one next to it
        near = "/".join(category.split("/")[:n])
        for r in rows:
            cat = r.get("category") or ""
            if "/" in cat and (cat == near or (n == 2 and cat.startswith(near + "/"))):
                return {"as": r["title"]}
    return None

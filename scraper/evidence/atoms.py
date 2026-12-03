"""Layer 2: evidence atoms.

Each mention the reader finds becomes an atom: (field, value, polarity/modality, zone, span,
rule). Phase 0 covers the three fields whose misreading removes a role from someone who may
apply to it, measured on the production tagger (docs/evidencerank.md, "Probes"):

  education   "a bachelor's degree is not required" was stored as requires-bachelors, a
              stated requirement that hid the role from everyone without a degree.
  years       "3-5 years preferred" was stored as a 3-year minimum.
  entry_open  "new grads are encouraged to apply" was ignored, so the years above removed
              the role from every new grad.

The summaries (`education_policy`, `years_policy`, `entry_open`) are what reconcile.py acts on;
the atoms themselves are kept as the trace stored beside the description.
"""
import re
from dataclasses import dataclass, field, asdict

from . import cues, zones as Z

_EDU_LEVELS = [
    ("phd", r"ph\.?\s?d\.?|doctorate|doctoral\s+degree|dphil"),
    ("masters", r"master(?:'|’)?s(?:\s+degree)?|m\.?\s?s\.?c?\b|m\.?\s?tech|m\.?\s?eng|mba|m\.?\s?a\.?\b(?=\s+(?:in|degree))"),
    ("bachelors", r"bachelor(?:'|’)?s(?:\s+degree)?|b\.?\s?s\.?c?\b|b\.?\s?a\.?\b(?=\s+(?:in|degree))|b\.?\s?tech|b\.?\s?e\.?\b(?=\s+(?:in|degree))"
                  r"|undergraduate\s+degree|4[\s-]year\s+degree|four[\s-]year\s+degree|graduate\s+degree"),
    ("diploma", r"associate(?:'|’)?s\s+degree|diploma|hnd|certificate\s+iv"),
    ("high_school", r"high\s+school(?:\s+diploma)?|ged|secondary\s+school|12th\s+(?:pass|grade)"),
    # A degree with no level ("degree not required", "college degree preferred").
    ("degree", r"(?:college|university|tertiary|academic|formal)\s+degree|degree"),
]
_EDU_RE = re.compile("|".join(f"(?P<{k}>\\b(?:{p}))" for k, p in _EDU_LEVELS), re.I)
_EDU_RANK = {"high_school": 0, "diploma": 1, "degree": 2, "bachelors": 2, "masters": 3, "phd": 4}

_NUM = r"(?:\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten)"
_YEARS_RE = re.compile(
    rf"\b(?P<lo>{_NUM})\s*(?:\+|plus)?\s*(?:(?:-|–|to)\s*(?P<hi>{_NUM})\s*)?(?:\+\s*)?"
    r"(?:years?|yrs?)(?:\s+of)?(?P<ctx>[^.;\n]{0,60})", re.I)
_YEARS_CTX_RE = re.compile(r"experience|exp\b|working|industry|professional|background|in\s+(?:a|an|the)\s", re.I)

_ENTRY_OPEN_RE = re.compile(
    r"\b(?:(?:new|recent|fresh)\s+(?:college\s+)?grad(?:uate)?s?|graduates|freshers|entry[\s-]level\s+candidates|"
    r"career\s+(?:changers|starters)|students\s+(?:and|or)\s+(?:new|recent)\s+grad(?:uate)?s)"
    r"[^.;\n]{0,40}?\b(?:(?:are|is)\s+)?(?:(?:also|very|more\s+than)\s+)?(?:welcome[ds]?|encouraged|"
    r"invited|eligible|considered|can\s+apply|may\s+apply|should\s+apply|are\s+fine)\b"
    r"|\bno\s+(?:prior\s+|previous\s+|professional\s+|work\s+)?experience\s+(?:is\s+)?(?:required|necessary|needed)\b"
    r"|\bopen\s+to\s+(?:new|recent)\s+grad(?:uate)?s\b|\bfreshers\s+(?:welcome|can\s+apply|may\s+apply)\b",
    re.I)
_ENTRY_CLOSED_RE = re.compile(
    r"\b(?:not\s+(?:an?\s+)?entry[\s-]level|not\s+(?:suitable|open)\s+(?:for|to)\s+(?:new|recent)\s+grad"
    r"|no\s+(?:new|recent)\s+grad(?:uate)?s|(?:new|recent)\s+grad(?:uate)?s\s+(?:will\s+)?not\s+be\s+considered)\b",
    re.I)

_WORDNUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
            "eight": 8, "nine": 9, "ten": 10}


def _num(s):
    if s is None:
        return None
    s = s.lower()
    return _WORDNUM.get(s) if s in _WORDNUM else int(s)


@dataclass
class Atom:
    field: str
    value: str
    modality: str          # cues.NEGATED / SOFT / HARD / PLAIN, already zone-adjusted
    zone: str
    span: tuple
    rule: str

    def as_list(self):
        return [self.field, self.value, self.modality, self.zone, list(self.span), self.rule]


@dataclass
class Evidence:
    atoms: list = field(default_factory=list)
    education_policy: str = "none"   # none | hard | soft | negated
    education_level: str = ""        # the lowest level stated as a requirement
    years_policy: str = "none"       # none | hard | soft
    years_min: int | None = None
    entry_open: bool | None = None   # True: says entry candidates may apply; False: says they may not

    def trace(self) -> dict:
        d = asdict(self)
        d["atoms"] = [a.as_list() for a in self.atoms]
        return d


def _effective(modality: str, zone: str) -> str:
    """Zone-adjusted modality: a plain mention under 'Nice to have' is a preference."""
    if modality == cues.PLAIN:
        if zone == Z.PREFERRED:
            return cues.SOFT
        if zone == Z.REQUIREMENTS:
            return cues.HARD
    if zone == Z.PREFERRED and modality == cues.HARD:
        return cues.SOFT
    return modality


def extract(title: str, description: str) -> Evidence:
    """All Phase-0 atoms of a posting. Pure function of its text."""
    ev = Evidence()
    text = description or ""
    if not text.strip():
        return ev
    zs = Z.segment(text)

    # --- education --------------------------------------------------------------
    edu = []
    for m in _EDU_RE.finditer(text):
        level = next(k for k, v in m.groupdict().items() if v)
        zone = Z.zone_at(zs, m.start(), text)
        if zone in Z.SILENT_ZONES:
            continue
        mod = _effective(cues.modality(text, m.start(), m.end()), zone)
        a = Atom("education", level, mod, zone, (m.start(), m.end()), f"edu.{level}")
        ev.atoms.append(a)
        edu.append(a)
    if edu:
        neg = [a for a in edu if a.modality == cues.NEGATED]
        req = [a for a in edu if a.modality in (cues.HARD, cues.PLAIN)]
        soft = [a for a in edu if a.modality == cues.SOFT]
        # "Degree not required" anywhere outweighs a stray "bachelor's" in a list of
        # preferred backgrounds, but not an explicit hard requirement elsewhere ("must
        # hold a bachelor's; a master's is not required" is still a bachelor's gate).
        if req and not any(a.modality == cues.HARD for a in req) and neg:
            ev.education_policy = "negated"
        elif req:
            ev.education_policy = "hard"
            ev.education_level = min((a.value for a in req), key=lambda v: _EDU_RANK[v])
        elif soft:
            ev.education_policy = "soft"
        elif neg:
            ev.education_policy = "negated"

    # --- years ------------------------------------------------------------------
    yrs = []
    for m in _YEARS_RE.finditer(text):
        if not _YEARS_CTX_RE.search(m.group("ctx") or "") and not _YEARS_CTX_RE.search(
                text[max(0, m.start() - 40):m.start()]):
            continue
        zone = Z.zone_at(zs, m.start(), text)
        if zone in Z.SILENT_ZONES:
            continue
        lo = _num(m.group("lo"))
        if lo is None or lo > 30:
            continue
        # The span is the number and its unit; the trailing context is only there to prove
        # it is about experience and must not swallow the cue that follows ("3-5 yrs exp
        # preferred but ...": "preferred" is after the span, inside the clause).
        end = m.start("ctx")
        mod = _effective(cues.modality(text, m.start(), end), zone)
        a = Atom("years", str(lo), mod, zone, (m.start(), end), "years.range")
        ev.atoms.append(a)
        yrs.append(a)
    if yrs:
        hard = [a for a in yrs if a.modality in (cues.HARD, cues.PLAIN)]
        if hard:
            ev.years_policy = "hard"
            ev.years_min = min(int(a.value) for a in hard)
        elif any(a.modality == cues.SOFT for a in yrs):
            ev.years_policy = "soft"
            ev.years_min = min(int(a.value) for a in yrs if a.modality == cues.SOFT)

    # --- entry-open / entry-closed ---------------------------------------------
    for rx, stated in ((_ENTRY_CLOSED_RE, False), (_ENTRY_OPEN_RE, True)):
        for m in rx.finditer(text):
            val = stated
            zone = Z.zone_at(zs, m.start(), text)
            if zone in Z.SILENT_ZONES:
                continue
            if val and re.search(r"\b(?:not|never)\b|n(?:'|\u2019)t\b", m.group(0), re.I):
                val = False        # "recent graduates are not eligible"
            ev.atoms.append(Atom("entry_open", str(val).lower(), cues.HARD, zone,
                                 (m.start(), m.end()), f"entry.{'open' if val else 'closed'}"))
            if ev.entry_open is None or val is False:
                ev.entry_open = val
    return ev

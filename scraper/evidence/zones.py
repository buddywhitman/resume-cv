"""Layer 1: split a posting into zones.

Most tagging errors this codebase has patched one at a time (benefit sentences filing servers
under dentistry, a legal footer filing a chef under law, "partner with marketing" filing a
backend engineer under marketing) have one cause: every sentence was read as equally about the
job. A posting has a structure and employers write it the same way everywhere: what you will
do, what you need, what would be nice, what we offer, who we are, the legal notice.

Headings are found in two shapes, because descriptions reach us both ways:
  * on their own line ("Requirements", "What you'll bring:") when the text kept its blocks;
  * inline, followed by a colon ("... team. Nice to have: Kubernetes ...") when a scraper
    collapsed the whitespace.

A zone runs from its heading to the next heading. Text before the first heading is GENERAL.
Legal/EEO sentences are recognised wherever they are, since they rarely carry a heading.
"""
import re
from dataclasses import dataclass

GENERAL = "general"
RESPONSIBILITIES = "responsibilities"
REQUIREMENTS = "requirements"
PREFERRED = "preferred"
BENEFITS = "benefits"
COMPANY = "company"
LEGAL = "legal"

# Zones whose text says nothing about who may apply. Atoms found there are ignored.
SILENT_ZONES = frozenset({BENEFITS, COMPANY, LEGAL})

_HEADINGS = [
    (PREFERRED, r"preferred\s+(?:qualifications|skills|experience|requirements)|nice[\s-]+to[\s-]+haves?"
                r"|bonus(?:\s+points)?|pluses|good\s+to\s+have|desired\s+(?:skills|qualifications)"
                r"|desirable(?:\s+skills)?|it(?:'|’)?s\s+a\s+plus\s+if|extra\s+credit|wünschenswert"
                r"|von\s+vorteil|souhaité|deseable"),
    (REQUIREMENTS, r"(?:minimum|basic|required|key|essential)?\s*(?:qualifications|requirements)"
                   r"|what\s+you(?:'|’)?ll\s+(?:need|bring)|what\s+we(?:'|’)?re\s+looking\s+for"
                   r"|who\s+you\s+are|you\s+(?:have|bring|should\s+have)|must[\s-]+haves?"
                   r"|skills\s+(?:and|&)\s+(?:experience|qualifications)|experience\s+required"
                   r"|your\s+profile|about\s+you|ihr\s+profil|dein\s+profil|anforderungen"
                   r"|requisitos|profil\s+recherché|votre\s+profil|qualifications\s+requises"),
    (RESPONSIBILITIES, r"(?:key\s+)?responsibilities|what\s+you(?:'|’)?ll\s+do|the\s+role|your\s+role"
                       r"|role\s+overview|your\s+impact|duties|day[\s-]+to[\s-]+day|ihre\s+aufgaben"
                       r"|deine\s+aufgaben|missions?|responsabilidades|vos\s+missions"),
    (BENEFITS, r"(?:our\s+)?benefits|perks(?:\s+(?:and|&)\s+benefits)?|what\s+we\s+offer|why\s+join\s+us"
               r"|compensation\s+(?:and|&)\s+benefits|wir\s+bieten|was\s+wir\s+bieten|beneficios"
               r"|avantages|total\s+rewards"),
    (COMPANY, r"about\s+(?:us|the\s+company|the\s+team|[A-Z][\w&.\-]*(?:\s+[A-Z][\w&.\-]*){0,3})"
              r"|who\s+we\s+are|our\s+(?:mission|story|company)|company\s+overview|über\s+uns"
              r"|qui\s+sommes[\s-]nous|sobre\s+nosotros"),
    (LEGAL, r"equal\s+(?:employment\s+)?opportunity(?:\s+employer)?|eeo(?:\s+statement)?"
            r"|(?:reasonable\s+)?accommodations?|privacy\s+(?:notice|policy)|e[\s-]?verify"
            r"|diversity(?:,|\s+and|\s+&)?\s+(?:equity|inclusion)[^.\n]{0,30}"),
]
_HEAD_ALT = "|".join(f"(?P<{z}_{i}>{p})" for i, (z, p) in enumerate(_HEADINGS))
# A heading line: short, nothing but the heading words (and maybe a trailing colon).
_LINE_HEAD_RE = re.compile(rf"^\s*(?:#+\s*|[*•\-]\s*)?(?:{_HEAD_ALT})\s*:?\s*$", re.I)
# An inline heading: the heading words, then a colon, at the start of the text or after a
# sentence end. The colon is what separates "Requirements: 5 years" from "requirements of
# our customers".
_INLINE_HEAD_RE = re.compile(rf"(?:^|(?<=[.!?:;\n])\s*|\s{{2,}})(?:{_HEAD_ALT})\s*:", re.I)

_LEGAL_SENTENCE_RE = re.compile(
    r"\b(equal\s+opportunity|without\s+regard\s+to\s+(?:race|age|sex)|protected\s+veteran|"
    r"e[\s-]?verify|reasonable\s+accommodation|national\s+origin|sexual\s+orientation|"
    r"gender\s+identity|pay\s+transparency\s+(?:act|law|notice)|fair\s+chance)\b", re.I)


@dataclass(frozen=True)
class Zone:
    name: str
    start: int
    end: int


def _zone_of(m: re.Match) -> str:
    for key, val in m.groupdict().items():
        if val is not None:
            return key.rsplit("_", 1)[0]
    return GENERAL


def segment(text: str) -> list[Zone]:
    """Zones covering the whole text, in order. Never empty for non-empty text."""
    if not text:
        return []
    marks: list[tuple[int, int, str]] = []      # (heading start, body start, zone)
    pos = 0
    for line in text.splitlines(keepends=True):
        m = _LINE_HEAD_RE.match(line)
        if m and len(line.strip()) <= 70:
            marks.append((pos, pos + len(line), _zone_of(m)))
        pos += len(line)
    for m in _INLINE_HEAD_RE.finditer(text):
        if not any(a <= m.start() < b for a, b, _ in marks):
            marks.append((m.start(), m.end(), _zone_of(m)))
    marks.sort()
    zones: list[Zone] = []
    cur_start, cur_name = 0, GENERAL
    for h_start, body_start, name in marks:
        if h_start > cur_start:
            zones.append(Zone(cur_name, cur_start, h_start))
        cur_start, cur_name = body_start, name
    zones.append(Zone(cur_name, cur_start, len(text)))
    return [z for z in zones if z.end > z.start] or [Zone(GENERAL, 0, len(text))]


def zone_at(zones: list[Zone], offset: int, text: str = "") -> str:
    """The zone an offset falls in. A legal/EEO sentence is LEGAL wherever it sits."""
    name = GENERAL
    for z in zones:
        if z.start <= offset < z.end:
            name = z.name
            break
    if text and name not in SILENT_ZONES:
        s = max(text.rfind(".", 0, offset), text.rfind("\n", 0, offset)) + 1
        e = len(text)
        for ch in ".\n":
            i = text.find(ch, offset)
            if i != -1:
                e = min(e, i)
        if _LEGAL_SENTENCE_RE.search(text[s:e]):
            return LEGAL
    return name

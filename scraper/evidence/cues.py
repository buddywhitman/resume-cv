"""Layer 2: negation and modality, one mechanism for every field.

A NegEx-style cue-and-scope reader (Chapman et al. 2001, the standard deterministic method for
clinical text). For a matched mention, the clause around it is searched for cues:

  NEGATED   the employer says the thing is NOT needed ("a degree is not required",
            "no experience necessary", "we are unable to sponsor").
  SOFT      the employer would like it but it does not gate ("preferred", "a plus",
            "or equivalent experience", "nice to have", "ideally").
  HARD      stated as a requirement ("must", "required", "minimum", "at least").
  PLAIN     stated with no cue. Treated as a requirement in a requirements zone, as a
            preference in a preferred zone, and as a plain statement elsewhere.

Scope ends at a clause boundary (sentence end, semicolon, bullet, newline) and at a
contrastive conjunction ("but", "however", "although"), so in "3-5 years preferred but new
grads are encouraged" the "preferred" binds to the years and not to the new grads.
"""
import re

NEGATED, SOFT, HARD, PLAIN = "negated", "soft", "hard", "plain"

_BOUNDARY_RE = re.compile(r"[.;!?\n•|]|\s[-–—]\s|\b(?:but|however|although|though|whereas|while)\b",
                          re.I)

# Cues before the mention (within the clause).
_NEG_PRE = re.compile(
    r"\b(?:no|not|without|never|neither|nor|unable\s+to|cannot|can(?:'|’)?t|won(?:'|’)?t|"
    r"will\s+not|do(?:es)?\s+not|don(?:'|’)?t|doesn(?:'|’)?t|isn(?:'|’)?t|is\s+not|"
    r"aren(?:'|’)?t|are\s+not|no\s+need\s+for|regardless\s+of|kein(?:e|en)?|sans|sin)\b", re.I)
_SOFT_PRE = re.compile(
    r"\b(?:preferably|ideally|nice\s+to\s+have|bonus|a\s+plus|preferred|desirable|would\s+be\s+nice|"
    r"we(?:'|’)?d\s+love|it(?:'|’)?s\s+a\s+plus\s+if|optionally|helpful|idealmente|idéalement)\b", re.I)
_HARD_PRE = re.compile(
    r"\b(?:must|required|requires?|requirement|minimum(?:\s+of)?|at\s+least|mandatory|essential|"
    r"need\s+to\s+have|you\s+(?:will\s+)?need|only\s+candidates|zwingend|obligatoire|imprescindible)\b", re.I)

# Cues after the mention (within the clause).
_NEG_POST = re.compile(
    r"^[^.;\n]{0,40}?\b(?:(?:is|are)\s+)?(?:not\s+(?:required|necessary|needed|mandatory|essential|a\s+requirement)|"
    r"optional|unnecessary|nicht\s+erforderlich|no\s+(?:es\s+)?(?:necesario|requerido)|pas\s+(?:obligatoire|"
    r"nécessaire|requis))\b", re.I)
_SOFT_POST = re.compile(
    r"^[^.;\n]{0,60}?\b(?:preferred|(?:is\s+)?a\s+(?:big\s+)?plus|nice\s+to\s+have|desirable|desired|"
    r"advantageous|an\s+advantage|a\s+bonus|bonus|beneficial|helpful|welcome|"
    r"or\s+equivalent(?:\s+(?:practical|work|professional|relevant))?(?:\s+experience)?|"
    r"or\s+(?:related|relevant|comparable)\s+(?:work\s+)?experience|or\s+similar|"
    r"wünschenswert|von\s+vorteil|deseable|souhaité|un\s+plus|un\s+atout)\b", re.I)
_HARD_POST = re.compile(r"^[^.;\n]{0,40}?\b(?:required|is\s+a\s+must|mandatory|essential|needed)\b", re.I)


def clause(text: str, start: int, end: int) -> tuple[int, int]:
    """[a, b) of the clause holding text[start:end]."""
    a = 0
    for m in _BOUNDARY_RE.finditer(text, 0, start):
        a = m.end()
    m = _BOUNDARY_RE.search(text, end)
    b = m.start() if m else len(text)
    return a, b


def modality(text: str, start: int, end: int) -> str:
    """NEGATED / SOFT / HARD / PLAIN for the mention text[start:end]."""
    a, b = clause(text, start, end)
    before, after = text[a:start], text[end:b]
    # Post-cues first: "a degree is not required" carries its cue after the noun, and a
    # pre-cue "no" there would belong to a different reading ("no degree required").
    if _NEG_POST.search(after):
        return NEGATED
    pre_neg = list(_NEG_PRE.finditer(before))
    # A negation cue directly governs the mention only when it is close: "no degree
    # required", "without a degree", "does not require a degree". A "not" twenty words
    # earlier in a long clause is somebody else's.
    if pre_neg and len(before) - pre_neg[-1].end() <= 40:
        return NEGATED
    if _SOFT_POST.search(after) or _SOFT_PRE.search(before):
        return SOFT
    if _HARD_POST.search(after) or _HARD_PRE.search(before):
        return HARD
    return PLAIN

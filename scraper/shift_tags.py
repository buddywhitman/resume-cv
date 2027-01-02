"""Which shifts a posting says the work is done on, read from its own words and hours.

`classify_shifts(title, text)` returns a sorted list out of SHIFTS, empty when the posting does not say. Nobody is told
"day" because a role merely says nothing: the filter and the card only repeat what the employer wrote.

- night, evening, day: a named shift ("Night Shift", "2nd shift", "RN - Nights", "US shift" for a role in India) or the
  hours next to a shift or schedule ("Sunday to Thursday, 9:00 PM to 5:30 AM").
- rotating: the pattern changes ("rotational shifts", "24x7 shifts", "rotating day and evening").
- weekend: Saturdays or Sundays are a regular part of it, not "occasionally".
- as_needed: PRN, per diem, zero hours, bank and casual shifts. An engineer's on-call rotation is not this.

What is paid for a shift says nothing about having to work it, so "night shift differential", "shift allowance" and the
like are not read; nor is anything the posting rules out ("no nights", "weekends off")."""
import re

SHIFTS = ("day", "evening", "night", "rotating", "weekend", "as_needed")
LABELS = {"day": "Day", "evening": "Evening", "night": "Night", "rotating": "Rotating", "weekend": "Weekend",
          "as_needed": "As needed (PRN)"}
BITS = {s: 1 << i for i, s in enumerate(SHIFTS)}

# After a shift's name: money for it, or a team of it, and not the shift of this role.
_PAID = r"(?!\s*(?:shifts?\s*)?(?:differentials?|premiums?|allowances?|diff\b|bonus\w*|pay\b|rates?\b|incentives?|uplift|supplement))"
_NAMED = {
    "night": r"(?:nights?|over[- ]?nights?|graveyard|third|3rd|nocturnal|noc|us|u\.s\.|est|pst|cst|north america\w*|american)",
    "evening": r"(?:(?:late |early )?evenings?|second|2nd|afternoons?|swing|twilight|late|pm|uk|u\.k\.|emea|european)",
    "day": r"(?:days?|first|1st|mornings?|early|am|general|daytime|australian?|apac)",
}
_SHIFT_WORD = r"(?:\s*/\s*\w+|\s+time)?[\s-]*(?:shifts?|turn)\b"
_BODY = {k: re.compile(rf"\b{v}{_SHIFT_WORD}{_PAID}", re.I) for k, v in _NAMED.items()}
_BODY["night"] = re.compile(_BODY["night"].pattern + r"|\bnightshifts?\b" + _PAID
                            + r"|\bwork(?:ing)?\s+(?:\w+\s+){0,2}?(?:nights|overnights?)\b(?!\s+(?:out|away|stay|travel|on[- ]call))"
                            r"|\b(?:shifts?|(?:schedule|times|hours)[^.\n]{0,40}\bincluding)\b[^.\n]{0,40}\b(?:nights|overnights?)\b"
                            r"(?!\s*(?:out|away|per|each|stays?|travel|on[- ]call))", re.I)
_BODY["evening"] = re.compile(_BODY["evening"].pattern
                              + r"|\bwork(?:ing)?\s+(?:\w+\s+){0,2}?evenings\b"
                              r"|\b(?:shifts?|(?:schedule|times|hours)[^.\n]{0,40}\bincluding)\b[^.\n]{0,40}\b(?:evenings|afternoons)\b", re.I)
_BODY["day"] = re.compile(_BODY["day"].pattern + r"|\bday ?shifts?\b" + _PAID + r"|\bshifts?\s*:\s*days\b", re.I)
_BODY["rotating"] = re.compile(
    r"\b(?:rotat(?:ing|ional|e|es|ed)|alternating|24\s?[x/*]\s?7|round[- ]the[- ]clock)\s+"
    r"(?:\w+\s+(?:and|/|&)\s+\w+\s+|work(?:ing)?\s+|\d+[- ]?h(?:ou)?rs?\.?\s+)?(?:shifts?|rosters?|rota)\b" + _PAID
    + r"|\bshifts?[- ](?:rotations?|rotates?)\b|\brotat\w+ (?:[\w-]+ ){0,4}shifts\b|\bshifts?\b[^.\n]{0,20}\brotating basis\b", re.I)
# "Various shifts available" says the hours vary and not which they are: kept only when nothing nearer is stated.
_VARIES = re.compile(
    r"\b(?:variable|various|varying|different|any|all)\s+(?:work(?:ing)?\s+)?shifts?\b(?=[^.\n]{0,40}\b(?:available|required|basis|flexib\w+)\b)"
    r"|\b(?:work|flexible|flexibility|willing\w*|comfortable)\b[^.\n]{0,40}\b(?:any|all|various|varying|variable|different|24\s?[x/*]\s?7)\s+(?:work(?:ing)?\s+)?shifts?\b", re.I)
_BODY["weekend"] = re.compile(
    r"\bweekend (?:shifts?|availability|work|rotations?|schedule|days?|coverage)\b" + _PAID
    + r"|\b(?:rotating|alternate|alternating|every(?:[- ]\w+)?)[- ]weekends?\b"
    r"|\b(?:work(?:ing)?|includ\w+|evenings,?|nights,?|available|availability|shifts)\b[^.\n]{0,45}\bweekends\b", re.I)
_BODY["as_needed"] = re.compile(
    r"\b(?:schedule|status|shifts?|position type|employment type|job type|hours|type)\s*[:\-]\s*(?:prn|per[- ]diem|casual|zero[- ]hours?)\b"
    r"|\b(?:prn|per[- ]diem|zero[- ]hours?|bank|casual) (?:position|role|contract|basis|shifts?|status|staff|employee|schedule|nurse)\b", re.I)

# In a title the shift stands on its own: "RN ICU - Nights", "Warehouse Associate (Nights)", "Store/Night Clerk".
_TITLE = {
    "night": re.compile(r"\b(?:nights?|over[- ]?nights?|nightshift|night[- ]?fill|graveyard|night[- ]auditor)\b(?!\s*(?:clubs?|life|sky|vision|market|out|differential))"
                        r"|\b(?:3rd|third)[- ]shift\b|\b(?:us|u\.s\.|est|pst) shift\b|\bnoc\b(?=\s+(?:shift|rn|cna|nurse|caregiver|aide))", re.I),
    "evening": re.compile(r"\b(?:evenings?|twilight|afternoons?)\b(?!\s+(?:tea|standard))|\b(?:2nd|second|swing|late|pm|uk)[- ]shift\b", re.I),
    "day": re.compile(r"\b(?:1st|first|day|days|morning|early|am)[- ]shift\b|\bdayshift\b|[-(,/|]\s*days?\s*(?=$|[-),/|])", re.I),
    "rotating": re.compile(r"\b(?:rotat\w+|variable|24\s?[x/]\s?7|all|any|various)[- ]shifts?\b|\bshift rotation\b", re.I),
    "weekend": re.compile(r"\bweekends?\b(?!\s*(?:off|home|edition|magazine))", re.I),
    "as_needed": re.compile(r"\b(?:prn|per[- ]diem|as[- ]needed|zero[- ]hours?|casual(?! (?:dining|games?|wear|shoes|footwear))|bank (?:staff|nurse|hca|worker|healthcare assistant))\b", re.I),
}
_TITLE_NOT = re.compile(r"\b(?:home|off|no)\s+(?:on |every )?(?:nights?|weekends?)\b|\bday ?care\b|\bday[- ](?:trad|nurser|surg|camp|center|centre|hab|program)\w*|\bopening night\b", re.I)

# Words before (or right after) a mention that take it back.
_NOT_BEFORE = re.compile(r"(?:\b(?:travel\w*|possibility|potential|open house|interviews?)\b[^.;\n]{0,45}|\b(?:no|not|without|never|nor|zero|excluding|except|instead of|rather than)\b[^.;:\n]{0,24}"
                         r"|\b(?:differentials?|premiums?|allowances?|extra|bonus\w*)\b[^.;:\n]{0,30}"
                         r"|\bper hour (?:when|if|for|while)\b[^.;:\n]{0,30}|\b(?:when|if) (?:assigned to|working(?: on)?|on) (?:the |a )?)$", re.I)
_SOMETIMES = re.compile(r"\b(?:occasional(?:ly)?|periodic(?:ally)?|sometimes|may|from time to time|rare(?:ly)?|potential(?:ly)?|some)\b[^.;:\n]{0,60}$", re.I)
_NOT_AFTER = re.compile(r"^\s*(?:are |is )?(?:off\b|free\b|not required|optional)", re.I)

# The posting rules it out somewhere: "no weekends", "weekends off". That beats any stock sentence elsewhere in it.
_RULED_OUT = {"weekend": re.compile(r"\bno (?:\w+,? (?:or )?)?weekends?\b|\bweekends? (?:are )?(?:off|free)\b|\bclosed (?:on )?weekends\b", re.I),
              "night": re.compile(r"\bno (?:\w+,? (?:or )?)?(?:nights?|overnights?)\b", re.I),
              "evening": re.compile(r"\bno (?:\w+,? (?:or )?)?evenings?\b", re.I)}
_MONEY = re.compile(r"\b(?:differentials?|premiums?|allowances?|closed)\b", re.I)

_CLOCK = r"(\d{1,2})(?:[:.]([0-5]\d))?\s*([ap])\.?\s*m\b\.?"
_HOURS_RE = re.compile(_CLOCK + r"(?:\s*(?:ist|est|pst|cst|gmt|et|pt|ct))?\s*(?:-|–|—|to|until|till)\s*" + _CLOCK, re.I)
# "Monday to Friday 7:00 PM start", "9:00PM - until shift is complete": an eight-hour shift from then.
_START_RE = re.compile(_CLOCK + r"\s*(?:start\b|(?:-|–|—)?\s*(?:until|till)\s+(?:the\s+)?(?:shift|complet|work|close))", re.I)
_HOURS_FOR = re.compile(r"\b(?:shifts?|schedules?|working hours|work hours|hours of work|timings?|hours)\b", re.I)
_WEEKDAY = re.compile(r"\b(?:mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?|sun)(?:day)?s?\b", re.I)
_HOURS_NOT = re.compile(r"\b(?:pharmacy|clinic|store|office|opening|business|core|facility|location|department|center|centre|branch|reception|visiting|contact|call us)\s*(?:hours|is open|open)\b|\b(?:interviews?|open house|tours?|in person|walk[- ]?ins?)\b", re.I)


def _clock(hour: str, minute: str, half: str) -> float:
    h = int(hour)
    return h % 12 + (12 if half.lower() == "p" else 0) + int(minute or 0) / 60 if 1 <= h <= 12 else -1


def _kind_of(start: float, length: float) -> str:
    end = start + length
    deep = max(0.0, min(end, 29) - max(start, 24)) + max(0.0, min(end, 5) - start)      # hours between midnight and 5 am
    if deep >= 2:
        return "night"
    if start >= 12 and end >= 20:
        return "evening"
    return "day" if 4 <= start < 12 and end <= 20.5 else ""


def _from_hours(text: str) -> set:
    """Shifts given as clock times near the word shift, schedule or hours: 9:00 PM to 5:30 AM is a night."""
    out = set()
    for rx in (_HOURS_RE, _START_RE):
        for m in rx.finditer(text):
            before = text[max(0, m.start() - 160):m.start()]
            weekdays = rx is _HOURS_RE and _WEEKDAY.search(before[-40:])      # "Sunday to Thursday 9:30PM - 6:00AM" needs no label
            if not (_HOURS_FOR.search(before + m.group(0)) or weekdays) or _HOURS_NOT.search(before[-70:]):
                continue
            start = _clock(*m.group(1, 2, 3))
            length = 8.0
            if rx is _HOURS_RE:
                end = _clock(*m.group(4, 5, 6))
                length = (end - start) % 24 if end >= 0 else 0
            if start < 0 or not 3.5 <= length <= 14:
                continue
            kind = _kind_of(start, length)
            # Office hours are not a shift: "day" needs the posting to speak of a shift or a schedule.
            if kind and (kind != "day" or re.search(r"\b(?:shifts?|schedule)\b", before, re.I)):
                out.add(kind)
    return out


# A text with none of these says nothing about shifts. One pattern for Python and Postgres (retag_jobs.shifts_pass).
ANY_WORD = r"shift|night|weekend|evening|afternoon|twilight|prn|per[- ]diem|casual|zero[- ]hour|roster|rota|[0-9] ?[ap]\.? ?m"
_ANY_RE = re.compile(ANY_WORD, re.I)


def classify_shifts(title: str, text: str = "") -> list:
    title, text = title or "", (text or "")[:20000]
    out = set()
    if not _TITLE_NOT.search(title):
        out |= {k for k, rx in _TITLE.items() if rx.search(title)}
    if text and _ANY_RE.search(text):
        for kind, rx in _BODY.items():
            if kind in out or (kind in _RULED_OUT and _RULED_OUT[kind].search(text)):
                continue
            for m in rx.finditer(text):
                before = text[max(0, m.start() - 70):m.start()]
                if _NOT_BEFORE.search(before) or _NOT_AFTER.search(text[m.end():m.end() + 24]) or _MONEY.search(m.group(0)):
                    continue
                if kind == "weekend" and (_SOMETIMES.search(before) or re.search(r"\b(?:no|occasional\w*|off)\b", m.group(0), re.I)):
                    continue
                if kind != "weekend" and _SOMETIMES.search(before[-30:]):
                    continue
                out.add(kind)
                break
        out |= _from_hours(text)
        if not out & {"day", "evening", "night", "rotating"} and _VARIES.search(text):
            out.add("rotating")
    return [s for s in SHIFTS if s in out]


# What a person can be asked: the hours of the clock. Weekends and PRN come on top of one of these.
CLOCK = ("day", "evening", "night", "rotating")


def wanted(values) -> list:
    """The saved answer to "which shifts can you work?". All four, like none, rules nothing out."""
    got = {str(v).strip().lower() for v in (values or [])} if isinstance(values, (list, tuple, set)) else set()
    keep = [s for s in CLOCK if s in got]
    return [] if len(keep) == len(CLOCK) else keep


def clashes(stated, can) -> bool:
    """The posting states its hours and none of them is one this person can work. Silence never clashes."""
    at, ok = mask(stated) & mask(CLOCK), mask(wanted(can))
    return bool(at and ok and not at & ok)


def mask(values) -> int:
    return sum(BITS[v] for v in set(values or ()) if v in BITS)

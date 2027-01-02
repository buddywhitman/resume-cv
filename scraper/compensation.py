"""Employer-stated pay, parsed out of the posting text.

WHY THIS AND NOT LEVELS.FYI
---------------------------
The ask was "integrate compensation data from levels.fyi ... make sure it's accurate and
reliable". Levels.fyi is the wrong source here, for three separate reasons:

  1. There is no public API, and scraping it is against its terms.
  2. Its data is self-reported and keyed on (company, *internal level*) - "L5", "IC3",
     "SDE II". We do not know a posting's internal level, and the mapping is not
     recoverable from a job title. Anything we produced would be an estimate wearing the
     costume of a salary.
  3. `levels_fyi_benchmark.py` in this repo is NOT levels.fyi data. It is a hand-written
     table of invented ranges labelled "Levels.fyi Benchmarks", complete with a currency
     typo ("S$45k - £75k"). Nothing has ever called it. It is precisely the fabricated
     per-job metadata that was already stripped from the job cards once, and it should not
     come back through a different door.

There is a better source, and we were already throwing it away. Pay-transparency law
(Colorado, NYC, California, Washington, and the EU Pay Transparency Directive) means a
large and growing share of postings state a real range in the posting itself. Measured on
live postings whose description we could fetch, **26.4% state a salary this module will
accept, rising to 43% of US roles**. (The old pattern appeared to hit 36.2%, but a third
of those were false positives - revenue figures, product prices, funding rounds - which
is the difference between coverage and coverage you can print.) That is still an order of
magnitude better than `visa_supported` ever had, and unlike a benchmark it is a fact the
employer published.

WHY A NEW PARSER
----------------
`hierarchical_tagger.SALARY_PATTERN` already finds *a* currency figure and stores it in
`comp_str`, which nothing reads. It also cannot be trusted to display: on the same sample
it returned `'$1.3 '` (from "$1.3 billion in revenue"), `'€0.00 '` (a price in the body),
`'$10k'` for a radiology technologist, and `'$163,000.00 - $224,000.00 L'` with the next
word glued on. The failure is structural - it matches any currency symbol anywhere,
rather than a figure that is *stated as pay*.

So this module anchors on compensation context, returns a structured range, and refuses
anything implausible. The bar is the one this codebase already applies to every other
signal: a number we are not sure of is worse than no number, because a wrong salary is
the single most consequential thing we could put on a card.
"""
import re
from typing import Optional

from compensation_eu import parse_european_compensation

# Words that make a nearby figure a salary rather than a revenue number, a product price
# or a funding round. A match must sit within CONTEXT_WINDOW characters of one of these.
_CONTEXT = (
    "salary", "compensation", "pay range", "base pay", "pay rate", "hourly rate",
    "annual base", "base salary", "total rewards", "remuneration", "ctc", "lpa",
    "per annum", "per year", "per hour", "an hour", "a year", "annually", "hourly",
    "wage", "stipend", "pay band", "salary range", "expected pay", "target pay",
    "starting pay", "starting salary", "compensation range", "pay transparency",
    # Bare "pay" is too loose ("pay attention", "pays dividends"), but these three
    # punctuated/lead-in forms are how a posting introduces a figure directly.
    "pay:", "pay is", "pay of",
)
_CONTEXT_RE = re.compile("|".join(re.escape(c) for c in _CONTEXT), re.I)
CONTEXT_WINDOW = 260
# How close a period word ('annually', 'per hour') must sit to the amount to be
# taken as describing it. See _period_near for the posting that forced this.
PERIOD_MAX_DISTANCE = 30

# Things that look like money and are definitely not pay.
_DISQUALIFY_RE = re.compile(
    r"\b(revenue|valuation|funding|raised|market cap|arr\b|aum\b|billion|"
    r"cost savings|budget of|contract value|in sales|portfolio)\b", re.I)

_CUR = {"$": "USD", "US$": "USD", "usd": "USD", "₹": "INR", "inr": "INR", "rs": "INR",
        "£": "GBP", "gbp": "GBP", "€": "EUR", "eur": "EUR", "c$": "CAD", "cad": "CAD",
        "a$": "AUD", "aud": "AUD", "s$": "SGD", "sgd": "SGD", "us$": "USD", "ca$": "CAD", "au$": "AUD",
        "sg$": "SGD", "hk$": "HKD", "nz$": "NZD", "nt$": "TWD", "mx$": "MXN", "r$": "BRL"}

# 120,000 | 120,000.00 | 120k | 1.2 | 12.5
_NUM = r"\d{1,3}(?:\.\d{3})+(?:,\d{2})?(?!\d)|\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?"

# A range, or a single figure, carrying a currency mark on at least the first number.
#
# The magnitude suffix MUST be \b-terminated. Without it, `l` (lakh) matched the "L" of
# "Location" in "…$163,000.00 - $224,000.00 Location", scaling $224,000 by 100,000 into
# 22.4 billion, which the plausibility check then rejected - so a perfectly well-formed
# US pay range parsed as "no salary stated". That is the same failure the old
# SALARY_PATTERN had (it returned the literal '$163,000.00 - $224,000.00 L'), reproduced
# in the replacement while trying to fix it.
_SUF = r"(?:(?P<%s>k|m|l|lakhs?|cr)\b)?"
# "$" on its own, or with the letters that say whose: R$347.900 is Brazilian and was shown as 347 US dollars an hour.
_SYM = r"(?:\b(?:US|CA|C|AU|A|SG|S|HK|NZ|NT|MX|R))?\$|[₹£]"
# What may stand between the two figures: "$144,000 CAD — ", "$136,552/yr - ", "$20.00 per hour to USD $25.00".
_BETWEEN = (r"(?:\s*(?:USD|CAD|AUD|SGD|MXN|BRL|GBP|INR)\b)?"
            r"(?:\s*(?:/|per\b|an?\b)?\s*(?:yr|year|annum|hr|hour|month|mo|week|wk|day)\b\.?)?"
            r"\s*(?:-|–|—|−|to|up to)\s*(?:(?:USD|CAD|AUD|SGD|MXN|BRL|GBP|INR)\s*)?")
_RANGE_RE = re.compile(
    r"(?P<cur>" + _SYM + r")\s*(?P<lo>" + _NUM + r")\s*" + (_SUF % "lok") + _BETWEEN +
    r"(?:" + _SYM + r")?\s*(?P<hi>" + _NUM + r")\s*" + (_SUF % "hik"),
    re.I)
_SINGLE_RE = re.compile(
    r"(?P<cur>" + _SYM + r")\s*(?P<lo>" + _NUM + r")\s*" + (_SUF % "lok"),
    re.I)

# An ISO code sitting right after the amount. "$" is shared by at least a dozen
# currencies, so this is the only thing that disambiguates them in most postings.
_ISO_AFTER_RE = re.compile(
    r"\s*(USD|CAD|AUD|MXN|SGD|HKD|NZD|INR|GBP|EUR|CHF|SEK|NOK|DKK|PLN|BRL|ZAR|"
    r"PHP|MYR|THB|IDR|VND|AED|SAR|ILS|TRY|JPY|KRW|CNY|TWD|CLP|COP|ARS)\b", re.I)

# Currencies whose plausible pay bands are far from the USD-shaped defaults, because they
# are quoted in much larger units. Without these an ordinary Mexican or Indonesian salary
# reads as implausible and gets thrown away.
_BOUNDS_BY_CUR = {
    "INR": {"year": (50_000, 500_000_000), "month": (5_000, 40_000_000),
            "hour": (50, 200_000)},
    "MXN": {"year": (60_000, 100_000_000), "month": (5_000, 8_000_000),
            "hour": (30, 100_000)},
    "JPY": {"year": (1_000_000, 2_000_000_000), "month": (80_000, 100_000_000),
            "hour": (700, 500_000)},
    "KRW": {"year": (15_000_000, 20_000_000_000), "month": (1_000_000, 1_000_000_000),
            "hour": (8_000, 5_000_000)},
    "IDR": {"year": (30_000_000, 50_000_000_000), "month": (2_000_000, 4_000_000_000),
            "hour": (15_000, 20_000_000)},
    "VND": {"year": (50_000_000, 100_000_000_000), "month": (4_000_000, 8_000_000_000),
            "hour": (30_000, 40_000_000)},
    "COP": {"year": (10_000_000, 20_000_000_000), "month": (900_000, 1_500_000_000),
            "hour": (5_000, 8_000_000)},
    "CLP": {"year": (3_000_000, 5_000_000_000), "month": (300_000, 400_000_000),
            "hour": (2_000, 2_000_000)},
}

_PERIOD_PATTERNS = (
    ("hour",  r"per\s*hour|/\s*hour|/\s*hr|\bhourly\b|an hour|/hr\b"),
    ("month", r"per\s*month|/\s*month|/\s*mo\b|\bmonthly\b|a month|per mensem"),
    ("week",  r"per\s*week|/\s*week|\bweekly\b|a week"),
    ("day",   r"per\s*day|/\s*day|\bdaily\b|a day|per diem"),
    ("year",  r"per\s*year|/\s*year|/\s*yr|\bannual(?:ly)?\b|a year|per annum|\bp\.?a\.?\b|\blpa\b|\bctc\b"),
)
_PERIOD_RES = [(p, re.compile(r, re.I)) for p, r in _PERIOD_PATTERNS]

# Plausibility, per period, per currency-magnitude. A figure outside these is not pay -
# it is a typo, a product price, or the parser having grabbed the wrong number. Rejecting
# is always the right call: the card simply shows nothing, which is what it does today.
_BOUNDS = {
    "year":  (8_000, 20_000_000),
    "month": (500, 120_000),      # a monthly salary is not six figures in USD/GBP/EUR
    "week":  (100, 200_000),
    "day":   (20, 50_000),
    "hour":  (5, 5_000),
}


def _figure(num: str, currency: str) -> float:
    """"120,000.00" everywhere, except that Brazil writes "3.500,00"."""
    if currency == "BRL" and re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d{2})?", num):
        num = num.replace(".", "").replace(",", ".")
    return float(num.replace(",", ""))


def _scale(n: float, suffix: Optional[str], currency: str) -> float:
    s = (suffix or "").lower()
    if s == "k":
        return n * 1_000
    if s == "m":
        return n * 1_000_000
    if s in ("l", "lakh", "lakhs"):
        return n * 100_000
    if s == "cr":
        return n * 10_000_000
    return n


def _period_near(text: str, start: int, end: int) -> Optional[str]:
    """Which period the figure is quoted in - decided by PROXIMITY, not by list order.

    Returning the first pattern that matched anywhere in the window is wrong, and it put
    a real six-figure salary on a card as a monthly rate. The posting read:

        "... Monthly internet allowance ... Pay Range $105,000.00 to $140,000.00
         annually - Salary to be influenced by ..."

    "annually" sits immediately after the figure; "Monthly" belongs to a benefits bullet
    further up. Because `month` precedes `year` in the pattern list, month won. Distance
    to the figure is the signal - the word that qualifies a number is the one next to it.
    """
    lo = max(0, start - 120)
    window = text[lo:min(len(text), end + 120)]
    # Position of the figure inside the window, so distance is measured from it.
    fig_lo, fig_hi = start - lo, end - lo
    best, best_dist = None, None
    for period, rx in _PERIOD_RES:
        for m in rx.finditer(window):
            if m.end() <= fig_lo:
                dist = fig_lo - m.end()          # keyword before the figure
            elif m.start() >= fig_hi:
                dist = m.start() - fig_hi        # keyword after the figure
            else:
                dist = 0
            # A qualifier that FOLLOWS the amount ("$120,000 annually") is the normal
            # phrasing and beats an equidistant one before it.
            if m.start() >= fig_hi:
                dist -= 1
            if best_dist is None or dist < best_dist:
                best, best_dist = period, dist
    # A qualifier only qualifies a number it is actually NEXT TO. Third variant of the
    # same bug, from a live posting:
    #     "Salary: $75,000- $85,000  Medical, Dental, Vision ... Monthly work-from-home
    #      stipend  Generous paid time off"
    # "Monthly" is ~85 characters away and belongs to a benefits bullet, but it was the
    # only period word anywhere in the window, so proximity alone still chose it and
    # stored an $85,000 annual salary as a monthly one. Beyond this distance the word is
    # describing something else, and magnitude inference is the better guess.
    # Kept generous enough for the real phrasings: "Mexico Monthly Pay Range $43,500"
    # (~17 chars) and "$120,000 annually" (0) both stay well inside it.
    if best_dist is not None and best_dist > PERIOD_MAX_DISTANCE:
        return None
    return best


def _plausible(lo: float, hi: float, period: str, currency: str) -> bool:
    per_cur = _BOUNDS_BY_CUR.get(currency)
    bounds = per_cur if per_cur and period in per_cur else _BOUNDS
    floor, ceil = bounds.get(period, _BOUNDS["year"])
    if not (floor <= lo <= ceil) or not (floor <= hi <= ceil):
        return False
    # A "range" whose top is 40x its bottom is two unrelated numbers, not a band.
    if hi > lo * 40:
        return False
    return hi >= lo


def parse_compensation(text: str) -> Optional[dict]:
    """Return {min, max, currency, period, snippet} for pay the posting STATES, else None.

    None is the honest and common answer - roughly two thirds of postings say nothing -
    and it must stay cheap to return, because this runs on every ingested row.

    Euro and zloty amounts follow their own conventions and are read by compensation_eu.
    """
    return _parse_symbol_first(text) or parse_european_compensation(text) or _parse_code_amounts(text)


def _parse_symbol_first(text: str) -> Optional[dict]:
    """Dollar, pound and rupee pay, written symbol-first with comma thousands."""
    if not text:
        return None
    low = text.lower()
    if not any(c in low for c in ("salary", "compensation", "pay", "wage", "ctc",
                                  "lpa", "stipend", "remuneration", "hourly")):
        return None

    best = None
    for ctx in _CONTEXT_RE.finditer(text):
        seg_start = max(0, ctx.start() - CONTEXT_WINDOW // 2)
        seg_end = min(len(text), ctx.end() + CONTEXT_WINDOW)
        segment = text[seg_start:seg_end]
        if _DISQUALIFY_RE.search(segment):
            continue

        m = _RANGE_RE.search(segment)
        single = False
        if not m:
            m = _SINGLE_RE.search(segment)
            single = True
        if not m:
            continue

        cur_raw = (m.group("cur") or "").lower()
        currency = _CUR.get(cur_raw) or _CUR.get(cur_raw.strip()) or None
        if not currency:
            continue

        # A trailing ISO code overrides the symbol, and getting this wrong is the worst
        # error this module can make. Airbnb's Mexico posting reads:
        #     "Mexico Monthly Pay Range $43,500 - $48,333 MXN"
        # A bare "$" made that 43,500 US dollars a month - about 23x the real figure,
        # which is ~2,500 USD and entirely normal for the role and country. "$" is not a
        # currency; it is a family of them.
        after = text[seg_start + m.end():seg_start + m.end() + 12]
        iso = _ISO_AFTER_RE.match(after) or re.search(r"\b(USD|CAD|AUD|SGD|MXN|BRL)\b", m.group(0), re.I)
        if iso:
            currency = iso.group(1).upper()

        try:
            lo = _scale(_figure(m.group("lo"), currency), m.group("lok"), currency)
            hi = lo if single else _scale(
                _figure(m.group("hi"), currency),
                m.group("hik") or m.group("lok"), currency)
        except (ValueError, TypeError):
            continue

        abs_start = seg_start + m.start()
        period = _period_near(text, abs_start, seg_start + m.end())
        if period is None:
            # Infer from magnitude rather than defaulting to "year": a bare "$22.50" next
            # to the word "pay" is an hourly rate, and calling it an annual salary would
            # be a spectacular lie on a card.
            period = "hour" if lo < 500 else "month" if (currency == "INR" and lo < 500_000) else "year"

        if not _plausible(lo, hi, period, currency):
            continue

        cand = {"min": round(lo, 2), "max": round(hi, 2), "currency": currency,
                "period": period,
                "snippet": re.sub(r"\s+", " ", m.group(0)).strip()[:60]}
        # Prefer an explicit range over a lone figure - it is strictly more informative
        # and much less likely to be a stray number that happened to sit near the word.
        if best is None or (single is False and best.get("_single")):
            cand["_single"] = single
            best = cand
        if not single:
            break

    if best:
        best.pop("_single", None)
    return best


# ── Amounts written with a currency code or an Indian unit ───────────────────
#
# "INR 30,000 per month", "15,000 - 20,000 INR", "Rs. 10,000 pm", "USD 90,000 - 110,000", "CTC: 6-8 LPA". There is no
# symbol to anchor on and a bare code sits next to deal sizes and card limits too, so the bar is higher than above: the
# figure must be introduced by a pay word in its own clause, or be followed directly by the period it is paid for AND
# have a pay word in the sentence. "LPA" (lakh per annum) is only ever used of pay.
_CODE = (r"(?:\b(?:USD|CAD|AUD|SGD|HKD|NZD|INR|GBP|CHF|AED|SAR|QAR|MYR|PHP|ZAR|MXN|BRL|SEK|NOK|DKK|JPY|KRW|THB|Rs)\b\.?|₹)")
_CODE_NUM = r"(?<![\d.,])(?:\d{1,3}(?:,\d{2,3})+|\d{1,9})(?:\.\d{1,2})?(?![\d,]*\d)"
_UNIT = r"(?:\s?(?:k|l|lacs?|lakhs?|lpa|cr|crores?)\b(?:\s?p\.?\s?a\b)?)?"
_DASH = r"\s*(?:/-)?\s*(?:-|–|—|\bto\b|\bup to\b)\s*"
_CODE_RE = re.compile(
    rf"(?P<pre>{_CODE})?\s?(?P<lo>{_CODE_NUM})(?P<lou>{_UNIT})"
    rf"(?:{_DASH}(?:{_CODE}\s?)?(?P<hi>{_CODE_NUM})(?P<hiu>{_UNIT}))?\s?(?:/-)?\s?(?P<post>{_CODE})?", re.I)
# The code or the unit with its figure beside it: what makes the rest of the reading worth doing at all.
_CODE_HINT_RE = re.compile(rf"{_CODE}\s?\d|\d\s?(?:k\s?)?(?:/-)?\s?(?:{_CODE}|(?:lpa|lakhs?|lacs?)\b)", re.I)
_PAY_WORD_RE = re.compile(
    r"\b(?:salary|salaries|compensation|remuneration|ctc|stipend|wages?|pay|package|earnings|base|ote)\b", re.I)
_CODE_PERIODS = [(p, re.compile(r"[\s,(]*(?:gross|base|fixed)?\s*(?:" + r + ")", re.I)) for p, r in (
    ("hour", r"(?:per|an|/)\s*(?:hour|hr)\b|hourly\b|p\.?h\b"),
    ("month", r"(?:per|a|/)\s*month\b|/\s*mo\b|monthly\b|p\.?\s?m\b"),
    ("week", r"(?:per|a|/)\s*week\b|weekly\b"),
    ("day", r"(?:per|a|/)\s*day\b|daily\b"),
    ("year", r"(?:per|a|/)\s*(?:year|yr)\b|per annum\b|annually\b|annual\b|yearly\b|p\.?\s?a\b"))]
# Money that goes with a job without being its pay.
_NOT_BASE_RE = re.compile(
    r"\b(?:bonus|allowance|reimburse\w*|insurance|cover(?:age)?|referral|refer|budget|revenue|turnover|sales|deal|deals|"
    r"grants?|funding|raised|fees?|deposit|award|voucher|gift|credits?|relocation|joining|sign[- ]on|signing|benefits?|"
    r"contributions?|up to|worth|ticket|quota|targets?|invest\w*|loans?|premium|accounts?|projects?|assets|clients?)\b", re.I)


def _parse_code_amounts(text: str) -> Optional[dict]:
    """Pay written with a code ("INR 30,000", "90,000 USD") or in lakhs ("6-8 LPA"). See above for the bar."""
    best, upto = None, 0
    for hint in _CODE_HINT_RE.finditer(text or ""):
        if hint.start() < upto:
            continue
        # From the start of the range the hint may close ("6 LPA to 8 LPA", "15,000 - 20,000 INR").
        m = next((x for x in _CODE_RE.finditer(text, max(upto, hint.start() - 30), hint.end() + 60)
                  if x.end() >= hint.end() - 1), None)
        if not m:
            continue
        upto = m.end()
        lou, hiu = (re.sub(r"[\s.]", "", m.group(g) or "").lower() for g in ("lou", "hiu"))
        code = m.group("pre") or m.group("post")
        unit = hiu or lou
        lakh = unit.startswith(("l", "cr"))
        before = re.split(r"[\n;•|]|(?<=[a-z)])[.!?]\s", text[max(0, m.start() - 90):m.start()])[-1]
        if re.search(r"[$₹£€–—−-]\s*$", before):
            continue                                    # the tail of an amount the readers above understand or refused
        words = list(_PAY_WORD_RE.finditer(before))
        introduced = bool(words) and len(before) - words[-1].end() <= 45
        if not code and not (lakh and (unit.startswith("lpa") or introduced)) and not introduced:
            continue
        after = text[m.end():m.end() + 40]
        period = next((p for p, rx in _CODE_PERIODS if rx.match(after)), None)
        if unit.startswith("lpa") or unit.endswith("pa") or re.search(r"\bctc\b", before, re.I):
            period = period or "year"
        if not (unit.startswith("lpa") or introduced):
            sentence = text[max(0, m.start() - 160):m.end() + 60]
            if not (period and _PAY_WORD_RE.search(sentence)):
                continue
        # What the figure is for: the words between the pay word and it, or the few before it when none introduces it.
        if _NOT_BASE_RE.search(before[words[-1].end():] if introduced else before[-60:]) \
                or re.match(r"\s*(?:\w+\s){0,2}(?:bonus|allowance|budget|revenue|insurance|cover)\b", after, re.I):
            continue
        cur = re.sub(r"[\s.]", "", code or "").upper()
        cur = {"RS": "INR", "₹": "INR", "": "INR"}.get(cur, cur)
        if not code and not lakh:
            # "stipend of 25k per month", "Stipend: 15,000 - 20,000 per month": no currency is stated, so none is claimed.
            continue

        def amount(num: str, u: str) -> float:
            v = float(num.replace(",", ""))
            return v * (1e7 if u.startswith("cr") else 1e5 if u.startswith("l") else 1e3 if u.startswith("k") else 1)
        lo = amount(m.group("lo"), lou or hiu)
        hi = amount(m.group("hi"), hiu or lou) if m.group("hi") else lo
        if period is None:
            if cur == "INR":
                period = "year" if lo >= 100_000 else None
            else:
                period = "year" if lo >= 15_000 and cur in ("USD", "CAD", "AUD", "SGD", "GBP", "CHF", "NZD") else None
        if period is None or not _plausible(lo, hi, period, cur):
            continue
        cand = {"min": round(lo, 2), "max": round(hi, 2), "currency": cur, "period": period,
                "snippet": re.sub(r"\s+", " ", m.group(0)).strip()[:60]}
        if m.group("hi"):
            return cand
        best = best or cand
    return best


# ── "This role does not pay a salary" ────────────────────────────────────────
#
# The opposite question to the one above, and a more urgent one. A posting that
# states no figure is the ordinary case (~74% of them) and the card simply stays
# blank. A posting that states it pays *nothing* - an unpaid internship, a founding
# role offered in equity, a "commission only" sales job - is a different thing
# entirely, and it looks exactly the same on a feed: no salary shown. Someone
# spends an hour on an application to find that out on the offer call.
#
# The bar is the same as everywhere else here: a wrong flag is worse than no flag,
# because it accuses an employer of not paying. So every pattern below has to match
# a statement *about this role's pay*, and the exclusions do most of the work -
# "unpaid" appears far more often in a benefits section ("unpaid leave", "paid and
# unpaid time off") than it ever does in a pay one, and "equity" appears in almost
# every startup posting that also pays a salary.
PAY_KINDS = ("unpaid", "equity_only", "commission_only")

# Things containing the trigger word that say nothing about whether the role pays.
# Checked against the window around the match, not the whole posting.
_PAY_KIND_EXCLUDE = re.compile(
    r"\b(?:un)?paid\s+(?:leave|time off|pto|holiday|vacation|sick|parental|"
    r"maternity|paternity|bereavement|sabbatical|invoice|balance|premium)"
    r"|\b(?:leave|time off|pto|holiday|vacation|sick|parental|maternity|"
    r"paternity|bereavement|sabbatical)\b[^.]{0,20}\bunpaid"
    r"|\baccounts payable\b|\bunpaid\s+(?:taxes|debt|claims|bills)\b"
    # The single most common false positive: a posting that exists to say it is NOT one.
    r"|\bnot\s+an?\s+unpaid\b|\bthis is not unpaid\b|\bno unpaid\b",
    re.I)

# Each pattern must assert something about what this role pays. "equity" alone is not
# here on purpose - a salaried job that also grants stock is the normal startup offer,
# and flagging it would make the badge meaningless within a week.
_PAY_KIND_RES = (
    ("unpaid", re.compile(
        r"\bunpaid\s+(?:intern(?:ship)?s?|position|role|opportunity|placement|work)\b"
        r"|\b(?:intern(?:ship)?|position|role)\s+is\s+unpaid\b"
        r"|\bthis\s+(?:is|role is|position is)\s+an?\s+unpaid\b"
        r"|\bno\s+(?:salary|stipend|compensation|monetary compensation|pay)\s+"
        r"(?:is\s+)?(?:offered|provided|available|for this)\b"
        r"|\bwithout\s+(?:any\s+)?(?:pay|salary|compensation|remuneration)\b"
        r"|\bvolunteer\s+(?:position|role|basis|opportunity)\b"
        r"|\bpro\s+bono\s+(?:position|role|basis)\b"
        # Internship-board phrasings: "Stipend: Unpaid", "no stipend", a certificate
        # offered in place of pay.
        r"|\bstipend\s*[:\-–]\s*(?:unpaid|none|nil|not\s+provided|no\s+stipend)\b"
        r"|\b(?:no|without(?:\s+any)?)\s+stipend\b"
        r"|\bcertificate\s+instead\s+of\s+(?:a\s+)?(?:stipend|salary|pay)\b"
        r"|\b(?:only|just)\s+an?\s+(?:experience|internship|completion)\s+certificate\b", re.I)),
    ("equity_only", re.compile(
        r"\bequity[\s-]?only\b|\besops?[\s-]only\b"
        r"|\bsweat\s+equity\b"
        r"|\b(?:compensation|pay|paid|remunerated)\s+(?:is\s+)?(?:solely\s+|purely\s+)?"
        r"in\s+(?:equity|shares|stock|esops?)\b"
        r"|\b(?:equity|esops?|shares|stock)\s+in\s+lieu\s+of\s+(?:a\s+)?(?:salary|cash|pay)\b"
        r"|\bno\s+(?:cash\s+)?salary\s+(?:until|till|before)\s+"
        r"(?:we\s+)?(?:raise|funding|funded|revenue|profitab)"
        r"|\bdeferred\s+(?:salary|compensation)\s+until\b", re.I)),
    ("commission_only", re.compile(
        r"\bcommission[\s-]?only\b"
        r"|\b100%\s+commission\b"
        r"|\bcommission\s+based\s+only\b"
        r"|\bno\s+base\s+salary\b"
        r"|\bpurely\s+commission\b", re.I)),
)
_PAY_KIND_WINDOW = 90


def detect_pay_kind(text: str) -> Optional[str]:
    """'unpaid' | 'equity_only' | 'commission_only' when the posting SAYS so, else None.

    None is the answer for the overwhelming majority of postings and must stay cheap -
    this runs on every ingested row, next to parse_compensation.

    Only ever returns what the employer wrote. It is not deduced from an absent salary:
    a posting that is silent about pay is silent, not unpaid, and the two must never be
    shown as the same thing.
    """
    if not text:
        return None
    # No keyword prefilter, unlike parse_compensation above. One was written and taken
    # out: keeping a word list in step with three alternations is how "No cash salary
    # until we raise" got skipped for not containing the literal "no salary". Three
    # regex passes cost ~260µs on a 2.5KB description - 1.3s across a 5,000-row run,
    # against a scrape measured in minutes. A gate that silently drops a real match
    # is not worth buying that back.
    for kind, rx in _PAY_KIND_RES:
        for m in rx.finditer(text):
            a = max(0, m.start() - _PAY_KIND_WINDOW)
            b = min(len(text), m.end() + _PAY_KIND_WINDOW)
            if _PAY_KIND_EXCLUDE.search(text[a:b]):
                continue
            return kind
    return None


PAY_KIND_LABEL = {"unpaid": "Unpaid", "equity_only": "Equity only",
                  "commission_only": "Commission only"}


def format_compensation(comp: Optional[dict]) -> str:
    """Human-readable, for a card. Never invents a period or a currency."""
    if not comp:
        return ""
    sym = {"USD": "$", "INR": "₹", "GBP": "£", "EUR": "€", "CAD": "C$",
           "AUD": "A$", "SGD": "S$"}.get(comp["currency"], comp["currency"] + " ")
    per = {"year": "/yr", "month": "/mo", "week": "/wk", "day": "/day",
           "hour": "/hr"}.get(comp["period"], "")

    def n(v):
        if comp["period"] in ("hour", "day") or v < 1000:
            return f"{v:,.2f}".rstrip("0").rstrip(".")
        if comp["currency"] == "INR":
            return f"{v/100000:,.1f}L".replace(".0L", "L") if v >= 100000 else f"{v:,.0f}"
        # A monthly 3,500 shown as "4k" is a different salary, so these print in full.
        if comp["period"] in ("month", "week"):
            return f"{v:,.0f}"
        return f"{v/1000:,.0f}k"

    if comp["min"] == comp["max"]:
        return f"{sym}{n(comp['min'])}{per}"
    return f"{sym}{n(comp['min'])} – {sym}{n(comp['max'])}{per}"


if __name__ == "__main__":
    # Cases lifted verbatim from the measurement run that motivated this module: the
    # first four are what the old pattern got wrong, the rest are what it got right.
    CASES = [
        ("Our revenue grew to $1.3 billion last year.", None),
        ("Buy the MIDI controller for €0.00 today", None),
        ("We raised $10k in seed funding for the radiology unit", None),
        ("The base pay range for this role is $163,000.00 - $224,000.00 Location",
         (163000.0, 224000.0, "USD", "year")),
        ("Salary range: $150,000-175,000 per year", (150000.0, 175000.0, "USD", "year")),
        ("Pay rate: $20 - $23 per hour", (20.0, 23.0, "USD", "hour")),
        ("Hourly pay of $15.15 - $18.15", (15.15, 18.15, "USD", "hour")),
        ("Compensation: £7,000-£10,000 per month", (7000.0, 10000.0, "GBP", "month")),
        ("Expected CTC ₹18,00,000 - ₹24,00,000 per annum", (1800000.0, 2400000.0, "INR", "year")),
        ("The annual salary for this position is $124,000", (124000.0, 124000.0, "USD", "year")),
        ("Stipend of ₹60,000 per month", (60000.0, 60000.0, "INR", "month")),
        ("A competitive salary and great benefits", None),
    ]
    import sys
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    fails = 0
    for text, want in CASES:
        got = parse_compensation(text)
        actual = (got["min"], got["max"], got["currency"], got["period"]) if got else None
        ok = actual == want
        fails += 0 if ok else 1
        print(f"  {'ok  ' if ok else 'FAIL'} {text[:52]:<54} -> {actual}"
              f"{'' if ok else '   want ' + str(want)}"
              f"{'   [' + format_compensation(got) + ']' if got else ''}")
    print(f"\n{len(CASES)-fails}/{len(CASES)} passed")
    raise SystemExit(1 if fails else 0)

"""Pay stated in euros or zloty, in the conventions European postings use.

`compensation.parse_compensation` handles `$120,000 - $150,000 per year`. It could not
read "55.000 € brutto pro Jahr" or "35 000 € à 40 000 € brut annuel": the amount comes
before the symbol, thousands are grouped with dots or spaces, decimals use a comma, and
the pay and period words are not English. Worse, "€ 45.500" was read as forty-five and a
half euros. Every euro and zloty amount is therefore read here.

The bar is unchanged: precision over recall. European postings list bonuses, transport
subsidies, meal vouchers and company turnover in the same currency as pay, so an amount is
accepted only when the words next to it say it is pay, and a small figure with no stated
period is never guessed at.
"""
import re
from typing import Optional

_CUR_TOKEN = r"(?:€|\bEUR\b|\beuros?\b|\bPLN\b|\bzł(?:otych|ote)?(?!\w))"
_HAS_CUR_RE = re.compile(_CUR_TOKEN, re.I)

# 55.000 | 35 000 | 1 805,00 | 60,000.00 | 15,50 | 3190
_NUM = (r"(?:\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?(?!\d)"
        r"|\d{1,3}(?: \d{3})+(?:,\d{1,2})?(?!\d)"
        r"|\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?(?!\d)"
        r"|\d+(?:[.,]\d{1,2})?(?!\d))")
# "€ 3.000,-", "€ 55.000,--": the Austrian way of writing "and no cents".
_TAIL = r"(?:\s?[,.]\s?[-–—]{1,2}|\s?(?:k\b|tys\.?))?"

# One amount, with the currency before it, after it, or neither (the other half of a range).
_AMT = (r"(?:(?P<{p}pre>{cur})\s?)?(?<![\d.,])(?P<{p}num>{num})(?P<{p}tail>{tail})"
        r"(?:\s?(?P<{p}post>{cur}))?")


def _amt(prefix: str) -> str:
    return _AMT.format(p=prefix, cur=_CUR_TOKEN, num=_NUM, tail=_TAIL)


# Words that may sit between the two ends of a range: "brutto", "/an".
_MID = r"(?:\s?(?:brutto|brut|bruts|bruto|brutos|gross))?"
_RANGE_RE = re.compile(
    _amt("a") + _MID +
    r"\s?(?P<sep>-|–|—|\bbis(?: zu)?\b|\bà\b|\ba\b|\bto\b|\btot\b|\bdo\b|\bhasta\b|"
    r"\bund\b|\band\b|\bet\b|\ben\b|\by\b|\bi\b)\s?" + _amt("b"), re.I)
_SINGLE_RE = re.compile(_amt("a"), re.I)
# "und" / "et" / "y" join a range only after "zwischen" / "entre" / "between", or when both
# figures carry a currency and a rate follows: "€ 17,37 en € 20,70 bruto per uur".
_CONJUNCTIONS = {"und", "and", "et", "en", "y", "i"}
_BETWEEN_RE = re.compile(r"\b(?:zwischen|between|entre|tussen|między|pomiędzy)\b[^\d]{0,25}$", re.I)

# Turnover, funding and market figures.
_HUGE_RE = re.compile(
    # "€5M", "€1B": only when attached, or "€ m/w/d" would read as millions.
    r"[mb]\b(?![/.])|\s?(?:milliarden?|mrd\b|milliards?|miljard|miljoen|millones|mil millones|millions?\b|"
    r"mio\b|mln\b|mld\b|miliard\w*|milion\w*|billion|bn\b)", re.I)

# Words that make the figure beside them pay.
_PAY_RE = re.compile(
    # German
    r"\b\w*gehalt(?:es|s)?\b|\b\w*lohn(?:es|s)?\b|\b\w*vergütung\b|\b\w*entgelt\b|"
    r"\bentlohnung\b|\bbezahlung\b|\bbezahlt\b|\bverdienst\b|\bdu bekommst\b|\bstundensatz\b|"
    # French
    r"\bsalaires?\b|\brémunération\b|\bgratification\b|"
    # Dutch
    r"\b\w*salaris\b|\bverloning\b|\b\w*loon\b|\bstagevergoeding\b|"
    # Spanish
    r"\bsalario\b|\bsueldo\b|\b(?:rango|banda) salarial\b|\bsalarial\b|\bretribución\b|"
    r"\bremuneración\b|\bbeca\b|\bayuda al estudio\b|"
    # Polish
    r"\bwynagrodzeni[eau]\b|\bpensja\b|\bpłaca\b|\bzarobki\b|\bstawk[aię]\b|"
    # English
    r"\bsalary\b|\bsalaries\b|\bpay\b|\bwages?\b|\bcompensation\b|\bremuneration\b|"
    r"\bstipend\b|\binternship allowance\b", re.I)

# Words that make it something else.
_NOT_PAY_RE = re.compile(
    # bonuses and premiums
    r"bonus|prämie|provision|\bprimes?\b|\bpremi[ae]\b|\bprima\b|\bplus\b|\bincentiv|"
    r"\bvariable\b|toeslag|\bzulagen?\b|zuschlag|zuschläge|maaltijdcheque|\bsonderzahlung|\burlaubsgeld|\bweihnachtsgeld|\bincentive|"
    # subsidies, allowances, vouchers, reimbursements
    r"zuschu[sß]|zuschü|\bsubvention|\bsubsidy|\bindemnité|\ballocation\b|"
    r"\b(?:travel|relocation|expense|childcare|meal|housing|mobility) allowance|"
    r"reimburse|kostenvergoeding|reisvergoeding|\bspesen\b|\bticket|\bvoucher|gutschein|"
    r"\bchèques?\b|\bbudget|\bbudżet|presupuesto|\bpension\b|\brelocation|\breferral|"
    r"refer[- ]a[- ]friend|\bwelcome\b|willkommen|\bgrant\b|\bdiscount|\brabatt|"
    r"\binsurance|versicherung|\bassurance\b|\bseguro|ubezpiecz|\bloan\b|darlehen|"
    r"\bsupport\b|\bcontribut|\bworth\b|\bim wert\b|dofinansowanie|\bdodatek|\bbon[yu]?\b|"
    # company figures
    r"umsatz|\brevenue\b|chiffre d.affaires|\bomzet\b|facturación|\bobrot|przych|"
    r"\bfunding\b|\braised\b|\bvaluation\b|\bprojekte?n?\b|\bprojects?\b|\bprojecten\b",
    re.I)

# Pay for the job that follows an apprenticeship, not for the one advertised.
_LATER_JOB_RE = re.compile(r"nach (?:deiner|der) ausbildung", re.I)
# Dutch employers often pay every four weeks. We have no such period, and calling it a week
# or a month would print a number the employer did not state.
_FOUR_WEEKS_RE = re.compile(r"\b(?:4|vier|four) (?:weken|weeks|wochen)\b", re.I)
_ENGLISH_RATE_RE = re.compile(r"\b(?:per (?:annum|year|hour)|annually|hourly|a year|an hour)\b", re.I)

# "Gehalt & Bonus 1.419 €" is a heading about both, and the figure under it is the salary.
_BOTH_RE = re.compile(
    r"(?P<pay>gehalt|salary|salaire|salaris|salario)\s?(?:&|\+|und|and|et|en|y)\s?"
    r"(?:bonus|benefits|prämien?)", re.I)

# "Jahresgehalt inkl. Prämie" and "salaris excl. toeslagen" are still about the salary.
_ASIDE_RE = re.compile(
    r"\b(?:inkl|incl|inclusief|including|exkl|excl|exclusief|zzgl|hors)\b\.?\s?"
    r"\w*(?:prämien?|bonus|toeslag|toeslagen|zulagen?|zuschläge|premies?|primes?)\b", re.I)

_GROSS_RE = re.compile(r"\b(?:brutto|bruts?|brutos?|gross)\b", re.I)

# Where one statement ends and the next begins.
_BREAK_RE = re.compile(r"[•●▪✓✅*;|]|(?<=[^\d\s]{3})[.!?]\s|\s\+\s")

_PERIOD_RES = [(p, re.compile(r, re.I)) for p, r in (
    ("hour", r"(?:pro|je) stunde|/\s?(?:stunde|std\b|h\b|hr\b|heure|uur|hora|godz)|"
             r"stunden(?:brutto)?lohn|stundensatz|de l.heure|par heure|\bhoraire\b|"
             r"per uur|uurloon|uur ?salaris|por hora|na godzin|za godzin|godzinow|per hour|\bhourly\b|an hour"),
    ("day", r"pro tag|/\s?(?:tag|jour|day|día|dzień)\b|par jour(?:née)?|per dag|al día|"
            r"por día|dziennie|per day|\bdaily\b"),
    ("week", r"pro woche|par semaine|per week|a la semana|tygodniowo|\bweekly\b"),
    ("month", r"(?:pro|im|je) monat|/\s?(?:monat|mtl|mois|maand|mes\b|mies|month|mo\b)|"
              r"monatlich|monats(?:brutto)?(?:gehalt|lohn|entgelt)|\bmtl\.|par mois|mensuel|"
              r"per maand|maandsalaris|maandloon|maandelijks|\bp/m\b|al mes|por mes|mensual|"
              r"miesięczn|na miesiąc|per month|\bmonthly\b|a month"),
    ("year", r"(?:pro|im) jahr|/\s?(?:jahr|an\b|jaar|año|rok|year|yr)|jährlich|"
             r"jahres(?:brutto)?(?:gehalt|lohn|einkommen|entgelt)|\bp\.\s?a\b|\bpa\b|"
             r"par an\b|annuel|per jaar|jaarsalaris|jaarlijks|al año|por año|\banual|"
             r"rocznie|roczn[ey]|na rok|per year|per annum|\bannual|a year"),
)]

_BOUNDS = {
    "EUR": {"year": (8_000, 1_000_000), "month": (500, 40_000), "week": (100, 10_000),
            "day": (20, 2_500), "hour": (5, 300)},
    "PLN": {"year": (30_000, 3_000_000), "month": (3_000, 150_000), "week": (800, 40_000),
            "day": (150, 10_000), "hour": (20, 1_000)},
}


def _number(num: str, tail: str) -> float:
    s = num.replace(" ", "")
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?", s):
        value = float(s.replace(".", "").replace(",", "."))
    elif re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?", s):
        value = float(s.replace(",", ""))
    else:
        value = float(s.replace(",", "."))
    if tail.strip().lower().startswith(("k", "tys")):
        value *= 1_000
    return value


def _before(text: str, start: int) -> str:
    return _ASIDE_RE.sub(" ", _BOTH_RE.sub(r"\g<pay>", text[max(0, start - 160):start]))


def _after(text: str, end: int) -> str:
    """What follows the figure, up to the end of its statement or the next figure."""
    tail = text[end:end + 50]
    brk = _BREAK_RE.search(tail)
    if brk:
        tail = tail[:brk.start()]
    nxt = _HAS_CUR_RE.search(tail)
    return tail[:nxt.start()] if nxt else tail


def _last(rx: re.Pattern, s: str) -> int:
    """Where the last match ends, or -1."""
    end = -1
    for m in rx.finditer(s):
        end = m.end()
    return end


def _is_pay(before: str, after: str, is_range: bool) -> bool:
    pay, other = _last(_PAY_RE, before), _last(_NOT_PAY_RE, before)
    after = _ASIDE_RE.sub(" ", after)
    # "200 € Bonus", "€1.500 learning budget": the noun straight after the figure names it.
    noun = _NOT_PAY_RE.search(after)
    if (noun and noun.start() < 14) or _LATER_JOB_RE.search(before[-80:]):
        return False
    # The nearest label before the figure decides, unless it belongs to an earlier sentence
    # and the figure goes on to call itself a gross rate: "... Netto-Spesen. Unsere
    # Einstiegsstufe liegt bei € 2.950 brutto pro Monat".
    if other > pay:
        gross_rate = _GROSS_RE.match(after.lstrip()) and _period(before, after) is not None
        return bool(gross_rate and _BREAK_RE.search(before, other))
    if pay >= 0 and len(before) - pay <= 120:
        return True
    # No label in front, so the words after the figure have to say what it is.
    if _NOT_PAY_RE.search(after):
        return False
    if _PAY_RE.search(after) or _ENGLISH_RATE_RE.search(after[:20]):
        return True
    return (is_range or bool(_GROSS_RE.search(after[:20]))) and _period(before, after) is not None


def _period(before: str, after: str) -> Optional[str]:
    """The period word nearest the figure; one that follows it wins a tie."""
    best, best_dist = None, None
    brk = None
    for brk in _BREAK_RE.finditer(before):
        pass
    near_before = (before[brk.end():] if brk else before)[-60:]
    for period, rx in _PERIOD_RES:
        m = rx.search(after)
        if m and (best_dist is None or m.start() < best_dist):
            best, best_dist = period, m.start()
        end = _last(rx, near_before)
        if end >= 0:
            dist = len(near_before) - end + 1
            if best_dist is None or dist < best_dist:
                best, best_dist = period, dist
    return best


def _infer_period(lo: float, currency: str) -> Optional[str]:
    """Only where the magnitude leaves no doubt. A bare "50 €" is not an hourly rate."""
    if currency == "EUR":
        return "year" if lo >= 12_000 else "month" if 1_000 <= lo < 8_000 else None
    return "year" if lo >= 60_000 else "month" if 4_000 <= lo < 40_000 else None


def _candidate(text: str, m: re.Match, single: bool) -> Optional[dict]:
    g = m.groupdict()
    marks = [g[k] for k in ("apre", "apost", "bpre", "bpost") if g.get(k)]
    if not marks or _HUGE_RE.match(text, m.end()):
        return None
    currency = "PLN" if marks[0].lower().startswith(("pln", "zł")) else "EUR"

    lo = _number(g["anum"], g["atail"])
    if single:
        hi = lo
    else:
        hi = _number(g["bnum"], g["btail"])
        if g["sep"].lower() in _CONJUNCTIONS and not _BETWEEN_RE.search(
                text[max(0, m.start() - 40):m.start()]):
            both_marked = (g["apre"] or g["apost"]) and (g["bpre"] or g["bpost"])
            rate_follows = _GROSS_RE.match(_after(text, m.end()).lstrip())
            if not (both_marked and rate_follows and lo < hi <= lo * 2):
                return None
        # "35-50.000 €" and "45 - 55k €" mean thousands at both ends.
        if lo < 1_000 and hi >= 10_000 and lo * 1_000 <= hi:
            lo *= 1_000

    # "Base salary range (excluding equity and bonus): €67.000" is the salary, not the bonus.
    before = re.sub(r"\((?:excluding|excl\.?|not\s+including|before)\b[^)]*\)", " ", _before(text, m.start()), flags=re.I)
    after = _after(text, m.end())
    if _FOUR_WEEKS_RE.search(before[-60:]) or _FOUR_WEEKS_RE.search(text[m.end():m.end() + 50]):
        return None
    if not _is_pay(before, after, not single):
        return None
    period = _period(before, after) or _infer_period(lo, currency)
    if period is None:
        return None
    floor, ceil = _BOUNDS[currency][period]
    if not (floor <= lo <= hi <= ceil) or hi > lo * 5:
        return None
    return {"min": round(lo, 2), "max": round(hi, 2), "currency": currency,
            "period": period, "snippet": m.group(0).strip()[:60]}


def parse_european_compensation(text: str) -> Optional[dict]:
    """{min, max, currency, period, snippet} for euro or zloty pay the posting states."""
    if not text or not _HAS_CUR_RE.search(text):
        return None
    text = re.sub(r"\s+", " ", text)
    for rx, single in ((_RANGE_RE, False), (_SINGLE_RE, True)):
        pos = 0
        while True:
            m = rx.search(text, pos)
            if not m:
                break
            found = _candidate(text, m, single)
            if found:
                return found
            # Step past the first number only, so "13. Gehalt - 3.000 €" is still seen.
            pos = max(m.end("anum"), pos + 1)
    return None

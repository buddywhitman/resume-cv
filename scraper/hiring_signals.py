"""One definition of a hiring change, a test of whether it is unusual, and dated events.

Pure functions, no I/O. `intel.py` loads employer-days into a `Panel`; every surface that shows
a change (Screener, Signals, Watchlist, Movers, the market-os export and its datasets) calls
`change()`, so the same name and dates always give the same number. docs/signals.md has the
method in words and the simulation behind the thresholds.

HONESTY RULES
-------------
* A change compares the SAME employers at both ends: `before` and `after` are sums over employers
  read at both dates, so anyone can add them up from `company_daily`. An employer whose number
  moved because of us (a board that first appeared, an overnight halving or doubling nobody has
  confirmed) is left out. When what is left covers under MIN_COVER of the name's roles the change is
  withheld and `mark` says why. A small base (under MIN_BASE) gives counts and no percentage.
* "Unusual" is a statement about the week's whole cross-section: the change is compared with the
  name's own turnover and past moves, its sector and size, and then corrected for how many names
  were tested (Benjamini-Hochberg). About one flag in ten is expected to be chance.
* Nothing here is a forecast.
"""
from __future__ import annotations

import bisect
import datetime as _dt
import math
import re
import statistics
from array import array
from typing import Any, Iterable, Optional

TOL_DAYS = 2              # a reading may be this many days older than the end it stands for
MIN_BASE = 30             # roles at the base below which a percentage is noise
MIN_COVER = 0.90          # share of the name's roles the compared employers must hold
MIN_GROUP = 8             # smallest group a median or percentile is taken from
MIN_OWN_WEEKS = 4         # clean prior weeks a name needs before it is tested
OWN_WEEKS = 12            # prior weeks its own variability is estimated from
Q_FLAG = 0.10             # false discovery rate of a flag
MIN_MOVE = 10             # roles an unusual rise or fall must move by
STOP_RATIO = 0.25         # openings must be at or under this share of the expected to have "stopped"
REMOVAL_SHARE = 0.20      # share of the base a fall must lose to be called a removal
MIN_Z_WEEKS = 12          # non-overlapping clean weeks before a name is compared with itself
WEEKDAY = 2               # events belong to weeks ending Wednesday (no weekend posting lull)
NEW_GEO_MIN = 3           # roles (and distinct titles) in a place never seen before
MIX_WINDOW = 28           # days a mix event looks back over, and must be free of our changes
LEAD_KEY = "lead_exec"
LEAD_P = 0.001            # Fisher exact, one-sided
SHARED_MIN, SHARED_SE = 20, 4.0       # employers on one source, and robust standard errors apart
STEP_MIN, BIG_STEP_MIN = 50, 200      # overnight steps nobody believes: see intel.STEP_MIN
EVENT_TYPES = ("surge", "fall", "mass_removal", "freeze", "new_geography", "leadership_hiring")
SIZE_BANDS = (30, 100, 500)
MARK_TEXT = {
    "partial": "a board was not read completely at both ends",
    "our_change": "a board we added or repaired inside the window",
    "checking": "an overnight jump that nobody has confirmed yet",
    "shared_move": "many employers on the same source moved together",
    "small": f"fewer than {MIN_BASE} roles at the start",
    "no_history": "our history does not reach back that far",
}
# Location text that is not a place ("2 Locations" from Workday, "multiple", "remote").
JUNK_PLACE_RE = re.compile(
    r"^(?:\d+\s+locations?|(?:multiple|various|several|all|other)(?:\s+(?:locations?|cities|sites))?|n/?a|none|"
    r"unspecified|unknown|remote|hybrid|anywhere|global|worldwide|international|flexible|tbd|)$", re.I)


def _d(s) -> _dt.date:
    return s if isinstance(s, _dt.date) and not isinstance(s, _dt.datetime) else _dt.date.fromisoformat(str(s)[:10])


class PlaceDay(_dt.date):
    """A day on which only the country counts changed meaning: it withholds a shift between countries, nothing else."""


# ------------------------------------------------------------------------- the employer panel
class Panel:
    """Employer-days that were actually read, compactly: four integer arrays per employer.

    `rows` are (company, date, open_roles, opened) for days read COMPLETELY only. `boards` is
    {company: days our reading of them changed}: a board first produced a posting, or its config or
    reader did. `confirmed` is {(company, date): the day it was confirmed} for overnight jumps whose
    pages were checked and are the employer's own; those stay in the chain."""

    def __init__(self, rows: Iterable[tuple], boards: Optional[dict] = None, confirmed: Optional[dict] = None):
        by: dict = {}
        for co, day, n, opened in rows:
            by.setdefault(co, []).append((_d(day).toordinal(), int(n or 0), int(opened or 0)))
        self.cos: dict = {}
        for co, rs in by.items():
            rs.sort()
            self.cos[co] = (array("i", [r[0] for r in rs]), array("i", [r[1] for r in rs]), array("i", [r[2] for r in rs]))
        self.boards = {co: sorted(_d(x).toordinal() for x in ds) for co, ds in (boards or {}).items()}
        self.confirmed = {(co, _d(d).toordinal()): known for (co, d), known in (confirmed or {}).items()}
        self._steps: dict = {}

    def reading(self, co: str, day: int, tol: int = TOL_DAYS) -> Optional[tuple[int, int]]:
        """(ordinal day, open roles) of the newest reading on or before `day`, at most `tol` older."""
        r = self.cos.get(co)
        if not r:
            return None
        i = bisect.bisect_right(r[0], day) - 1
        return (r[0][i], r[1][i]) if i >= 0 and r[0][i] >= day - tol else None

    def steps(self, co: str) -> list[int]:
        """Days this employer's count jumped overnight by more than an employer does."""
        if co not in self._steps:
            r = self.cos.get(co) or ((), (), ())
            self._steps[co] = [r[0][i] for i in range(1, len(r[0]))
                               if r[0][i] - r[0][i - 1] <= TOL_DAYS + 1 and is_step(r[1][i - 1], r[1][i])
                               and (co, r[0][i]) not in self.confirmed]
        return self._steps[co]

    def opened(self, co: str, lo: int, hi: int) -> tuple[int, int]:
        """(roles first seen, days read) in (lo, hi]."""
        r = self.cos.get(co)
        if not r:
            return 0, 0
        a, b = bisect.bisect_right(r[0], lo), bisect.bisect_right(r[0], hi)
        return sum(r[2][a:b]), b - a

    def first_day(self, cos: Iterable[str]) -> Optional[int]:
        ds = [self.cos[c][0][0] for c in cos if c in self.cos and len(self.cos[c][0])]
        return min(ds) if ds else None


def is_step(p: int, c: int) -> bool:
    """The overnight-jump rule of intel._STEP_SQL, in Python."""
    return ((c >= 2 * p and c - p >= STEP_MIN) or (c * 2 <= p and p - c >= STEP_MIN)
            or (c * 2 >= 3 * p and c - p >= BIG_STEP_MIN) or (c * 3 <= 2 * p and p - c >= BIG_STEP_MIN))


def _any_in(days: list[int], lo: int, hi: int) -> bool:
    i = bisect.bisect_right(days, lo)
    return i < len(days) and days[i] <= hi


def _pct(before, after) -> Optional[float]:
    return round(100.0 * (after - before) / before, 2) if before else None


# ------------------------------------------------------------------------- the one change
def change(panel: Panel, companies: Iterable[str], end, days: int, held: Optional[dict] = None,
           shared: Optional[dict] = None) -> dict:
    """The same-store change of a set of employers over the `days` ending `end`.

    before / after     roles at the two ends, over employers read at both (within TOL_DAYS)
    chg_pct            None whenever `mark` is one that withholds it
    opened, closed     roles first seen in the window, and what must have closed for the count to
                       move from `before` to `after` (opened - net, never below 0)
    employers, left_out, cover   who was compared, who was not and why, and the share of roles held
    mark               why the change is withheld, or None

    `held` = {company: mark} leaves an employer out for a reason decided elsewhere. `shared` =
    {company: ratio} is the median move of the employers on the same source when that source moved
    as one (`shared_moves`): the change is given net of it, `raw_pct` keeps the whole move and the
    mark is `shared_move`. `known` is the day the number could first be known, when an overnight
    jump inside it had to be confirmed."""
    hi = _d(end).toordinal()
    lo = hi - days
    before = after = opened = used = days_read = 0
    known = lost = 0
    why: dict = {}
    expected, moved, known_on = 0.0, 0, None
    for co in companies:
        n, t = panel.reading(co, hi), panel.reading(co, lo)
        # How big this employer is, to weigh what is missing: its newest reading of the last weeks.
        seen = n or panel.reading(co, hi, 45)
        if not seen and not t:
            continue
        size = max((seen or (0, 0))[1], (t or (0, 0))[1])
        known += size
        reason = (held or {}).get(co)
        if not reason and _any_in(panel.boards.get(co, []), lo, hi):
            reason = "our_change"
        if not reason and (not n or not t):
            reason = "partial"
        if not reason and _any_in(panel.steps(co), t[0], n[0]):
            reason = "checking"
        if reason:
            lost += size
            why[reason] = why.get(reason, 0) + size
            continue
        used += 1
        ratio = (shared or {}).get(co, 1.0)
        expected += t[1] * ratio
        moved += size if ratio != 1.0 else 0
        for d in range(t[0] + 1, n[0] + 1):
            if (co, d) in panel.confirmed:
                known_on = max(filter(None, (known_on, str(panel.confirmed[(co, d)])[:10])))
        before += t[1]
        after += n[1]
        o, dr = panel.opened(co, t[0], n[0])
        opened += o
        days_read = max(days_read, dr)
    cover = round((known - lost) / known, 3) if known else (1.0 if used else 0.0)
    first = panel.first_day(companies)
    mark = None
    if first is None or first > lo + TOL_DAYS:
        mark = "no_history"
    elif not used or cover < MIN_COVER:
        mark = max(why, key=why.get) if why else "partial"
    elif before < MIN_BASE:
        mark = "small"
    elif moved >= 0.5 * max(known - lost, 1):
        mark = "shared_move"
    ok = used > 0 and mark in (None, "small", "shared_move")
    chg = _pct(before, after) if mark is None else round(100.0 * (after - expected) / before, 2) if mark == "shared_move" else None
    return {"end": _d(end).isoformat(), "base": _dt.date.fromordinal(lo).isoformat(), "days": days,
            "before": before if ok else None, "after": after if ok else None,
            "chg_pct": chg, "raw_pct": _pct(before, after) if ok and before >= MIN_BASE else None,
            "expected": round(expected, 1) if ok else None, "known": known_on,
            "net": after - before if ok else None, "opened": opened if ok else None,
            "closed": max(0, opened - (after - before)) if ok else None,
            "employers": used, "left_out": sum(1 for _ in companies) - used if isinstance(companies, (list, tuple, set)) else None,
            "cover": cover, "days_read": days_read, "mark": mark,
            "mark_text": MARK_TEXT.get(mark) if mark else None}


def shared_moves(rows: Iterable[tuple]) -> dict:
    """Sources whose employers moved as one. `rows`: (company, source, before, after) for employers
    read completely at both ends.

    {source: {"employers", "ratio", "median_pct"}} for sources of SHARED_MIN or more employers whose
    median stabilised move differs from everybody else's by more than SHARED_SE robust standard
    errors. Either the season of one feed or our reading of it: not forty separate stories."""
    by: dict = {}
    for co, src, b, a in rows:
        if src and b >= 10:
            by.setdefault(src, []).append((_raw(b, a), a / b))
    out = {}
    for src, xs in by.items():
        rest = [x[0] for s, v in by.items() if s != src for x in v]
        if len(xs) < SHARED_MIN or len(rest) < SHARED_MIN:
            continue
        s = [x[0] for x in xs]
        m, m0 = statistics.median(s), statistics.median(rest)
        err = 1.2533 * max(1.4826 * statistics.median(abs(x - m) for x in s), 0.25) / math.sqrt(len(s))
        ratio = statistics.median(x[1] for x in xs)
        if abs(m - m0) > SHARED_SE * err and abs(ratio - 1) >= 0.02:
            out[src] = {"employers": len(xs), "ratio": round(ratio, 4), "median_pct": round(100 * (ratio - 1), 1)}
    return out


# ------------------------------------------------------------------------- is it unusual?
def _raw(before: int, after: int) -> float:
    """Variance-stabilised change of a count (Anscombe): its spread no longer depends on size."""
    return 2.0 * (math.sqrt(after + 0.375) - math.sqrt(before + 0.375))


def _band(n: int) -> int:
    return bisect.bisect_right(SIZE_BANDS, n)


def p_two_sided(z: float) -> float:
    return math.erfc(abs(z) / math.sqrt(2.0))


def bh_q(ps: list[float]) -> list[float]:
    """Benjamini-Hochberg q-values, in the order given."""
    m, q, best = len(ps), [1.0] * len(ps), 1.0
    order = sorted(range(m), key=lambda i: ps[i])
    for k in range(m - 1, -1, -1):
        i = order[k]
        best = min(best, ps[i] * m / (k + 1))
        q[i] = best
    return q


def _base(r: dict) -> float:
    """What the count would have been had the name moved with its source (`before` when it stands alone)."""
    return r.get("expected") or r["before"]


def _turnover(r: dict) -> float:
    """Roles that moved either way in the window. `closed` is derived, so a clean-up cannot enter."""
    return float((r["opened"] or 0) + (r["closed"] or 0))


def noise_ratio(r: dict) -> float:
    """The change in units of what this employer's own turnover in the window would cause by chance."""
    if not r.get("before"):
        return 0.0
    return _raw(r["before"], r["after"]) / math.sqrt(max(_turnover(r) / r["before"], 0.02))


def cross_section(rows: list[dict], history: dict) -> list[dict]:
    """Score one window's names against each other. Adds `s`, `z` (None when not tested) and the
    group they were compared with. `rows`: {"name", "sector", **change()}; `history`: {name: earlier
    weeks as returned here, oldest first}.

    1. The change is stabilised and divided by the name's own spread: the larger of what its
       turnover implies, its past weekly moves, and half its largest past move. A name that has
       swung like this before is not unusual when it does it again.
    2. The median of its sector and size (sector, then market, under MIN_GROUP names) is taken off.
    3. A robust spread over all names, never below 1, absorbs whatever noise is left."""
    clean = [r for r in rows if r.get("mark") in (None, "shared_move") and r.get("before")]
    if len(clean) < MIN_GROUP:
        return [dict(r, s=None, z=None, against=None) for r in rows]
    rates: dict = {}
    for r in clean:
        rates.setdefault(_band(r["before"]), []).append(_turnover(r) / r["before"])
    band_rate = {b: max(statistics.median(v), 0.02) for b, v in rates.items()}
    scored = []
    for r in clean:
        past = [h for h in history.get(r["name"], []) if h.get("mark") in (None, "shared_move") and h.get("before")][-OWN_WEEKS:]
        n0 = r["before"]
        rate = ((sum(_turnover(h) for h in past) + 2 * band_rate[_band(n0)] * n0)
                / (sum(h["before"] for h in past) + 2 * n0))
        moves = [_raw(_base(h), h["after"]) ** 2 for h in past]
        if moves:
            rate = max(rate, (sum(moves) + 4 * rate) / (len(moves) + 4), max(moves) / 4)
        scored.append((r, _raw(_base(r), r["after"]) / math.sqrt(rate), len(past)))
    cells: dict = {}
    for r, s, _n in scored:
        for k in ((r.get("sector"), _band(r["before"])), (r.get("sector"),), ()):
            cells.setdefault(k, []).append(s)
    adj = []
    for r, s, n in scored:
        for k, name in (((r.get("sector"), _band(r["before"])), "sector and size"), ((r.get("sector"),), "sector"), ((), "market")):
            if len(cells[k]) >= MIN_GROUP and (k == () or r.get("sector")):
                break
        # The median of a small group is itself noisy; its variance is added to the name's own.
        adj.append((r, s, n, (s - statistics.median(cells[k])) / math.sqrt(1 + 1.57 / len(cells[k])), name))
    mid = statistics.median(a[3] for a in adj)
    spread = max(1.0, 1.4826 * statistics.median(abs(a[3] - mid) for a in adj))
    out = {}
    for r, s, n, a, name in adj:
        out[r["name"]] = dict(r, s=round(s, 3), z=round((a - mid) / spread, 3) if n >= MIN_OWN_WEEKS else None,
                              against=name, own_weeks=n)
    return [out.get(r["name"], dict(r, s=None, z=None, against=None, own_weeks=0)) for r in rows]


def _binom_cdf(x: int, n: int, p: float) -> float:
    if p <= 0:
        return 1.0
    if p >= 1:
        return 1.0 if x >= n else 0.0
    lp, lq = math.log(p), math.log1p(-p)
    return min(1.0, sum(math.exp(math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1) + k * lp + (n - k) * lq)
                        for k in range(0, x + 1)))


def _stopped(names: dict) -> dict:
    """{name: test} of openings having stopped: the last two weeks' share of eight weeks' openings,
    against the same share in the name's sector (market under MIN_GROUP names). Bursty posters are
    tested on proportionally fewer openings. Needs every week clean and 5 openings a week before."""
    ok = {n: w for n, w in names.items() if len(w["weeks"]) == 8 and all(x.get("opened") is not None for x in w["weeks"])
          and all((x.get("days_read") or 0) >= 6 for x in w["weeks"][-2:])}
    # The usual share is a median over names, not a sum of roles: one large employer opening
    # thousands would otherwise make everybody else look stopped.
    shares: dict = {}
    for w in ok.values():
        recent, prior = sum(x["opened"] for x in w["weeks"][-2:]), sum(x["opened"] for x in w["weeks"][:6])
        if prior >= 30:
            for k in (w.get("sector"), None):
                shares.setdefault(k, []).append(recent / (recent + prior))
    out = {}
    for n, w in ok.items():
        weekly = [x["opened"] for x in w["weeks"][:6]]
        prior, recent = sum(weekly), sum(x["opened"] for x in w["weeks"][-2:])
        if prior < 30 or w["weeks"][-1].get("mark") not in (None, "small"):
            continue
        g = shares[w.get("sector")] if w.get("sector") and len(shares[w.get("sector")]) >= MIN_GROUP else shares[None]
        share = statistics.median(g) if len(g) >= MIN_GROUP else 0.25
        burst = max(1.0, statistics.variance(weekly) / (prior / 6.0))
        p = _binom_cdf(math.ceil(recent / burst), max(1, round((prior + recent) / burst)), share)
        out[n] = {"p": p, "opened_2w": recent, "opened_prior_6w": prior, "expected_2w": round(share * (prior + recent), 1)}
    return out


def test_week(rows: list[dict], history: dict, sectors: Optional[dict] = None) -> dict:
    """One window's flags. Every test of the week (rise or fall, openings stopped) is corrected
    together, so `q` holds for the page as a whole.

    {"rows": rows with s, z, q, unusual; "stopped": {name: {..., q}}, "n_tested", "n_flagged"}"""
    scored = cross_section(rows, history)
    stop = _stopped({r["name"]: {"sector": r.get("sector"), "weeks": (history.get(r["name"], []) + [r])[-8:]} for r in rows})
    tests = [(r["name"], "change", p_two_sided(r["z"])) for r in scored if r["z"] is not None]
    tests += [(n, "stopped", t["p"]) for n, t in stop.items()]
    q = {(n, k): round(v, 4) for (n, k, _p), v in zip(tests, bh_q([t[2] for t in tests]))}
    for r in scored:
        r["q"] = q.get((r["name"], "change"))
        r["unusual"] = bool(r["q"] is not None and r["q"] <= Q_FLAG and abs(r["after"] - _base(r)) >= MIN_MOVE)
    for n, t in stop.items():
        t["q"] = q[(n, "stopped")]
    # Fewer openings than expected is a slowdown; "stopped" needs next to none.
    stopped = {n: t for n, t in stop.items() if t["q"] <= Q_FLAG and t["opened_2w"] <= STOP_RATIO * t["expected_2w"]}
    return {"rows": scored, "stopped": stopped, "n_tested": len({t[0] for t in tests}), "n_tests": len(tests),
            "n_flagged": len({r["name"] for r in scored if r["unusual"]} | set(stopped))}


def week_ends(first: _dt.date, last: _dt.date) -> list[_dt.date]:
    """Every Wednesday with a full week behind it, oldest first."""
    d = last - _dt.timedelta(days=(last.weekday() - WEEKDAY) % 7)
    out = []
    while d - _dt.timedelta(days=7) >= first:
        out.append(d)
        d -= _dt.timedelta(days=7)
    return out[::-1]


def _event(kind: str, day: str, magnitude: float, **basis) -> dict:
    q = basis.pop("q", None)
    return {"type": kind, "date": day, "magnitude": round(magnitude, 2), "q": q, "basis": basis}


def week_events(tested: dict) -> dict:
    """{name: events} of one tested week: unusual rise, fall or removal, and openings stopped."""
    out: dict = {}
    for r in tested["rows"]:
        if r["unusual"]:
            net = r["after"] - _base(r)
            kind = "surge" if net > 0 else "mass_removal" if -net >= REMOVAL_SHARE * r["before"] else "fall"
            out.setdefault(r["name"], []).append(_event(
                kind, r["end"], r["chg_pct"], q=r["q"], before=r["before"], after=r["after"], opened=r["opened"],
                closed=r["closed"], against=r["against"], z=r["z"], n_tested=tested["n_tested"],
                **({"known": r["known"]} if r.get("known") else {}), **({"mark": r["mark"]} if r.get("mark") else {})))
    for n, t in tested["stopped"].items():
        end = next(r["end"] for r in tested["rows"] if r["name"] == n)
        out.setdefault(n, []).append(_event(
            "freeze", end, -100.0 * (1 - t["opened_2w"] / t["expected_2w"]) if t["expected_2w"] else -100.0, q=t["q"],
            opened_2w=t["opened_2w"], opened_prior_6w=t["opened_prior_6w"], expected_2w=t["expected_2w"],
            n_tested=tested["n_tested"]))
    return out


def weekly(panel: Panel, groups: dict, sectors: dict, last: _dt.date, held=None, shared=None) -> dict:
    """The whole universe, week by week: {"weeks": {end: tested week}, "history": {name: weeks},
    "events": {name: [...]}}. `groups`: {name: [companies]}. `held(end, days)` may give employers to
    leave out of a window, `shared(end, days)` the ratio of a source that moved as one."""
    first = panel.first_day(c for cs in groups.values() for c in cs)
    hist: dict = {n: [] for n in groups}
    events: dict = {n: [] for n in groups}
    weeks: dict = {}
    still: set = set()
    if first is not None:
        for end in week_ends(_dt.date.fromordinal(first), last):
            out = held(end, 7) if held else None
            ratios = shared(end, 7) if shared else None
            rows = [{"name": n, "sector": sectors.get(n), **change(panel, cs, end, 7, out, ratios)} for n, cs in groups.items()]
            t = weeks[end.isoformat()] = test_week(rows, hist)
            for n, evs in week_events(t).items():
                # Openings that stay stopped are one event, dated when they stopped.
                events[n] += [e for e in evs if e["type"] != "freeze" or n not in still]
            still = set(t["stopped"])
            for r in t["rows"]:
                hist[r["name"]].append(r)
    return {"weeks": weeks, "history": hist, "events": events}


# ------------------------------------------------------------------------- against itself
def own_z(value: Optional[float], earlier: list[Optional[float]], day: Optional[_dt.date] = None) -> dict:
    """This week's change against the name's own earlier weeks: `earlier` are NON-overlapping weekly
    changes, None where withheld. Needs MIN_Z_WEEKS clean ones; until then `z` is None and
    `possible_from` is the first date it can exist if every coming week is clean."""
    base = [v for v in earlier if v is not None]
    short = MIN_Z_WEEKS - len(base)
    if short > 0:
        return {"z": None, "weeks": len(base), "reason": f"history_short:{len(base)}_of_{MIN_Z_WEEKS}",
                "possible_from": (day + _dt.timedelta(days=7 * short)).isoformat() if day else None}
    if value is None:
        return {"z": None, "weeks": len(base), "reason": "no_current_change", "possible_from": None}
    sd = max(statistics.stdev(base), 1.0)       # percentage points: a flat history must not inflate z
    return {"z": round((value - statistics.fmean(base)) / sd, 2), "weeks": len(base), "reason": None, "possible_from": None}


def momentum(panel: Panel, companies: list, day: _dt.date, shared=None) -> Optional[dict]:
    """Changes over 7, 28 and 90 days ending `day`, with the numbers they came from."""
    if panel.first_day(companies) is None:
        return None
    c = {n: change(panel, companies, day, n, shared=shared(day, n) if shared else None) for n in (7, 28, 90)}
    earlier = [x["raw_pct"] if x["mark"] in (None, "shared_move") else None
               for k in range(1, 27) for x in [change(panel, companies, day - _dt.timedelta(days=7 * k), 7)]]
    z = own_z(c[7]["raw_pct"] if c[7]["mark"] in (None, "shared_move") else None, earlier, day)
    level = sum((panel.reading(co, day.toordinal()) or (0, 0))[1] for co in companies)
    return {"as_of": day.isoformat(), "open_roles": level,
            "chg_7d_pct": c[7]["chg_pct"], "chg_28d_pct": c[28]["chg_pct"], "chg_90d_pct": c[90]["chg_pct"],
            "changes": {f"{n}d": v for n, v in c.items()},
            "z_7d": z["z"], "z_weeks": z["weeks"], "z_blank_reason": z["reason"], "z_possible_from": z["possible_from"],
            "net_openings_7d": c[7]["net"], "opened_7d": c[7]["opened"], "closed_7d": c[7]["closed"], "mark": c[7]["mark"]}


# ------------------------------------------------------------------------- places and mix
def is_place(key) -> bool:
    return not JUNK_PLACE_RE.match(str(key or "").strip())


def _keys(row: dict, col: str) -> dict:
    return {k: int(n or 0) for k, n in (row.get(col) or {}).items()}


def _fisher_more(a: int, n1: int, b: int, n2: int) -> float:
    """P(at least `a` of n1) when `a`+`b` successes fall at random over n1+n2 (one-sided)."""
    k, n = a + b, n1 + n2
    if not n1 or not n2 or not k:
        return 1.0
    c = lambda x, y: math.lgamma(x + 1) - math.lgamma(y + 1) - math.lgamma(x - y + 1)      # noqa: E731
    base = c(n, k)
    return min(1.0, sum(math.exp(c(n1, i) + c(n2, k - i) - base) for i in range(a, min(k, n1) + 1) if k - i <= n2))


def mix_events(rows: list[dict], ours: Iterable = (), window: int = MIX_WINDOW) -> list[dict]:
    """new_geography and leadership_hiring from the entity's daily mix (observed days, oldest first).

    `ours` are the days our own reading or tagging changed (a new board, an unconfirmed jump, a
    re-tag): an event whose window holds one is not emitted. Places must already be resolved
    (city_resolver.label); text that is not a place is dropped here too.

    A place is new when it held no role on any read day of the `window` days before and holds
    NEW_GEO_MIN or more now. Leadership hiring: the lead_exec share is higher than `window` days
    ago by an exact test (p <= LEAD_P) and at least three roles were added."""
    rows = sorted((r for r in rows if r.get("observed", True)), key=lambda r: _d(r["d"]))
    ours = sorted(_d(x) for x in ours if not isinstance(x, PlaceDay))       # roles left the country counts, none was added
    out, seen_place, last_lead = [], set(), None
    for i, r in enumerate(rows):
        t = _d(r["d"])
        lo = t - _dt.timedelta(days=window)
        prior = [x for x in rows[:i] if lo <= _d(x["d"]) < t]
        if len(prior) < window * 0.7 or (t - _d(prior[0]["d"])).days < window - TOL_DAYS:
            continue
        if any(lo < x <= t for x in ours):
            continue
        for col, label in (("by_country", "country"), ("by_city", "city")):
            before = set().union(*[{k for k, n in _keys(x, col).items() if n} for x in prior])
            for k, n in _keys(r, col).items():
                if n >= NEW_GEO_MIN and k not in before and (label, k) not in seen_place and is_place(k):
                    out.append(_event("new_geography", t.isoformat(), n, scope=label, place=k, roles=n, window_days=window))
                    seen_place.add((label, k))
        a, b = _keys(r, "by_seniority"), _keys(prior[0], "by_seniority")
        now, then, n1, n2 = a.get(LEAD_KEY, 0), b.get(LEAD_KEY, 0), sum(a.values()), sum(b.values())
        if now - then >= 3 and (last_lead is None or (t - last_lead).days >= window):
            p = _fisher_more(now, n1, then, n2)
            if p <= LEAD_P:
                out.append(_event("leadership_hiring", t.isoformat(), now - then, lead_now=now, lead_before=then,
                                  roles_now=n1, roles_before=n2, p=round(p, 6)))
                last_lead = t
    return out


def mix_shift(rows: list[dict], col: str, recent_days: int = 7, base_days: int = 28, top: int = 5,
              min_share: float = 5.0, min_days: int = 4, ours: Iterable = ()) -> dict:
    """How the entity's role mix on `col` (by_function, by_skill, by_country, ...) moved.

    Share = key's roles over all roles in that dimension, pooled over the observed days of each
    window: the last `recent_days` against the `base_days` before them. Shift = recent share minus
    base share in percentage points. Keys under `min_share` percent in both windows are ignored; a
    window with fewer than `min_days` observed days, or one of our own changes (`ours`) inside
    them, returns no shift and `reason` says so. Descriptive: a skill column counts roles
    mentioning the skill, so shares do not sum to 100."""
    rows = sorted((r for r in rows if r.get("observed", True) and r.get(col)), key=lambda r: _d(r["d"]))
    if not rows:
        return {"col": col, "shifts": [], "reason": "no_observed_days"}
    last = _d(rows[-1]["d"])
    lo = last - _dt.timedelta(days=recent_days + base_days)
    hit = [x for x in (_d(o) for o in ours if col == "by_country" or not isinstance(o, PlaceDay)) if lo < x <= last]
    if hit:
        return {"col": col, "shifts": [], "reason": f"source_change:{max(hit).isoformat()}"}
    rec = [r for r in rows if last - _dt.timedelta(days=recent_days) < _d(r["d"]) <= last]
    base = [r for r in rows if lo < _d(r["d"]) <= last - _dt.timedelta(days=recent_days)]
    if len(rec) < min_days or len(base) < min_days:
        return {"col": col, "shifts": [], "reason": f"history_short:{len(rec)}_recent_{len(base)}_base_days"}

    def share(win):
        tot, agg = 0, {}
        for r in win:
            for k, n in _keys(r, col).items():
                if col in ("by_country", "by_city") and not is_place(k):
                    continue
                agg[k] = agg.get(k, 0) + n
                tot += n
        return {k: 100.0 * n / tot for k, n in agg.items()} if tot else {}

    a, b = share(rec), share(base)
    out = []
    for k in set(a) | set(b):
        ra, rb = a.get(k, 0.0), b.get(k, 0.0)
        if max(ra, rb) >= min_share:
            out.append({"key": k, "share_now": round(ra, 1), "share_before": round(rb, 1), "shift_pp": round(ra - rb, 1)})
    out.sort(key=lambda x: -abs(x["shift_pp"]))
    return {"col": col, "recent_days": recent_days, "base_days": base_days, "shifts": out[:top], "reason": None}


# ------------------------------------------------------------------------- the screen
def percentile(value: Optional[float], population: list[float]) -> Optional[float]:
    """Share of `population` at or below `value`, 0-100. None when either side is missing."""
    pop = [p for p in population if p is not None]
    if value is None or not pop:
        return None
    return round(100.0 * sum(1 for p in pop if p <= value) / len(pop), 1)


VIEWS = {"all": lambda r: True, "unusual": lambda r: r["unusual"] or r["openings_stopped"],
         "rising": lambda r: (r.get("chg_7_pct") or 0) > 0, "falling": lambda r: (r.get("chg_7_pct") or 0) < 0,
         "stopped": lambda r: r["openings_stopped"]}


def _evidence(r: dict) -> tuple:
    """Sort key: flagged names first, then by how strong the evidence is. A small or withheld name
    never sits above a tested one, however large its percentage looks."""
    tier = (0 if r["unusual"] or r["openings_stopped"] else 1 if r.get("q") is not None
            else 2 if r.get("mark") is None else 3 if r.get("mark") != "small" else 4)
    q = min(x for x in (r.get("q"), r.get("stopped_q"), 2.0) if x is not None)
    return (tier, q, -abs(r.get("z") or 0), -(r.get("open_roles") or 0), str(r.get("ticker") or r.get("name")))


def screen(rows: list[dict], days: int = 30, min_roles: int = 10, sector: Optional[str] = None,
           country: Optional[str] = None, index: Optional[str] = None, sort: str = "evidence",
           limit: int = 50, indices: Optional[dict] = None, tested: Optional[dict] = None,
           view: str = "all", q: str = "", page: int = 1) -> dict:
    """Cross-section of `intel.tickers()` rows. Pure.

    `tested` is `test_week` over the WHOLE universe: z, q and `unusual` are never recomputed on a
    filtered list, because picking the names after seeing them is what makes noise look like news.
    `sort="evidence"` (the default) ranks by strength of evidence, not by percent. Percentiles rank
    inside the screened universe and the sector (groups of MIN_GROUP or more). `index` filters on
    registry index tags ("S&P 500", "Nifty 50", ...), exact, case-blind. When nothing matches,
    `relax` says how many names each filter alone is hiding, largest first."""
    chg_n = f"chg_{days}_pct"
    indices = indices or {}
    scored = {r["name"]: r for r in (tested or {}).get("rows", [])}
    stopped = (tested or {}).get("stopped", {})
    every = []
    for r in rows:
        s = scored.get(r.get("ticker")) or {}
        every.append({**r, "indices": indices.get(str(r.get("ticker") or "").upper(), []), "z": s.get("z"), "q": s.get("q"),
                      "unusual": bool(s.get("unusual")), "against": s.get("against"),
                      "openings_stopped": r.get("ticker") in stopped, "stopped_q": (stopped.get(r.get("ticker")) or {}).get("q")})
    view = view if view in VIEWS else "all"
    text = str(q or "").strip().lower()
    tests = {
        "min_roles": (min_roles if min_roles > 0 else None, lambda r: (r.get("open_roles") or 0) >= min_roles),
        "country": (country, lambda r: str(r.get("country") or "").lower() == str(country).lower()),
        "index": (index, lambda r: str(index).strip().lower() in [t.lower() for t in r["indices"]]),
        "sector": (sector, lambda r: str(r.get("sector") or "").lower() == str(sector).lower()),
        "view": (view if view != "all" else None, VIEWS[view]),
        "q": (text or None, lambda r: text in f"{r.get('ticker')} {r.get('name')}".lower())}
    on = {k: f for k, (v, f) in tests.items() if v}
    base = [r for r in every if all(f(r) for k, f in on.items() if k in ("min_roles", "country", "index"))]
    pool7 = [r["chg_7_pct"] for r in base if r.get("chg_7_pct") is not None]
    pooln = [r[chg_n] for r in base if r.get(chg_n) is not None]
    by_sector: dict = {}
    for r in base:
        by_sector.setdefault(r.get("sector") or "", []).append(r)
    for r in base:
        peers = by_sector[r.get("sector") or ""] if r.get("sector") else []
        p7 = [x["chg_7_pct"] for x in peers if x.get("chg_7_pct") is not None]
        r["universe_pctile_7d"] = percentile(r.get("chg_7_pct"), pool7) if len(pool7) >= MIN_GROUP else None
        r["universe_pctile_n"] = percentile(r.get(chg_n), pooln) if len(pooln) >= MIN_GROUP else None
        r["sector_pctile_7d"] = percentile(r.get("chg_7_pct"), p7) if len(p7) >= MIN_GROUP else None
    hit = [r for r in base if all(f(r) for f in on.values())]
    relax = []
    if not hit:
        relax = sorted(({"filter": k, "value": tests[k][0], "rows": n} for k in on
                        for n in [sum(all(f(r) for j, f in on.items() if j != k) for r in every)] if n), key=lambda x: -x["rows"])
    key = sort if sort in ("chg_7_pct", chg_n, "open_roles", "universe_pctile_7d", "sector_pctile_7d") else "evidence"
    hit.sort(key=_evidence if key == "evidence" else lambda r: (r.get(key) is None, -(r.get(key) or 0)))
    limit = max(1, min(limit, 500))
    pages = max(1, -(-len(hit) // limit))
    page = max(1, min(int(page or 1), pages))
    n_t, n_f = (tested or {}).get("n_tested", 0), (tested or {}).get("n_flagged", 0)
    return {"days": days, "min_roles": min_roles, "universe": len(pool7), "sort": key, "view": view,
            "rows": hit[(page - 1) * limit:page * limit], "total": len(hit), "page": page, "pages": pages, "relax": relax,
            "n_tested": n_t, "n_flagged": n_f, "expected_by_chance": round(Q_FLAG * n_f, 1),
            "note": (f"Change on the same employers at both dates. {n_t} names were tested this week and {n_f} flagged at a "
                     f"false discovery rate of {Q_FLAG:.0%}: about one flag in ten is chance. A percentile needs a group of "
                     f"{MIN_GROUP}. Hiring moves over weeks: a screen is a watchlist filter, not a trading signal.")}


def signals(panel: Panel, companies: list, day: Optional[_dt.date], events: Optional[list] = None,
            mix_rows: Optional[list[dict]] = None, ours: Iterable = (), shared=None, tested: bool = False,
            as_of_events_days: int = 90) -> dict[str, Any]:
    """Everything for one entity: changes, the week's dated events and how its mix moved."""
    m = momentum(panel, companies, day, shared) if day else None
    ev = list(events or []) + (mix_events(mix_rows, ours) if mix_rows else [])
    if day:
        cut = (day - _dt.timedelta(days=as_of_events_days)).isoformat()
        ev = [e for e in ev if e["date"] >= cut]
    shifts = {c: mix_shift(mix_rows, c, ours=ours) for c in ("by_function", "by_skill", "by_country")} if mix_rows else {}
    return {"momentum": m, "events": sorted(ev, key=lambda e: (e["date"], e["type"])), "mix_shift": shifts,
            "tested": tested,
            "note": ("A change compares the same employers at both dates and is withheld, with a reason, when our own reading "
                     "changed. Rises, falls and stopped openings are published for weeks ending Wednesday and only when they "
                     "survive a test against every listed name that week (q is the false discovery rate)."
                     + ("" if tested else " This entity is not a listed name, so those tests do not apply to it.")
                     + " Events are dated observations, never forecasts.")}

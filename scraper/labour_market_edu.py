"""Universities workspace endpoints: lm_programmes, lm_programme, lm_programme_compare, lm_curriculum,
lm_unit, lm_unit_compare, lm_match, lm_skill_groups.

Registered into labour_market.ENDPOINTS (see the last line). Same rules as labour_market.py:
answers come from the in-memory FeedIndex, `scraped_at` is never "posted on", sourced and
inferred are labelled apart, and a number we cannot state is null with a reason. The only SQL is
ONE bounded aggregate over live entry-level rows (stated entry salary, named graduating years),
cached for six hours like labour_market.salary_table.

A programme (programmes.py) maps to the job functions/categories its graduates enter and the
skills it teaches. A unit (campus, school or department) is whatever the university defines: a
name, the cities it recruits in and the programmes it runs, taken from the user's uploaded
documents or picks, never from a built-in list of institutions. Demand is the live roles in
those categories: an estimate of the market a graduate faces, not a count of jobs only that
programme qualifies for, and never a placement figure. When a niche programme has too few roles
the view is widened in steps (programme, discipline, parent function) and the step is reported.
"""
from __future__ import annotations

import threading
import time

import numpy as np

import feed_index
import labour_market as lm
import programmes as catalogue

EDU_RANK = {"high_school": 0, "diploma": 1, "associate": 1, "bachelors": 2, "masters": 3, "phd": 4, "doctorate": 4}
LEVEL_ORDER = ["ug", "pg", "diploma", "certificate", "doctoral"]
MAX_TAUGHT = 200
MAX_COMPARE = 6
MAX_FIELDS = 60
MIN_ROLES = 30          # below this many entry roles a programme view is widened one step
MAX_UNITS = 6
STUDENT_TYPES = ("internship", "apprenticeship", "trainee", "new_grad_program")
AGG_TTL = 6 * 3600
PROGRAMME_NOTE = ("A programme is mapped to the job functions and categories its graduates usually enter, "
                  "so demand is the live roles in those categories: an estimate of the market a graduate "
                  "faces, not a count of jobs only this programme qualifies for.")


# ---------------------------------------------------------------------------------------
# One cached aggregate for what the in-memory index does not carry: stated pay and named batches
# ---------------------------------------------------------------------------------------
_AGG = {"at": 0.0, "data": None}
_AGG_LOCK = threading.Lock()


def edu_aggregates(conn) -> dict:
    """{"salary": {(function, scope): [{currency, period, p25, median, p75, n}]}, "batch": {(function, year): n}}
    over live non-aggregator ENTRY-level roles (intern, new grad, junior titles). Cached 6 h; {} on failure."""
    with _AGG_LOCK:
        if _AGG["data"] is not None and time.time() - _AGG["at"] < AGG_TTL:
            return _AGG["data"]
    out = {"salary": {}, "batch": {}}
    if conn is None:
        return out
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT split_part(category_path, '/', 1), LOWER(location_scope), salary_currency, salary_period, COUNT(*),
                       percentile_cont(0.25) WITHIN GROUP (ORDER BY (salary_min + COALESCE(salary_max, salary_min)) / 2.0),
                       percentile_cont(0.5) WITHIN GROUP (ORDER BY (salary_min + COALESCE(salary_max, salary_min)) / 2.0),
                       percentile_cont(0.75) WITHIN GROUP (ORDER BY (salary_min + COALESCE(salary_max, salary_min)) / 2.0)
                FROM jobs
                WHERE is_active AND NOT COALESCE(is_aggregator, FALSE) AND salary_min > 0
                  AND LOWER(role_type) IN ('internship', 'new_grad', 'junior')
                  AND salary_currency IS NOT NULL AND salary_period IS NOT NULL AND location_scope IS NOT NULL
                  AND category_path IS NOT NULL
                GROUP BY 1, 2, 3, 4 HAVING COUNT(*) >= 5;""")
            for fn, sc, cur_, per, n, p25, med, p75 in cur.fetchall():
                out["salary"].setdefault((fn, sc), []).append(
                    {"currency": cur_, "period": per, "p25": lm._r(p25, 2), "median": lm._r(med, 2), "p75": lm._r(p75, 2), "n": int(n)})
            cur.execute("""
                SELECT split_part(category_path, '/', 1), y, COUNT(*)
                FROM jobs, LATERAL unnest(grad_years) AS y
                WHERE is_active AND NOT COALESCE(is_aggregator, FALSE) AND grad_years IS NOT NULL
                  AND LOWER(role_type) IN ('internship', 'new_grad', 'junior') AND category_path IS NOT NULL
                  AND y BETWEEN 2024 AND 2032
                GROUP BY 1, 2;""")
            for fn, y, n in cur.fetchall():
                out["batch"][(fn, int(y))] = int(n)
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        return _AGG["data"] or out
    with _AGG_LOCK:
        _AGG.update(at=time.time(), data=out)
    return out


# ---------------------------------------------------------------------------------------
def lm_programmes(ctx, conn, query):
    """The catalogue: tiers, search and one programme's detail. No live demand figures."""
    pid = lm._q1(query, "id")
    if pid:
        p = catalogue.get(pid)
        if not p:
            raise ValueError(f"Unknown programme {pid!r}. Use lm_programmes to list ids.")
        view = catalogue.programme_view(p)
        view["taught"] = catalogue.skills_of(p, lm._q1(query, "specialisation"))
        view["education_req"] = {lv: catalogue.education_req(lv) for lv in p["levels"]}
        return {"programme": view, "meta": catalogue.meta()}
    level = lm._q1(query, "plevel").lower()
    disc = lm._q1(query, "discipline").lower()
    q = lm._q1(query, "q")
    limit = lm._int(lm._q1(query, "limit"), 500, 1, 500)
    if q:
        rows = catalogue.search(q, level, limit)
    else:
        rows = [catalogue.programme_view(p, full=False) for p in catalogue.all_programmes() if not level or level in p["levels"]]
    if disc:
        rows = [r for r in rows if r["discipline"] == disc]
    discs = []
    for d in catalogue.disciplines():
        n = sum(1 for p in catalogue.all_programmes() if p["discipline"] == d["id"] and (not level or level in p["levels"]))
        if n:
            discs.append({"id": d["id"], "name": d["name"], "group": d["group"], "programmes": n})
    lv = [dict(x, programmes=sum(1 for p in catalogue.all_programmes() if x["id"] in p["levels"])) for x in catalogue.levels()]
    return {"levels": lv, "disciplines": discs, "programmes": rows[:limit], "total": len(rows),
            "specialisations": sum(r["specialisation_count"] for r in rows), "meta": catalogue.meta(),
            "method": "A reviewed generic taxonomy on the Indian regulators' degree names (see meta.sources). "
                      "Taught skills are a generic reading of each field, to be replaced by an uploaded syllabus."}


# ---------------------------------------------------------------------------------------
def _roots():
    import taxonomy
    return set(taxonomy.ROOT_CATEGORIES)


def _resolve(query):
    """(programme | None, name, taught keys, functions, categories, plevel, spec)."""
    pid = lm._q1(query, "programme").lower()
    spec = lm._q1(query, "specialisation")
    plevel = lm._q1(query, "plevel").lower()
    p = None
    if pid:
        p = catalogue.get(pid)
        if not p:
            raise ValueError(f"Unknown programme {pid!r}. Use lm_programmes to list ids.")
    taught = [t.lower() for t in lm._list(query, "taught")]
    funcs = [f.lower() for f in lm._list(query, "pfunction")]
    cats = [c.lower() for c in lm._list(query, "pcategory")]
    if p:
        # An explicit taught= list replaces the catalogue's (a university that edited or uploaded
        # its own skills is measured on those, not on the generic reading of the field).
        taught = taught or catalogue.skills_of(p, spec)
        funcs = funcs or list(p["functions"])
        cats = cats or list(p["categories"])
        if plevel and plevel not in p["levels"]:
            raise ValueError(f"{p['name']} is not offered at level {plevel!r}; levels: {', '.join(p['levels'])}.")
        plevel = plevel or next(l for l in LEVEL_ORDER if l in p["levels"])
    roots = _roots()
    for f in funcs:
        if f not in roots:
            raise ValueError(f"Unknown function {f!r}.")
    name = p["name"] if p else (lm._q1(query, "name") or "Custom programme")
    return p, name, list(dict.fromkeys(taught))[:MAX_TAUGHT], funcs, cats, plevel, spec


def _parents(cats) -> list:
    """The two-segment categories a list of paths sits in, order kept."""
    return list(dict.fromkeys("/".join(c.split("/")[:2]) for c in cats))


def _pinned(ladder, query, widen):
    """basis=<step>: use that step of the ladder and no other. The evidence drawer sends back the step a card
    used, so narrowing the card to one city cannot pick a different set of roles."""
    basis = lm._q1(query, "basis").strip().lower()
    step = [x for x in ladder if x[0] == basis]
    if basis and not step:
        raise ValueError(f"basis must be one of: {', '.join(x[0] for x in ladder)}.")
    return (step, False) if step else (ladder, widen)


def _selection(ctx, conn, query, funcs, cats, p=None):
    """(sel at entry level, sel over every level, defaults used, widening info).

    The ladder is the programme's own categories (leaves where the taxonomy has them), the categories those
    leaves sit in, the discipline's categories, then the parent functions; the first step with MIN_ROLES entry roles wins, else the widest. Explicit
    function/category filters or widen=off pin the first step. The step used is always reported."""
    explicit = {d for d in ("function", "category") if lm._list(query, d)}
    ladder = []
    if cats and lm._q1(query, "scope", "category") != "function":
        ladder.append(("programme categories", {"category": cats}))
        parents = _parents(cats)
        if set(parents) != set(cats):
            ladder.append(("wider categories", {"category": parents}))
        d = catalogue.discipline(p["discipline"]) if p else None
        if d and set(d["categories"]) - set(parents):
            ladder.append(("discipline categories", {"category": list(dict.fromkeys(parents + d["categories"]))}))
    if funcs:
        ladder.append(("parent functions", {"function": funcs}))
    first = ladder[0][0] if ladder else None
    if explicit or not ladder:
        sel = lm.parse_filters(ctx, conn, query, defaults=dict({}, level=["entry"]))
        sel_all = lm.parse_filters(ctx, conn, query, defaults={}, skip=("level",))
        return sel, sel_all, {}, {"used": "your filters", "steps": [], "min_roles": MIN_ROLES, "widened": False, "note": None}
    widen = lm._q1(query, "widen", "on") != "off"
    ladder, widen = _pinned(ladder, query, widen)
    steps, chosen = [], None
    for label, d in ladder:
        sel = lm.parse_filters(ctx, conn, query, defaults=dict(d, level=["entry"]))
        n = int(len(sel.rows[ctx.noagg[sel.rows]]))
        steps.append({"basis": label, "entry_roles": n})
        chosen = (label, d, sel)
        if n >= MIN_ROLES or not widen:
            break
    label, d, sel = chosen
    sel_all = lm.parse_filters(ctx, conn, query, defaults=d, skip=("level",))
    info = {"used": label, "steps": steps, "min_roles": MIN_ROLES, "widened": label != first,
            "note": (f"Only {steps[0]['entry_roles']} entry-level roles matched {first}, so the view was widened to {label} "
                     f"({steps[-1]['entry_roles']} roles). Counts below are for the wider set." if label != first and len(steps) > 1 else None)}
    return sel, sel_all, d, info


def _own_filters(sel, query):
    """`ignored` lists what the caller typed that matched nothing. A category from the programme's own mapping
    that no live role carries today is not their mistake."""
    sel.ignored = {k: v for k, v in sel.ignored.items() if lm._list(query, k)}
    return sel


def _mix(codes, keys, rows, total, limit=12, label=None):
    return [{"key": k, "label": (label or (lambda x: x))(k), "roles": n, "share": lm._r(n / total) if total else None}
            for k, n in lm.top_counts(codes[rows], keys, limit)]


def split_places(values) -> tuple:
    """Places as the location picker (lm_search kind=location) sends them: 'city:pune',
    'country:germany' or a bare city key -> (city keys, country keys), lower-cased, order kept."""
    cities, countries = [], []
    for v in values or []:
        v = str(v).strip().lower()
        kind, sep, key = v.partition(":")
        if not sep:
            kind, key = "city", v
        key = key.strip()
        if not key:
            continue
        if kind == "country":
            key = lm.COUNTRY_ALIASES.get(key, key)
            if key not in countries:
                countries.append(key)
        elif kind in ("city", "region") and key not in cities:
            cities.append(key)
    return cities, countries


def _filter_places(ctx, conn, base, cities, countries, **kw):
    """parse_filters limited to the chosen places. Cities and countries together mean either
    (a union), not a city that is also inside a listed country."""
    if cities and countries:
        a = lm.parse_filters(ctx, conn, dict(base, city=cities), **kw)
        b = lm.parse_filters(ctx, conn, dict(base, country=countries), **kw)
        return lm.Sel(ctx, a.mask | b.mask, a.applied, a.ignored)
    if cities:
        return lm.parse_filters(ctx, conn, dict(base, city=cities), **kw)
    if countries:
        return lm.parse_filters(ctx, conn, dict(base, country=countries), **kw)
    return lm.parse_filters(ctx, conn, base, **kw)


def _city_order(rows_out: list, priority: list) -> list:
    """Priority places first (in the given order), then the rest by roles."""
    pr = {c: i for i, c in enumerate(priority)}
    return sorted(rows_out, key=lambda r: (pr.get(r["key"], 999), -r["roles"]))


def _growth(ctx, conn, sel):
    """(skill -> (4-week change, "field" | "all_fields" | None), what each covers). The weekly skill table is
    split by category, so a programme's skills are read in its own categories where the four weeks before
    hold enough mentions; otherwise at the same country and level across all fields, marked as the wider figure."""
    keep = {k: v for k, v in sel.applied.items() if k in ("country", "level", "exclude_aggregators")}
    field = sel.applied.get("category") or sel.applied.get("function") or []
    parents = list(dict.fromkeys("/".join(c.split("/")[:2]) for c in field))
    dim = "category" if sel.applied.get("category") else "function"
    own = lm.growth_fn(ctx, conn, lm.Sel(ctx, sel.mask, dict(keep, **{dim: parents}), {})) if parents else (lambda s: None)
    wide = lm.growth_fn(ctx, conn, lm.Sel(ctx, sel.mask, keep, {}))

    def g(skill):
        v = own(skill)
        if v is not None:
            return v, "field"
        v = wide(skill)
        return v, "all_fields" if v is not None else None
    place = " + ".join(lm.label_of("country", c) for c in keep.get("country", [])) or "all countries"
    level = " + ".join(keep.get("level", [])) or "every"
    return g, {"field": ", ".join(lm.category_name(c) for c in parents) or None, "label": f"{place}, {level} level",
               "note": "Read in the programme's own field; a figure marked \"all fields\" had too few mentions there."}


HALF_MIN_SKILLS = 2      # a role naming one skill says nothing about how much of its ask is taught
ADD_MAX = 5
ADD_MIN_SHARE = 0.01     # stop adding when the next skill brings under 1% of scored roles
HOST_MIN_LIFT = 1.2
MAX_COURSES = 150


def wilson(k: int, n: int, z: float = 1.96) -> tuple:
    """95% interval for a share of k in n."""
    if not n:
        return None, None
    p, z2 = k / n, z * z
    mid = (p + z2 / (2 * n)) / (1 + z2 / n)
    half = z * ((p * (1 - p) / n + z2 / (4 * n * n)) ** 0.5) / (1 + z2 / n)
    return max(0.0, mid - half), min(1.0, mid + half)


def _role_cover(ctx, sel, taught, adds=True):
    """How much of each role's own ask is taught, and which skills would change that most.

    A role is scored when it names two or more tracked skills, and is half covered when at least half of
    them are taught. add_first is a greedy pick: each step takes the untaught skill that brings the most
    roles to half covered given the ones already added; ties go to demand, then name, so it is repeatable."""
    sv = ctx.ix.v_skill
    rows = sel.rows[ctx.noagg[sel.rows]]
    codes, owner = lm.csr_take(ctx, rows)
    if len(codes):
        pair = np.unique(owner * (len(sv.values) + 1) + codes)         # a skill listed twice counts once
        owner, codes = pair // (len(sv.values) + 1), pair % (len(sv.values) + 1)
    per = np.bincount(owner, minlength=len(rows)) if len(codes) else np.zeros(len(rows), dtype=np.int64)
    scored = per >= HALF_MIN_SKILLS
    n = int(scored.sum())
    keep = scored[owner] if len(codes) else np.zeros(0, dtype=bool)
    codes, owner = codes[keep], owner[keep]
    is_taught = np.zeros(len(sv.values) + 1, dtype=bool)
    is_taught[[sv.codes[t] for t in taught if t in sv.codes]] = True
    have = np.bincount(owner, weights=is_taught[codes], minlength=len(rows)).astype(np.int64) if len(codes) else np.zeros(len(rows), dtype=np.int64)
    done = scored & (2 * have >= per)
    base = int(done.sum())
    lo, hi = wilson(base, n)
    enough = n >= MIN_ROLES
    out = {"share": lm._r(base / n) if enough else None, "low": lm._r(lo) if enough else None, "high": lm._r(hi) if enough else None,
           "roles": base, "n_scored": n, "n_not_scorable": int(len(rows)) - n, "min_scored": MIN_ROLES,
           "reason": None if enough else f"Only {n} roles name two or more skills; {MIN_ROLES} are needed."}
    want, adds = adds, []
    if enough and want:
        ask = lm.skill_stats(ctx, sel.mask)["roles"]          # every role asking, scored or not: the number the drawer opens
        while len(adds) < ADD_MAX:
            near = ~done[owner] & ~is_taught[codes] & (2 * (have[owner] + 1) >= per[owner])
            gain = np.bincount(codes[near], minlength=len(sv.values))
            best = int(gain.max()) if len(gain) else 0
            if best < max(1, ADD_MIN_SHARE * n):
                break
            pick = min((int(i) for i in np.flatnonzero(gain == best)), key=lambda i: (-int(ask[i]), sv.values[i]))
            is_taught[pick] = True
            have += np.bincount(owner[codes == pick], minlength=len(rows)).astype(np.int64)
            done = scored & (2 * have >= per)
            adds.append({"skill": sv.values[pick], "roles": int(ask[pick]), "share": lm._r(ask[pick] / len(rows)),
                         "adds_roles": best, "reaches": lm._r(int(done.sum()) / n)})
    return out, adds


def parse_courses(raw: str) -> list:
    """`1:python+sql|4:docker+linux` -> [(1, [skills])]: the caller's course numbers and the tracked skills each carries."""
    out = []
    for item in (raw or "").split("|")[:MAX_COURSES]:
        num, sep, sk = item.partition(":")
        if not sep or not num.strip().isdigit():
            continue
        out.append((int(num), list(dict.fromkeys(x.strip().lower() for x in sk.split("+") if x.strip()))[:12]))
    return out


def host_course(ctx, sel, skill: str, courses: list):
    """(course number, mean lift) of the course whose skills are asked together with `skill` most, or
    (None, None): a course needs two tracked skills that these roles ask for, and a mean lift of 1.2."""
    total = sel.total
    mask = np.zeros(ctx.n, dtype=bool)
    mask[ctx.skill_rows(skill)] = True
    mask &= sel.mask
    own = int(mask.sum())
    best = (None, None)
    if not total or not own:
        return best
    lifts: dict = {}
    for num, sks in courses:
        vals = []
        for k in sks:
            if k == skill:
                continue
            if k not in lifts:
                rk = ctx.skill_rows(k)
                nk = int(sel.mask[rk].sum())
                lifts[k] = (int(mask[rk].sum()) * total) / (own * nk) if nk else None
            if lifts[k] is not None:
                vals.append(lifts[k])
        if len(vals) < 2:
            continue
        m = sum(vals) / len(vals)
        if m >= HOST_MIN_LIFT and (best[1] is None or m > best[1]):
            best = (num, m)
    return best[0], (lm._r(best[1], 2) if best[1] is not None else None)


def _skills(ctx, conn, sel, taught, top_n=40, missing_n=15, low_n=15, courses=()):
    """Taught skills against what the selected roles ask. The one place coverage is computed, so the
    curriculum check and the programme view cannot disagree about the same programme."""
    ix = ctx.ix
    st = lm.skill_stats(ctx, sel.mask)
    gfn, growth_basis = _growth(ctx, conn, sel)
    sv = ix.v_skill
    tcodes = [sv.codes[t] for t in taught if t in sv.codes]
    tset = set(tcodes)

    def row(i):
        r = lm.skill_row(ctx, sel, i, lambda s: None)
        r["growth_4w"], r["growth_scope"] = gfn(r["skill"])
        r.pop("top_companies", None)
        r["taught"] = i in tset
        return r
    demand_order = [int(i) for i in np.argsort(-st["roles"], kind="stable") if st["roles"][i] > 0]
    top = [row(i) for i in demand_order[:top_n]]
    missing = [row(i) for i in [i for i in demand_order if i not in tset][:missing_n]]
    emerging = []
    for i in demand_order[:200]:
        if st["roles"][i] < 8:
            continue
        gr, scope = gfn(sv.values[i])
        if gr is not None and gr > 0:
            emerging.append({"skill": sv.values[i], "roles": int(st["roles"][i]), "growth_4w": gr, "growth_scope": scope, "taught": i in tset,
                             "entry_share": lm._r(st["entry"][i] / st["roles"][i])})
    emerging.sort(key=lambda r: -r["growth_4w"])
    cov_mask = np.zeros(ctx.n, dtype=bool)
    for t in taught:
        cov_mask[ctx.skill_rows(t)] = True
    hit = int((cov_mask & sel.mask).sum())
    tagged = int(lm.has_skill(ctx)[sel.rows].sum())
    mentions = int(st["roles"].sum())
    taught_m = int(sum(st["roles"][c] for c in tcodes))
    thresh = max(1, int(0.001 * sel.total))
    low = sorted((c for c in tcodes if st["roles"][c] < thresh), key=lambda c: st["roles"][c])[:low_n]
    half, add_first = _role_cover(ctx, sel, taught)
    for a in add_first:
        a["course"], a["course_lift"] = host_course(ctx, sel, a["skill"], courses)
    return {"half_covered": half, "add_first": add_first, "top": top, "missing": missing, "emerging": emerging[:15],
            "low_demand": [{x: r[x] for x in ("skill", "roles", "share", "new_30d", "growth_4w", "growth_scope")} for r in map(row, low)],
            "taught_rows": [row(c) for c in sorted(tcodes, key=lambda c: -st["roles"][c])],
            "coverage": lm._r(hit / sel.total) if sel.total else None,
            "coverage_of_tagged": lm._r(hit / tagged) if tagged else None,
            "demand_weighted_coverage": lm._r(taught_m / mentions) if mentions else None, "roles_with_skills": tagged,
            "enough": tagged >= MIN_ROLES, "growth_basis": growth_basis,
            "unknown": [t for t in taught if t not in sv.codes]}


def _trend(conn, sel):
    return _trend_of(lm.flow_or_none(conn), sel.applied)


def _trend_of(flow, applied):
    """New entry-level roles per week in the selection's own categories (or functions, when it was widened to
    them): the filters the weekly table can split by, the rest named in `without`. None with no table."""
    field = applied.get("category") or applied.get("function")
    if flow is None or not field:
        return None
    dim = "category" if applied.get("category") else "function"
    filt = {k: set(applied[k]) for k in (dim, "country", "city", "level", "education", "seniority") if applied.get(k)}
    try:
        vec = flow.series(filt)[0][1]
    except Exception:  # noqa: BLE001 - a missing trend must not take the card down
        return None
    c = flow.complete
    lo = max([flow.first_valid] + [flow.city_start(x) for x in filt.get("city", ())] + [c - lm.FLOW_WEEKS])
    without = [k for k in applied if k not in filt and k != "exclude_aggregators"]
    covers = ", ".join(lm.category_name(x) for x in field[:6]) + (" and more" if len(field) > 6 else "")
    return {"unit": "roles first seen by us per week", "weeks": [w.isoformat() for w in flow.weeks[lo:c]],
            "values": [int(x) for x in vec[lo:c]], "growth_4w": lm._r(flow.growth_4w(vec)), "growth_reason": flow.growth_why(vec),
            "categories": list(field), "covers": covers, "without": without,
            "basis": f"{covers}. Boards new to us are left out for their first week."
                     + (f" The {', '.join(without)} filter does not apply here." if without else "")}


FIT_MIN_ROLES = 3        # an employer with fewer scored roles here gets no band
FIT_PRIOR_MIN, FIT_PRIOR_MAX = 2.0, 1000.0


def employer_fit(ctx, rows, taught) -> dict:
    """{company code: {band, scored, taught, missing}}: how much of what an employer asks here is taught.

    The raw figure is taught mentions over all skill mentions in the employer's roles. One role naming one
    taught skill would read 100%, so each figure is pulled towards the average of all employers here with a
    beta-binomial prior whose strength comes from how much employers really differ (method of moments).
    Bands are thirds of the employers with three or more scored roles; the rest say "Too few roles"."""
    ix, sv = ctx.ix, ctx.ix.v_skill
    codes, owner = lm.csr_take(ctx, rows)
    if not len(codes) or not taught:
        return {}
    is_taught = np.zeros(len(sv.values), dtype=bool)
    is_taught[[sv.codes[t] for t in taught if t in sv.codes]] = True
    co = ix.company[rows].astype(np.int64)
    asked = np.bincount(co[owner], minlength=ctx.C + 1).astype(float)
    hit = np.bincount(co[owner], weights=is_taught[codes], minlength=ctx.C + 1)
    named = np.unique(owner)
    scored = np.bincount(co[named], minlength=ctx.C + 1)
    who = np.flatnonzero(asked > 0)
    m, a = asked[who], hit[who]
    N, p0 = m.sum(), hit.sum() / asked.sum()
    spread = p0 * (1 - p0)
    strength = FIT_PRIOR_MAX
    if len(who) > 1 and spread > 0:
        between = (float((m * (a / m - p0) ** 2).sum()) - (len(who) - 1) * spread) / (N - (m * m).sum() / N)
        if between > 0:
            strength = min(FIT_PRIOR_MAX, max(FIT_PRIOR_MIN, spread / between - 1))
    est = (a + strength * p0) / (m + strength)
    ranked = est[scored[who] >= FIT_MIN_ROLES]
    order = np.lexsort((codes, co[owner]))
    sc, so = codes[order], co[owner][order]
    starts = np.searchsorted(so, who)
    out = {}
    for i, c in enumerate(who):
        mine = sc[starts[i]:starts[i] + int(m[i])]
        u, n = np.unique(mine, return_counts=True)
        u = u[np.lexsort((u, -n))]
        band = None
        if scored[c] >= FIT_MIN_ROLES and len(ranked) >= 3:
            below, above = float((ranked < est[i] - 1e-9).mean()), float((ranked > est[i] + 1e-9).mean())
            band = "High" if below >= 0.66 else "Low" if above >= 0.66 else "Medium"
        out[int(c)] = {"band": band, "score": lm._r(est[i]) if band else None, "scored": int(scored[c]),
                       "reason": None if band else "Too few roles" if scored[c] < FIT_MIN_ROLES else "Too few employers to rank",
                       "taught": [sv.values[x] for x in u if is_taught[x]][:4], "missing": [sv.values[x] for x in u if not is_taught[x]][:4]}
    return out


def _core(ctx, conn, query, sel, sel_all, taught, plevel, funcs, limit, home, priority, anywhere, extra_funcs=None):
    """Every demand section for one selection of live rows (a programme or a unit). `anywhere` is the same
    selection without its region filter: roles abroad are counted there, or a home-region filter hides them."""
    ix = ctx.ix
    rows = sel.rows[ctx.noagg[sel.rows]]
    total = int(len(rows))
    all_rows = sel_all.rows[ctx.noagg[sel_all.rows]]
    lv = np.bincount(ctx.lvl[all_rows], minlength=3) if len(all_rows) else np.zeros(3, dtype=np.int64)
    funcs = list(dict.fromkeys(list(funcs) + list(extra_funcs or [])))

    # ---- what employers ask of this graduate --------------------------------------------
    ec, ek = ctx.dim("education")
    edu_keys = {k: i for i, k in enumerate(ek)}
    erow = ec[rows]
    edu = [{"key": k, "label": lm.label_of("education", k), "roles": n, "share": lm._r(n / total) if total else None}
           for k, n in lm.top_counts(erow, ek, 8)]
    req = catalogue.education_req(plevel) if plevel else None
    fit = None
    if req and total:
        rank = EDU_RANK.get(req, 2)
        above = int(sum((erow == edu_keys[k]).sum() for k in ek if EDU_RANK.get(k, -1) > rank))
        fit = {"programme_level": plevel, "level_education": req, "stated_above_level": above,
               "stated_above_share": lm._r(above / total), "unstated": int((erow < 0).sum()),
               "unstated_share": lm._r((erow < 0).sum() / total),
               "note": "Roles that ask for a degree above this level; roles that state nothing are shown apart, never counted as a match."}
    sc, sk = ctx.dim("seniority")
    rt = _mix(sc, sk, rows, total, 8, lambda k: k.replace("_", " ").title())
    intern = sum(r["roles"] for r in rt if r["key"] == "internship")
    gradrole = sum(r["roles"] for r in rt if r["key"] in ("new_grad", "junior"))
    ev = ix.emp_values if hasattr(ix, "emp_values") else ix.v_emp.values
    emp_counts = np.bincount(ix.emp[rows].astype(np.int64), minlength=len(ev)) if total else np.zeros(len(ev), dtype=np.int64)
    emp = [{"key": ev[i], "label": str(ev[i]).replace("_", " ").title(), "roles": int(emp_counts[i]),
            "share": lm._r(emp_counts[i] / total) if total else None}
           for i in np.argsort(-emp_counts, kind="stable")[:8] if emp_counts[i] > 0 and ev[i] != feed_index.NULL]
    student = {t: int(emp_counts[ev.index(t)]) if t in ev else 0 for t in STUDENT_TYPES}
    ac, ak = ctx.dim("arrangement")
    arr = _mix(ac, ak, rows, total, 5, lambda k: k.replace("_", " ").title())

    # ---- where ------------------------------------------------------------------------------
    cc, ck = ctx.dim("country")
    cic, cik = ctx.dim("city")
    countries, cities = [], []
    if total:
        cmet = lm.agg(ctx, rows, cc[rows].astype(np.int64), len(ck) + 1)
        for i in np.argsort(-cmet["roles"], kind="stable")[:40]:
            if cmet["roles"][i] > 0 and ck[i] not in lm.NON_COUNTRY:
                countries.append(dict(key=ck[i], label=lm.label_of("country", ck[i]), **lm.metric_row(cmet, int(i), total)))
        countries = _city_order(countries, split_places(priority)[1])[:12]
        cg = cic[rows].astype(np.int64)
        met = lm.agg(ctx, rows, cg, len(cik) + 1)
        for i in np.argsort(-met["roles"], kind="stable")[:40]:
            if met["roles"][i] <= 0:
                break
            mrows = rows[cg == i]
            ctry = lm.top_counts(cc[mrows], ck, 1)
            cities.append(dict(key=cik[i], label=lm.label_of("city", cik[i]), country=ctry[0][0] if ctry else None,
                               **lm.metric_row(met, int(i), total)))
        cities = _city_order(cities, split_places(priority)[0])[:20]

    # ---- who hires them ----------------------------------------------------------------------
    g30 = lm.growth_window(conn, query, 30)
    abroad = _abroad_rows(ctx, anywhere[0], home)
    stated = abroad[ix.visa[abroad] == 1] if len(abroad) else abroad
    pool = lm._q1(query, "pool")
    if pool not in ("", "abroad"):
        raise ValueError("pool must be abroad (employers of roles abroad that state sponsorship) or absent.")
    prow = stated if pool == "abroad" else rows
    rows_s, b = lm.by_group(prow, ix.company[prow].astype(np.int64), ctx.C + 1)
    cnt = np.diff(b)
    order = [int(c) for c in np.argsort(-cnt, kind="stable")[:limit] if cnt[c] > 0]
    fit_by = employer_fit(ctx, prow, taught)
    fresh = lm.entrants(ctx, rows, 90, lm.new_board_codes(ctx, conn, 90))
    fresh_codes = {c for c, _n, _f in fresh}
    employers = []
    for c in order:
        r = lm.employer_row(ctx, rows_s[b[c]:b[c + 1]], c, g30)
        r["programme_roles"] = int(cnt[c])
        r["fit"] = fit_by.get(c) or {"band": None, "score": None, "scored": 0, "reason": "Too few roles", "taught": [], "missing": []}
        r["new_to_field"] = c in fresh_codes
        employers.append(r)
    new_emp = []
    for c, n, f in fresh[:25]:
        mine = rows[ix.company[rows] == c]
        city = lm.top_counts(cic[mine], cik, 1)
        new_emp.append({"company": ix.v_company.values[c], "roles": n, "first_seen": lm._day(f),
                        "city": city[0][0] if city else None, "hq": lm._attr(ctx, "hq", c)})

    skills = _skills(ctx, conn, sel, taught, courses=parse_courses(lm._q1(query, "courses")))
    skills.pop("taught_rows")

    # ---- pay, batches, trend, visas ----------------------------------------------------------
    agg = edu_aggregates(conn)
    salary = []
    for c in countries[:6]:
        for fn in funcs[:4]:
            for x in agg["salary"].get((fn, c["key"]), [])[:2]:
                salary.append(dict(x, function=fn, country=c["key"], country_label=c["label"]))
    batches = {}
    for (fn, y), n in agg["batch"].items():
        if fn in funcs:
            batches[y] = batches.get(y, 0) + n
    batch_rows = [{"year": y, "roles": n} for y, n in sorted(batches.items())]
    trend = _trend(conn, sel)
    visa_c = []
    for k, n in (lm.top_counts(cc[stated], ck, 10) if len(stated) else []):
        mrows = stated[cc[stated] == ck.index(k)]
        visa_c.append({"key": k, "label": lm.label_of("country", k), "roles": n, "employers": int(len(np.unique(ix.company[mrows]))),
                       "top_employers": [{"company": e, "roles": m} for e, m in lm.top_counts(ix.company[mrows], ix.v_company.values, 3, ctx.C + 1)]})
    mkt = lm.parse_filters(ctx, conn, lm.region_query(query, []), defaults=None)
    return dict(
        entry_roles=total, employers_count=int(len(np.unique(ix.company[rows]))) if total else 0, employers_new=len(fresh), all_levels_roles=int(len(all_rows)), new_30d=int(ctx.newrow[rows].sum()),
        share_of_market=lm._r(len(all_rows) / int(len(mkt.rows[ctx.noagg[mkt.rows]]))) if len(mkt.rows) else None,
        levels={k: lm._r(lv[i] / len(all_rows)) if len(all_rows) else None for i, k in enumerate(lm.LEVELS)},
        education=edu, education_fit=fit, role_types=rt, internship_share=lm._r(intern / total) if total else None,
        graduate_role_share=lm._r(gradrole / total) if total else None, employment_types=emp, student_programmes=student,
        arrangements=arr, countries=countries, cities=cities, employers=employers, new_employers=new_emp,
        taught=taught, taught_unknown=skills.pop("unknown"),
        skills=skills,
        salary_entry=salary,
        salary_note="As STATED in entry-level postings (intern, new graduate, junior titles) that carry pay: lower quartile, median and upper quartile "
                    "of the stated midpoint, with n. Only groups of 5 or more are shown. Never converted between currencies; most postings state no pay.",
        batches=batch_rows,
        batches_note="Entry-level postings that name a graduating year, in the programme's functions. Most postings name none, so this is a floor, not eligibility.",
        trend=trend,
        visa={"home_country": home, "roles_abroad": int(len(abroad)), "roles_stating_sponsorship": int(len(stated)), "countries": visa_c,
              "basis": anywhere[3]["used"],
              "note": "Counts postings outside the home country, whatever the region filter, that STATE visa sponsorship in the text. Inferred likelihood is not used; absence means the posting says nothing."})


def _abroad_rows(ctx, sel, home):
    """Rows of a region-less selection placed in a country other than `home` (remote and unplaced are neither)."""
    rows = sel.rows[ctx.noagg[sel.rows]]
    codes, keys = ctx.dim("country")
    ok = np.array([k != home and k not in lm.NON_COUNTRY for k in keys] + [False], dtype=bool)
    return rows[ok[codes[rows]]]


def _home_of(query):
    """The university's own country (home=), never read off the region filter: a filter says what to look
    at, not where the university is."""
    h = (lm._q1(query, "home") or "india").strip().lower()
    return lm.COUNTRY_ALIASES.get(h, h)


def _priority(query):
    """Cities the user wants listed first (their recruiting cities), in the order given."""
    return [c.lower() for c in lm._list(query, "priority_cities")]    # 'city:x', 'country:y' or a bare city key


def lm_programme(ctx, conn, query):
    p, name, taught, funcs, cats, plevel, spec = _resolve(query)
    if not p and not taught and not funcs and not cats:
        raise ValueError("programme= (a catalogue id) or taught=/pfunction=/pcategory= is required.")
    sel, sel_all, defaults, widening = _selection(ctx, conn, query, funcs, cats, p)
    _own_filters(sel, query)
    limit = lm._int(lm._q1(query, "limit"), 25, 1, 200)
    home = _home_of(query)
    anywhere = _selection(ctx, conn, lm.region_query(query, []), funcs, cats, p)
    core = _core(ctx, conn, query, sel, sel_all, taught, plevel, funcs, limit, home, _priority(query), anywhere)
    return sel.env(
        same_market=catalogue.same_market(p["id"]) if p else [],
        programme=({"id": p["id"], "name": p["name"], "discipline": p["discipline"], "level": plevel,
                    "specialisation": spec or None, "preset_id": p.get("preset_id")} if p else
                   {"id": None, "name": name, "level": plevel or None}),
        scope={"functions": funcs, "categories": cats, "used": defaults, "home_country": home}, widening=widening,
        method=lm.METHOD_ROLES + " " + PROGRAMME_NOTE + " Education is the posting's stated requirement; roles that state none are unstated.",
        **core)


# ---------------------------------------------------------------------------------------
def lm_curriculum(ctx, conn, query):
    """A skill list against demand. With programme= it is the same role set, taught list and coverage as
    lm_programme; with taught= alone it is every role under the filters."""
    taught = [t.lower() for t in lm._list(query, "taught")]
    widening = None
    if lm._list(query, "programmes"):           # several programmes together: the roles and skills lm_unit uses
        sel, _all, widening, toks, own, funcs, cats = _union_selection(ctx, conn, query, lm._list(query, "programmes")[:MAX_FIELDS], [],
                                                                       lm._q1(query, "widen", "on") != "off")
        taught = list(dict.fromkeys(taught or own))[:MAX_TAUGHT]
        prog = {"id": None, "name": ", ".join(t[1] for t in toks[:3]) + (" and more" if len(toks) > 3 else ""), "functions": funcs, "categories": cats, "level": None}
    elif lm._q1(query, "programme") or lm._list(query, "pfunction") or lm._list(query, "pcategory"):
        p, name, taught, funcs, cats, plevel, _spec = _resolve(query)
        sel, _all, _d, widening = _selection(ctx, conn, query, funcs, cats, p)
        prog = {"id": lm._q1(query, "programme").lower() or None, "name": name, "functions": funcs, "categories": cats, "level": plevel or None}
    else:
        prog, taught = None, list(dict.fromkeys(taught))[:MAX_TAUGHT]
        sel = lm.parse_filters(ctx, conn, query)
    if prog:
        _own_filters(sel, query)
    limit = lm._int(lm._q1(query, "limit"), 25, 1, 100)
    k = _skills(ctx, conn, sel, taught, top_n=0, missing_n=limit, low_n=limit, courses=parse_courses(lm._q1(query, "courses")))
    return sel.env(
        roles_with_skills=k["roles_with_skills"], programme=prog, widening=widening, taught=taught, taught_unknown=k["unknown"],
        half_covered=k["half_covered"], add_first=k["add_first"], coverage=k["coverage"], coverage_of_tagged=k["coverage_of_tagged"], demand_weighted_coverage=k["demand_weighted_coverage"],
        growth_basis=k["growth_basis"], enough=k["enough"],
        missing=k["missing"], low_demand=k["low_demand"], skills=k["taught_rows"], emerging=k["emerging"],
        method=lm.METHOD_ROLES + " taught= replaces a programme's catalogue skills; programme= alone uses them. A programme is measured on "
        "its own categories at entry level, the same roles lm_programme counts. half_covered = roles naming two or more skills with at least "
        "half of them taught / those roles, with a 95% Wilson interval. add_first adds the skill that brings most roles to half, one at a time. coverage = those roles naming at least one taught skill / "
        "those roles; demand_weighted_coverage = taught-skill mentions / all skill mentions.")


# ---------------------------------------------------------------------------------------
def lm_programme_compare(ctx, conn, query):
    ids = lm._list(query, "programmes")[:MAX_COMPARE]
    if len(ids) < 2:
        raise ValueError("programmes= needs at least two catalogue ids, e.g. programmes=cse,ece.")
    out, sets = [], {}
    for pid in ids:
        sub = {k: v for k, v in query.items() if not k.startswith("taught.") and k not in ("programmes", "taught", "pfunction", "pcategory", "specialisation", "plevel")}
        sub["programme"] = [pid]
        own = query.get("taught." + pid)            # the skills the university saved for this one, else the catalogue's
        if own:
            sub["taught"] = own
        sub["limit"] = ["10"]
        r = lm_programme(ctx, conn, sub)
        sets[pid] = set(r["taught"])
        out.append(_compare_row(r["programme"], r))
    return {"as_of": lm._iso(ctx.ix.loaded_at), "programmes": out, "skill_overlap": _overlap(sets),
            "method": lm.METHOD_ROLES + " " + PROGRAMME_NOTE + " Every programme is measured under the same other filters."}


def _compare_row(head, r):
    return {"programme": head, "entry_roles": r["entry_roles"], "all_levels_roles": r["all_levels_roles"], "new_30d": r["new_30d"],
            "employers": r["employers_count"], "levels": r["levels"], "internship_share": r["internship_share"],
            "graduate_role_share": r["graduate_role_share"], "student_programmes": r["student_programmes"], "education": r["education"][:4],
            "countries": [{k: c[k] for k in ("key", "label", "roles", "share")} for c in r["countries"][:5]],
            "cities": [{k: c[k] for k in ("key", "label", "roles", "share")} for c in r["cities"][:5]],
            "top_skills": [{k: s[k] for k in ("skill", "roles", "share", "taught")} for s in r["skills"]["top"][:8]],
            "half_covered": r["skills"]["half_covered"], "coverage": r["skills"]["coverage"], "demand_weighted_coverage": r["skills"]["demand_weighted_coverage"],
            "missing": [s["skill"] for s in r["skills"]["missing"][:6]],
            "top_employers": [{"company": e["company"], "roles": e["programme_roles"]} for e in r["employers"][:5]],
            "trend_growth_4w": (r.get("trend") or {}).get("growth_4w"), "trend_reason": (r.get("trend") or {}).get("growth_reason"), "same_market": r.get("same_market") or [], "taught_count": len(r["taught"]), "widening": r.get("widening")}


def _overlap(sets):
    keys, out = list(sets), []
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            a, b = sets[keys[i]], sets[keys[j]]
            out.append({"a": keys[i], "b": keys[j], "shared": sorted(a & b)[:25], "shared_count": len(a & b),
                        "jaccard": lm._r(len(a & b) / len(a | b)) if (a | b) else None})
    return out


# ---------------------------------------------------------------------------------------
# Units: a campus, school or department the user defines (name, cities, programmes)
# ---------------------------------------------------------------------------------------
def _token_programme(tok):
    """A unit's programme token -> (id, name, taught, funcs, cats). Catalogue id, `fn:<function>`
    or `cat:<category>` (an uploaded programme with no catalogue match carries its own mapping)."""
    t = tok.strip().lower()
    if t.startswith("fn:") or t.startswith("cat:"):
        kind, _, val = t.partition(":")
        if kind == "fn":
            if val not in _roots():
                raise ValueError(f"Unknown function {val!r}.")
            return t, "Any " + val.replace("_", " ") + " role", [], [val], []
        import taxonomy
        if val not in set(taxonomy.CATEGORY_ORDER):
            raise ValueError(f"Unknown category {val!r}.")
        return t, val, [], [val.split("/")[0]], [val]
    p = catalogue.get(t)
    if not p:
        raise ValueError(f"Unknown programme {tok!r}. Use lm_programmes to list ids.")
    return p["id"], p["name"], catalogue.skills_of(p), list(p["functions"]), list(p["categories"])


def _parse_unit(raw):
    """'Label~city1+city2~prog1+prog2' -> {label, cities, programmes}."""
    parts = (str(raw).split("~") + ["", "", ""])[:3]
    label = parts[0].strip()[:60] or "Unit"
    cities = [c.strip().lower() for c in parts[1].split("+") if c.strip()][:20]     # places: city:x, country:y or a bare city
    progs = [x.strip() for x in parts[2].split("+") if x.strip()][:MAX_FIELDS]
    if not progs:
        raise ValueError(f"{label}: no programme here is matched to a job field yet. Choose the closest catalogue programme for one of them first.")
    return {"label": label, "cities": cities, "programmes": progs}


def _union_selection(ctx, conn, query, progs, cities, widen=True):
    """Entry-level rows of the union of the programmes' categories, optionally only in `cities`.
    Widened in steps when too thin. -> (sel, sel_all, info dict)."""
    toks = [_token_programme(t) for t in progs]
    cats = list(dict.fromkeys(c for t in toks for c in t[4]))
    funcs = list(dict.fromkeys(f for t in toks for f in t[3]))
    taught = list(dict.fromkeys(s for t in toks for s in t[2]))[:MAX_TAUGHT]
    # A unit's own places replace the city filter; a unit with none keeps the filter it was asked under.
    base = {k: v for k, v in query.items() if k not in ("function", "category", "programmes", "units", "taught") and (k != "city" or not cities)}
    pc, pk = split_places(cities)
    ladder = [("programme categories", {"category": cats} if cats else {"function": funcs})]
    if cats and set(_parents(cats)) != set(cats):
        ladder.append(("wider categories", {"category": _parents(cats)}))
    if cats and funcs:
        ladder.append(("parent functions", {"function": funcs}))
    first = ladder[0][0]
    ladder, widen = _pinned(ladder, query, widen)
    steps, chosen = [], None
    for label, d in ladder:
        sel = _filter_places(ctx, conn, base, pc, pk, defaults=dict(d, level=["entry"]))
        n = int(len(sel.rows[ctx.noagg[sel.rows]]))
        steps.append({"basis": label, "entry_roles": n})
        chosen = (label, d, sel)
        if n >= MIN_ROLES or not widen:
            break
    label, d, sel = chosen
    sel_all = _filter_places(ctx, conn, base, pc, pk, defaults=d, skip=("level",))
    info = {"used": label, "steps": steps, "min_roles": MIN_ROLES, "widened": label != first,
            "note": (f"Only {steps[0]['entry_roles']} entry-level roles matched the programmes' own categories, so the view was widened to "
                     f"{label} ({steps[-1]['entry_roles']} roles)." if label != first and len(steps) > 1 else None)}
    return sel, sel_all, info, toks, taught, funcs, cats


SPARK_WEEKS = 8


def _programme_rows(ctx, toks, sel, query=None, flow=None):
    """Per-programme demand inside the unit's selection: one row each, in the programme's own categories. With
    `query` (lm_unit) each row also carries role-level coverage, internship share and its weekly line."""
    sc, sk = ctx.dim("seniority")
    intern = sk.index("internship") if "internship" in sk else -9
    cic, cik = ctx.dim("city")
    rows = []
    for tid, name, _t, funcs, cats in toks:
        idx = np.flatnonzero(sel.mask & ctx.cat_rows(cats or funcs) & ctx.noagg)
        n = int(len(idx))
        city = lm.top_counts(cic[idx], cik, 1) if n else []
        more = {}
        if query is not None:
            own = lm._list(query, "taught." + tid)          # the skills the university saved, else the catalogue's
            m = np.zeros(ctx.n, dtype=bool)
            m[idx] = True
            half, _adds = _role_cover(ctx, lm.Sel(ctx, m, sel.applied, {}), [t.lower() for t in own] or _t, adds=False)
            more = {"half_covered": half, "internship_share": lm._r(float((sc[idx] == intern).mean())) if n else None}
            applied = {k: v for k, v in sel.applied.items() if k not in ("category", "function")}
            applied["category" if cats else "function"] = cats or funcs
            tr = _trend_of(flow, applied) if n else None
            more.update(growth_4w=tr and tr["growth_4w"], growth_reason=tr["growth_reason"] if tr else "no weekly table",
                        weekly=tr and {"weeks": tr["weeks"], "values": tr["values"]})
        rows.append({"id": tid, **more, "name": name, "entry_roles": n, "employers": int(len(np.unique(ctx.ix.company[idx]))) if n else 0,
                     "same_market": catalogue.same_market(tid), "top_city": city[0][0] if city else None, "new_30d": int(ctx.newrow[idx].sum()) if n else 0})
    rows.sort(key=lambda r: -r["entry_roles"])
    return rows


def lm_unit(ctx, conn, query):
    raw = lm._q1(query, "unit")
    if raw:
        u = _parse_unit(raw)
    else:
        u = {"label": lm._q1(query, "name") or "Unit", "cities": [c.lower() for c in lm._list(query, "city")],
             "programmes": lm._list(query, "programmes")}
        if not u["programmes"]:
            raise ValueError("unit=Label~city1+city2~prog1+prog2 or programmes=a,b is required.")
    sel, sel_all, info, toks, taught, funcs, cats = _union_selection(ctx, conn, query, u["programmes"], u["cities"],
                                                                      lm._q1(query, "widen", "on") != "off")
    _own_filters(sel, query)
    custom = [t.lower() for t in lm._list(query, "taught")]
    limit = lm._int(lm._q1(query, "limit"), 25, 1, 200)
    anywhere = _union_selection(ctx, conn, lm.region_query(query, []), u["programmes"], [], lm._q1(query, "widen", "on") != "off")
    anywhere = (anywhere[0], None, None, anywhere[2])
    core = _core(ctx, conn, query, sel, sel_all, custom or taught, "", funcs, limit, _home_of(query), _priority(query), anywhere)
    core["education_fit"] = None
    return sel.env(
        unit={"label": u["label"], "cities": u["cities"], "programmes": [{"id": t[0], "name": t[1]} for t in toks]},
        widening=info, programmes_rows=_programme_rows(ctx, toks, sel, query, lm.flow_or_none(conn)),
        taught_basis="your own list (taught=)" if custom else "the generic catalogue reading of each programme; replace it with your uploaded syllabi",
        method=lm.METHOD_ROLES + " " + PROGRAMME_NOTE + " A unit's rows are the union of its programmes' categories, so a role that suits two "
               "programmes counts once. Market-side figures only: no placement, salary or outcome is taken from you or from any peer.",
        **core)


def lm_unit_compare(ctx, conn, query):
    raws = []
    for v in query.get("units") or []:
        raws += [x for x in str(v).split("|") if x.strip()]
    units = [_parse_unit(r) for r in raws[:MAX_UNITS]]
    if len(units) < 2:
        raise ValueError("units= needs two or more: Label~city1+city2~prog1+prog2|Label2~city~prog.")
    cols, matrix = [], {}
    cic, cik = ctx.dim("city")
    sc, sk = ctx.dim("seniority")
    for u in units:
        sel, sel_all, info, toks, taught, funcs, cats = _union_selection(ctx, conn, query, u["programmes"], u["cities"])
        prog = _programme_rows(ctx, toks, sel)
        rows = sel.rows[ctx.noagg[sel.rows]]
        n = int(len(rows))
        intern = int((sc[rows] == sk.index("internship")).sum()) if n and "internship" in sk else 0
        top_emp = lm.top_counts(ctx.ix.company[rows], ctx.ix.v_company.values, 5, ctx.C + 1) if n else []
        cols.append({"label": u["label"], "cities": u["cities"], "programmes": len(toks), "entry_roles": n,
                     "employers": int(len(np.unique(ctx.ix.company[rows]))) if n else 0, "new_30d": int(ctx.newrow[rows].sum()) if n else 0,
                     "internship_share": lm._r(intern / n) if n else None, "widening": info,
                     "cities_by_roles": [{"key": k, "roles": c} for k, c in lm.top_counts(cic[rows], cik, 5)] if n else [],
                     "top_employers": [{"company": k, "roles": c} for k, c in top_emp],
                     "top_programmes": prog[:5]})
        for r in prog:
            matrix.setdefault(r["id"], {"id": r["id"], "name": r["name"], "cells": {}})["cells"][u["label"]] = {"entry_roles": r["entry_roles"], "employers": r["employers"]}
    both = [m for m in matrix.values() if len(m["cells"]) >= 2]
    both.sort(key=lambda m: -sum(c["entry_roles"] for c in m["cells"].values()))
    return {"as_of": lm._iso(ctx.ix.loaded_at), "units": cols, "shared_programmes": both[:40],
            "only_in_one": sorted([{"id": m["id"], "name": m["name"], "in": list(m["cells"])[0]} for m in matrix.values() if len(m["cells"]) == 1],
                                  key=lambda r: r["name"])[:60],
            "method": lm.METHOD_ROLES + " Units are compared on market-side demand only, each in its own cities. "
                      "A peer's placements, fees or outcomes are never inferred: only the roles its programmes face."}


# ---------------------------------------------------------------------------------------
# Custom skills and concepts: say how a term is matched, and what it would find, before it is saved
# ---------------------------------------------------------------------------------------
def _near(term, vocab, n=5):
    import difflib
    out = difflib.get_close_matches(term, vocab, n=n, cutoff=0.6)
    if len(out) < n:
        first = term.split()[0] if term.split() else term
        out += [v for v in vocab if first and len(first) >= 4 and first in v and v not in out][: n - len(out)]
    return out[:n]


def lm_match(ctx, conn, query):
    terms = lm._list(query, "terms") or lm._list(query, "term")
    if not terms:
        raise ValueError("terms= is required: one or more skill names or keywords, comma separated.")
    terms = list(dict.fromkeys(t.lower() for t in terms))[:12]
    import hierarchical_tagger as ht
    import taxonomy
    ix = ctx.ix
    sel = lm.parse_filters(ctx, conn, query)
    sv = ix.v_skill
    vocab = list(sv.values)
    cic, cik = ctx.dim("city")
    rows_out, union = [], np.zeros(ctx.n, dtype=bool)
    aliases = {}
    for alias, canon in taxonomy.SKILL_ALIASES.items():
        aliases.setdefault(canon.lower(), []).append(alias)
    for t in terms:
        rs, rt, rj = ctx.kw_rows(t)
        a = rs[sel.mask[rs]]
        b = rt[sel.mask[rt]]
        ma = np.zeros(ctx.n, dtype=bool)
        ma[a] = True
        mb = np.zeros(ctx.n, dtype=bool)
        mb[b] = True
        mj = np.zeros(ctx.n, dtype=bool)
        mj[rj[sel.mask[rj]]] = True           # stored description text: only for keywords lm_jd has scanned
        both = ma & mb
        either = ma | mb | mj
        union |= either
        idx = np.flatnonzero(either & ctx.noagg)
        pat = ht.SKILL_PATTERNS.get(t)
        in_vocab = t in sv.codes
        words = [w for w in re_split(t)]
        if pat is not None:
            how = [{"kind": "skill tag", "pattern": pat[0].pattern, "synonyms": _alts(pat[0].pattern),
                    "note": "Our skill vocabulary reads the posting's description and tags a role with this skill when the pattern matches."}]
        elif t in ht.TECH_KEYWORDS:
            how = [{"kind": "skill tag", "pattern": ht.TECH_KEYWORDS[t].pattern, "synonyms": [],
                    "note": "A technical keyword in our vocabulary, matched against the posting's description."}]
        else:
            how = [{"kind": "skill tag", "pattern": None, "synonyms": [],
                    "note": "Not in our skill vocabulary, so no description pattern exists for it: only the title can match."}]
        if mj.any():
            how.append({"kind": "description text", "pattern": t, "synonyms": [],
                        "note": "The keyword is also searched as a whole word or phrase in the stored description text of postings whose description we kept (a minority of roles), so this adds to the skill and title routes."})
        how.append({"kind": "title", "pattern": " ".join(words), "synonyms": [],
                    "note": "A role also matches when every word of the term is a whole word of its title (case ignored). Words are not stemmed, so 'nurse' does not match 'nursing'."})
        samples = []
        if len(idx):
            seen = set()
            order = idx[np.argsort(~ctx.newrow[idx].astype(bool), kind="stable")]
            for i in order:
                key = (int(ix.title[i]), int(ix.company[i]))
                if key in seen:
                    continue
                seen.add(key)
                samples.append({"title": ix.v_title.values[ix.title[i]], "company": ix.v_company.values[ix.company[i]],
                                "city": cik[cic[i]] if 0 <= cic[i] < len(cik) else None,
                                "matched_by": "skill and title" if both[i] else "skill tag" if ma[i] else "title" if mb[i] else "description text"})
                if len(samples) >= 5:
                    break
        n = int(len(idx))
        sug = []
        if n == 0:
            near = _near(t, vocab)
            if near:
                sug.append({"kind": "vocabulary", "text": "Closest skills we track: " + ", ".join(near) + ". Use one of these to get a demand figure.", "terms": near})
            ws = t.split()
            if len(ws) > 1:
                sug.append({"kind": "shorter", "text": f"Try a shorter phrase such as '{ws[-1]}' or '{ws[0]}': a title must contain every word you type.", "terms": [ws[-1], ws[0]]})
            if t.endswith("s") and len(t) > 4:
                sug.append({"kind": "singular", "text": f"Words are not stemmed; try '{t[:-1]}'.", "terms": [t[:-1]]})
            if not sug:
                sug.append({"kind": "none", "text": "No role under the current filters mentions it. Widen the filters or remove it; it will be kept as a topic with no demand figure.", "terms": []})
        rows_out.append({"term": t, "in_vocabulary": in_vocab, "skill_label": taxonomy.skill_label(t) if in_vocab else None,
                         "known_aliases": sorted(aliases.get(t, []))[:6], "how": how,
                         "matches": {"roles": n, "via_skill_tag": int((ma & ctx.noagg).sum()), "via_title": int((mb & ctx.noagg).sum()),
                                     "via_both": int((both & ctx.noagg).sum()), "via_description": int((mj & ctx.noagg).sum()),
                                     "entry_roles": int(((ctx.lvl == 0) & either & ctx.noagg).sum()), "share": lm._r(n / max(1, int((sel.mask & ctx.noagg).sum())))},
                         "samples": samples, "suggestions": sug})
    tot = np.flatnonzero(union & ctx.noagg)
    return sel.env(
        terms=rows_out, union_roles=int(len(tot)), employers=int(len(np.unique(ix.company[tot]))) if len(tot) else 0,
        where_matched=["Skill tags: the skills our reader extracts from the posting description (list of patterns shown per term).",
                       "Title: whole words of the job title.",
                       "Description text: whole words or phrases in the stored description, only where we kept it and the keyword has been scanned.",
                       "Not searched: company names, or descriptions we did not store."],
        method="Counts are live roles under the current filters, aggregators excluded; a role matching by skill and title counts once.")


def re_split(t):
    import re
    return re.findall(r"[a-z0-9+#.]+", t.lower())


def _alts(pattern):
    """The literal alternatives inside a skill pattern, for display (best effort)."""
    import re
    out = []
    for part in pattern.split("|"):
        txt = re.sub(r"\(\?<!\[\\w\+#\]\)|\(\?!\[\\w\+#\]\)", "", part)
        txt = txt.replace(r"\s+", " ").replace("[\\s-]?", "-").replace("(?:&|and)", "and")
        txt = re.sub(r"\\(.)", r"\1", txt)
        if txt.strip():
            out.append(txt.strip())
    return out[:12]


_GROUPS = {}


def _skill_area_map():
    if "m" not in _GROUPS:
        import hierarchical_tagger as ht
        import taxonomy
        m = {}
        for aid, label, items in taxonomy.SKILL_AREAS:
            for it in items:
                m.setdefault(ht._skill_key(it), (aid, label))
        _GROUPS["m"] = m
    return _GROUPS["m"]


def lm_skill_groups(ctx, conn, query):
    """Every skill we track, grouped by taxonomy area, with live roles, searchable and sortable."""
    import taxonomy
    sel = lm.parse_filters(ctx, conn, query)
    q = lm._q1(query, "q").lower()
    sort = lm._q1(query, "sort", "roles")
    if sort not in ("roles", "growth", "name", "entry"):
        raise ValueError("sort must be roles, growth, name or entry.")
    min_roles = lm._int(lm._q1(query, "min_roles"), 1, 0, 100000)
    per = lm._int(lm._q1(query, "per_group"), 40, 1, 400)
    area = lm._q1(query, "area").lower()
    st = lm.skill_stats(ctx, sel.mask)
    gfn = lm.growth_fn(ctx, conn, sel)
    sv = ctx.ix.v_skill
    amap = _skill_area_map()
    groups = {}
    for i, k in enumerate(sv.values):
        n = int(st["roles"][i])
        if n < min_roles or (q and q not in k):
            continue
        aid, alabel = amap.get(k, ("other", "Other skills"))
        if area and aid != area:
            continue
        g = groups.setdefault(aid, {"area": aid, "label": alabel, "skills": [], "roles": 0})
        g["skills"].append({"skill": k, "label": taxonomy.skill_label(k), "roles": n, "share": lm._r(n / sel.total) if sel.total else None,
                            "entry_share": lm._r(st["entry"][i] / n) if n else None, "new_30d": int(st["new"][i])})
        g["roles"] += n
    out = []
    for g in groups.values():
        n_all = len(g["skills"])
        if sort == "name":
            g["skills"].sort(key=lambda r: r["skill"])
        elif sort == "entry":
            g["skills"].sort(key=lambda r: (-(r["entry_share"] or 0), -r["roles"]))
        else:
            g["skills"].sort(key=lambda r: -r["roles"])
        g["count"] = n_all
        g["skills"] = g["skills"][:per]
        for r in g["skills"]:
            r["growth_4w"] = gfn(r["skill"])
        if sort == "growth":
            g["skills"].sort(key=lambda r: (r["growth_4w"] is None, -(r["growth_4w"] or 0)))
        out.append(g)
    out.sort(key=lambda g: -g["roles"])
    return sel.env(groups=out, areas=[{"area": g["area"], "label": g["label"], "count": g["count"]} for g in out],
                   skills_total=sum(g["count"] for g in out),
                   method=lm.METHOD_ROLES + " Skills are the tags our reader extracts from posting descriptions; areas follow the onboarding skill list. "
                          "A skill we do not track has no entry here: add it as a custom skill and use lm_match to see how it would be found.")


ENDPOINTS = {"lm_programmes": lm_programmes, "lm_programme": lm_programme, "lm_programme_compare": lm_programme_compare, "lm_curriculum": lm_curriculum,
             "lm_unit": lm_unit, "lm_unit_compare": lm_unit_compare, "lm_match": lm_match, "lm_skill_groups": lm_skill_groups}
lm.ENDPOINTS.update(ENDPOINTS)

"""Universities workspace endpoints: lm_programmes, lm_programme, lm_programme_compare,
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


def _selection(ctx, conn, query, funcs, cats, p=None):
    """(sel at entry level, sel over every level, defaults used, widening info).

    The ladder is programme categories, then the discipline's categories, then the parent
    functions; the first step with MIN_ROLES entry roles wins, else the widest. Explicit
    function/category filters or widen=off pin the first step. The step used is always reported."""
    explicit = {d for d in ("function", "category") if lm._list(query, d)}
    ladder = []
    if cats and lm._q1(query, "scope", "category") != "function":
        ladder.append(("programme categories", {"category": cats}))
        d = catalogue.discipline(p["discipline"]) if p else None
        if d and set(d["categories"]) - set(cats):
            ladder.append(("discipline categories", {"category": list(dict.fromkeys(cats + d["categories"]))}))
    if funcs:
        ladder.append(("parent functions", {"function": funcs}))
    if explicit or not ladder:
        sel = lm.parse_filters(ctx, conn, query, defaults=dict({}, level=["entry"]))
        sel_all = lm.parse_filters(ctx, conn, query, defaults={}, skip=("level",))
        return sel, sel_all, {}, {"used": "your filters", "steps": [], "min_roles": MIN_ROLES, "widened": False, "note": None}
    widen = lm._q1(query, "widen", "on") != "off"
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
    first = ladder[0][0]
    info = {"used": label, "steps": steps, "min_roles": MIN_ROLES, "widened": label != first,
            "note": (f"Only {steps[0]['entry_roles']} entry-level roles matched {first}, so the view was widened to {label} "
                     f"({steps[-1]['entry_roles']} roles). Counts below are for the wider set." if label != first else None)}
    return sel, sel_all, d, info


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


def _core(ctx, conn, query, sel, sel_all, taught, plevel, funcs, limit, home, priority, extra_funcs=None):
    """Every demand section for one selection of live rows (a programme or a unit)."""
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
    rows_s, b = lm.company_rows(ctx, sel)
    cnt = np.diff(b)
    order = [int(c) for c in np.argsort(-cnt, kind="stable")[:limit] if cnt[c] > 0]
    employers = []
    for c in order:
        r = lm.employer_row(ctx, rows_s[b[c]:b[c + 1]], c, g30)
        r["programme_roles"] = int(cnt[c])
        employers.append(r)
    new_emp = []
    for c, n, f in lm.entrants(ctx, rows, 90)[:25]:
        mine = rows[ix.company[rows] == c]
        city = lm.top_counts(cic[mine], cik, 1)
        new_emp.append({"company": ix.v_company.values[c], "roles": n, "first_seen": lm._day(f),
                        "city": city[0][0] if city else None, "hq": lm._attr(ctx, "hq", c)})

    # ---- skills: taught against demanded -----------------------------------------------------
    st = lm.skill_stats(ctx, sel.mask)
    gfn = lm.growth_fn(ctx, conn, sel)
    sv = ix.v_skill
    tcodes = [sv.codes[t] for t in taught if t in sv.codes]
    tset = set(tcodes)
    unknown = [t for t in taught if t not in sv.codes]
    demand_order = [int(i) for i in np.argsort(-st["roles"], kind="stable") if st["roles"][i] > 0]
    top = []
    for i in demand_order[:40]:
        r = lm.skill_row(ctx, sel, i, gfn)
        r.pop("top_companies", None)
        r["taught"] = i in tset
        top.append(r)
    missing = [r for r in top if not r["taught"]][:15]
    emerging = []
    for i in demand_order[:200]:
        if st["roles"][i] < 8:
            continue
        gr = gfn(sv.values[i])
        if gr is not None and gr > 0:
            emerging.append({"skill": sv.values[i], "roles": int(st["roles"][i]), "growth_4w": gr, "taught": i in tset,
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
    low = [{"skill": sv.values[c], "roles": int(st["roles"][c])} for c in
           sorted((c for c in tcodes if st["roles"][c] < thresh), key=lambda c: st["roles"][c])[:15]]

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
    trend = None
    flow = lm.flow_or_none(conn)
    if flow is not None and funcs:
        filt = {"function": set(funcs), "level": {"entry"}}
        for dim in ("country", "city"):
            if sel.applied.get(dim):
                filt[dim] = set(sel.applied[dim])
        try:
            vec = flow.series(filt)[0][1]
            c = flow.complete
            lo = max(flow.first_valid, c - lm.FLOW_WEEKS)
            trend = {"unit": "entry-level roles first seen by us per week, programme functions", "weeks": [w.isoformat() for w in flow.weeks[lo:c]],
                     "values": [int(x) for x in vec[lo:c]], "growth_4w": lm._r(flow.growth_4w(vec)),
                     "basis": "function level: the weekly table has no category split, so this covers every role in the programme's functions"}
        except Exception:
            trend = None
    abroad = rows[(cc[rows] >= 0) & np.array([ck[i] != home for i in cc[rows]], dtype=bool)] if total else rows
    stated = abroad[ix.visa[abroad] == 1] if len(abroad) else abroad
    visa_c = []
    for k, n in (lm.top_counts(cc[stated], ck, 10) if len(stated) else []):
        mrows = stated[cc[stated] == ck.index(k)]
        visa_c.append({"key": k, "label": lm.label_of("country", k), "roles": n, "employers": int(len(np.unique(ix.company[mrows]))),
                       "top_employers": [{"company": e, "roles": m} for e, m in lm.top_counts(ix.company[mrows], ix.v_company.values, 3, ctx.C + 1)]})
    mkt = lm.parse_filters(ctx, conn, lm.region_query(query, []), defaults=None)
    return dict(
        entry_roles=total, employers_count=int((cnt > 0).sum()), all_levels_roles=int(len(all_rows)), new_30d=int(ctx.newrow[rows].sum()),
        share_of_market=lm._r(len(all_rows) / int(len(mkt.rows[ctx.noagg[mkt.rows]]))) if len(mkt.rows) else None,
        levels={k: lm._r(lv[i] / len(all_rows)) if len(all_rows) else None for i, k in enumerate(lm.LEVELS)},
        education=edu, education_fit=fit, role_types=rt, internship_share=lm._r(intern / total) if total else None,
        graduate_role_share=lm._r(gradrole / total) if total else None, employment_types=emp, student_programmes=student,
        arrangements=arr, countries=countries, cities=cities, employers=employers, new_employers=new_emp,
        taught=taught, taught_unknown=unknown,
        skills={"top": top, "missing": missing, "emerging": emerging[:15], "low_demand": low,
                "coverage": lm._r(hit / sel.total) if sel.total else None,
                "coverage_of_tagged": lm._r(hit / tagged) if tagged else None,
                "demand_weighted_coverage": lm._r(taught_m / mentions) if mentions else None, "roles_with_skills": tagged},
        salary_entry=salary,
        salary_note="As STATED in entry-level postings (intern, new graduate, junior titles) that carry pay: lower quartile, median and upper quartile "
                    "of the stated midpoint, with n. Only groups of 5 or more are shown. Never converted between currencies; most postings state no pay.",
        batches=batch_rows,
        batches_note="Entry-level postings that name a graduating year, in the programme's functions. Most postings name none, so this is a floor, not eligibility.",
        trend=trend,
        visa={"home_country": home, "roles_abroad": int(len(abroad)), "roles_stating_sponsorship": int(len(stated)), "countries": visa_c,
              "note": "Counts postings outside the home country that STATE visa sponsorship in the text. Inferred likelihood is not used; absence means the posting says nothing."})


def _home_of(query):
    h = (lm._list(query, "country") or ["india"])[0].lower()
    return lm.COUNTRY_ALIASES.get(h, h)


def _priority(query):
    """Cities the user wants listed first (their recruiting cities), in the order given."""
    return [c.lower() for c in lm._list(query, "priority_cities")]    # 'city:x', 'country:y' or a bare city key


def lm_programme(ctx, conn, query):
    p, name, taught, funcs, cats, plevel, spec = _resolve(query)
    if not p and not taught and not funcs and not cats:
        raise ValueError("programme= (a catalogue id) or taught=/pfunction=/pcategory= is required.")
    sel, sel_all, defaults, widening = _selection(ctx, conn, query, funcs, cats, p)
    limit = lm._int(lm._q1(query, "limit"), 25, 1, 200)
    home = _home_of(query)
    core = _core(ctx, conn, query, sel, sel_all, taught, plevel, funcs, limit, home, _priority(query))
    return sel.env(
        programme=({"id": p["id"], "name": p["name"], "discipline": p["discipline"], "level": plevel,
                    "specialisation": spec or None, "preset_id": p.get("preset_id")} if p else
                   {"id": None, "name": name, "level": plevel or None}),
        scope={"functions": funcs, "categories": cats, "used": defaults, "home_country": home}, widening=widening,
        method=lm.METHOD_ROLES + " " + PROGRAMME_NOTE + " Education is the posting's stated requirement; roles that state none are unstated.",
        **core)


# ---------------------------------------------------------------------------------------
def lm_programme_compare(ctx, conn, query):
    ids = lm._list(query, "programmes")[:MAX_COMPARE]
    if len(ids) < 2:
        raise ValueError("programmes= needs at least two catalogue ids, e.g. programmes=cse,ece.")
    out, sets = [], {}
    for pid in ids:
        sub = {k: v for k, v in query.items() if k not in ("programmes", "taught", "pfunction", "pcategory", "specialisation", "plevel")}
        sub["programme"] = [pid]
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
            "coverage": r["skills"]["coverage"], "demand_weighted_coverage": r["skills"]["demand_weighted_coverage"],
            "missing": [s["skill"] for s in r["skills"]["missing"][:6]],
            "top_employers": [{"company": e["company"], "roles": e["programme_roles"]} for e in r["employers"][:5]],
            "trend_growth_4w": (r.get("trend") or {}).get("growth_4w"), "taught_count": len(r["taught"]), "widening": r.get("widening")}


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
        raise ValueError(f"Unit {label!r} needs at least one programme: Label~city1+city2~prog1+prog2.")
    return {"label": label, "cities": cities, "programmes": progs}


def _union_selection(ctx, conn, query, progs, cities, widen=True):
    """Entry-level rows of the union of the programmes' categories, optionally only in `cities`.
    Widened in steps when too thin. -> (sel, sel_all, info dict)."""
    toks = [_token_programme(t) for t in progs]
    cats = list(dict.fromkeys(c for t in toks for c in t[4]))
    funcs = list(dict.fromkeys(f for t in toks for f in t[3]))
    taught = list(dict.fromkeys(s for t in toks for s in t[2]))[:MAX_TAUGHT]
    base = {k: v for k, v in query.items() if k not in ("function", "category", "city", "programmes", "units", "taught")}
    pc, pk = split_places(cities)
    ladder = [("programme categories", {"category": cats} if cats else {"function": funcs})]
    if cats and funcs:
        ladder.append(("parent functions", {"function": funcs}))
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
    info = {"used": label, "steps": steps, "min_roles": MIN_ROLES, "widened": label != ladder[0][0],
            "note": (f"Only {steps[0]['entry_roles']} entry-level roles matched the programmes' own categories, so the view was widened to "
                     f"{label} ({steps[-1]['entry_roles']} roles)." if label != ladder[0][0] else None)}
    return sel, sel_all, info, toks, taught, funcs, cats


def _programme_rows(ctx, toks, sel):
    """Per-programme demand inside the unit's selection: one cheap row each."""
    cat_codes, ckeys = ctx.dim("category")
    fn_codes, fkeys = ctx.dim("function")
    cic, cik = ctx.dim("city")
    rows = []
    for tid, name, _t, funcs, cats in toks:
        ok = np.zeros(len(ckeys) + 1, dtype=bool)
        for i, k in enumerate(ckeys):
            if k in cats or (not cats and k.split("/")[0] in funcs):
                ok[i] = True
        idx = np.flatnonzero(sel.mask & ok[cat_codes] & ctx.noagg)
        n = int(len(idx))
        city = lm.top_counts(cic[idx], cik, 1) if n else []
        rows.append({"id": tid, "name": name, "entry_roles": n, "employers": int(len(np.unique(ctx.ix.company[idx]))) if n else 0,
                     "top_city": city[0][0] if city else None, "new_30d": int(ctx.newrow[idx].sum()) if n else 0})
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
    custom = [t.lower() for t in lm._list(query, "taught")]
    limit = lm._int(lm._q1(query, "limit"), 25, 1, 200)
    core = _core(ctx, conn, query, sel, sel_all, custom or taught, "", funcs, limit, _home_of(query), _priority(query))
    core["education_fit"] = None
    return sel.env(
        unit={"label": u["label"], "cities": u["cities"], "programmes": [{"id": t[0], "name": t[1]} for t in toks]},
        widening=info, programmes_rows=_programme_rows(ctx, toks, sel),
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


ENDPOINTS = {"lm_programmes": lm_programmes, "lm_programme": lm_programme, "lm_programme_compare": lm_programme_compare,
             "lm_unit": lm_unit, "lm_unit_compare": lm_unit_compare, "lm_match": lm_match, "lm_skill_groups": lm_skill_groups}
lm.ENDPOINTS.update(ENDPOINTS)

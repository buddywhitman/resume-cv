"""Universities workspace endpoints (/api/intel/lm_programmes, lm_programme, lm_programme_compare).

Registered into labour_market.ENDPOINTS at the bottom of labour_market.py. Same rules as
labour_market.py: answers come from the in-memory FeedIndex, `scraped_at` is never "posted on",
sourced and inferred are labelled apart, and a number we cannot state is null with a reason.

A programme (programmes.py) maps to the job functions/categories its graduates enter and the
skills it teaches. Demand is the live roles in those categories, entry level by default.
"""
from __future__ import annotations

import numpy as np

import feed_index
import labour_market as lm
import programmes as catalogue

EDU_ORDER = ["high_school", "diploma", "associate", "bachelors", "masters", "phd", "doctorate"]
EDU_RANK = {"high_school": 0, "diploma": 1, "associate": 1, "bachelors": 2, "masters": 3, "phd": 4, "doctorate": 4}
ENTRY_RT = ("internship", "new_grad", "junior")
MAX_TAUGHT = 200
MAX_COMPARE = 6
PROGRAMME_NOTE = ("A programme is mapped to the job functions and categories its graduates usually enter, "
                  "so demand is the live roles in those categories: an estimate of the market a graduate "
                  "faces, not a count of jobs only this programme qualifies for.")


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
            "method": "Static catalogue built from MAHE and Amity published programme lists plus common programmes. "
                      "Taught skills are a generic reading of each field, to be replaced by an uploaded syllabus."}


# ---------------------------------------------------------------------------------------
def _resolve(query):
    """(programme dict | None, name, taught keys, functions, categories, plevel, spec)."""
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
        order = ["ug", "pg", "diploma", "certificate", "doctoral"]
        if plevel and plevel not in p["levels"]:
            raise ValueError(f"{p['name']} is not offered at level {plevel!r}; levels: {', '.join(p['levels'])}.")
        plevel = plevel or next(l for l in order if l in p["levels"])
    roots = _roots()
    for f in funcs:
        if f not in roots:
            raise ValueError(f"Unknown function {f!r}.")
    name = p["name"] if p else (lm._q1(query, "name") or "Custom programme")
    return p, name, list(dict.fromkeys(taught))[:MAX_TAUGHT], funcs, cats, plevel, spec


def _roots():
    import taxonomy
    return set(taxonomy.ROOT_CATEGORIES)


def _selection(ctx, conn, query, funcs, cats):
    """(sel at the programme's entry level, sel over every level, defaults used)."""
    explicit = {d for d in ("function", "category") if lm._list(query, d)}
    defaults = {}
    if not explicit:
        if cats and lm._q1(query, "scope", "category") != "function":
            defaults["category"] = cats
        elif funcs:
            defaults["function"] = funcs
    lvl_default = dict(defaults, level=["entry"])
    sel = lm.parse_filters(ctx, conn, query, defaults=lvl_default)
    sel_all = lm.parse_filters(ctx, conn, query, defaults=defaults, skip=("level",))
    return sel, sel_all, defaults


def _mix(codes, keys, rows, total, limit=12, label=None):
    return [{"key": k, "label": (label or (lambda x: x))(k), "roles": n, "share": lm._r(n / total) if total else None}
            for k, n in lm.top_counts(codes[rows], keys, limit)]


def lm_programme(ctx, conn, query):
    p, name, taught, funcs, cats, plevel, spec = _resolve(query)
    if not p and not taught and not funcs and not cats:
        raise ValueError("programme= (a catalogue id) or taught=/pfunction=/pcategory= is required.")
    sel, sel_all, defaults = _selection(ctx, conn, query, funcs, cats)
    ix = ctx.ix
    limit = lm._int(lm._q1(query, "limit"), 25, 1, 200)
    rows = sel.rows[ctx.noagg[sel.rows]]
    total = int(len(rows))
    all_rows = sel_all.rows[ctx.noagg[sel_all.rows]]
    lv = np.bincount(ctx.lvl[all_rows], minlength=3) if len(all_rows) else np.zeros(3, dtype=np.int64)
    home = (lm._list(query, "country") or ["india"])[0].lower()
    home = lm.COUNTRY_ALIASES.get(home, home)

    # ---- who asks what of this graduate -------------------------------------------------
    ec, ek = ctx.dim("education")
    edu_keys = {k: i for i, k in enumerate(ek)}
    erow = ec[rows]
    edu = [{"key": k, "label": lm.label_of("education", k), "roles": n, "share": lm._r(n / total) if total else None}
           for k, n in lm.top_counts(erow, ek, 8)]
    req = catalogue.education_req(plevel) if plevel else None
    fit = None
    if req and total:
        rank = EDU_RANK.get(req, 2)
        above = int(sum((erow == edu_keys[k]).sum() for k in ek if EDU_RANK.get(k, -1) > rank and k in edu_keys))
        fit = {"programme_level": plevel, "level_education": req, "stated_above_level": above,
               "stated_above_share": lm._r(above / total), "unstated": int((erow < 0).sum()),
               "unstated_share": lm._r((erow < 0).sum() / total),
               "note": "Roles that ask for a degree above this programme's level; roles that state nothing are shown apart, never counted as a match."}
    sc, sk = ctx.dim("seniority")
    rt = _mix(sc, sk, rows, total, 8, lambda k: k.replace("_", " ").title())
    intern = sum(r["roles"] for r in rt if r["key"] == "internship")
    gradrole = sum(r["roles"] for r in rt if r["key"] in ("new_grad", "junior"))
    emp_codes = ix.emp[rows]
    ev = ix.v_emp.values
    emp = [{"key": ev[i], "label": str(ev[i]).replace("_", " ").title(), "roles": n, "share": lm._r(n / total) if total else None}
           for i, n in lm.top_counts(emp_codes.astype(np.int64), list(range(len(ev))), 6, len(ev)) if ev[i] != feed_index.NULL]
    ac, ak = ctx.dim("arrangement")
    arr = _mix(ac, ak, rows, total, 5, lambda k: k.replace("_", " ").title())

    # ---- where ----------------------------------------------------------------------------
    cc, ck = ctx.dim("country")
    cic, cik = ctx.dim("city")
    cmet = lm.agg(ctx, rows, cc[rows].astype(np.int64), len(ck) + 1) if total else None
    ctop = [(i, int(cmet["roles"][i])) for i in np.argsort(-cmet["roles"], kind="stable")[:12] if cmet["roles"][i] > 0] if total else []
    countries = [dict(key=ck[i], label=lm.label_of("country", ck[i]), **lm.metric_row(cmet, i, total)) for i, _ in ctop
                 if ck[i] not in lm.NON_COUNTRY]
    cities = []
    if total:
        cg = cic[rows].astype(np.int64)
        met = lm.agg(ctx, rows, cg, len(cik) + 1)
        for i in np.argsort(-met["roles"], kind="stable")[:15]:
            if met["roles"][i] <= 0:
                break
            mrows = rows[cg == i]
            ctry = lm.top_counts(cc[mrows], ck, 1)
            cities.append(dict(key=cik[i], label=lm.label_of("city", cik[i]), country=ctry[0][0] if ctry else None,
                               **lm.metric_row(met, int(i), total)))

    # ---- who hires them (placement outreach) -----------------------------------------------
    g30 = lm.growth_window(conn, query, 30)
    rows_s, b = lm.company_rows(ctx, sel)
    cnt = np.diff(b)
    order = [int(c) for c in np.argsort(-cnt, kind="stable")[:limit] if cnt[c] > 0]
    employers = []
    for c in order:
        r = lm.employer_row(ctx, rows_s[b[c]:b[c + 1]], c, g30)
        r["programme_roles"] = int(cnt[c])
        employers.append(r)
    ent = lm.entrants(ctx, rows, 90)
    new_emp = []
    for c, n, f in ent[:25]:
        mine = rows[ix.company[rows] == c]
        city = lm.top_counts(cic[mine], cik, 1)
        new_emp.append({"company": ix.v_company.values[c], "roles": n, "first_seen": lm._day(f),
                        "city": city[0][0] if city else None, "hq": lm._attr(ctx, "hq", c)})

    # ---- skills: taught against demanded ----------------------------------------------------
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

    # ---- pay and visas ----------------------------------------------------------------------
    sal_tab = lm.salary_table(conn) if conn is not None else {}
    salary = []
    for c in countries[:6]:
        for x in sal_tab.get(c["key"], [])[:2]:
            salary.append(dict(x, country=c["key"], country_label=c["label"]))
    abroad = rows[(cc[rows] >= 0) & np.array([ck[i] != home if i >= 0 else False for i in cc[rows]], dtype=bool)] if total else rows
    stated = abroad[ix.visa[abroad] == 1] if len(abroad) else abroad
    visa_c = []
    if len(stated):
        for k, n in lm.top_counts(cc[stated], ck, 10):
            mrows = stated[cc[stated] == ck.index(k)]
            visa_c.append({"key": k, "label": lm.label_of("country", k), "roles": n,
                           "employers": int(len(np.unique(ix.company[mrows]))),
                           "top_employers": [{"company": e, "roles": m} for e, m in
                                             lm.top_counts(ix.company[mrows], ix.v_company.values, 3, ctx.C + 1)]})
    mkt = lm.parse_filters(ctx, conn, lm.region_query(query, []), defaults=None)
    out = sel.env(
        programme=({"id": p["id"], "name": p["name"], "discipline": p["discipline"], "level": plevel,
                    "specialisation": spec or None, "preset_id": p.get("preset_id")} if p else
                   {"id": None, "name": name, "level": plevel or None}),
        scope={"functions": funcs, "categories": cats, "used": defaults, "home_country": home},
        entry_roles=total, employers_count=int(len(order)) if len(order) < limit else int((cnt > 0).sum()),
        all_levels_roles=int(len(all_rows)), new_30d=int(ctx.newrow[rows].sum()),
        share_of_market=lm._r(len(all_rows) / int(len(mkt.rows[ctx.noagg[mkt.rows]]))) if len(mkt.rows) else None,
        levels={k: lm._r(lv[i] / len(all_rows)) if len(all_rows) else None for i, k in enumerate(lm.LEVELS)},
        education=edu, education_fit=fit, role_types=rt, internship_share=lm._r(intern / total) if total else None,
        graduate_role_share=lm._r(gradrole / total) if total else None, employment_types=emp, arrangements=arr,
        countries=countries, cities=cities, employers=employers, new_employers=new_emp,
        taught=taught, taught_unknown=unknown,
        skills={"top": top, "missing": missing, "emerging": emerging[:15], "low_demand": low,
                "coverage": lm._r(hit / sel.total) if sel.total else None,
                "coverage_of_tagged": lm._r(hit / tagged) if tagged else None,
                "demand_weighted_coverage": lm._r(taught_m / mentions) if mentions else None,
                "roles_with_skills": tagged},
        salary=salary,
        salary_note="Median of the stated midpoint across ALL levels in the country (not this programme, not entry only), only where postings state pay. Never converted between currencies.",
        visa={"home_country": home, "roles_abroad": int(len(abroad)), "roles_stating_sponsorship": int(len(stated)),
              "countries": visa_c,
              "note": "Counts postings outside the home country that STATE visa sponsorship in the text. Inferred likelihood is not used here; absence means the posting says nothing."},
        method=lm.METHOD_ROLES + " " + PROGRAMME_NOTE + " Education is the posting's stated requirement; roles that state none are shown as unstated.")
    return out


# ---------------------------------------------------------------------------------------
def lm_programme_compare(ctx, conn, query):
    ids = lm._list(query, "programmes")[:MAX_COMPARE]
    if len(ids) < 2:
        raise ValueError("programmes= needs at least two catalogue ids, e.g. programmes=cse,ece.")
    out, sets = [], {}
    sv = ctx.ix.v_skill
    for pid in ids:
        sub = dict(query)
        sub["programme"] = [pid]
        sub.pop("programmes", None)
        sub["limit"] = ["10"]
        r = lm_programme(ctx, conn, sub)
        taught = set(r["taught"])
        sets[pid] = taught
        out.append({"programme": r["programme"], "entry_roles": r["entry_roles"], "all_levels_roles": r["all_levels_roles"],
                    "new_30d": r["new_30d"], "employers": r["employers_count"], "levels": r["levels"],
                    "internship_share": r["internship_share"], "graduate_role_share": r["graduate_role_share"],
                    "education": r["education"][:4], "countries": [{k: c[k] for k in ("key", "label", "roles", "share")} for c in r["countries"][:5]],
                    "cities": [{k: c[k] for k in ("key", "label", "roles", "share")} for c in r["cities"][:5]],
                    "top_skills": [{k: s[k] for k in ("skill", "roles", "share", "taught")} for s in r["skills"]["top"][:8]],
                    "coverage": r["skills"]["coverage"], "demand_weighted_coverage": r["skills"]["demand_weighted_coverage"],
                    "top_employers": [{"company": e["company"], "roles": e["programme_roles"]} for e in r["employers"][:5]],
                    "taught_count": len(taught)})
    overlap = []
    keys = list(sets)
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            a, b = sets[keys[i]], sets[keys[j]]
            overlap.append({"a": keys[i], "b": keys[j], "shared": sorted(a & b)[:25], "shared_count": len(a & b),
                            "jaccard": lm._r(len(a & b) / len(a | b)) if (a | b) else None})
    return {"as_of": lm._iso(ctx.ix.loaded_at), "programmes": out, "skill_overlap": overlap,
            "method": lm.METHOD_ROLES + " " + PROGRAMME_NOTE + " Every programme is measured under the same other filters."}


ENDPOINTS = {"lm_programmes": lm_programmes, "lm_programme": lm_programme, "lm_programme_compare": lm_programme_compare}

lm.ENDPOINTS.update(ENDPOINTS)

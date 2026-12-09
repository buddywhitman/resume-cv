"""Portfolio mode for the private-markets persona (`vc`): any number of portfolio companies.

An investor pastes or uploads a list (VC, PE, angels, accelerators, family offices, corporate
development); each name is resolved to our employers with a visible status, and the answers are
per company and for the portfolio as a whole.

RULES (docs/b2b-personas.md "Data principles")
  * Resolution never guesses. `matched` needs the same spelling after mechanical normalisation
    (or a curated alias); a near match is `suggested` and is NOT counted until the user accepts it.
    A name we have no live roles for is `no_open_roles` (known to us) or `not_covered`.
  * Trend = same-store change from company_daily (boards new to us excluded, said per company).
    New roles = first seen by us, never posted-on. Skills and description mentions come from live
    roles by first-seen week and are labelled indicative.
  * Aggregates are over the matched companies only and say how many that is.
"""
from __future__ import annotations

import math
from typing import Optional

import numpy as np

import coverage_requests
import labour_market as lm
import lm_jd
import lm_search

MAX_NAMES = 500
PAGE = 25


def parse_names(query: dict, cap: int = MAX_NAMES) -> list:
    """Names from `companies` (comma list) and `companies_nl` (one per line: for names with commas)."""
    out, seen = [], set()
    items = []
    for v in query.get("companies_nl") or []:
        items += [x.strip() for x in str(v).replace("\r", "\n").split("\n")]
    for v in query.get("companies") or []:
        items += [x.strip() for x in str(v).split(",")]
    for it in items:
        it = it.strip(" \t\"'")
        if it and it.lower() not in seen:
            seen.add(it.lower())
            out.append(it[:120])
    return out[:cap]


def _key_form(name: str) -> bool:
    return len(name) > 2 and name[1] == ":" and name[0].upper() in "TPSIMEFCN"


def resolve_one(ctx, conn, name: str, fuzzy_budget=None) -> dict:
    fuzzy_budget = fuzzy_budget if fuzzy_budget is not None else [60]
    raw = name
    pc = coverage_requests.parse_company(name)
    if pc["domain"]:
        name = pc["name"]            # a website or domain is matched by its name; the raw text is kept for the request
    out = {"input": raw, "status": "not_covered", "value": None, "label": name, "roles": 0, "domain": pc["domain"],
           "candidates": [], "ticker": None, "sector": None, "stage": None}
    if _key_form(name):
        try:
            codes = lm.entity_codes(ctx, conn, name)
        except Exception:
            codes = []
        roles = int(sum(lm.co_roles(ctx)[c] for c in codes))
        if codes and roles:
            names = [ctx.ix.v_company.values[c] for c in codes]
            out.update(status="matched", value=name, roles=roles, label=names[0] if len(names) == 1 else name[2:],
                       matched_names=names[:6])
        return out
    # an exact raw spelling in the index always wins (case-insensitive)
    codes = ctx.company_codes(name)
    if codes:
        roles = int(sum(lm.co_roles(ctx)[c] for c in codes))
        if roles:
            nm = ctx.ix.v_company.values[codes[0]]
            rec = next((r for r, s in lm_search.lookup(ctx, nm, 2) if codes[0] in r["codes"]), None)
            out.update(status="matched", value=nm, label=nm, roles=roles, matched_names=[nm])
            if rec:
                out.update(ticker=rec.get("ticker"), sector=rec.get("sector"), stage=rec.get("stage"))
            return out
    hits = lm_search.lookup(ctx, name, 5)
    exact = [r for r, s in hits if s >= 1000]
    if len(exact) == 1 and exact[0]["roles"] > 0:
        r = exact[0]
        out.update(status="matched", value=r["value"], label=r["label"], roles=r["roles"], ticker=r.get("ticker"),
                   sector=r.get("sector"), stage=r.get("stage"), matched_names=[r["label"]])
        return out
    if len(exact) > 1:
        out.update(status="ambiguous", candidates=[_cand(r) for r in exact[:4]])
        return out
    if len(exact) == 1:        # known, nothing open
        r = exact[0]
        out.update(status="no_open_roles", label=r["label"], candidates=[_cand(r)], ticker=r.get("ticker"),
                   sector=r.get("sector"), stage=r.get("stage"))
        return out
    cands = [(r, s) for r, s in hits if s >= 600]
    if cands:
        out.update(status="suggested", candidates=[_cand(r) for r, _s in cands[:3]])
    elif fuzzy_budget[0] > 0:
        fuzzy_budget[0] -= 1
        near = lm_search.fuzzy(ctx, name)
        if near:
            out.update(status="suggested", candidates=[_cand(r) for r in near], fuzzy=True)
    return out


def _cand(r: dict) -> dict:
    return {"value": r["value"], "label": r["label"], "roles": r["roles"], "ticker": r.get("ticker"),
            "sector": r.get("sector"), "status": r.get("status")}


def resolve_all(ctx, conn, names: list, accept: Optional[dict] = None) -> list:
    """Resolve every name; `accept` maps an input to a candidate value the user has confirmed."""
    out = []
    budget = [60]          # near-spelling searches per call: a pasted list must stay fast
    for n in names:
        r = resolve_one(ctx, conn, n, budget)
        v = (accept or {}).get(n)
        if v and r["status"] in ("suggested", "ambiguous"):
            pick = next((c for c in r["candidates"] if c["value"] == v), None)
            if pick and pick["roles"]:
                r.update(status="matched", value=pick["value"], label=pick["label"], roles=pick["roles"],
                         accepted=True)
        out.append(r)
    return out


def lm_resolve(ctx, conn, query):
    names = parse_names(query)
    if not names:
        raise ValueError("companies= (comma list) or companies_nl= (one per line) is required.")
    res = resolve_all(ctx, conn, names)
    counts = {}
    for r in res:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return {"as_of": lm._iso(ctx.ix.loaded_at), "total": len(res), "counts": counts, "results": res,
            "limits": {"names": MAX_NAMES},
            "method": "matched: same spelling after mechanical normalisation or a curated alias, with live roles. "
                      "suggested/ambiguous: candidates to confirm, never counted until accepted. no_open_roles: "
                      "we know the employer but nothing is open. not_covered: not in our records; request coverage."}


def _codes_of(ctx, conn, value: str) -> list:
    return lm.entity_codes(ctx, conn, value)


def _mix(ctx, rows, dim, k):
    c, keys = ctx.dim(dim)
    return [{"key": a, "label": lm.label_of(dim, a), "roles": n} for a, n in lm.top_counts(c[rows], keys, k)]


def competitors(ctx, matched_codes: list, per: list, limit: int = 15) -> list:
    """Employers (any size) sharing the portfolio's skills in the same cities, outside the portfolio."""
    mine = set(matched_codes)
    agg: dict = {}
    for name, codes in per[:15]:
        for c, shared, post, _r, _ratio in lm.similar_employers(ctx, codes, 15):
            if c in mine:
                continue
            a = agg.setdefault(c, {"shared": 0, "post": 0, "with": []})
            a["shared"] += shared
            a["post"] += post
            a["with"].append(name)
    names = ctx.ix.v_company.values
    rows = []
    for c, a in sorted(agg.items(), key=lambda kv: (-len(kv[1]["with"]), -kv[1]["shared"]))[:limit]:
        rows.append({"company": names[c], "overlaps_portfolio_companies": len(a["with"]), "with": a["with"][:5],
                     "shared_skill_city_pairs": a["shared"], "overlapping_postings": a["post"],
                     "roles": int(lm.co_roles(ctx)[c]), "sector": lm._attr(ctx, "sector", c),
                     "funding_stage": lm._attr(ctx, "funding_stage", c), "ticker": lm._attr(ctx, "ticker", c),
                     "listed": lm._attr(ctx, "listed", c)})
    return rows


def lm_portfolio(ctx, conn, query):
    names = parse_names(query)
    if not names:
        raise ValueError("companies= (comma list) or companies_nl= (one per line) is required.")
    accept = {}
    for pair in lm._list(query, "accept"):
        k, _, v = pair.partition("=")
        if v:
            accept[k.strip()] = v.strip()
    sel = lm.parse_filters(ctx, conn, query)
    rows_s, b = lm.company_rows(ctx, sel)
    gs = lm._windows(conn, query)
    res = resolve_all(ctx, conn, names, accept)
    export = lm._q1(query, "export", "0") in ("1", "true")
    page_size = lm._int(lm._q1(query, "page_size"), PAGE, 1, 500 if export else 100)
    offset = lm._int(lm._q1(query, "offset"), 0, 0, 100000)
    matched = [r for r in res if r["status"] == "matched"]
    sort = lm._q1(query, "sort", "roles")
    if sort not in ("roles", "name", "input"):
        raise ValueError("sort must be roles, name or input.")
    if sort == "roles":
        matched.sort(key=lambda r: -r["roles"])
    elif sort == "name":
        matched.sort(key=lambda r: r["label"].lower())
    page = matched[offset:offset + page_size]
    entries, empty = [], []
    for r in page:
        e = lm.portfolio_entry(ctx, conn, query, r["value"], sel, gs, rows_s, b)
        if e:
            e["input"] = r["input"]
            e["match"] = r["status"]
            entries.append(e)
        else:
            empty.append(r["input"])        # matched, but no role passes the filters
    # --- portfolio aggregate over every matched company (not just the page) ---
    per, allcodes = [], []
    for r in matched:
        cs = _codes_of(ctx, conn, r["value"])
        cs = [c for c in cs if b[c + 1] > b[c]]
        if cs:
            per.append((r["label"], cs))
            allcodes += cs
    allcodes = sorted(set(allcodes))
    agg = None
    if allcodes:
        parts = [rows_s[b[c]:b[c + 1]] for c in allcodes]
        rows = np.concatenate(parts)
        lv = np.bincount(ctx.lvl[rows], minlength=3)
        ix = ctx.ix
        names_all = [ix.v_company.values[c] for c in allcodes]
        g30 = lm.growth_for(gs[30], names_all) if gs.get(30) else (None, "unobserved")
        g90 = lm.growth_for(gs[90], names_all) if gs.get(90) else (None, "unobserved")
        measured30 = sum(1 for n in names_all if gs.get(30) and n in gs[30]["map"] and n not in gs[30]["excl"])
        skc, _ = lm.csr_take(ctx, rows)
        sv = ix.v_skill.values
        weeks, wvals = lm.live_weekly(ctx, rows)
        agg = {"companies_matched": len(per), "employer_spellings": len(allcodes), "roles": int(len(rows)),
               "new_30d": int(ctx.newrow[rows].sum()),
               "levels": {"entry": int(lv[0]), "mid": int(lv[1]), "experienced": int(lv[2])},
               "growth_30d": lm._r(g30[0]), "growth_30d_flag": g30[1], "growth_90d": lm._r(g90[0]),
               "growth_90d_flag": g90[1],
               "growth_basis": f"same-store open roles over the matched employers that are comparable "
                               f"({measured30} of {len(allcodes)} spellings measured in the 30-day window)",
               "functions": _mix(ctx, rows, "function", 8), "countries": _mix(ctx, rows, "country", 8),
               "cities": _mix(ctx, rows, "city", 10), "sectors": _mix(ctx, rows, "sector", 8),
               "funding_stages": _mix(ctx, rows, "funding_stage", 8),
               "top_skills": [{"skill": k, "roles": n} for k, n in lm.top_counts(skc, sv, 15, len(sv))] if len(skc) else [],
               "weekly_new_roles": {"weeks": weeks, "values": wvals,
                                    "basis": "live roles by first-seen week, new boards' first week excluded; "
                                             "closed roles are absent so older weeks are understated"}}
        if lm._q1(query, "competitors", "1") not in ("0", "false"):
            agg["competitors"] = competitors(ctx, allcodes, sorted(per, key=lambda p: -sum(
                int(lm.co_roles(ctx)[c]) for c in p[1])))
    counts = {}
    for r in res:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return sel.env(companies=entries, unmatched=[r["input"] for r in res if r["status"] != "matched"],
                   no_roles_in_filters=empty, resolution=[{k: v for k, v in r.items() if k != "codes"} for r in res],
                   counts=counts, aggregate=agg,
                   paging={"offset": offset, "page_size": page_size, "matched": len(matched), "names": len(res)},
                   method=lm.METHOD_ROLES + " growth_* is the same-store change in open roles from the daily panel "
                   "(boards new to us and coverage steps excluded; null with growth_flag when not stateable). "
                   "The aggregate covers every matched company, not just the page; `resolution` lists how each "
                   "input name was read (matched, suggested, ambiguous, no_open_roles, not_covered).")


def lm_portfolio_skills(ctx, conn, query):
    """What the portfolio asks for: skills, vendor/tool mentions and thesis-keyword mentions in its
    postings, against the market, with new-role counts (first seen in the last 30 days vs the 30
    before) from live roles. Indicative, not a hiring history."""
    names = parse_names(query)
    if not names:
        raise ValueError("companies= (comma list) or companies_nl= (one per line) is required.")
    sel = lm.parse_filters(ctx, conn, query)
    accept = {}
    for pair in lm._list(query, "accept"):
        k, _, v = pair.partition("=")
        if v:
            accept[k.strip()] = v.strip()
    res = resolve_all(ctx, conn, names, accept)
    codes = sorted({c for r in res if r["status"] == "matched" for c in _codes_of(ctx, conn, r["value"])})
    ix = ctx.ix
    pm = np.zeros(ctx.C + 1, dtype=bool)
    pm[codes] = True
    live = sel.mask & ctx.noagg
    prows = np.flatnonzero(live & pm[ix.company])
    mrows = np.flatnonzero(live)
    sv = ix.v_skill.values
    pc, _ = lm.csr_take(ctx, prows)
    mc, _ = lm.csr_take(ctx, mrows)
    limit = lm._int(lm._q1(query, "limit"), 25, 1, 100)
    pn = np.bincount(pc, minlength=len(sv)) if len(pc) else np.zeros(len(sv), dtype=np.int64)
    mn = np.bincount(mc, minlength=len(sv)) if len(mc) else np.zeros(len(sv), dtype=np.int64)
    now = ctx.now
    scr = ix.scraped.astype(np.int64)
    d30, d60 = now - 30 * 86400, now - 60 * 86400
    okrow = scr >= ctx.cofirst[ix.company] + lm.GRACE_DAYS * 86400
    n_p, n_m = max(1, len(prows)), max(1, len(mrows))
    sk_rows, bb = ctx.skills()
    skills = []
    for i in np.argsort(-pn, kind="stable")[:limit * 3]:
        if pn[i] < 2:
            break
        r = sk_rows[bb[i]:bb[i + 1]]
        r = r[pm[ix.company[r]] & live[r]]
        a = int((okrow[r] & (scr[r] >= d30)).sum())
        p = int((okrow[r] & (scr[r] >= d60) & (scr[r] < d30)).sum())
        share, mshare = pn[i] / n_p, mn[i] / n_m
        skills.append({"skill": sv[i], "roles": int(pn[i]), "share": lm._r(share), "market_share": lm._r(mshare),
                       "lift": lm._r(share / mshare, 2) if mshare else None,
                       "employers": int(len(np.unique(ix.company[r]))), "new_30d": a, "new_prev_30d": p})
    skills.sort(key=lambda x: -x["roles"])
    skills = skills[:limit]
    vendors = []
    try:
        import vendors as V
        for nm, (cat, _h, _rx) in V.VENDOR_DEFS.items():
            code = ix.v_skill.codes.get(nm)
            if code is None or pn[code] <= 0:
                continue
            r = sk_rows[bb[code]:bb[code + 1]]
            r = r[pm[ix.company[r]] & live[r]]
            vendors.append({"vendor": nm, "category": cat, "roles": int(pn[code]),
                            "portfolio_companies": int(len(np.unique(ix.company[r]))),
                            "market_roles": int(mn[code]), "market_share": lm._r(mn[code] / n_m),
                            "share": lm._r(pn[code] / n_p), "new_30d": int((okrow[r] & (scr[r] >= d30)).sum())})
        vendors.sort(key=lambda x: -x["roles"])
    except Exception:
        vendors = []
    kws = lm.theme_keywords(lm._list(query, "kw"))
    cov = lm_jd.ensure(conn, kws) if kws else lm_jd.coverage()
    mentions = []
    if kws:
        _m, info = lm.theme_mask(ctx, kws)
        pmask = np.zeros(ctx.n, dtype=bool)
        pmask[prows] = True
        for k_i, inf in zip(lm.kw_info(info, pmask), info):
            r = np.unique(np.concatenate((inf["_rs"], inf["_rt"], inf["_rj"])))
            r = r[pmask[r]]
            mkt = np.unique(np.concatenate((inf["_rs"], inf["_rt"], inf["_rj"])))
            mkt = mkt[live[mkt]]
            mentions.append({"keyword": k_i["keyword"], "roles": int(len(r)), "by_route": k_i["by_route"],
                             "market_roles": int(len(mkt)), "new_30d": int((okrow[r] & (scr[r] >= d30)).sum()),
                             "new_prev_30d": int((okrow[r] & (scr[r] >= d60) & (scr[r] < d30)).sum())})
    return sel.env(matched_companies=int(len(codes)), portfolio_roles=int(len(prows)), skills=skills,
                   vendors=vendors, mentions=mentions, description_coverage=cov,
                   method=lm.METHOD_ROLES + " lift = portfolio share / market share of live roles. new_30d vs "
                   "new_prev_30d count live roles by first-seen date (boards new to us excluded); roles that have "
                   "closed are absent, so the earlier window is understated: indicative, not a hiring history. "
                   "mentions: a keyword counts through skill tag, title or stored description (see "
                   "description_coverage); vendors are the tagged vendor/tool names in vendors.py.")

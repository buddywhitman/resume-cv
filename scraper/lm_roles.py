"""lm_roles: the postings behind any number in the workspaces, for the shared evidence drawer.

One rule makes the drawer honest: it does not re-ask the question, it repeats it. The caller sends the
same parameters the card used (filters, and `programme=`, `programmes=`, `unit=` or `kw=` when the card
had one) plus `pick=dim:value` for the row, bar or cell that was clicked. Counting goes through the same
selection code as the card, so `total` equals the number on screen.

A programme card may have been widened because too few roles matched. The card says which step it used
(`widening.used`); sending it back as `basis=` pins that step, so narrowing to one city cannot make the
ladder choose a different set.

`pick` never splits on commas: company names contain them. Repeat the parameter to narrow further.
"""
from __future__ import annotations

import numpy as np

import feed_index
import labour_market as lm

MAX_LIMIT = 100
MAX_PICKS = 6
MAX_OFFSET = 5000
UNSTATED = "unstated"
# Picks answered from an index dimension; the rest are handled one by one in _pick_mask.
DIM_PICKS = ("city", "country", "function", "category", "level", "seniority", "education", "arrangement", "sector", "industry")
FLAG_PICKS = {"new": "New in 30 days", "abroad": "Outside the home country", "visa_stated": "States visa sponsorship"}


def parse_picks(query: dict) -> list:
    """[(dim, value)] from repeated pick= parameters, exactly as sent (a company name may hold a comma)."""
    out = []
    for raw in query.get("pick") or []:
        raw = str(raw).strip()
        if not raw:
            continue
        dim, sep, val = raw.partition(":")
        dim, val = dim.strip().lower(), val.strip()
        if raw.lower() in FLAG_PICKS:
            dim, val = raw.lower(), "1"
        elif not sep or not val or dim not in DIM_PICKS + ("company", "skill", "employment"):
            raise ValueError(f"pick={raw!r} must be {', '.join(FLAG_PICKS)} or one of "
                             f"{', '.join(DIM_PICKS + ('company', 'skill', 'employment'))} as dim:value.")
        if (dim, val) not in out:
            out.append((dim, val))
    if len(out) > MAX_PICKS:
        raise ValueError(f"At most {MAX_PICKS} pick= parameters.")
    return out


def _pick_mask(ctx, dim: str, val: str) -> np.ndarray:
    ix = ctx.ix
    m = np.zeros(ctx.n, dtype=bool)
    if dim == "new":
        return ctx.newrow.copy()
    if dim == "visa_stated":
        return ix.visa == 1
    if dim == "skill":
        m[ctx.skill_rows(val)] = True
        return m
    if dim == "company":
        code = ix.v_company.codes.get(val)
        codes = [code] if code is not None else ctx.company_codes(val)
        return np.isin(ix.company, codes)
    if dim == "employment":
        ev = ix.emp_values if hasattr(ix, "emp_values") else ix.v_emp.values
        return ix.emp == ev.index(val) if val in ev else m
    if dim == "category" and val.count("/") >= 2:
        return ctx.cat_rows([val.lower()])
    codes, keys = ctx.dim(dim)
    if val.lower() == UNSTATED:
        return codes < 0
    if dim == "country":
        val = lm.COUNTRY_ALIASES.get(val.lower(), val)
    i = ctx.key_index(dim).get(val.lower())
    return codes == i if i is not None else m


def pick_label(dim: str, val: str) -> str:
    if dim in FLAG_PICKS:
        return FLAG_PICKS[dim]
    if dim == "skill":
        import taxonomy
        return taxonomy.skill_label(val.lower())
    if val.lower() == UNSTATED:
        return f"{dim.title()} not stated"
    if dim in ("company", "sector", "industry"):
        return val
    if dim in ("seniority", "employment", "arrangement"):
        return val.replace("_", " ").title()
    if dim == "category":
        return lm.category_name(val.lower())
    return lm.label_of(dim, lm.COUNTRY_ALIASES.get(val.lower(), val.lower()) if dim == "country" else val)


def base_selection(ctx, conn, query: dict, picks: list):
    """(selection, widening | None, name of what was measured | None) for the card that was clicked."""
    import labour_market_edu as edu
    q = query
    if any(d == "abroad" for d, _v in picks):      # roles abroad are counted without the region filter
        q = lm.region_query(query, [])
    if lm._q1(q, "unit") or lm._list(q, "programmes"):
        raw = lm._q1(q, "unit")
        u = edu._parse_unit(raw) if raw else {"label": None, "cities": [], "programmes": lm._list(q, "programmes")[:edu.MAX_FIELDS]}
        cities = [] if any(d == "abroad" for d, _v in picks) else u["cities"]
        sel, _all, info, *_ = edu._union_selection(ctx, conn, q, u["programmes"], cities, lm._q1(q, "widen", "on") != "off")
        return edu._own_filters(sel, q), info, u["label"]
    if lm._q1(q, "programme") or lm._list(q, "pfunction") or lm._list(q, "pcategory"):
        p, name, _t, funcs, cats, _pl, _s = edu._resolve({k: v for k, v in q.items() if k != "plevel"})
        sel, _all, _d, info = edu._selection(ctx, conn, q, funcs, cats, p)
        return edu._own_filters(sel, q), info, name
    sel = lm.parse_filters(ctx, conn, q)
    kws = lm.theme_keywords(lm._list(q, "kw"))
    if kws:
        import lm_jd
        lm_jd.ensure(conn, kws)
        m, _info = lm.theme_mask(ctx, kws)
        sel = lm.Sel(ctx, sel.mask & m, dict(sel.applied, kw=kws), sel.ignored)
    return sel, None, None


def _details(conn, ids: list) -> dict:
    """{id: row} for the page only: the title as posted, the employer's own link and pay when stated."""
    if conn is None or not ids:
        return {}
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT id, title, url, location, salary_min, salary_max, salary_currency, salary_period
                           FROM jobs WHERE id = ANY(%s)""", (ids,))
            rows = cur.fetchall()
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        return {}
    return {r[0]: r for r in rows}


def _why(ctx, i: int, picks: list, kws: list, widened: bool) -> str:
    """Why this posting is in the list, in a few words."""
    out = []
    for d, v in picks:
        if d == "skill":
            out.append("asks for " + pick_label("skill", v))
        elif d == "visa_stated":
            out.append("states sponsorship")
    for k in kws[:20]:
        rs, rt, rj = ctx.kw_rows(k)
        via = "skill" if i in rs else "title" if i in rt else "description" if i in rj else None
        if via:
            out.append(f"{k} ({via})")
            break
    cat = ctx.ix.v_cat.values[ctx.ix.cat[i]]
    if not out and cat not in (feed_index.NULL, ""):
        out.append(("wider set: " if widened else "") + lm.category_name(cat))
    return "; ".join(out)


def lm_roles(ctx, conn, query):
    picks = parse_picks(query)
    sort = lm._q1(query, "sort", "newest")
    if sort not in ("newest", "company"):
        raise ValueError("sort must be newest or company.")
    limit = lm._int(lm._q1(query, "limit"), 25, 1, MAX_LIMIT)
    offset = lm._int(lm._q1(query, "offset"), 0, 0, MAX_OFFSET)
    sel, widening, name = base_selection(ctx, conn, query, picks)
    mask = sel.mask.copy()
    if lm._q1(query, "exclude_aggregators", "1").lower() not in ("0", "false", "no"):
        mask &= ctx.noagg
    for d, v in picks:
        if d == "abroad":
            import labour_market_edu as edu
            m = np.zeros(ctx.n, dtype=bool)
            m[edu._abroad_rows(ctx, sel, edu._home_of(query))] = True
            mask &= m
        else:
            mask &= _pick_mask(ctx, d, v)
    ix = ctx.ix
    rows = np.flatnonzero(mask)
    if sort == "company":
        low = np.array([v.lower() for v in ix.v_company.values], dtype=object)
        order = rows[np.lexsort((-ix.scraped[rows].astype(np.int64), low[ix.company[rows]].astype(str)))]
    else:
        order = rows[np.lexsort((-ix.id[rows].astype(np.int64), -ix.scraped[rows].astype(np.int64)))]
    page = order[offset:offset + limit]
    det = _details(conn, [int(ix.id[i]) for i in page])
    cc, ck = ctx.dim("city")
    sc, sk = ctx.dim("country")
    rt, rk = ctx.dim("seniority")
    kws = sel.applied.get("kw") or []
    widened = bool(widening and widening.get("widened"))
    out = []
    for i in page:
        i = int(i)
        jid = int(ix.id[i])
        d = det.get(jid)
        out.append({
            "id": jid, "title": d[1] if d else ix.v_title.values[ix.title[i]], "company": ix.v_company.values[ix.company[i]],
            "url": d[2] if d else None, "city": lm.label_of("city", ck[cc[i]]) if cc[i] >= 0 else None,
            "country": lm.label_of("country", sk[sc[i]]) if sc[i] >= 0 else None,
            "level": rk[rt[i]].replace("_", " ") if rt[i] >= 0 else None, "first_seen": lm._day(int(ix.scraped[i])),
            "pay": ({"min": lm._r(d[4], 2), "max": lm._r(d[5], 2), "currency": d[6], "period": d[7]} if d and d[4] and d[6] else None),
            "matched_by": _why(ctx, i, picks, kws, widened)})
    total = int(len(rows))
    env = sel.env(
        scope=name, widening=widening, picks=[{"dim": d, "value": v, "label": pick_label(d, v)} for d, v in picks],
        employers=int(len(np.unique(ix.company[rows]))) if total else 0, offset=offset, has_more=offset + len(out) < min(total, MAX_OFFSET + limit),
        roles=out,
        method="The live postings behind one number: the same filters and programme as the card, narrowed by pick=. first_seen is the day we "
               "first saw the posting on the employer's own board. Pay is shown only when the posting states it.")
    env["total"] = total
    return env


lm.ENDPOINTS["lm_roles"] = lm_roles

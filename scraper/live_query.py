"""Counts and lists over the live postings, answered from the feed index instead of Postgres.

Why this exists. On 24 Dec 2026 the database spent about 20,000 seconds a day scanning `jobs`
end to end for a few repeated questions: the public headline numbers (300 times a day), every
/jobs page refresh (a listing query that often hit its 15 s ceiling), the city and country
options, and /v1/jobs (p95 80 s). Everything else queued behind those scans, including the
primary-key read before an Apply redirect. The dashboard already holds every live row in
memory for the feed (feed_index.FeedIndex), so these questions are answered there: a boolean
mask per filter, a count, or the newest few ids, whose rows are then read by primary key.

Every function takes a FeedIndex snapshot and is pure. Callers keep their SQL as the fallback
for the first seconds after a start, or when FEED_INDEX is off. The snapshot is at most a
minute behind for new and closed rows (feed_index.LiveIndex.delta).
"""
from __future__ import annotations

import datetime
import re
import time

import numpy as np

import feed_index
import shift_tags
import taxonomy

DAY = 86400
_NOT_A_PLACE = ("", "unspecified", "multiple", feed_index.NULL)
_UTC = datetime.timezone.utc


def _codes(vocab, values) -> np.ndarray:
    return vocab.mask([v for v in values if v is not None])


def _company_mask(ix, names) -> np.ndarray:
    """Over company codes: the name equals one of `names`, ignoring case."""
    import pyarrow as pa
    import pyarrow.compute as pc
    arr = ix._pa_values("v_company")
    t = np.zeros(len(arr) + 1, dtype=bool)
    t[:len(arr)] = pc.is_in(arr, value_set=pa.array([n.lower() for n in names], type=pa.string())
                            ).to_numpy(zero_copy_only=False)
    return t


def _company_regex(ix, pattern: str) -> np.ndarray:
    """Over company codes: Postgres `~*`, whose \\y is a word boundary."""
    rx = re.compile(pattern.replace(r"\y", r"\b"), re.I)
    return ix._cached(("co_rx", pattern, len(ix.v_company.values)), lambda: np.array(
        [bool(rx.search(v or "")) for v in ix.v_company.values[:]] + [False], dtype=bool))


def in_scopes(ix, scopes) -> np.ndarray:
    """Rows workable from one of these places: their own scope, or any of a multi-place role's."""
    t = ix.scope_table(scopes)
    return t[ix.scope] | feed_index._scopes_any_full(ix, t)


def newest(ix, mask: np.ndarray, k: int) -> list:
    """The ids of the k rows first seen most recently, newest first (id breaks ties)."""
    return newest_of(ix, np.flatnonzero(mask), k)


def _top_companies(ix, mask, k: int) -> list:
    counts = np.bincount(ix.company[mask], minlength=1)
    best = np.argsort(-counts, kind="stable")[:k]
    return [(ix.v_company.values[int(c)], int(counts[c])) for c in best if counts[c]]


def _epoch(ts) -> datetime.datetime | None:
    return datetime.datetime.fromtimestamp(int(ts), _UTC) if ts else None


# --- public headline numbers (public_numbers.build) -----------------------------------------
def headline(ix, now: float) -> dict:
    live = ix.alive
    scopes = np.zeros(len(ix.v_scope.values) + 1, dtype=bool)
    if len(ix.scopes_codes):
        row = np.repeat(live, np.diff(ix.scopes_ptr))
        scopes[np.unique(ix.scopes_codes[row])] = True
    scopes[:len(ix.v_scope.values)] &= np.array([bool(v) for v in ix.v_scope.values[:]], dtype=bool)
    return {"live_postings": int(live.sum()),
            "employers": int(len(np.unique(ix.company[live]))),
            "checked_24h": int((live & (ix.seen >= now - DAY)).sum()),
            "fresh_24h": int((live & (ix.scraped >= now - DAY)).sum()),
            "new_direct_24h": int((live & (ix.agg == 0) & (ix.scraped >= now - DAY)).sum()),
            "countries": int(scopes.sum())}


def scope_counts(ix, minimum: int = 25) -> list:
    """[(location_scope, live roles)], most first."""
    n = np.bincount(ix.scope[ix.alive], minlength=len(ix.v_scope.values))
    out = {}
    for code in np.flatnonzero(n):
        v = ix.v_scope.values[int(code)]
        key = "unspecified" if v == feed_index.NULL else v
        out[key] = out.get(key, 0) + int(n[code])
    return sorted(((s, c) for s, c in out.items() if c >= minimum), key=lambda x: -x[1])


def employment_counts(ix) -> list:
    """[(engagement, level, live roles)]: what an unstated one is called is the chips' own rule (full time, no level)."""
    k = len(ix.v_rt.values) + 1
    pair, n = np.unique(ix.emp[ix.alive].astype(np.int64) * k + ix.rt[ix.alive], return_counts=True)
    name = lambda vocab, c, unstated: unstated if vocab.values[c] == feed_index.NULL else vocab.values[c]  # noqa: E731
    return [(name(ix.v_emp, int(p // k), "full_time"), name(ix.v_rt, int(p % k), ""), int(c)) for p, c in zip(pair, n)]


def source_counts(ix) -> list:
    """Live roles by where they were read: [the employer's own board, then feed_index's numbered job boards]."""
    return [int(c) for c in np.bincount(ix.host[ix.alive], minlength=4)]


def companies_like(ix, text: str, k: int) -> list:
    """Employers with open roles whose name contains `text`: names that start with it first, then the busiest."""
    t = text.lower()
    arr = ix._pa_values("v_company")
    import pyarrow.compute as pc
    codes = np.flatnonzero(pc.match_substring(arr, t).to_numpy(zero_copy_only=False))
    if not len(codes):
        return []
    n = ix._cached(("co_live",), lambda: np.bincount(ix.company[ix.alive], minlength=len(arr)))
    codes = [int(c) for c in codes if c < len(n) and n[c]]
    codes.sort(key=lambda c: (not (ix.v_company.values[c] or "").lower().startswith(t), -n[c]))
    return [ix.v_company.values[c] for c in codes[:k]]


def city_counts(ix, by_country: dict) -> tuple:
    """({scope: {city: roles}}, [(scope, first part of the location, roles)]).

    A role counts once for a city however many of its spellings the location names, and only
    inside the city's own country, as taxonomy.city_patterns expects."""
    import pyarrow as pa
    import pyarrow.compute as pc
    n_loc = len(ix.v_loc.values)
    per_country = {}
    for scope, cities in by_country.items():
        rows = ix.alive & in_scopes(ix, [scope])
        by_loc = np.bincount(ix.loc[rows], minlength=n_loc + 1)
        present = np.flatnonzero(by_loc)
        texts = pa.array([ix.v_loc.values[int(c)] for c in present], type=pa.string())
        weight = by_loc[present]
        got = {}
        for city in cities:
            hit = np.zeros(len(present), dtype=bool)
            for s in taxonomy.city_spellings(city):
                hit |= pc.match_substring(texts, s).to_numpy(zero_copy_only=False)
            total = int(weight[hit].sum())
            if total:
                got[city] = total
        per_country[scope] = got
    # Every other place that has roles: the first comma-separated part of each live location.
    live = ix.alive
    key = ix.scope[live].astype(np.int64) * (n_loc + 1) + ix.loc[live]
    pair, n = np.unique(key, return_counts=True)
    first = {}
    for p, c in zip(pair, n):
        scope = ix.v_scope.values[int(p // (n_loc + 1))]
        seg = ix.v_loc.values[int(p % (n_loc + 1))].split(",", 1)[0]
        if seg:
            k = ("" if scope == feed_index.NULL else scope, seg)
            first[k] = first.get(k, 0) + int(c)
    return per_country, [(s, seg, c) for (s, seg), c in first.items() if c >= 3]


# --- /jobs pages (job_hubs.page_data) -------------------------------------------------------
def hub_mask(ix, spec: dict, sets: dict) -> np.ndarray:
    """job_hubs._where as a mask over the snapshot."""
    m = ix.alive & (ix.agg == 0)
    if spec.get("company"):
        m &= _codes(ix.v_company, [spec["company"]])[ix.company]
    if spec.get("scope"):
        t = ix.scope_table([spec["scope"]])
        multiple = ix.scope_table(["multiple"])[ix.scope]
        m &= t[ix.scope] | (multiple & feed_index._scopes_any_full(ix, t))
    entry = _codes(ix.v_rt, ["internship", "new_grad"])[ix.rt]
    if spec["kind"] == "gfield":
        m &= _codes(ix.v_rt, ["new_grad"])[ix.rt]
    field = spec.get("field")
    if field in sets:
        c = sets[field]
        if field == "set:new-grad":
            m &= _codes(ix.v_rt, ["new_grad"])[ix.rt]
        else:
            hit = _company_regex(ix, c["firms"])[ix.company]
            if c["cats"]:
                hit = hit | ix.cat_table(c["cats"], prefix=False)[ix.cat]
            if c["scoped"]:
                hit = hit | (_company_regex(ix, c["scoped"])[ix.company] & ix.cat_table(c["scope_cats"])[ix.cat])
            m &= hit
    elif field:
        m &= ix.cat_table([field])[ix.cat]
    if spec["kind"] in ("visa", "vfield"):
        m &= ix.visa == 1
    if spec["kind"] == "entry":
        m &= entry
    return m


def hub_data(ix, spec: dict, sets: dict, listing: int) -> dict:
    """Everything job_hubs.page_data reads with scans; `ids` are the roles to list."""
    return summary(ix, np.flatnonzero(hub_mask(ix, spec, sets)), listing)


def company_flow(ix, company: str, places, fields) -> dict:
    """job_hubs.company_flow without the closed roles: new this week, and where and in what the employer hires."""
    r = np.flatnonzero(hub_mask(ix, {"kind": "company", "company": company}, {}))
    scope = np.zeros(len(ix.v_scope.values), dtype=np.int64)
    for i in r:
        own = ix.scopes_codes[ix.scopes_ptr[i]:ix.scopes_ptr[i + 1]]
        np.add.at(scope, own if len(own) else [ix.scope[i]], 1)
    skip = ("unspecified", "multiple", "", feed_index.NULL)
    where = [(ix.v_scope.values[c], int(scope[c])) for c in np.argsort(-scope, kind="stable") if scope[c]]
    where = [(s, n) for s, n in where if s not in skip][:6]
    n = {}
    for c, k in zip(*np.unique(ix.cat[r], return_counts=True)):
        v = ix.v_cat.values[int(c)]
        if v != feed_index.NULL:
            f = v.split("/", 1)[0]
            n[f] = n.get(f, 0) + int(k)
    what = sorted(n.items(), key=lambda x: -x[1])[:6]
    return {"opened_7d": int((ix.scraped[r] >= time.time() - 7 * DAY).sum()),
            "places": [(s, k) for s, k in where if s in places], "fields": [(f, k) for f, k in what if f in fields]}


# A posting with one of these scopes can still name a city; the map places it by that city.
_ANYWHERE = ("all", "remote", "multiple", "unspecified", feed_index.NULL)


def _rows_at(ix, codes: np.ndarray) -> np.ndarray:
    """The rows whose location is one of `codes`, from a list of rows per location made once per
    index. A page about one town reads its own few rows, not all 800,000: crawlers walked 15,000 map
    pages an hour, and a scan of every column for each kept the server busy enough that its health
    check timed out and it was restarted four times (29 Dec 2026)."""
    at = ix.__dict__.get("_rows_by_loc")
    if at is None:
        order = np.argsort(ix.loc, kind="stable").astype(np.int32)
        ends = np.cumsum(np.bincount(ix.loc, minlength=len(ix.v_loc.values)))
        at = ix.__dict__["_rows_by_loc"] = (order, np.concatenate(([0], ends)))
    order, start = at
    # The list of locations is shared with newer snapshots and grows: a code past this one has no rows here.
    parts = [order[start[c]:start[c + 1]] for c in codes if c + 1 < len(start)]
    return np.concatenate(parts) if parts else np.empty(0, np.int32)


def map_rows(ix, scope: str, locs, field=None, kind=None) -> np.ndarray:
    """The rows of a /map page: roles whose location is one of `locs` (map_hubs.build_index)."""
    r = _rows_at(ix, ix.v_loc.find(locs))
    r = r[ix.alive[r] & (ix.agg[r] == 0) & _codes(ix.v_scope, (scope,) + _ANYWHERE)[ix.scope[r]]]
    if field:
        r = r[ix.cat_table([field])[ix.cat[r]]]
    if kind == "visa":
        r = r[ix.visa[r] == 1]
    if kind in ("entry", "centry"):
        r = r[_codes(ix.v_rt, ["internship", "new_grad"])[ix.rt[r]]]
    return r


def place_rows(ix, scope=None, own_scope=None, places=None, category=None, levels=None) -> np.ndarray:
    """The rows of one /now step (instant_feed.steps): roles on an employer's own board in a place, a field, at a level."""
    m = ix.alive & (ix.agg == 0)
    if scope:
        t = ix.scope_table([scope])
        m &= t[ix.scope] | (ix.scope_table(["multiple"])[ix.scope] & feed_index._scopes_any_full(ix, t))
    if own_scope:
        m &= ix.scope_table([own_scope])[ix.scope]
    if category:
        m &= ix.cat_table([category])[ix.cat]
    if levels:
        m &= _codes(ix.v_rt, levels)[ix.rt]
    if places:
        m &= ix._pa_match("v_loc", [p.lower() for p in places])[ix.loc]
    return np.flatnonzero(m)


def newest_of(ix, idx: np.ndarray, k: int) -> list:
    """The ids of the k newest of the rows `idx`, newest first (id breaks ties)."""
    if len(idx) > k:
        cut = np.partition(ix.scraped[idx], len(idx) - k)[len(idx) - k]
        idx = idx[ix.scraped[idx] >= cut]
    order = np.lexsort((-ix.id[idx].astype(np.int64), -ix.scraped[idx].astype(np.int64)))
    return [int(i) for i in ix.id[idx[order[:k]]]]


def summary(ix, r: np.ndarray, listing: int) -> dict:
    """What a page says about the rows `r`, and the ids it lists."""
    n = len(r)
    if not n:
        return {"n": 0, "ids": []}
    arr = ix.arr[r]
    stated = (ix.inf[r] & feed_index.INF_BITS["work_arrangement"]) == 0
    visa = ix.visa[r]
    company, count = np.unique(ix.company[r], return_counts=True)
    best = np.argsort(-count, kind="stable")[:8]
    return {"n": n, "companies": len(company),
            "visa_yes": int((visa == 1).sum()), "visa_no": int((visa == 0).sum()),
            "remote": int((_codes(ix.v_arr, ["remote"])[arr] & stated).sum()),
            "hybrid": int(_codes(ix.v_arr, ["hybrid"])[arr].sum()),
            "entry": int(_codes(ix.v_rt, ["internship", "new_grad"])[ix.rt[r]].sum()), "paid": int((ix.paid[r] == 1).sum()),
            "seen": _epoch(ix.seen[r].max()), "top": [(ix.v_company.values[int(company[b])], int(count[b])) for b in best],
            "ids": newest_of(ix, r, listing)}


# --- the public API (public_api.build_where) ------------------------------------------------
# Filters the snapshot can answer. Anything else in the request sends the caller to SQL.
API_FILTERS = frozenset((
    "q", "company", "domain", "role_type", "employment_type", "education", "org_type", "location_scope",
    "work_mode", "shift", "category", "city", "skills", "tech", "tech_stack", "visa", "yoe_min", "yoe_max", "seen_after", "seen_before",
    "posted_after", "posted_before", "scraped_after"))
API_NEUTRAL = frozenset(("limit", "cursor", "api_key", "format", "fields"))
_COLUMN = {"domain": ("v_dom", "dom"), "role_type": ("v_rt", "rt"), "employment_type": ("v_emp", "emp"),
           "education": ("v_edu", "edu"), "org_type": ("v_org", "org"),
           "location_scope": ("v_scope", "scope"), "work_mode": ("v_arr", "arr")}


def api_mask(ix, params: dict, many, one, whole, date) -> np.ndarray | None:
    """public_api.build_where as a mask, or None when a filter needs SQL. `many`, `one`,
    `whole` and `date` are public_api's own parsers, so a bad value fails the same way."""
    if any(k not in API_FILTERS and k not in API_NEUTRAL for k, v in params.items() if v):
        return None
    m = ix.alive.copy()
    q = one(params, "q").lower()
    if q:
        if "%" in q or "_" in q:            # LIKE wildcards: leave the meaning to Postgres
            return None
        m &= ix._pa_match("v_title", [q])[ix.title] | ix._pa_match("v_company", [q])[ix.company]
    names = many(params, "company")
    if names:
        m &= _company_mask(ix, names)[ix.company]
    for key, (vocab, col) in _COLUMN.items():
        vals = many(params, key)
        if vals:
            m &= _codes(getattr(ix, vocab), vals)[getattr(ix, col)]
    shifts = many(params, "shift")
    if shifts:
        if not all(s in shift_tags.BITS for s in shifts):
            return None                      # public_api raises the documented error
        m &= (ix.shift & shift_tags.mask(shifts)) != 0
    cats = many(params, "category")
    if cats:
        m &= ix.cat_table([c.rstrip("/") for c in cats])[ix.cat]
    cities = many(params, "city")
    if cities:
        spellings = {s.lower() for c in cities for s in [c, *taxonomy.city_spellings(c)]}
        if any("%" in s or "_" in s for s in spellings):
            return None
        m &= ix._pa_match("v_loc", sorted(spellings))[ix.loc]
    import public_api
    skills = public_api.skills_asked(params)
    if skills:
        t = _codes(ix.v_skill, skills)
        m &= feed_index._csr_any(ix.skills_ptr, ix.skills_codes, t) if len(ix.skills_codes) else False
    visa = one(params, "visa").lower()
    if visa in ("1", "true", "stated"):
        m &= ix.visa == 1
    elif visa == "likely":
        m &= (ix.visa == 1) | (np.nan_to_num(ix.vlik, nan=-1.0) >= 0.5)
    elif visa in ("0", "false", "refused"):
        m &= ix.visa == 0
    elif visa:
        return None                          # public_api raises the documented error
    lo, hi = whole(params, "yoe_min"), whole(params, "yoe_max")
    if lo is not None:
        m &= (ix.yoe >= 0) & (ix.yoe >= lo)
    if hi is not None:
        m &= (ix.yoe >= 0) & (ix.yoe <= hi)
    posted = np.where(ix.posted > 0, ix.posted, ix.scraped)
    for key, col, after in (("seen_after", ix.seen, True), ("seen_before", ix.seen, False),
                            ("posted_after", posted, True), ("posted_before", posted, False),
                            ("scraped_after", ix.scraped, True)):
        d = date(params, key)
        if d:
            at = datetime.datetime(d.year, d.month, d.day, tzinfo=_UTC).timestamp()
            m &= (col >= at) if after else (col < at)
    return m


def page_ids(ix, mask: np.ndarray, limit: int, cursor=None) -> list:
    """Matching ids, highest first, below `cursor`: the order /v1/jobs pages in."""
    ids = ix.id[mask]
    if cursor is not None:
        ids = ids[ids < cursor]
    if len(ids) > limit:
        ids = np.partition(ids, len(ids) - limit)[len(ids) - limit:]
    return [int(i) for i in np.sort(ids)[::-1]]


def company_counts(ix, mask: np.ndarray, limit: int) -> list:
    """/v1/companies rows for the matching postings."""
    idx = np.flatnonzero(mask)
    if not len(idx):
        return []
    co = ix.company[idx]
    n = np.bincount(co)
    seen = np.zeros(len(n), dtype=np.int64)
    np.maximum.at(seen, co, ix.seen[idx])
    pairs = np.unique(co.astype(np.int64) * 65536 + ix.scope[idx][:])
    pairs = pairs[(pairs % 65536) != ix.v_scope.codes.get(feed_index.NULL, -1)]
    geo = np.bincount(pairs // 65536, minlength=len(n))
    best = np.argsort(-n, kind="stable")[:limit]
    return [{"company": ix.v_company.values[int(c)], "open_roles": int(n[c]),
             "last_seen": _epoch(seen[c]), "geographies": int(geo[c])} for c in best if n[c]]

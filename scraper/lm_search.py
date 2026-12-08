"""Picker search for the intel workspace: every employer, city, region and country we have.

WHY
---
The investor/portfolio picker offered only the 300 employers with the most roles
(`lm_employers limit=300`), so Anthropic, Swiggy, Anduril and every small or private employer were
simply not in the list although their roles were in the index (prod 2026-12-06: Anduril 2,603 live
roles, Anthropic 683, Swiggy 173). Location filters were cut at 300 cities. Both lists now come
from an in-memory index built once per FeedIndex build (no SQL per keystroke).

COMPANIES: one result per employer *group*. Raw names that `entities.resolve` maps to the same
canonical issuer (mechanical suffix/region stripping and the curated ALIASES; never a guess) are
one result, with every spelling searchable. A result's `value` resolves back through
`labour_market.entity_codes`: the raw name when the group has one spelling, otherwise `N:<canonical>`.
Employers with no live role are included when we know them (company_entities, targets.json) with
`status` tracked/known and `roles` 0, so the UI can say "covered, nothing open" vs "not covered".
Aggregator-only names are left out (`aggregator_only` is counted in meta, never listed).

LOCATIONS: every resolved city/region in the live index and every country, with aliases from the
city vocabulary (Bangalore = Bengaluru, Bombay = Mumbai, Madras = Chennai ...) plus a few
curated spellings the vocabulary lacks (Gurgaon/Gurugram).
"""
from __future__ import annotations

import bisect
import json
import re
import threading
import unicodedata
from pathlib import Path
from typing import Optional

import numpy as np

import entities

_TARGETS_FILE = Path(__file__).parent / "targets.json"
_LOCK = threading.RLock()
_CACHE: dict = {}
MAX_LIMIT = 50

# Extra spellings: alias -> the name the city dimension may use. Matched against the city keys
# present in the index, so an alias for a city we do not hold does nothing.
CITY_ALIASES = {
    "gurugram": "gurgaon", "gurgaon": "gurugram", "bangalore": "bengaluru", "bengaluru": "bangalore",
    "bombay": "mumbai", "madras": "chennai", "calcutta": "kolkata", "poona": "pune", "cochin": "kochi",
    "trivandrum": "thiruvananthapuram", "baroda": "vadodara", "mysore": "mysuru", "new delhi": "delhi",
    "ncr": "delhi", "nyc": "new york", "new york city": "new york", "sf": "san francisco",
    "sfo": "san francisco", "la": "los angeles", "dc": "washington dc", "washington d.c.": "washington dc",
    "saigon": "ho chi minh city", "peking": "beijing", "bay area": "san francisco bay area",
}
COUNTRY_EXTRA = {"us": ["usa", "united states", "america", "u.s."], "uk": ["united kingdom", "britain",
                 "great britain", "england"], "ae": ["uae", "emirates", "dubai"], "de": ["germany", "deutschland"],
                 "india": ["bharat"], "nl": ["holland"], "kr": ["korea"], "cz": ["czech republic"]}


def fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = re.sub(r"[’']", "", s)
    s = re.sub(r"[^a-z0-9+#&. ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


class _Index:
    """Records plus a sorted (string, record) list for prefix lookups."""

    def __init__(self, recs: list, names: list):
        self.recs = recs
        pairs = sorted((n, i) for i, ns in enumerate(names) for n in set(ns) if n)
        self.keys = [p[0] for p in pairs]
        self.rec_of = [p[1] for p in pairs]
        self.names = names

    def search(self, q: str, limit: int, boost=None) -> list:
        q = fold(q)
        if not q:
            return [(i, 0, "") for i in sorted(range(len(self.recs)), key=lambda i: -self.recs[i]["roles"])[:limit]]
        scores: dict = {}
        matched: dict = {}

        def put(i, sc, via):
            if sc > scores.get(i, -1):
                scores[i], matched[i] = sc, via
        lo = bisect.bisect_left(self.keys, q)
        j = lo
        while j < len(self.keys) and self.keys[j].startswith(q):
            i, k = self.rec_of[j], self.keys[j]
            put(i, 1000 if k == q else 800 - min(len(k) - len(q), 60), k)
            j += 1
            if j - lo > 4000:
                break
        toks = q.split()
        if len(scores) < limit * 4 or len(toks) > 1:
            for i, ns in enumerate(self.names):
                if scores.get(i, 0) >= 800:
                    continue
                for n in ns:
                    if not n:
                        continue
                    if len(toks) > 1:
                        words = n.split()
                        if all(any(w.startswith(t) for w in words) for t in toks):
                            put(i, 600, n)
                            break
                    elif (" " + q) in (" " + n) and n.find(" " + q) >= 0:
                        put(i, 600, n)
                        break
                    elif len(q) >= 3 and q in n:
                        put(i, 300, n)
                        break
        out = sorted(scores, key=lambda i: (-(scores[i] + min(60.0, np.log1p(self.recs[i]["roles"]) * 6)),
                                            self.recs[i]["label"]))
        return [(i, scores[i], matched[i]) for i in out[:limit]]


def _targets() -> list:
    try:
        st = _TARGETS_FILE.stat()
    except OSError:
        return []
    hit = _CACHE.get("targets")
    if hit and hit[0] == st.st_mtime:
        return hit[1]
    try:
        names = [str(t.get("name") or "").strip() for t in json.loads(_TARGETS_FILE.read_text(encoding="utf-8"))
                 if isinstance(t, dict)]
    except (OSError, ValueError):
        names = []
    names = [n for n in names if n]
    _CACHE["targets"] = (st.st_mtime, names)
    return names


def _display(canon: str, members: list, roles_by_name: dict) -> str:
    """The name shown for a group: the curated display name, else the spelling with most roles."""
    if canon in entities.CANONICAL_DISPLAY:
        return entities.CANONICAL_DISPLAY[canon]
    if members:
        return max(members, key=lambda n: (roles_by_name.get(n, 0), -len(n)))
    return canon.title()


def build_companies(ctx) -> dict:
    ix = ctx.ix
    names = ix.v_company.values
    C = len(names)
    live = ctx.live()
    roles = np.bincount(ix.company[np.flatnonzero(live)], minlength=C + 1)
    allroles = np.bincount(ix.company[np.flatnonzero(ctx.ix.alive)], minlength=C + 1)
    groups: dict = {}          # canonical -> {"codes": [], "raw": set()}
    agg_only = 0
    for c, nm in enumerate(names):
        if not nm:
            continue
        if roles[c] == 0:
            if allroles[c] > 0:
                agg_only += 1
            continue
        canon = entities.resolve(nm)["canonical"] or fold(nm)
        g = groups.setdefault(canon, {"codes": [], "raw": []})
        g["codes"].append(c)
        g["raw"].append(nm)
    live_raw = {n for g in groups.values() for n in g["raw"]}
    live_fold = {fold(n) for n in live_raw}
    # alias strings per canonical (entities.ALIASES: alias -> canonical)
    alias_of: dict = {}
    for a, canon in entities.ALIASES.items():
        alias_of.setdefault(canon, []).append(a)
    ent = ctx.ent or {}
    for raw, e in ent.items():       # known to company_entities but nothing live
        if raw in live_raw or not raw:
            continue
        canon = entities.resolve(raw)["canonical"] or fold(raw)
        g = groups.setdefault(canon, {"codes": [], "raw": [], "known": []})
        g.setdefault("known", []).append(raw)
    tset = set(_targets())
    for nm in _targets():
        if nm in live_raw or fold(nm) in live_fold:
            continue
        canon = entities.resolve(nm)["canonical"] or fold(nm)
        g = groups.setdefault(canon, {"codes": [], "raw": [], "known": []})
        g.setdefault("known", []).append(nm)
    recs, nmlist = [], []
    tk, tkeys = ctx.co_attr("ticker")
    sc, skeys = ctx.co_attr("sector")
    fc, fkeys = ctx.co_attr("funding_stage")
    hc, hkeys = ctx.co_attr("hq")
    by_name = {names[c]: int(roles[c]) for c in range(C)}
    for canon, g in groups.items():
        codes = g["codes"]
        r = int(sum(roles[c] for c in codes))
        members = g["raw"] or g.get("known", [])
        label = _display(canon, members, by_name)
        value = (g["raw"][0] if len(g["raw"]) == 1 else "N:" + canon) if codes else \
            (g["known"][0] if len(set(g.get("known", []))) == 1 else "N:" + canon)
        c0 = max(codes, key=lambda c: roles[c]) if codes else None
        ticker = tkeys[tk[c0]] if c0 is not None and tk[c0] >= 0 else None
        e0 = ent.get((g.get("known") or [None])[0]) if c0 is None else None
        if ticker is None and e0 and e0.get("ticker"):
            ticker = e0["ticker"]
        rec = {"value": value, "label": label, "kind": "company", "roles": r,
               "status": "live" if r else ("tracked" if g.get("known") and not codes and
                                            any(n in tset for n in g["known"][:3]) else "known"),
               "variants": len(set(members)), "ticker": ticker,
               "sector": skeys[sc[c0]] if c0 is not None and sc[c0] >= 0 else (e0 or {}).get("sector"),
               "stage": fkeys[fc[c0]] if c0 is not None and fc[c0] >= 0 else (e0 or {}).get("funding_stage"),
               "hq": hkeys[hc[c0]] if c0 is not None and hc[c0] >= 0 else (e0 or {}).get("hq"),
               "canonical": canon, "codes": codes}
        ns = {fold(label), fold(canon)} | {fold(m) for m in members} | {fold(a) for a in alias_of.get(canon, [])}
        ns |= {fold(entities.normalize(m)) for m in members[:6]}
        if ticker:
            ns.add(fold(str(ticker).split(".")[0]))
        recs.append(rec)
        nmlist.append([n for n in ns if n])
    idx = _Index(recs, nmlist)
    by_canon = {r["canonical"]: r for r in recs}
    return {"index": idx, "by_canon": by_canon, "aggregator_only": agg_only,
            "live_groups": sum(1 for r in recs if r["roles"]),
            "known_groups": sum(1 for r in recs if not r["roles"])}


def build_locations(ctx) -> dict:
    import city_resolver
    from labour_market import COUNTRY_ALIASES, COUNTRY_NAMES, label_of
    live = np.flatnonzero(ctx.live())
    recs, names = [], []
    cc, ck = ctx.dim("city")
    sc, sk = ctx.dim("country")
    c = cc[live]
    n_city = np.bincount(c[c >= 0], minlength=len(ck))
    # the country each city mostly sits in
    best: dict = {}
    ok = (c >= 0) & (sc[live] >= 0)
    if ok.any():
        S = len(sk) + 1
        u, n = np.unique(c[ok].astype(np.int64) * S + sc[live][ok], return_counts=True)
        for k, cnt in zip(u, n):
            city, country = int(k // S), int(k % S)
            if city not in best or cnt > best[city][1]:
                best[city] = (country, cnt)
    alias_idx = city_resolver._alias_index()
    by_card: dict = {}
    for a, hits in alias_idx.items():
        for card, _scope in hits:
            by_card.setdefault(card.lower(), set()).add(a)
    present = set(ck)
    for i, key in enumerate(ck):
        if n_city[i] <= 0:
            continue
        country = sk[best[i][0]] if i in best else None
        cname = COUNTRY_NAMES.get(country, country.upper() if country and len(country) <= 3 else (country or "").title())
        label = label_of("city", key)
        ns = {fold(key), fold(label)} | {fold(a) for a in by_card.get(key, ())}
        extra = CITY_ALIASES.get(key)
        if extra:
            ns.add(fold(extra))
        ns |= {fold(a) for a, t in CITY_ALIASES.items() if t == key}
        recs.append({"value": "city:" + key, "label": label + (", " + cname if cname else ""), "kind": "city",
                     "roles": int(n_city[i]), "country": country, "name": label})
        names.append([n for n in ns if n])
    cs = ctx.dim("country")[0][live]
    n_ctry = np.bincount(cs[cs >= 0], minlength=len(sk))
    for i, key in enumerate(sk):
        if n_ctry[i] <= 0 or key in ("remote", "multiple"):
            continue
        label = label_of("country", key)
        ns = {fold(key), fold(label)} | {fold(x) for x in COUNTRY_EXTRA.get(key, [])}
        ns |= {fold(a) for a, t in COUNTRY_ALIASES.items() if t == key}
        recs.append({"value": "country:" + key, "label": label, "kind": "country", "roles": int(n_ctry[i]),
                     "country": key, "name": label})
        names.append([n for n in ns if n])
    return {"index": _Index(recs, names)}


def _per_ctx(ctx, name: str, build):
    key = (id(ctx.ix), getattr(ctx.ix, "loaded_at", 0), id(ctx.ent), name)
    with _LOCK:
        hit = _CACHE.get(name)
        if hit and hit[0] == key:
            return hit[1]
    val = build(ctx)
    with _LOCK:
        _CACHE[name] = (key, val)
        _CACHE.pop("q:" + name, None)
    return val


def companies(ctx) -> dict:
    return _per_ctx(ctx, "companies", build_companies)


def locations(ctx) -> dict:
    return _per_ctx(ctx, "locations", build_locations)


def codes_for_group(ctx, canonical: str) -> list:
    """Company codes of an `N:<canonical>` key (or [] when no live spelling)."""
    r = companies(ctx)["by_canon"].get(canonical.strip().lower()) or companies(ctx)["by_canon"].get(
        entities.normalize(canonical))
    return list(r["codes"]) if r else []


def fuzzy(ctx, text: str, limit: int = 3, cutoff: float = 0.86) -> list:
    """Near spellings of `text` (typos: Swigy -> Swiggy) as candidate records, best first. Only ever
    offered as a suggestion for the user to confirm; never counted as a match."""
    import difflib
    q = fold(text)
    if len(q) < 4:
        return []
    c = companies(ctx)
    buckets = c.get("_buckets")
    if buckets is None:
        buckets = {}
        for i, ns in enumerate(c["index"].names):
            for n in ns:
                if n:
                    buckets.setdefault(n[:1], []).append((n, i))
        c["_buckets"] = buckets
    cand = buckets.get(q[:1], [])
    best: dict = {}
    for n, i in cand:
        if abs(len(n) - len(q)) > 3:
            continue
        r = difflib.SequenceMatcher(None, q, n).ratio()
        if r >= cutoff and r > best.get(i, 0):
            best[i] = r
    recs = c["index"].recs
    return [recs[i] for i in sorted(best, key=lambda i: (-best[i], -recs[i]["roles"]))[:limit]]


def lookup(ctx, text: str, limit: int = 3) -> list:
    """Candidate employers for free text (a pasted portfolio name): [(record, score)], best first.
    Score 1000 = same spelling after normalisation; lower = prefix/word match."""
    idx = companies(ctx)["index"]
    return [(idx.recs[i], s) for i, s, _v in idx.search(text, limit)]


def _public(rec: dict, via: str, q: str) -> dict:
    out = {k: v for k, v in rec.items() if k not in ("codes", "canonical")}
    if via and q and fold(via) != fold(rec["label"]) and fold(q):
        out["matched"] = via
    return {k: v for k, v in out.items() if v is not None}


def search(ctx, kind: str, q: str, limit: int = 12) -> dict:
    kind = (kind or "company").lower()
    limit = max(1, min(int(limit), MAX_LIMIT))
    ck = ("q", kind, fold(q), limit)
    with _LOCK:
        hit = _CACHE.get("q:" + kind)
    key = (id(ctx.ix), getattr(ctx.ix, "loaded_at", 0), id(ctx.ent))
    if hit and hit[0] == key and ck in hit[1]:
        return hit[1][ck]
    if kind == "company":
        c = companies(ctx)
        res = [_public(c["index"].recs[i], via, q) for i, _s, via in c["index"].search(q, limit)]
        meta = {"employers": c["live_groups"], "known_without_live_roles": c["known_groups"],
                "aggregator_only_excluded": c["aggregator_only"]}
    elif kind in ("location", "city", "region", "country"):
        loc = locations(ctx)
        found = loc["index"].search(q, limit * 3 if kind != "location" else limit)
        res = [_public(loc["index"].recs[i], via, q) for i, _s, via in found]
        if kind in ("city", "country"):
            res = [r for r in res if r["kind"] == kind][:limit]
        meta = {"places": len(loc["index"].recs)}
    elif kind == "skill":
        from labour_market import skill_stats
        st = _per_ctx(ctx, "skills", lambda cx: _Index(
            [{"value": v, "label": v, "kind": "skill", "roles": int(n)} for v, n in
             zip(cx.ix.v_skill.values, skill_stats(cx, cx.live())["roles"])],
            [[fold(v)] for v in cx.ix.v_skill.values]))
        res = [_public(st.recs[i], via, q) for i, _s, via in st.search(q, limit) if st.recs[i]["roles"] > 0]
        meta = {"skills": len(st.recs)}
    elif kind == "sector":
        sc, sk = ctx.co_attr("sector")
        live = ctx.live()
        co = ctx.ix.company[np.flatnonzero(live)]
        n = np.bincount(sc[co][sc[co] >= 0], minlength=len(sk))
        st = _per_ctx(ctx, "sectors", lambda cx: _Index(
            [{"value": k, "label": k, "kind": "sector", "roles": int(n[i])} for i, k in enumerate(sk)],
            [[fold(k)] for k in sk]))
        res = [_public(st.recs[i], via, q) for i, _s, via in st.search(q, limit)]
        meta = {"sectors": len(sk)}
    else:
        raise ValueError("kind must be company, location, city, country, skill or sector.")
    out = {"kind": kind, "q": q, "results": res, "meta": meta,
           "method": "In-memory index over every employer in the live index (spellings grouped by "
                     "entities.resolve, never fuzzy-merged) and every resolved city and country; ranked by "
                     "match quality, then live roles. status: live = open roles now; tracked/known = in our "
                     "records with none open."}
    with _LOCK:
        h = _CACHE.get("q:" + kind)
        if not h or h[0] != key:
            h = _CACHE["q:" + kind] = (key, {})
        if len(h[1]) > 2000:
            h[1].clear()
        h[1][ck] = out
    return out

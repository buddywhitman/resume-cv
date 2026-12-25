"""The tiered programme catalogue (data/programmes.json): level -> discipline -> programme ->
specialisation, each programme mapped to the skills it teaches and to the job functions and
categories its graduates enter.

A reviewed generic taxonomy on the Indian regulators' degree nomenclature; provenance and the
builder live in data/programmes.json's _meta and scripts/maintenance/build_programmes.py. Pure
data access: no database, no index. Demand numbers come from labour_market_edu.py, which reads
this module for the mapping.
"""
from __future__ import annotations

import json
import os
import re
import threading
from typing import Optional

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "programmes.json")
_LOCK = threading.Lock()
_DATA: dict = {}


def load_data(d: dict) -> None:
    """Use `d` instead of the file (the builder maps titles before the file exists)."""
    with _LOCK:
        _DATA.clear()
    _index(d)


def _index(d: dict) -> None:
    with _LOCK:
        if True:
            by_id = {p["id"]: p for p in d["programmes"]}
            alias = {}
            for p in d["programmes"]:
                if p.get("preset_id"):
                    alias[p["preset_id"]] = p["id"]
            _DATA.update(d=d, by_id=by_id, alias=alias, disc={x["id"]: x for x in d["disciplines"]},
                         levels={x["id"]: x for x in d["levels"]})


def _load() -> dict:
    if not _DATA:
        with open(PATH, encoding="utf-8") as fh:
            _index(json.load(fh))
    return _DATA


def meta() -> dict:
    return _load()["d"]["_meta"]


def levels() -> list:
    return _load()["d"]["levels"]


def disciplines() -> list:
    return _load()["d"]["disciplines"]


def all_programmes() -> list:
    return _load()["d"]["programmes"]


def get(pid: str) -> Optional[dict]:
    """A programme by catalogue id or by one of the original preset ids (cse_it, mba, ...)."""
    d = _load()
    pid = (pid or "").strip().lower()
    return d["by_id"].get(d["alias"].get(pid, pid))


def level_name(level: str) -> str:
    return (_load()["levels"].get(level) or {}).get("name", level)


def education_req(level: str) -> Optional[str]:
    return (_load()["levels"].get(level) or {}).get("education_req")


def discipline(did: str) -> Optional[dict]:
    return _load()["disc"].get(did)


def same_market(pid: str) -> list:
    """Names of other programmes read against exactly the same categories. The taxonomy has no finer field to
    tell them apart (allied health is one flat category), so their figures are the same and must say so."""
    d = _load()
    if "_same" not in d:
        by: dict = {}
        for p in d["by_id"].values():
            by.setdefault(tuple(sorted(p["categories"])), []).append(p)
        d["_same"] = {p["id"]: [o["name"] for o in ps if o is not p] for ps in by.values() for p in ps}
    return d["_same"].get(pid, [])


def programme_view(p: dict, full: bool = True) -> dict:
    """The programme as the API returns it (skills merged with its discipline's shared ones)."""
    d = _load()
    disc = d["disc"][p["discipline"]]
    out = {"id": p["id"], "name": p["name"], "discipline": p["discipline"], "discipline_name": disc["name"],
           "group": disc["group"], "levels": p["levels"], "sources": p["sources"],
           "functions": p["functions"], "categories": p["categories"],
           "specialisation_count": len(p["specialisations"]), "same_market": same_market(p["id"])}
    if p.get("preset_id"):
        out["preset_id"] = p["preset_id"]
    if full:
        out.update(skills=skills_of(p), topics=p["topics"], aliases=p["aliases"],
                   specialisations=p["specialisations"])
    return out


def skills_of(p: dict, specialisation: str = "") -> list:
    """Taught skill keys: the programme's own, the discipline's shared ones, and (when named)
    the chosen specialisation's. Order is stable; duplicates removed."""
    d = _load()
    out = list(p["skills"]) + list(d["disc"][p["discipline"]]["skills"])
    if specialisation:
        s = specialisation.strip().lower()
        for sp in p["specialisations"]:
            if sp["name"].lower() == s:
                out += sp["skills"]
    return list(dict.fromkeys(out))


def tree(level: str = "") -> dict:
    """{level: {discipline: [programme summaries]}} (one level when `level` is given)."""
    out: dict = {}
    for p in all_programmes():
        for lv in p["levels"]:
            if level and lv != level:
                continue
            out.setdefault(lv, {}).setdefault(p["discipline"], []).append(
                {"id": p["id"], "name": p["name"], "degrees": [x["degree"] for x in p["levels"][lv]],
                 "specialisations": len(p["specialisations"])})
    return out


_WORD = re.compile(r"[a-z0-9+#&]+")
_STOP = {"of", "and", "in", "the", "for", "with", "to", "a", "an", "bachelor", "master", "masters", "degree", "programme",
         "program", "course", "science", "sciences", "technology", "technologies", "studies", "lateral", "entry", "transfer", "international", "hons", "honours", "honors", "research", "integrated", "dual", "diploma", "certificate", "fellowship", "pg"}


def _tokens(s: str) -> set:
    return {w for w in _WORD.findall((s or "").lower()) if w not in _STOP and len(w) > 1}


def _degrees(p: dict) -> set:
    out = p.get("_deg")
    if out is None:
        out = p["_deg"] = {re.sub(r"[^a-z0-9]", "", d["degree"].lower()) for ds in p["levels"].values() for d in ds}
    return out


def search(q: str, level: str = "", limit: int = 20) -> list:
    """Programmes ranked by how well the query matches name, alias or specialisation. Exact
    id/name matches first, then token overlap; programmes that do not offer `level` are skipped."""
    qt = _tokens(q)
    ql = (q or "").strip().lower()
    qn = re.sub(r"[^a-z0-9]", "", ql)
    scored = []
    for p in all_programmes():
        if level and level not in p["levels"]:
            continue
        s = 0.0
        names = [p["name"]] + p["aliases"]
        if qn and qn in _degrees(p):
            s = 60                                    # the degree itself: "B.Des", "BHM", "MBBS"
        if ql and (ql == p["id"] or ql in (n.lower() for n in names)):
            s = 100
        if s >= 100:
            pass
        elif qt:
            best = max((len(qt & _tokens(n)) / max(1, len(qt | _tokens(n))) for n in names), default=0)
            sp = max((len(qt & _tokens(x["name"])) / max(1, len(qt)) for x in p["specialisations"]), default=0)
            s = max(s, 10 * max(best, 0.45 * sp))
            if ql and any(ql in n.lower() for n in names):
                s += 4
        if s > 0:
            scored.append((s, p))
    scored.sort(key=lambda t: (-t[0], t[1]["name"]))
    return [dict(programme_view(p, full=False), score=round(s, 2)) for s, p in scored[:limit]]


def best_match(name: str, level: str = "", min_score: float = 2.0) -> list:
    """Top catalogue candidates for a programme name read from a document (confidence is a
    token-overlap score, shown to the user; never a silent answer)."""
    return [m for m in search(name, level, 3) if m["score"] >= min_score] or \
           [m for m in search(name, "", 3) if m["score"] >= min_score]

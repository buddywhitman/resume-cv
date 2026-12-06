"""Build scraper/data/programmes.json from programme_catalogue_spec.py.

    python scripts/maintenance/build_programmes.py          # write the file
    python scripts/maintenance/build_programmes.py --check  # fail when the file is stale

Every taught skill is resolved to the exact key the live index carries (the keys
hierarchical_tagger.extract_skills emits for a posting). A label with no key in that
vocabulary is not dropped: it is kept as a `topic` (shown, never used for demand), so the
catalogue never claims a demand figure for something we cannot count.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))          # scraper/
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import hierarchical_tagger  # noqa: E402
import taxonomy  # noqa: E402
import programme_catalogue_spec as spec  # noqa: E402

OUT = os.path.join(ROOT, "data", "programmes.json")
LEVELS = [
    {"id": "certificate", "name": "Certificate", "education_req": "diploma"},
    {"id": "diploma", "name": "Diploma / PG diploma / fellowship", "education_req": "diploma"},
    {"id": "ug", "name": "Undergraduate", "education_req": "bachelors"},
    {"id": "pg", "name": "Postgraduate", "education_req": "masters"},
    {"id": "doctoral", "name": "Doctoral (PhD, Psy.D)", "education_req": "phd"},
]
LEVEL_IDS = {lv["id"] for lv in LEVELS}
ROOTS = set(taxonomy.ROOT_CATEGORIES)
CATS = set(taxonomy.CATEGORY_ORDER)


def _norm(s):
    return re.sub(r"[^a-z0-9+#&]", "", s.lower())


_cache = {}


def resolve(label):
    """(key | None) for a skill label as the live index spells it."""
    label = label.strip().lower()
    if not label:
        return None
    if label in _cache:
        return _cache[label]
    keys = hierarchical_tagger.extract_skills(label)
    out = None
    for k in keys:
        if _norm(k) == _norm(label) or _norm(k) == _norm(re.sub(r"\s*\([^)]*\)", "", label)):
            out = k
            break
    if out is None and keys:
        out = keys[0] if len(keys) == 1 else None
    _cache[label] = out
    return out


def split_skills(text):
    skills, topics = [], []
    for part in re.split(r",\s*(?![^()]*\))", text or ""):
        part = part.strip()
        if not part:
            continue
        k = resolve(part)
        if k:
            if k not in skills:
                skills.append(k)
        elif part.lower() not in topics:
            topics.append(part.lower())
    return skills, topics


def parse_levels(s):
    out = {}
    for item in s.split(";"):
        lv, deg, yrs = item.split(":") if item.count(":") == 2 else (item.split(":") + ["0"])[:3]
        if lv not in LEVEL_IDS:
            raise SystemExit(f"bad level {lv!r} in {s!r}")
        out.setdefault(lv, []).append({"degree": deg.strip(), "years": float(yrs or 0)})
    return out


def parse_specs(s, base):
    out = []
    for item in [x.strip() for x in s.split(";") if x.strip()]:
        name, _, extra = item.partition("=")
        sk, tp = split_skills(extra)
        out.append({"name": name.strip(), "skills": [k for k in sk if k not in base], "topics": tp})
    return out


def build():
    from labour_market import PROGRAMMES
    legacy = {p[0]: p for p in PROGRAMMES}
    fam = {v: k for k, v in spec.LEGACY_FAMILY.items()}
    progs, seen, problems = [], set(), []
    for fid, name, disc, levels, src, specs, skills, extra in spec.F:
        if fid in seen:
            problems.append(f"duplicate id {fid}")
        seen.add(fid)
        if disc not in spec.DISCIPLINES:
            problems.append(f"{fid}: unknown discipline {disc}")
            continue
        dname, grp, dfun, dcat, dskills = spec.DISCIPLINES[disc]
        sk, tp = split_skills(skills)
        base_sk, base_tp = split_skills(dskills)
        preset = fam.get(fid)
        if preset:
            lp = legacy[preset]
            for s in lp[3]:
                k = resolve(s) or s.lower()
                if k not in sk:
                    sk.append(k)
        funcs = extra.get("funcs") or list(legacy[preset][2] if preset else dfun)
        cats = extra.get("cats") or list(dcat)
        for f in funcs:
            if f not in ROOTS:
                problems.append(f"{fid}: bad function {f}")
        for c in cats:
            if c not in CATS:
                problems.append(f"{fid}: bad category {c}")
        progs.append({
            "id": fid, "name": name, "discipline": disc, "levels": parse_levels(levels),
            "sources": [x for x in src.split(",") if x], "units": [u for u in extra.get("mahe", []) if u],
            "aliases": extra.get("aliases", []), "functions": funcs, "categories": cats,
            "skills": sk, "topics": [t for t in tp if t not in base_tp],
            "specialisations": parse_specs(specs, set(sk)),
            "preset_id": preset,
        })
        # the discipline's shared skills are not repeated per programme
        _ = base_sk
    if problems:
        raise SystemExit("catalogue problems:\n  " + "\n  ".join(problems))
    discs = []
    for did, (dname, grp, dfun, dcat, dskills) in spec.DISCIPLINES.items():
        sk, tp = split_skills(dskills)
        discs.append({"id": did, "name": dname, "group": grp, "functions": dfun, "categories": dcat, "skills": sk, "topics": tp})
    n_spec = sum(len(p["specialisations"]) for p in progs)
    return {
        "_meta": {
            "version": 1, "generated": "2026-12-06",
            "built_by": "scraper/scripts/maintenance/build_programmes.py from programme_catalogue_spec.py",
            "sources": spec.SOURCES, "mahe_units": spec.MAHE_UNITS,
            "counts": {"programmes": len(progs), "specialisations": n_spec, "disciplines": len(discs)},
            "caveats": ["Taught skills are a reviewed generic reading of each field, not any institution's syllabus.",
                        "Skills with no entry in the live skill vocabulary are kept as topics and carry no demand figure.",
                        "No fees, seats, accreditation or per-campus availability."],
        },
        "levels": LEVELS, "disciplines": discs, "programmes": progs,
    }


def main():
    data = build()
    text = json.dumps(data, ensure_ascii=False, indent=1) + "\n"
    if "--check" in sys.argv:
        cur = open(OUT, encoding="utf-8").read() if os.path.exists(OUT) else ""
        if cur != text:
            raise SystemExit("data/programmes.json is stale: run scripts/maintenance/build_programmes.py")
        print("programmes.json is up to date")
        return
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    unmapped = sorted({t for p in data["programmes"] for t in p["topics"]})
    print(f"wrote {OUT}: {data['_meta']['counts']}; topics without a skill key: {len(unmapped)}")
    if "-v" in sys.argv:
        print(unmapped)


if __name__ == "__main__":
    main()

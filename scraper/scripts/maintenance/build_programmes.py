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
    """[keys] for a skill label as the live index spells it ([] when the vocabulary has none)."""
    label = label.strip().lower()
    if not label:
        return []
    if label in _cache:
        return _cache[label]
    keys = hierarchical_tagger.extract_skills(label)
    out = [k for k in keys if _norm(k) == _norm(label) or _norm(k) == _norm(re.sub(r"\s*\([^)]*\)", "", label))]
    _cache[label] = out or list(keys)
    return _cache[label]


def split_skills(text):
    skills, topics = [], []
    for part in re.split(r",\s*(?![^()]*\))", text or ""):
        part = part.strip()
        if not part:
            continue
        ks = resolve(part)
        if ks:
            skills += [k for k in ks if k not in skills]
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
                ks = resolve(s)
                if not ks and s.lower() not in tp:
                    tp.append(s.lower())
                sk += [k for k in ks if k not in sk]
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


_MAHE_DEG = {"btech": "B.Tech", "mtech": "M.Tech", "bsc": "B.Sc", "msc": "M.Sc", "bba": "BBA", "mba": "MBA", "bcom": "B.Com",
             "mcom": "M.Com", "ba": "B.A.", "ma": "M.A.", "llb": "LL.B", "llm": "LL.M", "bpharm": "B.Pharm", "mpharm": "M.Pharm",
             "bpt": "BPT", "mpt": "MPT", "mbbs": "MBBS", "bds": "BDS", "mds": "MDS", "md": "MD", "ms": "MS", "dm": "DM",
             "mch": "MCh", "bdes": "B.Des", "mdes": "M.Des", "march": "M.Arch", "me": "M.E.", "mca": "MCA", "pharm": "Pharm.D",
             "bpsy": "B.Psy", "dpharm": "D.Pharm", "pgd": "PG Diploma", "bsn": "B.Sc Nursing"}
_PG_START = ("m", "pg", "advanced-postgraduate")
_DEGREE_PREFIX = re.compile(r"^(?:integrated\s+)?(?:b\.?\s?tech|m\.?\s?tech|b\.?\s?sc\.?|m\.?\s?sc\.?|b\.?\s?com\.?|m\.?\s?com\.?|b\.?\s?a\.?|m\.?\s?a\.?|"
                            r"bba|mba|bca|mca|bfa|mfa|b\.?\s?des\.?|m\.?\s?des\.?|b\.?\s?arch\.?|m\.?\s?arch\.?|b\.?\s?pharm\.?|m\.?\s?pharm\.?|"
                            r"ll\.?\s?b\.?|ll\.?\s?m\.?|executive mba|bachelor of|master of|masters in|master in|bachelor in|pg diploma in|post graduate diploma in|"
                            r"diploma in|certificate in|certificate course in|advance diploma in|professional diploma in|b\.?\s?ed\.?|m\.?\s?ed\.?|"
                            r"psy\.?\s?d\.?|m\.?\s?phil|ph\.?\s?d\.?)\b[\s.\-:,]*", re.I)


# A title that opens with one of these degrees is that degree's field (the specialisation is read from the rest).
DEGREE_FIXED = [("mba", "mba"), ("executivemba", "mba"), ("bbamba", "mba"), ("bba", "bba"), ("bca", "bca_mca"), ("mca", "bca_mca"),
                ("llb", "law_prog"), ("llm", "law_prog"), ("balb", "law_prog"), ("bcomllb", "law_prog"), ("bcom", "bcom"),
                ("mcom", "bcom"), ("bfa", "visual_comm"), ("mfa", "fine_arts"), ("bed", "education_prog"), ("med", "education_prog"),
                ("belEd", "education_prog"), ("bpharm", "pharm"), ("mpharm", "pharm"), ("pharmd", "pharm"), ("doctorofpharmacy", "pharm"),
                ("barch", "architecture"), ("march", "architecture"), ("mbbs", "mbbs"), ("bds", "dental"), ("mds", "dental"),
                ("bpt", "physio"), ("mpt", "physio"), ("bot", "ot"), ("mot", "ot"), ("bsw", "social_work"), ("msw", "social_work"),
                ("bachelorofsocialwork", "social_work"), ("masterofsocialwork", "social_work"), ("psyd", "psychology"),
                ("bhm", "hotel_mgmt"), ("bachelorofhotel", "hotel_mgmt"), ("bachelorofplanning", "urban_planning"), ("mplan", "urban_planning"),
                ("bachelorofarch", "architecture"), ("bachelorofphar", "pharm"), ("bachelorofocc", "ot"), ("bachelorofphy", "physio")]


def title_level(title):
    t = title.strip()
    low = t.lower()
    if re.match(r"(?i)^(ph\.?\s?d|psy\.?\s?d|doctor of philosophy|integrated master of science \(.*\) - doctor)", t):
        return "doctoral"
    if re.match(r"(?i)^(certificate|english enhancement|amity-merck certificate)", t):
        return "certificate"
    if re.match(r"(?i)^(pg diploma|post graduate diploma|postgraduate diploma|diploma|advance|professional diploma|fellowship)", t):
        return "diploma"
    if re.match(r"(?i)^(m\.?\s?(tech|sc|a|com|des|arch|pharm|ed|phil|p\.?\s?ed|plan|e)\b|mba|mca|mfa|m\.?\s?a\.?\(|ma\b|master|masters|ll\.?\s?m|executive mba|msc|mtech|mdes|mpharm)", t):
        return "pg"
    if "doctor of pharmacy" in low:
        return "ug"
    return "ug"


def mahe_title(slug):
    toks = slug.split("-")
    head = toks[0]
    lvl = "ug"
    if head in ("phd",):
        return "Ph.D " + " ".join(toks[1:]).title(), "doctoral"
    if head in ("fellowship", "pg", "pgd", "advanced", "mlt") or slug.startswith(("fellowship", "pgd", "pg-", "advanced-postgraduate", "post-graduate")):
        lvl = "diploma"
    elif head.startswith("certificate") or slug.startswith(("certificate", "nurse-practitioner")):
        lvl = "certificate" if head.startswith("certificate") else "diploma"
    elif head in ("mtech", "msc", "mba", "mcom", "ma", "mpt", "mpharm", "md", "ms", "dm", "mch", "mds", "mdes", "march", "me", "mca", "llm",
                  "master", "masters", "msw") or slug.startswith(("master", "m-")):
        lvl = "pg"
    elif head in ("dpharm",) or slug.startswith("diploma"):
        lvl = "diploma"
    rest = toks[1:] if head in _MAHE_DEG else toks
    words = [w if w in ("and", "of", "in", "the", "for") else w.capitalize() for w in rest]
    prefix = _MAHE_DEG.get(head, "")
    if slug.startswith(("bachelor", "master")):
        prefix, words = "", [w if w in ("and", "of", "in") else w.capitalize() for w in toks]
    return (prefix + " " + " ".join(words)).strip(), lvl


def build_titles(data):
    """Published titles (MAHE slugs, Amity course finder) mapped to catalogue fields by name."""
    import programmes as cat
    cat.load_data(data)
    src = os.path.join(ROOT, "data", "source")
    mahe = json.load(open(os.path.join(src, "mahe_programs.json"), encoding="utf-8"))
    amity = json.load(open(os.path.join(src, "amity_courses.json"), encoding="utf-8"))
    campus_ids = {"manipal": "manipal", "bengaluru": "bengaluru", "mangalore": "mangalore", "jamshedpur": "jamshedpur", "": "manipal"}
    titles, unmatched = [], []

    def match(name, level):
        core = _DEGREE_PREFIX.sub("", name).strip() or name
        dk = re.sub(r"[^a-z]", "", re.match(r"[A-Za-z. ,]+", name.lower() + " ").group(0).split("(")[0])[:8]
        fixed = next((f for k, f in DEGREE_FIXED if dk.startswith(k)), None)
        if fixed:
            h = {"id": fixed, "score": 50.0}
        else:
            hits = cat.search(core, level, 3) or cat.search(core, "", 3)
            h = hits[0] if hits and hits[0]["score"] >= 3.0 else None
        if not h:
            return None, None, 0
        p = cat.get(h["id"])
        qt = cat._tokens(core)
        best, bs = "", 0
        for sp in p["specialisations"]:
            ov = len(qt & cat._tokens(sp["name"])) / max(1, len(cat._tokens(sp["name"])))
            if ov > bs and ov >= 0.5:
                best, bs = sp["name"], ov
        return h["id"], best, h["score"]

    for r in mahe["programmes"]:
        title, lvl = mahe_title(r["slug"])
        fid, sp, sc = match(title, lvl)
        titles.append({"inst": "mahe", "title": title, "level": lvl, "years": None, "unit": r["unit"], "campuses": [campus_ids.get(r["campus"], "manipal")],
                       "field": fid, "specialisation": sp or None, "score": round(sc, 1), "title_basis": "derived from the page URL slug"})
        if not fid:
            unmatched.append(title)
    amity_campus = {c["name"]: c["id"] for c in spec.INSTITUTIONS["amity"]["campuses"]}
    for c in amity["courses"]:
        lvl = title_level(c["title"])
        fid, sp, sc = match(c["title"], lvl)
        schools = spec.AMITY_SCHOOL_OF_FIELD.get(fid) or spec.AMITY_SCHOOL_OF_DISCIPLINE.get((cat.get(fid) or {}).get("discipline"), []) if fid else []
        titles.append({"inst": "amity", "title": c["title"], "level": lvl, "years": c["years"], "unit": "",
                       "campuses": [amity_campus[x] for x in c["campuses"] if x in amity_campus], "schools": schools,
                       "field": fid, "specialisation": sp or None, "score": round(sc, 1), "title_basis": "as listed"})
        if not fid:
            unmatched.append(c["title"])
    return titles, unmatched


def add_institutions(data):
    titles, unmatched = build_titles(data)
    insts = []
    for iid, d in spec.INSTITUTIONS.items():
        units = []
        if iid == "mahe":
            seen = {t["unit"] for t in titles if t["inst"] == "mahe" and t["unit"]}
            for code in sorted(seen):
                units.append({"code": code, "name": spec.MAHE_UNITS.get(code, code.upper()), "basis": "sourced"})
            for code, (nm, basis) in d["extra_units"].items():
                if code not in seen:
                    units.append({"code": code, "name": nm, "basis": basis})
        else:
            units = [{"code": k, "name": v, "basis": "known"} for k, v in d["schools"].items()]
        insts.append({"id": iid, "name": d["name"], "short": d["short"], "kind": d["kind"], "website": d["website"],
                      "campuses": d["campuses"], "units": units, "catchments": d["catchments"],
                      "units_basis": d.get("schools_basis", "unit named in each programme page URL"),
                      "titles": sum(1 for t in titles if t["inst"] == iid)})
    data["institutions"] = insts
    data["titles"] = titles
    # which institutions/units/campuses offer each field, from the published titles only
    for p in data["programmes"]:
        offered = {}
        for t in titles:
            if t["field"] != p["id"]:
                continue
            o = offered.setdefault(t["inst"], {"titles": 0, "units": set(), "campuses": set(), "levels": set()})
            o["titles"] += 1
            o["units"] |= set([t["unit"]] if t["unit"] else t.get("schools", []))
            o["campuses"] |= set(t["campuses"])
            o["levels"].add(t["level"])
        p["offered"] = {k: {"titles": v["titles"], "units": sorted(v["units"]), "campuses": sorted(v["campuses"]), "levels": sorted(v["levels"])}
                        for k, v in offered.items()}
    data["_meta"]["counts"].update(titles=len(titles), titles_mapped=len(titles) - len(unmatched), institutions=len(insts))
    data["_meta"]["unmapped_titles"] = sorted(set(unmatched))[:400]
    data["_meta"]["priority_cities"] = spec.PRIORITY_CITIES
    return data


def main():
    data = add_institutions(build())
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

"""BL-21 feasibility spike: how many of our employers can be matched to public H-1B filings?

Reads one or more DOL OFLC LCA disclosure files (LCA_Disclosure_Data_FY*.xlsx, public, from
https://www.dol.gov/agencies/eta/foreign-labor/performance), counts certified H-1B
applications per employer, and matches a list of our employer names against them.

Three match tiers, reported separately so the rate is never flattered by a loose rule:
  * exact: same name after normalising case, punctuation and legal suffixes (Inc, LLC, ...);
  * alias (checked first): a short, reviewed list of names we display differently from how they
    file (ALIASES below), so "citi" lands on Citibank rather than a small Citi fund entity;
  * prefix: the filer's normalised name starts with ours as whole words
    ("nvidia" -> "nvidia corporation", "cisco" -> "cisco systems"), except PREFIX_DENY names whose
    prefix hits were checked and are another company. Each alias and denial is a fact checked by
    hand, not a fuzzy guess.

This is a spike, not the feature: it prints a report and writes nothing to the database.

    python scripts/audits/sponsor_match_spike.py --lca DIR_OR_XLSX --names names.txt [--top 200] [--json out.json]

names.txt: one employer per line, most roles first (as list_companies returns them).
"""
import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

SUFFIXES = {"inc", "incorporated", "llc", "l l c", "corp", "corporation", "co", "company", "ltd", "limited",
            "lp", "llp", "plc", "na", "n a", "the", "group", "holdings", "usa", "us", "america", "of america"}
# How we display a name -> how it files. Checked by hand against the FY2026 Q4 file.
ALIASES = {
    "jpmc": "jpmorgan chase", "ey": "ernst young", "jll": "jones lang lasalle", "gpc": "genuine parts",
    "bae": "bae systems", "amd": "advanced micro devices", "t mobile": "t mobile usa",
    "home depot": "home depot", "the home depot": "home depot", "hp": "hp", "kla": "kla",
    "abb": "abb", "dhl": "dhl", "spacex": "space exploration technologies", "northrop": "northrop grumman",
    "raytheon": "raytheon", "citi": "citibank", "fidelity": "fmr", "caci": "caci", "paypal": "paypal",
    "doordash": "doordash", "intuitive": "intuitive surgical", "lucid": "lucid usa",
    "marsh mclennan": "marsh mclennan", "trane": "trane technologies", "amerisourcebergen": "cencora",
    "u s bank": "u s bank", "td bank": "td bank", "bmo": "bmo bank", "capital one": "capital one services",
    "cvs health": "cvs", "esri": "environmental systems research institute",
    "marvell technology": "marvell semiconductor", "scotiabank": "bank of nova scotia",
    "sap it business systeme": "sap", "ge aerospace": "general electric",  # GE Aerospace's legal name
}
# Names whose whole-word prefix hits are a different company (checked by hand): "equinox" files as
# Equinox IT Solutions, "flex" as Flex-N-Gate, "sharp" as Sharp Decisions. These stay unmatched
# unless an alias above names the right entity.
PREFIX_DENY = {"equinox", "flex", "sharp", "sgs", "relativity"}
# Not employers: job boards, staffing aggregators and placeholders the list can contain.
NOT_EMPLOYERS = {"jobgether", "northpoint search group", "discovery management group", "ladder"}


def norm(name: str) -> str:
    s = (name or "").lower().replace("&", " ").replace("+", " ")
    s = re.sub(r"\(.*?\)", " ", s)                 # "Cisco (Silicon One)" -> "cisco"
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    words = s.split()
    while words and words[-1] in {"inc", "incorporated", "llc", "corp", "corporation", "co", "company",
                                  "ltd", "limited", "lp", "llp", "plc", "na"}:
        words.pop()
    if words and words[0] == "the":
        words = words[1:]
    s = " ".join(words)
    s = re.sub(r"\b(l l c|n a)$", "", s).strip()
    s = re.sub(r"\b(india|usa|us)$", "", s).strip()  # "GE Aerospace India" is filed by the US entity
    return s


def read_lca(paths) -> Counter:
    """Certified H-1B applications per normalised employer name."""
    import openpyxl
    counts = Counter()
    for p in paths:
        wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
        ws = wb[wb.sheetnames[0]]
        rows = ws.iter_rows(values_only=True)
        head = [str(h or "").strip().upper() for h in next(rows)]
        ie, iv, ist = head.index("EMPLOYER_NAME"), head.index("VISA_CLASS"), head.index("CASE_STATUS")
        for r in rows:
            if not r or r[ie] is None:
                continue
            if str(r[iv] or "").upper() != "H-1B" or not str(r[ist] or "").upper().startswith("CERTIFIED"):
                continue
            counts[norm(str(r[ie]))] += 1
        wb.close()
    return counts


def match(name: str, filers: Counter, by_first: dict):
    n = norm(name)
    if not n:
        return None, None, 0
    a = norm(ALIASES.get(n, ""))
    if a and a != n:  # an alias equal to the name is a plain exact/prefix match, counted as such
        hits = [f for f in by_first.get(a.split()[0], ()) if f == a or f.startswith(a + " ")]
        if hits:
            return "alias", max(hits, key=lambda f: filers[f]), sum(filers[f] for f in hits)
    if n in filers:
        return "exact", n, filers[n]
    if n in PREFIX_DENY:
        return None, None, 0
    hits = [f for f in by_first.get(n.split()[0], ()) if f.startswith(n + " ")]
    if hits:
        best = max(hits, key=lambda f: filers[f])
        return "prefix", best, sum(filers[f] for f in hits)
    return None, None, 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--lca", required=True, help="an LCA disclosure .xlsx, or a directory of them")
    ap.add_argument("--names", required=True)
    ap.add_argument("--top", type=int, default=200)
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    src = Path(a.lca)
    paths = sorted(src.glob("LCA_Disclosure_Data_*.xlsx")) if src.is_dir() else [src]
    if not paths:
        sys.exit("no LCA files found")
    filers = read_lca(paths)
    by_first = {}
    for f in filers:
        if f:
            by_first.setdefault(f.split()[0], []).append(f)
    names = [l.strip() for l in Path(a.names).read_text(encoding="utf-8").splitlines() if l.strip()][:a.top]
    rows, skipped = [], []
    for nm in names:
        if norm(nm) in NOT_EMPLOYERS:
            skipped.append(nm)
            continue
        tier, filer, n = match(nm, filers, by_first)
        rows.append({"name": nm, "tier": tier, "filer": filer, "certified_h1b": n})
    tiers = Counter(r["tier"] for r in rows)
    total = len(rows)
    report = {
        "lca_files": [p.name for p in paths], "filers": len(filers),
        "employers_checked": total, "not_employers_skipped": skipped,
        "matched": total - tiers[None], "match_rate": round((total - tiers[None]) / total, 3) if total else 0,
        "by_tier": {k or "none": v for k, v in tiers.items()},
        "strict_rate_exact_prefix": round((tiers["exact"] + tiers["prefix"]) / total, 3) if total else 0,
        "unmatched": [r["name"] for r in rows if not r["tier"]],
        "rows": rows,
    }
    print(json.dumps({k: v for k, v in report.items() if k != "rows"}, indent=2))
    if a.json:
        Path(a.json).write_text(json.dumps(report, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())

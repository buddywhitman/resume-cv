#!/usr/bin/env python3
"""Make generic Indian-exchange registry rows exact-only (idempotent).

A one-word or very short canonical ("avalon", "titan", "urban", "acc") would map ANY employer
whose name normalises to it onto an Indian ticker. A row is GENERIC when its canonical is at most
three characters, or is a whole word in at least TOKEN_MIN distinct live employer names (the
corpus is the dictionary: "titan" sits in 5, "urban" in 12, "marico" in 1), or is itself a live
employer name with a non-India majority (3+ roles, under half in India). A generic row now resolves only through
`exact` names that carry evidence:
  1. its legal-name forms of two or more words ("Titan Company Limited", "Urban Company");
  2. employer names seen live in `jobs` with at least MIN_ROLES roles and a majority located in
     India (the TSV from scripts/audits/nse_collision_audit.py's query);
  3. REVIEWED: names a person checked against the issuer (reason recorded in `evidence`).
The bare generic word never maps by itself. Usage:
    python guard_generic.py employers.tsv        # rewrites ../../../data/listed_issuers.json
"""
import collections
import json
import re
import sys
from pathlib import Path

SCRAPER = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SCRAPER))
import entities as E  # noqa: E402

FILE = SCRAPER / "data" / "listed_issuers.json"
MIN_ROLES = 3
TOKEN_MIN = 3
REVIEWED = {  # ticker -> (names, reason)
    "LUPIN": (["Lupin"], "Indian pharma; postings 48% India, remainder US/EU sites of the same group"),
    "DELHIVERY": (["Delhivery"], "Indian logistics brand, no other employer of the name; 43% India"),
    "UPL": (["UPL"], "Indian agrochemicals group; global sites of the same company; 15% India"),
    "URBANCO": (["Urban Company"], "Indian services marketplace; 45% India, rest UAE/SG/AU sites of the same company"),
}


def generic(canon: str, tok, foreign) -> bool:
    if "[nse:" in canon or " " in canon.strip() and len(canon) > 3:
        return False
    return len(canon) <= 3 or tok[canon] >= TOKEN_MIN or E.exact_key(canon) in foreign


def main(tsv: str) -> None:
    doc = json.loads(FILE.read_text(encoding="utf-8"))
    seen, foreign, tok = {}, set(), collections.Counter()
    for ln in Path(tsv).read_text(encoding="utf-8").splitlines():
        p = ln.split("\t")
        tok.update(set(re.findall(r"[a-z0-9&]+", p[0].lower())))
        if len(p) >= 3 and p[1].isdigit() and int(p[1]) >= MIN_ROLES and int(p[2]) / int(p[1]) < 0.5:
            foreign.add(E.exact_key(p[0]))
        if len(p) >= 3 and p[1].isdigit() and int(p[1]) >= MIN_ROLES and int(p[2]) / int(p[1]) >= 0.5:
            seen[E.exact_key(p[0])] = (p[0], int(p[1]), int(p[2]))
    changed, dropped = 0, []
    moved = {}
    for r in doc["issuers"]:
        if r.get("exchange") not in ("NSE", "BSE") or not generic(r["canonical"], tok, foreign):
            continue
        old = r["canonical"]
        legal = re.sub(r"[\s,]+(ltd|limited)\.?$", "", r["name"].strip(), flags=re.I)
        forms = {E.exact_key(legal + s) for s in ("", " ltd", " limited")}
        keep = {k for k in forms if " " in k}
        ev = [f"{v[0]} ({v[1]} live roles, {v[2]} in India)" for k, v in seen.items()
              if k == E.exact_key(old) or k in forms or k == E.exact_key(r["name"])]
        keep |= {E.exact_key(v[0]) for k, v in seen.items() if k == E.exact_key(old) or k in forms}
        names, why = REVIEWED.get(r["ticker"], ([], ""))
        keep |= {E.exact_key(n) for n in names}
        r["canonical"] = f"{old} [nse:{r['ticker'].lower()}]"
        r["exact"] = sorted(keep)
        r["evidence"] = "; ".join(filter(None, ["exact-only: generic canonical", why, *(["India-majority postings: " + ", ".join(ev)] if ev else [])]))
        moved[old] = r["canonical"]
        changed += 1
        if E.exact_key(old) not in keep:
            dropped.append(r["ticker"])
    for k, v in list(doc.get("aliases", {}).items()):
        if v in moved:
            doc["aliases"][k] = moved[v]
    FILE.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{changed} rows made exact-only; bare name no longer maps for {len(dropped)}: {' '.join(sorted(dropped))}")


if __name__ == "__main__":
    main(sys.argv[1])

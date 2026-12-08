"""Add every NSE-listed issuer we can source to scraper/data/listed_issuers.json.

    python build_nse_registry.py WORKDIR [DATE]      # run from anywhere; WORKDIR holds the downloads

WORKDIR needs (README.md, "NSE" section for where each comes from):
  ind_nifty50list.csv ind_nifty100list.csv ind_nifty500list.csv ind_niftymidcap150list.csv
  ind_niftysmallcap250list.csv ind_niftymicrocap250_list.csv ind_niftytotalmarket_list.csv
      from https://niftyindices.com/IndexConstituent/<name>.csv
  EQUITY_L.csv      https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv   (main board)
  SME_EQUITY_L.csv  https://nsearchives.nseindia.com/emerge/corporates/content/SME_EQUITY_L.csv (Emerge)
  companies.tsv + evidence.tsv   read-only corpus dump (corpus.sql), used for the sweep report

Rules (entities.py: never guess a merge):
  * An NSE symbol already in the registry (hand rows or file) is left alone; only its index tags grow.
  * canonical = entities.normalize(legal name). When that key is already taken, refused, claimed by
    two NSE rows, or is one generic token left after a legal-form suffix ("Zen Technologies" -> "zen",
    "Tata Technologies" -> "tata"), the row is *exact-only*: its canonical carries an "[nse:SYMBOL]" tag no
    posting string can normalise onto, and it resolves only through the legal-name forms in "exact"
    ("Siemens Limited", "Bosch Ltd"). The parent's bare name keeps resolving to the parent.
  * Nothing is merged by similarity. The SWEEP report lists every corpus string a new key would claim
    with the board it came from; REJECT_KEYS below holds the reviewed refusals, with reasons.
Idempotent: a re-run with the same inputs changes nothing.
"""
import csv
import datetime
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

SCRAPER = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SCRAPER))
import entities as E  # noqa: E402

OUT = SCRAPER / "data" / "listed_issuers.json"
WORK = Path(sys.argv[1])
DATE = sys.argv[2] if len(sys.argv) > 2 else datetime.date.today().isoformat()

INDEX_FILES = [  # most specific first; every membership is recorded
    ("Nifty 50", "ind_nifty50list.csv"), ("Nifty 100", "ind_nifty100list.csv"),
    ("Nifty 500", "ind_nifty500list.csv"), ("Nifty Midcap 150", "ind_niftymidcap150list.csv"),
    ("Nifty Smallcap 250", "ind_niftysmallcap250list.csv"),
    ("Nifty Microcap 250", "ind_niftymicrocap250_list.csv"),
    ("Nifty Total Market", "ind_niftytotalmarket_list.csv"),
]

# Corpus strings a reviewer refused to hand to an NSE issuer (key -> reason). A key listed here
# is NOT claimed by the new row: the row becomes exact-only instead.
REJECT_KEYS = {
    "bosch": "'Bosch India (RBEI)' is Robert Bosch Engineering and Business Solutions, owned by Robert Bosch GmbH, not Bosch Ltd (BOSCHLTD)",
    "siemens": "bare 'Siemens' is the German parent (SIE.DE); Siemens Ltd is the separately listed Indian company",
    "pfizer": "pfizer.wd1 board is Pfizer Inc (PFE); Pfizer Ltd (PFIZER) is the separately listed Indian company",
    "tata": "the group name; 'Tata Technologies' normalises onto it",
    "zen": "zen.ai is not Zen Technologies",
    "nmdc": "the 191-role oraclecloud board is NMDC Group in the UAE, not NMDC Ltd",
    "ethos": "greenhouse.io/ethoslife is Ethos Technologies (US insurtech), not Ethos Ltd (watches)",
    "ems": "emsofvirginia.applytojob.com is an ambulance service, not EMS Ltd",
    "delta": "deltacomputer.com is not Delta Corp",
    "mazda": "'Mazda Group' on LinkedIn is not identifiably Mazda Ltd (Ahmedabad)",
    "cura": "shipcura.applytojob.com is not CURA Technologies",
    "raymond": "Raymond Lifestyle (RAYMONDLSL) was demerged from Raymond Ltd; the careers board does not say which hires",
}
GENERIC_SUFFIX = re.compile(r"\b(technologies|technology|group|holdings?|industries|enterprises)\b\.?$", re.I)


def read(name):
    p = WORK / name
    return list(csv.DictReader(open(p, encoding="utf-8-sig"))) if p.exists() else []


def strip_cols(row):
    return {k.strip(): (v or "").strip() for k, v in row.items() if k}


def variants(legal, bare_ok):
    """Legal-name forms that resolve an exact-only row, as the lowercase punctuation-free keys
    entities.exact_key() produces. The bare form ("Siemens") is left out when it is also the
    parent's name: only "Siemens Ltd" / "Siemens Limited" name the listed Indian company."""
    base = re.sub(r"[\s,]+(ltd|limited)\.?$", "", legal.strip(), flags=re.I).strip()
    out = {base + " ltd", base + " limited", legal}
    if bare_ok:
        out.add(base)
    return sorted({E.exact_key(v) for v in out if v})


members = defaultdict(list)       # symbol -> index tags
rows = {}                         # symbol -> {name, isin, series, listing}
for tag, f in INDEX_FILES:
    for r in map(strip_cols, read(f)):
        members[r["Symbol"]].append(tag)
        rows.setdefault(r["Symbol"], {"name": r["Company Name"], "isin": r.get("ISIN Code", ""),
                                      "industry": r.get("Industry", ""), "listing": "NSE"})
for r in map(strip_cols, read("EQUITY_L.csv")):
    s = r["SYMBOL"]
    members[s].append("NSE main board") if s not in members else None
    rows.setdefault(s, {"name": r["NAME OF COMPANY"], "isin": r["ISIN NUMBER"], "industry": "", "listing": "NSE"})
for r in map(strip_cols, read("SME_EQUITY_L.csv")):
    s = r["SYMBOL"]
    members.setdefault(s, []).append("NSE Emerge (SME)") if s not in rows else None
    rows.setdefault(s, {"name": r["NAME_OF_COMPANY"], "isin": r["ISIN_NUMBER"], "industry": "", "listing": "NSE"})
if not rows:
    sys.exit("no input files found in " + str(WORK))

doc = json.loads(OUT.read_text(encoding="utf-8"))
us_sym = {t for t, ex, _c, _p in E.ENTITIES.values() if ex in E._US_EXCHANGES and t}
have_sym = {t for t, ex, _c, _p in E.ENTITIES.values() if ex == "NSE" and t}
taken = set(E.ENTITIES) | set(E.ALIASES) | E.REJECTED
file_by_sym = {r["ticker"]: r for r in doc["issuers"] if r.get("exchange") == "NSE"}

keys = defaultdict(list)
for s, r in rows.items():
    if s not in have_sym:
        keys[E.normalize(r["name"])].append(s)

added, exact_only, refused, deferred = [], [], {}, []
existing_canon = {r["canonical"] for r in doc["issuers"]}
for s, r in sorted(rows.items()):
    if s in have_sym:
        fr = file_by_sym.get(s)                       # only extend index tags on file rows
        if fr:
            fr["indices"] = sorted(set(fr.get("indices", [])) | set(members[s]))
        continue
    if s in us_sym:      # entities.symbol() would rename the US listing to SYM.US: deferred, see README
        deferred.append(s)
        continue
    name = re.sub(r"\s+", " ", r["name"]).strip()
    key = E.normalize(name)
    generic = bool(GENERIC_SUFFIX.search(name)) and " " not in key
    twin = key.endswith(" india") and key[:-6] in taken   # "3M India" would otherwise read as 3M Co
    ends_india = key.endswith(" india")   # normalize() strips a final "India" from the bare name only
    clash = key in taken or key in REJECT_KEYS or len(keys[key]) > 1 or not key or twin or ends_india or E.normalize(key) != key
    if key in REJECT_KEYS:
        refused[s] = REJECT_KEYS[key]
    row = {"canonical": key, "name": re.sub(r"\s+(Limited|Ltd\.?)$", "", name, flags=re.I),
           "ticker": s, "exchange": "NSE", "country": "IN", "parent": None, "aliases": [],
           "isin": r["isin"], "indices": sorted(set(members[s])),
           "source": f"NSE {', '.join(sorted(set(members[s])))}, {DATE}", "evidence": ""}
    if clash or generic:
        row["canonical"] = f"{key} [nse:{s.lower()}]"
        row["exact"] = variants(name, bare_ok=not (key in taken or twin or key in REJECT_KEYS))
        exact_only.append(s)
    if row["canonical"] in existing_canon:
        continue
    added.append(row)
    existing_canon.add(row["canonical"])

doc["issuers"].extend(added)
doc["generated"] = DATE
OUT.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

# ---- reports ------------------------------------------------------------------------------
new_keys = {r["canonical"]: r for r in added}
comp = dict(l.rstrip("\n").split("\t") for l in open(WORK / "companies.tsv", encoding="utf-8")) if (WORK / "companies.tsv").exists() else {}
ev = dict(l.rstrip("\n").split("\t", 1) for l in open(WORK / "evidence.tsv", encoding="utf-8")) if (WORK / "evidence.tsv").exists() else {}
print(f"deferred (symbol collides with a US ticker): {deferred}")
print(f"added {len(added)} NSE issuers ({len(exact_only)} exact-only); refused-key notes: {len(refused)}")
print("SWEEP: every corpus string a new key claims (review each):")
for c, n in comp.items():
    k = E.normalize(c)
    if k in new_keys:
        print(f"  {new_keys[k]['ticker']:12} <- {c!r} ({n}) via {ev.get(c, '')[:70]}")

"""Share of NSE index issuers with live postings, and roles per issuer. Read-only, offline.

    # 1. corpus (read-only prod): company<TAB>active postings   (scripts/audits/ticker_registry/corpus.sql, first query)
    # 2. index lists from niftyindices.com into a directory (README in ticker_registry)
    python scripts/audits/nse_coverage.py CORPUS_TSV INDEX_DIR [--listed OLD_listed_issuers.json]

--listed measures the "before" state against an older registry file. Every company string is
resolved through entities.resolve(); an issuer counts as live when at least one string resolving
to its symbol has an active posting. Aggregator-sourced strings are counted as ingested, not endorsed.
"""
import argparse, csv, os, sys
from collections import defaultdict
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("corpus"); ap.add_argument("index_dir"); ap.add_argument("--listed")
a = ap.parse_args()
if a.listed:
    os.environ["LISTED_ISSUERS_FILE"] = a.listed
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import entities as E  # noqa: E402

INDEXES = [("Nifty 50", "ind_nifty50list.csv"), ("Nifty 100", "ind_nifty100list.csv"),
           ("Nifty 500", "ind_nifty500list.csv"), ("Nifty Midcap 150", "ind_niftymidcap150list.csv"),
           ("Nifty Smallcap 250", "ind_niftysmallcap250list.csv"),
           ("Nifty Microcap 250", "ind_niftymicrocap250_list.csv"),
           ("Nifty Total Market", "ind_niftytotalmarket_list.csv")]
roles = defaultdict(int)
for line in open(a.corpus, encoding="utf-8"):
    c, _, n = line.rstrip("\n").rpartition("\t")
    t = E.resolve(c)["ticker"]
    if t and n.isdigit():
        roles[t] += int(n)
print("| index | issuers | mapped | with live roles | >=10 roles | total roles |\n|---|---|---|---|---|---|")
for name, f in INDEXES:
    rows = list(csv.DictReader(open(Path(a.index_dir) / f, encoding="utf-8-sig")))
    syms = [r["Symbol"].strip() for r in rows]
    mapped = [s for s in syms if s in E.SYMBOLS]
    live = [s for s in mapped if roles.get(s, 0) >= 1]
    print(f"| {name} | {len(syms)} | {len(mapped)} | {len(live)} ({len(live)*100//len(syms)}%) | "
          f"{sum(roles.get(s,0)>=10 for s in mapped)} | {sum(roles.get(s,0) for s in mapped)} |")

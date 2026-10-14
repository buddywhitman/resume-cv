"""Step 3: still-unresolved employers whose normalised name equals an index constituent's.

Run from the work directory that holds universe.json (build_universe.py), the Nasdaq Trader
directories and companies.tsv / evidence.tsv (README.md). Writes:

    universe_x.json   the universe with each US ticker's real exchange (NYSE / NASDAQ / ...)
    cands.json        [postings, company, [[ticker, exchange, index, name], ...]]
    review.tsv        the same, one line each, with the company's dominant board URL
    unmatched.tsv     the busiest employers with neither a ticker nor a candidate

Employers the registry already resolves are skipped, so a rerun only proposes new rows.
A candidate is a question for a reviewer, never an answer (README.md).
"""
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
import entities as E  # noqa: E402

EXN = {"N": "NYSE", "A": "NYSE American", "P": "NYSE Arca", "Z": "Cboe BZX", "V": "IEX"}


def us_exchanges():
    usx = {}
    for f in ("nasdaqlisted.txt", "otherlisted.txt"):
        for line in open(f, encoding="utf-8"):
            p = line.split("|")
            if len(p) > 3 and p[0] not in ("Symbol", "ACT Symbol"):
                usx[p[0]] = "NASDAQ" if f.startswith("nasdaq") else EXN.get(p[2], p[2])
    return usx


def read_tsv(path):
    for line in open(path, encoding="utf-8"):
        yield line.rstrip("\n").split("\t")


def main():
    usx = us_exchanges()
    uni = json.load(open("universe.json", encoding="utf-8"))
    for u in uni:
        if u["exchange"] == "US":
            tk = u["ticker"]
            # "US?" = not in today's directory: delisted, acquired or moved. Never used.
            u["exchange"] = usx.get(tk) or usx.get(tk.replace(".", "-")) or "US?"
    by_norm = defaultdict(list)
    for u in uni:
        by_norm[E.normalize(u["name"])].append(u)

    corpus = {c: int(n) for c, n in read_tsv("companies.tsv")}
    board = {c: url for c, url in read_tsv("evidence.tsv")}

    cands, unmatched = [], []
    for c, n in sorted(corpus.items(), key=lambda x: -x[1]):
        r = E.resolve(c)
        if r["ticker"] or r["method"] != "normalized_only" or E.normalize(c) in E.REJECTED:
            continue
        hit = by_norm.get(E.normalize(c))
        if hit:
            cands.append((n, c, [(h["ticker"], h["exchange"], h["index"], h["name"]) for h in hit]))
        elif n >= 60:
            unmatched.append((n, c))

    json.dump(uni, open("universe_x.json", "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    json.dump([[n, c, h] for n, c, h in cands], open("cands.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=0)
    with open("review.tsv", "w", encoding="utf-8") as f:
        for i, (n, c, h) in enumerate(cands):
            hits = "; ".join(f"{t}/{x}/{ix}/{nm}" for t, x, ix, nm in h)
            f.write(f"{i}\t{n}\t{c}\t{board.get(c, '')}\t{hits}\n")
    with open("unmatched.tsv", "w", encoding="utf-8") as f:
        for n, c in unmatched:
            f.write(f"{n}\t{c}\t{board.get(c, '')}\n")
    json.dump(sorted(corpus.items(), key=lambda x: -x[1]),
              open("corpus.json", "w", encoding="utf-8"), ensure_ascii=False)
    print(f"candidates {len(cands)} ({sum(c[0] for c in cands)} postings); "
          f"unmatched busy employers {len(unmatched)}")


if __name__ == "__main__":
    main()

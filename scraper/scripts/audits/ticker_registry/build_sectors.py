"""Sector and industry for every listed issuer we map, read from index constituent pages.

Writes scraper/data/issuer_sectors.json: {symbol: {sector, industry, scheme, source}}.
`sector` is always one of the 11 GICS sectors. `industry` is the source's own finer label
(GICS sub-industry, ICB sector, NSE industry). `scheme` says which classification the
source used, because an ICB or NSE label mapped onto a GICS sector is close but not the
official GICS assignment. A symbol with no source row is simply absent: never guessed here.

Manual audit tool, same shape as build_universe.py (needs pandas + lxml). Run from a work
directory holding the downloaded pages (file names below) and nifty500.csv:

    python build_sectors.py <workdir> [YYYY-MM-DD]

Earlier rows win, so GICS sources come first. Unmapped labels are printed: extend LABEL_MAP
and re-run rather than letting them through as None.
"""
import csv
import datetime as dt
import json
import re
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[3]))
import entities as E  # noqa: E402

GICS = ("Communication Services", "Consumer Discretionary", "Consumer Staples", "Energy",
        "Financials", "Health Care", "Industrials", "Information Technology", "Materials",
        "Real Estate", "Utilities")

# Source label (lower-case) -> GICS sector. ICB industries/supersectors/sectors, NSE
# industries, Deutsche Boerse Prime Standard sectors and the free-text "Sector" columns.
LABEL_MAP = {
    # ICB industries and supersectors
    "technology": "Information Technology", "telecommunications": "Communication Services",
    "telecommunication": "Communication Services", "telecom": "Communication Services",
    "health care": "Health Care", "healthcare": "Health Care", "financials": "Financials",
    "banks": "Financials", "banking": "Financials", "insurance": "Financials",
    "financial services": "Financials", "real estate": "Real Estate",
    "consumer discretionary": "Consumer Discretionary", "consumer staples": "Consumer Staples",
    "industrials": "Industrials", "basic materials": "Materials", "materials": "Materials",
    "energy": "Energy", "utilities": "Utilities", "oil & gas": "Energy", "oil and gas": "Energy",
    "automobiles & parts": "Consumer Discretionary", "automobiles and parts": "Consumer Discretionary",
    "automobile and auto components": "Consumer Discretionary", "automotive": "Consumer Discretionary",
    "consumer products & services": "Consumer Discretionary",
    "consumer products and services": "Consumer Discretionary",
    "media": "Communication Services", "media & entertainment": "Communication Services",
    "retail": "Consumer Discretionary", "retailers": "Consumer Discretionary",
    "travel & leisure": "Consumer Discretionary", "travel and leisure": "Consumer Discretionary",
    "food, beverage & tobacco": "Consumer Staples", "food, beverage and tobacco": "Consumer Staples",
    "food & beverage": "Consumer Staples", "personal care, drug & grocery stores": "Consumer Staples",
    "personal care, drug and grocery stores": "Consumer Staples",
    "fast moving consumer goods": "Consumer Staples", "consumer goods": "Consumer Staples",
    "chemicals": "Materials", "basic resources": "Materials", "metals & mining": "Materials",
    "metals and mining": "Materials", "construction & materials": "Industrials",
    "construction and materials": "Industrials", "construction materials": "Materials",
    "industrial goods & services": "Industrials", "industrial goods and services": "Industrials",
    "capital goods": "Industrials", "construction": "Industrials", "services": "Industrials",
    "pharmaceuticals": "Health Care", "pharmaceuticals & biotechnology": "Health Care",
    "pharmaceuticals and biotechnology": "Health Care", "medical equipment and services": "Health Care",
    "health care equipment & services": "Health Care", "software & computer services": "Information Technology",
    "software and computer services": "Information Technology",
    "technology hardware & equipment": "Information Technology",
    "technology hardware and equipment": "Information Technology",
    "information technology": "Information Technology", "it": "Information Technology",
    "aerospace & defence": "Industrials", "aerospace and defence": "Industrials",
    "aerospace & defense": "Industrials", "industrial transportation": "Industrials",
    "transportation": "Industrials", "transport": "Industrials", "logistics": "Industrials",
    "electricity": "Utilities", "gas, water & multi-utilities": "Utilities",
    "gas, water and multi-utilities": "Utilities", "power": "Utilities",
    "real estate investment trusts": "Real Estate", "real estate investment & services": "Real Estate",
    "real estate investment and services": "Real Estate", "realty": "Real Estate",
    "investment banking & brokerage services": "Financials", "investment banking and brokerage services": "Financials",
    "closed end investments": "Financials", "life insurance": "Financials",
    "non-life insurance": "Financials", "finance and credit services": "Financials",
    "general industrials": "Industrials", "industrial support services": "Industrials",
    "industrial engineering": "Industrials", "electronic & electrical equipment": "Industrials",
    "electronic and electrical equipment": "Industrials", "industrial metals & mining": "Materials",
    "industrial metals and mining": "Materials", "precious metals and mining": "Materials",
    "industrial materials": "Materials", "beverages": "Consumer Staples", "food producers": "Consumer Staples",
    "tobacco": "Consumer Staples", "personal goods": "Consumer Discretionary",
    "household goods & home construction": "Consumer Discretionary",
    "household goods and home construction": "Consumer Discretionary",
    "leisure goods": "Consumer Discretionary", "consumer services": "Consumer Discretionary",
    "travel and leisure ": "Consumer Discretionary", "oil, gas and coal": "Energy",
    "alternative energy": "Energy", "telecommunications service providers": "Communication Services",
    "telecommunications equipment": "Information Technology",
    "waste and disposal services": "Industrials", "media services": "Communication Services",
    # NSE industries
    "capital markets": "Financials", "construction materials ": "Materials",
    "consumer durables": "Consumer Discretionary", "consumer services ": "Consumer Discretionary",
    "diversified": "Industrials", "forest materials": "Materials", "textiles": "Consumer Discretionary",
    "media entertainment & publication": "Communication Services",
    "metals": "Materials", "oil gas & consumable fuels": "Energy", "fmcg": "Consumer Staples",
    # Prime Standard sectors and free-text columns
    "automobile": "Consumer Discretionary", "consumer": "Consumer Discretionary",
    "pharma & healthcare": "Health Care", "software": "Information Technology",
    "industrial": "Industrials", "chemicals ": "Materials", "food & beverages": "Consumer Staples",
    "financial": "Financials", "telecommunication ": "Communication Services",
    "retail ": "Consumer Discretionary", "basic resources ": "Materials", "semiconductors": "Information Technology",
    "mining": "Materials", "communication services": "Communication Services",
    "consumer cyclical": "Consumer Discretionary", "consumer defensive": "Consumer Staples",
    "health": "Health Care", "luxury goods": "Consumer Discretionary", "aerospace": "Industrials",
    "defence": "Industrials", "defense": "Industrials", "engineering": "Industrials",
    "conglomerate": "Industrials", "electrical equipment": "Industrials", "steel": "Materials",
    "building materials": "Materials", "medical devices": "Health Care", "biotechnology": "Health Care",
    "investment trusts": "Financials", "food & drug retailers": "Consumer Staples",
    "integrated oil and gas": "Energy", "machinery: industrial": "Industrials", "packaging": "Materials",
    "meal kit": "Consumer Discretionary",
}


def gics(label: str):
    lab = re.sub(r"\[.*?\]", "", str(label or "")).strip()
    if not lab or lab.lower() == "nan":
        return None, None
    for g in GICS:
        if lab.lower() == g.lower():
            return g, lab
    return LABEL_MAP.get(lab.lower()) or LABEL_MAP.get(lab.lower().strip()), lab


def table(path, must):
    for t in pd.read_html(path):
        c = [str(x) for x in t.columns]
        if all(any(m.lower() in x.lower() for x in c) for m in must):
            t.columns = c
            return t
    raise SystemExit(f"{path}: no table with {must}")


def col(t, key):
    return next(c for c in t.columns if key.lower() in c.lower())


def clean(s):
    return re.sub(r"\[.*?\]", "", str(s)).strip()


def main(work: Path, day: str) -> None:
    rows = []      # (symbol, sector_label, industry_label, scheme, source)

    def add(ticker, exchange, sector_label, industry_label, scheme, index):
        tk = clean(ticker)
        if not tk or tk == "nan":
            return
        sym = E.symbol(tk, exchange)
        rows.append((sym, sector_label, industry_label, scheme, f"{index}, {day}"))

    for f, idx in (("sp500.html", "S&P 500"), ("sp400.html", "S&P 400"), ("sp600.html", "S&P 600")):
        t = table(work / f, ["Symbol", "GICS Sector"])
        for _, r in t.iterrows():
            add(r["Symbol"], "NYSE", r[col(t, "GICS Sector")], r[col(t, "Sub-Industry")], "GICS", idx)
    t = table(work / "kospi200.html", ["Symbol", "GICS"])
    for _, r in t.iterrows():
        add(str(r["Symbol"]).zfill(6), "KRX", r[col(t, "GICS")], None, "GICS", "KOSPI 200")
    t = table(work / "omxs30.html", ["Ticker", "GICS"])
    for _, r in t.iterrows():
        add(clean(r["Ticker"]).split(".")[0].replace(" ", "-"), "STO", r[col(t, "GICS")], None, "GICS", "OMXS30")
    t = table(work / "cac40.html", ["Company", "GICS Sub-Industry", "Ticker"])
    for _, r in t.iterrows():
        add(clean(r["Ticker"]).split(".")[0], "EPA", r["Sector"], r["GICS Sub-Industry"], "GICS", "CAC 40")
    for f, idx in (("tsx.html", "S&P/TSX Composite"), ("tsx60.html", "S&P/TSX 60")):
        t = table(work / f, ["Company", "Sector"])
        tk = col(t, "Ticker") if any("ticker" in c.lower() for c in t.columns) else col(t, "Symbol")
        ind = next((c for c in t.columns if c.lower().startswith("industry")), None)
        for _, r in t.iterrows():
            add(clean(r[tk]).split(".")[0], "TSX", r[col(t, "Sector")], r[ind] if ind else None,
                "GICS", idx)
    t = table(work / "asx200.html", ["Code", "Sector"])
    for _, r in t.iterrows():
        add(r["Code"], "ASX", r["Sector"], None, "GICS", "S&P/ASX 200")
    # ICB and other schemes.
    with open(work / "nifty500.csv", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            add(r["Symbol"], "NSE", r["Industry"], r["Industry"], "NSE", "Nifty 500")
    t = table(work / "ftse250.html", ["Company", "Ticker", "sector"])
    for _, r in t.iterrows():
        add(str(r["Ticker"]).rstrip("."), "LSE", r[col(t, "sector")], r[col(t, "sector")], "ICB", "FTSE 250")
    for f, idx, ex, tkc, sc in (("aex.html", "AEX", "AMS", "Ticker", "ICB Sector"),
                                ("ftsemib.html", "FTSE MIB", "BIT", "Ticker", "ICB Sector"),
                                ("bel20.html", "BEL 20", "EBR", "Ticker symbol", "ICB Sector"),
                                ("obx.html", "OBX", "OSL", "Ticker symbol", "ICB subsector")):
        t = table(work / f, [tkc, sc])
        for _, r in t.iterrows():
            tk = clean(r[tkc]).split(":")[-1].strip().split(".")[0]
            add(tk, ex, r[sc], r[sc], "ICB", idx)
    t = table(work / "stoxx600.html", ["Ticker", "Country", "Supersector"])
    cx = {"United Kingdom": "LSE", "Germany": "XETRA", "France": "EPA", "Netherlands": "AMS",
          "Switzerland": "SIX", "Sweden": "STO", "Spain": "BME", "Italy": "BIT", "Denmark": "CPH",
          "Finland": "HEL", "Norway": "OSL", "Belgium": "EBR", "Ireland": "ISE", "Austria": "VIE",
          "Portugal": "ELI", "Poland": "WSE"}
    for _, r in t.iterrows():
        ex = cx.get(clean(r["Country"]))
        if ex:
            add(clean(r["Ticker"]).split(".")[0], ex, r["Supersector"], r["Supersector"], "ICB",
                "STOXX Europe 600")
    for f, idx, ex, tkc, sc in (("dax.html", "DAX", "XETRA", "Ticker", "Prime Standard Sector"),
                                ("mdax.html", "MDAX", "XETRA", "Symbol", "Industry"),
                                ("smi.html", "SMI", "SIX", "Ticker", "Sector"),
                                ("ibex.html", "IBEX 35", "BME", "Ticker", "Sector"),
                                ("es50.html", "Euro Stoxx 50", None, "Ticker", "Sector")):
        t = table(work / f, [tkc, sc])
        for _, r in t.iterrows():
            raw = clean(r[tkc])
            e = ex
            if e is None:                        # Euro Stoxx 50 tickers carry a Yahoo suffix
                m = re.match(r"^(.+)\.([A-Z]{1,2})$", raw)
                inv = {v: k for k, v in E._SUFFIX.items()}
                if not m or m.group(2) not in inv:
                    continue
                raw, e = m.group(1), inv[m.group(2)]
            add(raw.split(".")[0], e, r[sc], r[sc], "index", idx)

    ours = E.SYMBOLS
    out, unmapped = {}, {}
    for sym, sec_label, ind_label, scheme, source in rows:
        if sym not in ours or sym in out:
            continue
        sector, raw = gics(sec_label)
        if sector is None:
            unmapped[raw] = unmapped.get(raw, 0) + 1
            continue
        ind = clean(ind_label) if ind_label is not None and clean(ind_label) != "nan" else raw
        out[sym] = {"sector": sector, "industry": ind, "scheme": scheme, "source": source}
    dest = HERE.parents[3] / "data" / "issuer_sectors.json"
    dest.write_text(json.dumps({"generated": day, "method": __doc__.split("\n\n")[0],
                                "issuers": dict(sorted(out.items()))}, indent=1,
                               ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(out)} of {len(ours)} symbols classified; wrote {dest}")
    if unmapped:
        print("UNMAPPED labels (extend LABEL_MAP):", sorted(unmapped.items(), key=lambda kv: -kv[1]))
    print("Unclassified symbols:", sorted(ours - set(out))[:400])


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else dt.date.today().isoformat())

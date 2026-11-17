"""Step 1 of README.md: parse the downloaded constituent pages into universe.json.

One row per constituent: name, local ticker, exchange, country, index. Manual audit tool;
needs pandas and lxml (not in requirements.txt). Run from the work directory.
"""
import csv
import json
import re
import sys

import pandas as pd

YSUF = {"DE": ("XETRA", "DE"), "PA": ("EPA", "FR"), "AS": ("AMS", "NL"), "ST": ("STO", "SE"),
        "MI": ("BIT", "IT"), "MC": ("BME", "ES"), "SW": ("SIX", "CH"), "L": ("LSE", "GB"),
        "BR": ("EBR", "BE"), "HE": ("HEL", "FI"), "CO": ("CPH", "DK"), "OL": ("OSL", "NO"),
        "IR": ("ISE", "IE"), "LS": ("ELI", "PT"), "VI": ("VIE", "AT")}
COUNTRY_EX = {"United Kingdom": ("LSE", "GB"), "Germany": ("XETRA", "DE"), "France": ("EPA", "FR"),
              "Netherlands": ("AMS", "NL"), "Switzerland": ("SIX", "CH"), "Sweden": ("STO", "SE"),
              "Spain": ("BME", "ES"), "Italy": ("BIT", "IT"), "Denmark": ("CPH", "DK"),
              "Finland": ("HEL", "FI"), "Norway": ("OSL", "NO"), "Belgium": ("EBR", "BE"),
              "Ireland": ("ISE", "IE"), "Austria": ("VIE", "AT"), "Portugal": ("ELI", "PT"),
              "Poland": ("WSE", "PL"), "Luxembourg": (None, "LU")}


def tab(f, cols):
    for t in pd.read_html(f):
        c = [str(x) for x in t.columns]
        if all(any(k.lower() in x.lower() for x in c) for k in cols):
            t.columns = c
            return t
    raise SystemExit(f"no table {cols} in {f}")


def col(t, key):
    for c in t.columns:
        if key.lower() in c.lower():
            return c


def clean(s):
    s = re.sub(r"\[.*?\]", "", str(s)).strip()
    return s


rows = []


def add(name, ticker, exchange, country, index):
    name, ticker = clean(name), clean(ticker)
    if not name or not ticker or name == "nan" or ticker == "nan":
        return
    rows.append({"name": name, "ticker": ticker, "exchange": exchange, "country": country,
                 "index": index})


def ysplit(tk):
    m = re.match(r"^(.+)\.([A-Z]{1,2})$", tk)
    if m and m.group(2) in YSUF:
        return m.group(1), *YSUF[m.group(2)]
    return tk, None, None


for f, idx in (("List_of_SandP_500_companies.html", "S&P 500"),
               ("List_of_SandP_400_companies.html", "S&P 400"),
               ("List_of_SandP_600_companies.html", "S&P 600")):
    t = tab(f, ["Symbol", "Security", "GICS Sector"])
    for _, r in t.iterrows():
        add(r[col(t, "Security")], r[col(t, "Symbol")], "US", "US", idx)

with open("nifty500.csv", encoding="utf-8") as fh:
    for r in csv.DictReader(fh):
        add(r["Company Name"], r["Symbol"], "NSE", "IN", "Nifty 500")

for f, idx in (("FTSE_100_Index.html", "FTSE 100"), ("FTSE_250_Index.html", "FTSE 250")):
    t = tab(f, ["Company", "Ticker"])
    for _, r in t.iterrows():
        add(r[col(t, "Company")], str(r[col(t, "Ticker")]).rstrip("."), "LSE", "GB", idx)

t = tab("TSX_60.html", ["Symbol", "Company"])
for _, r in t.iterrows():
    add(r["Company"], r["Symbol"], "TSX", "CA", "TSX 60")

for f, idx, cols, ncol in (("Euro_Stoxx_50.html", "Euro Stoxx 50", ["Ticker", "Main listing"], "Name"),
                           ("DAX.html", "DAX", ["Ticker", "Company"], "Company"),
                           ("CAC_40.html", "CAC 40", ["Company", "Ticker"], "Company"),
                           ("OMX_Stockholm_30.html", "OMXS30", ["Ticker", "Company"], "Company"),
                           ("FTSE_MIB.html", "FTSE MIB", ["Ticker", "Company"], "Company"),
                           ("IBEX_35.html", "IBEX 35", ["Ticker", "Company"], "Company"),
                           ("AEX_index.html", "AEX", ["Ticker", "Company"], "Company")):
    t = tab(f, cols)
    for _, r in t.iterrows():
        tk, ex, cc = ysplit(clean(r[col(t, "Ticker")]))
        if ex:
            add(r[col(t, ncol)], tk, ex, cc, idx)

t = tab("Swiss_Market_Index.html", ["Name", "Ticker"])
for _, r in t.iterrows():
    add(r["Name"], r["Ticker"], "SIX", "CH", "SMI")

t = tab("MDAX.html", ["Name", "Industry"])
for _, r in t.iterrows():
    add(r["Name"], r[col(t, "Symbol")], "XETRA", "DE", "MDAX")

t = tab("STOXX_Europe_600.html", ["Ticker", "Company", "Country"])
for _, r in t.iterrows():
    ex, cc = COUNTRY_EX.get(clean(r["Country"]), (None, None))
    if ex:
        add(r["Company"], r["Ticker"], ex, cc, "STOXX 600")

t = tab("x_Hang_Seng_Index.html", ["Ticker", "Name", "Sub-index"])
for _, r in t.iterrows():
    m = re.search(r"(\d+)", str(r["Ticker"]))
    if m:
        add(r["Name"], m.group(1).zfill(4), "HKEX", "HK", "Hang Seng")
t = tab("x_KOSPI_200.html", ["Company", "Symbol", "GICS"])
for _, r in t.iterrows():
    add(r["Company"], str(r["Symbol"]).zfill(6), "KRX", "KR", "KOSPI 200")
t = tab("x_ASX_200.html", ["Code", "Company"])
for _, r in t.iterrows():
    add(r["Company"], r["Code"], "ASX", "AU", "ASX 200")
t = tab("x_TSX_Composite_Index.html", ["Ticker", "Company", "Sector"])
for _, r in t.iterrows():
    add(r["Company"], r["Ticker"], "TSX", "CA", "TSX Composite")
for f, idx, ex, cc in (("x_BEL_20.html", "BEL 20", "EBR", "BE"), ("x_OBX_Index.html", "OBX", "OSL", "NO")):
    t = tab(f, ["Company", "Ticker symbol"])
    for _, r in t.iterrows():
        add(r["Company"], str(r["Ticker symbol"]).split(":")[-1].strip(), ex, cc, idx)

json.dump(rows, open("universe.json", "w", encoding="utf-8"), indent=0, ensure_ascii=False)
from collections import Counter
print(len(rows), Counter(r["index"] for r in rows))

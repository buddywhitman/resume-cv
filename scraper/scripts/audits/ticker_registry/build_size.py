"""Firm size for every listed issuer we map: market cap (USD), employees, founding year.

Writes scraper/data/issuer_size.json: {"as_of", "sources", "issuers": {symbol: {...}}}.
Each issuer row: market_cap_usd, cap_band, currency, market_cap_local, employees,
employee_band, founded_year (when Wikidata has it), and the date each was read. A field
the source does not give is absent: never guessed, never filled from memory.

Bands are the conventions analysts already filter on:
  cap_band       mega >= 200B, large 10-200B, mid 2-10B, small 300M-2B, micro 50-300M,
                 nano < 50M (USD).
  employee_band  1-10, 11-50, 51-200, 201-500, 501-1,000, 1,001-5,000, 5,001-10,000,
                 10,001+ (the company-size buckets every B2B data vendor uses).

Sources: Yahoo Finance quote (market cap, currency, full-time employees) and FX through
yfinance; Wikidata inception (P571) matched by exchange + ticker (P414/P249) for the
founding year. Needs `pip install yfinance`. Runs monthly on the edge runner
(.github/workflows/issuer-size.yml), which commits the file and deploys; by hand:

    python build_size.py [--limit N]
"""
import datetime as dt
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[3]))
import entities as E  # noqa: E402

OUT = HERE.parents[3] / "data" / "issuer_size.json"
CAP_BANDS = [(200e9, "mega"), (10e9, "large"), (2e9, "mid"), (300e6, "small"), (50e6, "micro"), (0, "nano")]
EMP_BANDS = [(10001, "10,001+"), (5001, "5,001-10,000"), (1001, "1,001-5,000"), (501, "501-1,000"),
             (201, "201-500"), (51, "51-200"), (11, "11-50"), (1, "1-10")]
# Wikidata items for the exchanges we map (P414 values), checked by label and usage count
# with a SPARQL query on 2026-11-15. An exchange without a verified item gets no founding
# year rather than a guessed one (VIE).
WD_EXCHANGE = {"NYSE": ("Q13677",), "NASDAQ": ("Q82059",), "NSE": ("Q638740",),
               "LSE": ("Q171240",), "XETRA": ("Q151139",), "EPA": ("Q2385849",),
               "SIX": ("Q661834",), "STO": ("Q1019992",), "TSX": ("Q818723",),
               "AMS": ("Q478720",), "ASX": ("Q732670",), "HEL": ("Q581755",),
               "TSE": ("Q217475",), "KRX": ("Q495364", "Q495372"), "BME": ("Q617426",),
               "CPH": ("Q1019983",), "EBR": ("Q1146518",), "BIT": ("Q936563",),
               "OSL": ("Q909158",), "HKEX": ("Q496672",), "SGX": ("Q1515558",),
               "WSE": ("Q59551",)}


# Listings Yahoo quotes under another code. Roche's SIX listing is the non-voting
# Genussschein ROG; Yahoo answers 404 for ROG.SW (2026-11-27) but quotes the bearer share
# RO.SW, whose marketCap is the whole company's. Not a delisting: the registry keeps ROG.
YAHOO_ALIAS = {"ROG.SW": "RO.SW"}


def cap_band(usd):
    return next(b for lo, b in CAP_BANDS if usd >= lo) if usd is not None else None


def employee_band(n):
    return next((b for lo, b in EMP_BANDS if n >= lo), None) if n else None


def yahoo(sym: str, ticker: str, exchange: str) -> str:
    if sym in YAHOO_ALIAS:
        return YAHOO_ALIAS[sym]
    if exchange == "NSE":
        return ticker + ".NS"
    if sym.endswith(".US"):
        sym = sym[:-3]
    return sym.replace(".", "-") if exchange in E._US_EXCHANGES else sym


def wikidata_founded() -> dict:
    """{(exchange code, TICKER): year} from one SPARQL query."""
    q = """SELECT ?ex ?t (MIN(YEAR(?inc)) AS ?y) WHERE {
             ?c p:P414 ?st . ?st ps:P414 ?ex ; pq:P249 ?t . ?c wdt:P571 ?inc .
             VALUES ?ex { %s } } GROUP BY ?ex ?t""" % " ".join("wd:" + q for qs in WD_EXCHANGE.values() for q in qs)
    url = "https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(q)
    req = urllib.request.Request(url, headers={"User-Agent": "employed-issuer-size/1.0 (audit script)"})
    rows = json.load(urllib.request.urlopen(req, timeout=120))["results"]["bindings"]
    code = {q: ex for ex, qs in WD_EXCHANGE.items() for q in qs}
    out = {}
    for r in rows:
        if r.get("y"):
            k = (code[r["ex"]["value"].rsplit("/", 1)[1]], r["t"]["value"].upper())
            out[k] = min(out.get(k, 9999), int(r["y"]["value"]))
    return out


def main(limit=None):
    import yfinance as yf
    today = dt.date.today().isoformat()
    listings = {}
    for _c, (t, ex, _co, _p) in E.ENTITIES.items():
        if t:
            listings.setdefault(E.symbol(t, ex), (t, ex))
    founded = wikidata_founded()
    fx = {"USD": 1.0}
    out, misses = {}, []
    for i, (sym, (t, ex)) in enumerate(sorted(listings.items())):
        if limit and i >= limit:
            break
        row = {}
        try:
            tk = yf.Ticker(yahoo(sym, t, ex))
            fi = tk.fast_info
            mc, cur = fi.get("marketCap"), fi.get("currency")
            if cur == "GBp":                          # LSE quotes in pence
                mc, cur = (mc / 100.0 if mc else mc), "GBP"
            if mc and cur:
                if cur not in fx:
                    fx[cur] = yf.Ticker(f"{cur}USD=X").fast_info.get("lastPrice")
                if fx[cur]:
                    row.update(market_cap_local=round(mc), currency=cur,
                               market_cap_usd=round(mc * fx[cur]), cap_band=cap_band(mc * fx[cur]),
                               market_cap_as_of=today)
            emp = (tk.get_info() or {}).get("fullTimeEmployees")
            if emp:
                row.update(employees=int(emp), employee_band=employee_band(int(emp)), employees_as_of=today)
        except Exception as e:                        # one bad symbol never stops the run
            misses.append((sym, str(e)[:80]))
        y = founded.get((ex, t.upper()))
        if y:
            row["founded_year"] = y
        if row:
            out[sym] = row
        else:
            misses.append((sym, "no data"))
        time.sleep(0.2)
    doc = {"as_of": today,
           "sources": {"market_cap": "Yahoo Finance quote via yfinance, converted to USD at that day's rate",
                       "employees": "Yahoo Finance profile (fullTimeEmployees)",
                       "founded_year": "Wikidata P571 (inception), matched on exchange + ticker"},
           "bands": {"cap_band": [b for _, b in CAP_BANDS], "employee_band": [b for _, b in EMP_BANDS]},
           "issuers": out}
    # Scheduled monthly (.github/workflows/issuer-size.yml). A blocked or throttled source
    # returns mostly nothing; never let that overwrite a good file with a near-empty one.
    try:
        before = len(json.loads(OUT.read_text(encoding="utf-8"))["issuers"])
    except (OSError, ValueError, KeyError):
        before = 0
    if not limit and len(out) < 0.9 * before:
        print(f"refusing to write: {len(out)} issuers now vs {before} in the current file")
        sys.exit(1)
    OUT.write_text(json.dumps(doc, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {len(out)} of {len(listings)} issuers; {len(misses)} without data")
    for m in misses[:40]:
        print("  miss", *m)


if __name__ == "__main__":
    lim = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else None
    main(lim)

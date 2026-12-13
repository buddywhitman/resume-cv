"""Step 4: write scraper/data/listed_issuers.json from the reviewer's decisions.

    python build_registry.py [DATE]        # from the work directory (README.md)

Incremental: the committed file is read first and kept, then this pass adds the exact
matches in cands.json that REJECT does not refuse, and the CURATED identifications. Every
ticker is looked up in that day's constituent or listing data (universe_x.json, the Nasdaq
Trader directories); a curated row whose ticker is not found there aborts the build. The
decision lists below are the record of WHY: append to them, do not rewrite them.
"""
import datetime
import json
import re
import sys
from pathlib import Path

SCRAPER = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SCRAPER))
import entities as E  # noqa: E402

OUT = SCRAPER / "data" / "listed_issuers.json"
DATE = sys.argv[1] if len(sys.argv) > 1 else datetime.date.today().isoformat()
uni = json.load(open("universe_x.json", encoding="utf-8"))
cands = json.load(open("cands.json", encoding="utf-8"))
ev = dict(line.rstrip("\n").split("\t", 1) for line in open("evidence.tsv", encoding="utf-8"))

existing = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
FILE_ROWS = {r["canonical"]: r for r in existing.get("issuers", [])}
# Rows written by hand in entities.py; the file never repeats or overrides them.
HAND = set(E.ENTITIES) - set(FILE_ROWS)

usdir = {}
for f in ("nasdaqlisted.txt", "otherlisted.txt"):
    for line in open(f, encoding="utf-8"):
        p = line.split("|")
        if len(p) > 3 and p[0] not in ("Symbol", "ACT Symbol"):
            ex = "NASDAQ" if f.startswith("nasdaq") else {"N": "NYSE", "A": "NYSE American",
                                                           "P": "NYSE Arca", "Z": "Cboe BZX"}.get(p[2], p[2])
            usdir[p[0]] = (ex, p[1].split(" - ")[0].strip())

PRIORITY = ["S&P 500", "S&P 400", "S&P 600", "Nifty 500", "FTSE 100", "FTSE 250", "TSX 60",
            "Euro Stoxx 50", "DAX", "CAC 40", "SMI", "AEX", "OMXS30", "IBEX 35", "FTSE MIB",
            "BEL 20", "OBX", "Hang Seng", "KOSPI 200", "ASX 200", "TSX Composite", "MDAX",
            "STOXX 600"]

# Exact-name matches a reviewer rejected: a different issuer that normalises to the same
# words, or a row whose source does not identify the employer. Reason kept with each.
REJECT = {
    "SIG": "careers.sig.com is Susquehanna (private), not SIG Group",
    "NMDC": "UAE tug and dredging roles: NMDC Group (ADX), not NMDC Ltd (NSE)",
    "StepStone Group": "the German job platform (private), not StepStone Group Inc",
    "Brunswick Group": "the PR consultancy, not Brunswick Corp",
    "Vinci": "a Palo Alto startup on Ashby, not VINCI SA",
    "Fortis": "Fortis Healthcare (India), not Fortis Inc (TSX)",
    "Fortis Group": "a US PEO, not Fortis Inc",
    "Tata": "'Tata Technologies' normalises to 'tata'; the row is the Tata group",
    "Davita UK (Ltd)": "ownership of the UK arm not verified",
    "Compass": "NHS listing; Compass Group not identifiable",
    "Compass Technology Group": "normalises onto Compass Group; unrelated",
    "Cummins India": "separately listed on NSE (CUMMINSIND), not Cummins Inc",
    "RS Group LLC": "a US logistics firm, not RS Group plc",
    "Goodwin": "Goodwin Procter (law firm), not Goodwin plc",
    "Healthcare Services": "generic name, not Healthcare Services Group",
    "Mobility Global": "not identifiable from the source",
    "Zen": "zen.ai, not Zen Technologies",
    "ASM International": "asminternational.org is the materials society",
    "FCC": "not identifiable (could be the US subsidiary or another FCC)",
    "Next": "source is a music.apple.com page",
    "People Group": "not People Inc",
    "Reliance": "matched Reliance Inc (steel); row is ril.com",
    "Qorvo": "not in today's US listing directory",
    "Leggett & Platt": "not in today's US listing directory",
    "Spectris": "taken private",
    "Ucb": "source is careers.cisco.com",
    "Doosan": "the board is Doosan Bobcat (separately listed)",
    "Zip": "Zip (US procurement software), not Zip Co",
    "Orion": "Orion Advisor Solutions (private), not Orion Corp",
    "CSL Group Ltd.": "not CSL Ltd",
    "Air India": "'Air India' and 'Air Canada' both normalise to 'air'",
    "Lg": "brand page, issuer not identifiable",
    "DB Insurance Co., Ltd.": "US applytojob board, not verified",
    "Alibaba": "source is a product page",
    "Hanwha": "US applytojob board, not verified",
}

# Accepted identifications whose NORMALISED key is a generic word, so any other employer
# with that name would inherit the ticker ("Pilot Company" -> "pilot", Lucid Motors vs
# Lucid Software -> "lucid", Circle Internet vs any "Circle").
DROP = {"Pilot Company", "Lucid", "Circle"}
# Earlier passes' refusals, so a rerun does not propose them again.
for _k, _why in (existing.get("rejected") or {}).items():
    if _k not in DROP:
        REJECT.setdefault(_k, _why)

# Exact-match rows whose hit needs a specific line rather than the first by priority.
PICK = {
    "Fresenius Medical Care": ("FME", "XETRA"),
    "Roche": ("ROG", "SIX"),
    "Under Armour": ("UAA", "NYSE"),
    "STMicroelectronics India": ("STMPA", "EPA"),
    "STMicroelectronics": ("STMPA", "EPA"),
    "Man Group": ("EMG", "LSE"),
    "Volkswagen": ("VOW3", "XETRA"),
    "Volkswagen Group": ("VOW3", "XETRA"),
    "ResMed": ("RMD", "NYSE"),
    "Resmed": ("RMD", "NYSE"),
}

# Local tickers Wikipedia writes differently from the exchange.
TICKER_FIX = {
    ("NOV N", "SIX"): "NOVN", ("SRENH", "SIX"): "SREN", ("NSN", "HEL"): "NESTE",
    ("IPX", "EPA"): "IPS", ("ATOS", "EPA"): "ATO", ("VESTAS", "CPH"): "VWS",
    ("TOM", "AMS"): "TOM2",   # TomTom trades as TOM2 on Euronext Amsterdam (checked 2026-11-27)
}


def local(ticker, exchange):
    t = TICKER_FIX.get((ticker, exchange), ticker)
    if exchange in ("STO", "CPH", "HEL", "OSL", "TSX"):
        t = re.sub(r"([A-Z])([ab])$", lambda m: m.group(1) + "-" + m.group(2).upper(), t)
        t = t.replace(" ", "-").replace(".", "-")
    return t


def pick(comp, hits):
    if comp in PICK:
        tk, ex = PICK[comp]
        for h in hits:
            if h[0] == tk and h[1] == ex:
                return h
        if ex in ("NYSE", "NASDAQ") and tk in usdir:
            return [tk, usdir[tk][0], "US listing", usdir[tk][1]]
        raise SystemExit(f"PICK {comp} {tk} not in hits {hits}")
    return sorted(hits, key=lambda h: PRIORITY.index(h[2]))[0]


rows = dict(FILE_ROWS)


def put(canonical, name, ticker, exchange, country, parent, aliases, source, evidence):
    if canonical in HAND:
        return  # the hand-written registry already has it
    r = rows.setdefault(canonical, {"canonical": canonical, "name": name, "ticker": ticker,
                                    "exchange": exchange, "country": country,
                                    "parent": parent, "aliases": [], "source": source,
                                    "evidence": evidence})
    if (r["ticker"], r["exchange"]) != (ticker, exchange):
        raise SystemExit(f"conflict for {canonical}: {r['ticker']} vs {ticker}")
    for a in aliases:
        if a not in r["aliases"] and E.normalize(a) != canonical:
            r["aliases"].append(a)


COUNTRY = {u["exchange"]: u["country"] for u in uni if u["exchange"] not in ("NYSE", "NASDAQ")}

for n, comp, hits in cands:
    if comp in REJECT or n <= 0 and comp != "Visteon":
        continue
    h = pick(comp, hits)
    tk, ex, idx, nm = h
    if ex == "US?":
        continue
    cc = "US" if ex in ("NYSE", "NASDAQ", "NYSE American") else next(
        (u["country"] for u in uni if u["ticker"] == tk and u["exchange"] == ex), COUNTRY.get(ex))
    put(E.normalize(comp), comp, local(tk, ex), ex, cc, None, [],
        f"{idx}, {DATE}", ev.get(comp, ""))

# Curated: corpus string -> issuer. (ticker, exchange) is looked up below; the parent is
# the canonical of the listed parent for a genuine subsidiary or business.
U = {(u["ticker"], u["exchange"]): u for u in uni}


def issuer(tk, ex):
    if (tk, ex) in U:
        u = U[(tk, ex)]
        return u["name"], u["country"], f"{u['index']}, {DATE}"
    if tk in usdir and usdir[tk][0] == ex:
        return usdir[tk][1], "US", f"Nasdaq Trader symbol directory, {DATE}"
    raise SystemExit(f"{tk} {ex} not found in any source")


CURATED = [
    # (corpus strings, issuer canonical, ticker, exchange, parent canonical or None)
    (["AccorHotel", "AccorCorpo"], "accor", "AC", "EPA", None),
    (["Raytheon"], "raytheon", "RTX", "NYSE", "rtx"),
    ([], "rtx", "RTX", "NYSE", None),
    (["SGS"], "sgs", "SGSN", "SIX", None),
    (["Marsh & McLennan"], "marsh mclennan", "MRSH", "NYSE", None),
    (["Veolia Environnement SA"], "veolia", "VIE", "EPA", None),
    (["Eurofins"], "eurofins scientific", "ERF", "EPA", None),
    (["T Mobile"], "t-mobile us", "TMUS", "NASDAQ", None),
    (["Truist"], "truist financial", "TFC", "NYSE", None),
    (["The Home Depot"], "home depot", "HD", "NYSE", None),
    (["HDFC ERGO"], "hdfc ergo", "HDFCBANK", "NSE", "hdfc bank"),
    (["Pilot Company"], "pilot company", "BRK.B", "NYSE", "berkshire hathaway"),
    (["Scotiabank"], "bank of nova scotia", "BNS", "TSX", None),
    (["BMO"], "bank of montreal", "BMO", "TSX", None),
    (["Merck KGaA"], "merck kgaa", "MRK", "XETRA", None),
    (["P&G - Procter & Gamble", "Procter & Gamble (P&G)"], "procter & gamble", "PG", "NYSE", None),
    (["Manulife"], "manulife financial", "MFC", "TSX", None),
    (["Avanade"], "avanade", "ACN", "NYSE", "accenture"),
    (["Gilead"], "gilead sciences", "GILD", "NASDAQ", None),
    (["Continental Group Sector ContiTech"], "continental group sector contitech", "CON",
     "XETRA", "continental"),
    (["CIBC"], "canadian imperial bank of commerce", "CM", "TSX", None),
    (["Regeneron"], "regeneron pharmaceuticals", "REGN", "NASDAQ", None),
    (["FIS"], "fidelity national information services", "FIS", "NYSE", None),
    (["Axon"], "axon enterprise", "AXON", "NASDAQ", None),
    (["Baxter", "Baxter International Inc."], "baxter international", "BAX", "NYSE", None),
    (["Expeditors"], "expeditors international", "EXPD", "NYSE", None),
    (["AIG"], "american international", "AIG", "NYSE", None),
    (["Travelers"], "travelers companies", "TRV", "NYSE", None),
    (["IFF"], "international flavors & fragrances", "IFF", "NYSE", None),
    (["Credit Karma"], "credit karma", "INTU", "NASDAQ", "intuit"),
    ([], "intuit", "INTU", "NASDAQ", None),
    (["Sephora"], "sephora", "MC", "EPA", "lvmh"),
    ([], "lvmh", "MC", "EPA", None),
    (["Gulfstream", "General Dynamics Mission Systems"], "gulfstream", "GD", "NYSE",
     "general dynamics"),
    (["Pure Storage"], "everpure", "P", "NYSE", None),
    (["Waymo", "Verily"], "waymo", "GOOGL", "NASDAQ", "alphabet"),
    (["Marina Bay Sands"], "marina bay sands", "LVS", "NYSE", "las vegas sands"),
    ([], "las vegas sands", "LVS", "NYSE", None),
    (["Raymond James"], "raymond james financial", "RJF", "NYSE", None),
    (["Agoda"], "agoda", "BKNG", "NASDAQ", "booking"),
    (["GXO"], "gxo logistics", "GXO", "NYSE", None),
    (["Broadridge"], "broadridge financial solutions", "BR", "NYSE", None),
    (["Behance"], "behance", "ADBE", "NASDAQ", "adobe"),
    (["Old Dominion Freight Line"], "old dominion", "ODFL", "NASDAQ", None),
    (["Zoox"], "zoox", "AMZN", "NASDAQ", "amazon"),
    (["Harris Computer"], "harris computer", "CSU", "TSX", "constellation software"),
    ([], "constellation software", "CSU", "TSX", None),
    (["Chipotle"], "chipotle mexican grill", "CMG", "NYSE", None),
    (["Elsevier"], "elsevier", "REL", "LSE", "relx"),
    (["Snap"], "snap", "SNAP", "NYSE", None),
    (["Scania"], "scania", "8TRA", "XETRA", "traton"),
    ([], "traton", "8TRA", "XETRA", None),
    (["JioStar"], "jiostar", "RELIANCE", "NSE", "reliance industries"),
    (["Cemex"], "cemex", "CX", "NYSE", None),
    (["Tencent"], "tencent", "0700", "HKEX", None),
    (["Riot Games"], "riot games", "0700", "HKEX", "tencent"),
    (["Cloudflare"], "cloudflare", "NET", "NYSE", None),
    (["Lucid"], "lucid", "LCID", "NASDAQ", None),
    (["Unisys"], "unisys", "UIS", "NYSE", None),
    (["Elastic"], "elastic", "ESTC", "NYSE", None),
    (["Braze"], "braze", "BRZE", "NASDAQ", None),
    (["Enviri Corporation"], "enviri", "NVRI", "NYSE", None),
    (["SS&C"], "ss&c", "SSNC", "NASDAQ", None),
    (["Roblox"], "roblox", "RBLX", "NYSE", None),
    (["Samsara"], "samsara", "IOT", "NYSE", None),
    (["GitLab"], "gitlab", "GTLB", "NASDAQ", None),
    (["Affirm"], "affirm", "AFRM", "NASDAQ", None),
    (["Coupang"], "coupang", "CPNG", "NYSE", None),
    (["Grab"], "grab", "GRAB", "NASDAQ", None),
    (["Nebius"], "nebius", "NBIS", "NASDAQ", None),
    (["CoreWeave"], "coreweave", "CRWV", "NASDAQ", None),
    (["Rocket Lab"], "rocket lab", "RKLB", "NASDAQ", None),
    (["GlobalFoundries"], "globalfoundries", "GFS", "NASDAQ", None),
    (["Atlassian"], "atlassian", "TEAM", "NASDAQ", None),
    (["Check Point Software Technologies"], "check point software", "CHKP", "NASDAQ", None),
    (["NielsenIQ"], "nielseniq", "NIQ", "NYSE", None),
    (["Nomura"], "nomura", "NMR", "NYSE", None),
    (["Astera Labs"], "astera labs", "ALAB", "NASDAQ", None),
    (["Figma"], "figma", "FIG", "NYSE", None),
    (["Netskope"], "netskope", "NTSK", "NASDAQ", None),
    (["Rubrik"], "rubrik", "RBRK", "NYSE", None),
    (["Endava"], "endava", "DAVA", "NYSE", None),
    (["Freshworks"], "freshworks", "FRSH", "NASDAQ", None),
    (["Veeco"], "veeco instruments", "VECO", "NASDAQ", None),
    (["BioNTech"], "biontech", "BNTX", "NASDAQ", None),
    (["Instacart"], "instacart", "CART", "NASDAQ", None),
    (["Sony"], "sony", "SONY", "NYSE", None),
    (["Ellation"], "ellation", "SONY", "NYSE", "sony"),
    (["Sportradar"], "sportradar", "SRAD", "NASDAQ", None),
    (["Asana"], "asana", "ASAN", "NYSE", None),
    (["Payoneer"], "payoneer", "PAYO", "NASDAQ", None),
    (["Alliancebernstein"], "alliancebernstein", "AB", "NYSE", None),
    (["Upstart"], "upstart", "UPST", "NASDAQ", None),
    (["Adtran"], "adtran", "ADTN", "NASDAQ", None),
    (["Altisource"], "altisource", "ASPS", "NASDAQ", None),
    (["Zoom"], "zoom", "ZM", "NASDAQ", None),
    (["Spotify"], "spotify", "SPOT", "NYSE", None),
    (["Circle"], "circle internet", "CRCL", "NYSE", None),
    (["Robinhood"], "robinhood markets", "HOOD", "NASDAQ", None),
    (["The New York Times"], "new york times", "NYT", "NYSE", None),
    (["Colliers"], "colliers international", "CIGI", "TSX", None),
    (["Ryanair"], "ryanair", "RYAAY", "NASDAQ", None),
    (["Telefonica"], "telefonica", "TEF", "BME", None),
    (["Berger Paints India"], "berger paints", "BERGEPAINT", "NSE", None),
    (["AspenTech"], "aspentech", "EMR", "NYSE", "emerson electric"),
    ([], "emerson electric", "EMR", "NYSE", None),
    (["Redhat"], "red hat", "IBM", "NYSE", "ibm"),
    (["Ogilvy"], "ogilvy", "WPP", "LSE", "wpp"),
    (["Uber Freight"], "uber freight", "UBER", "NYSE", "uber"),
    (["Kimberly Clark", "Kimberly-Clark Corporation"], "kimberly-clark", "KMB", "NASDAQ", None),
    (["Fractal"], "fractal analytics", "FRACTAL", "NSE", None),
    (["Legal and General"], "legal & general", "LGEN", "LSE", None),
    (["RBC - Royal Bank of Canada"], "royal bank of canada", "RY", "NYSE", None),
    (["Google / DeepMind India"], "alphabet", "GOOGL", "NASDAQ", None),
    (["Microsoft Research India"], "microsoft", "MSFT", "NASDAQ", None),
    (["Doosan"], "doosan bobcat", "241560", "KRX", None),
    # 2026-12-13: found by the SEC office harvest, which only accepts a one-word employer name when
    # entities knows its US ticker. Boards checked: jacobs.jobs (Jacobs Solutions), jobs.ashbyhq.com/cerebras
    # (Sunnyvale), Unity's 145 roles (Mountain View, Montreal, Copenhagen: the game engine company).
    # Logitech stays out: its issuer row is the SIX listing (LOGN) and EDGAR's address is not its HQ.
    (["Skyworks"], "skyworks solutions", "SWKS", "NASDAQ", None),
    (["Jacobs"], "jacobs solutions", "J", "NYSE", None),
    (["Cerebras"], "cerebras systems", "CBRS", "NASDAQ", None),
    (["Unity"], "unity software", "U", "NYSE", None),
]

for strings, canon, tk, ex, parent in CURATED:
    if set(strings) & DROP:
        continue
    nm, cc, src = issuer(tk, ex)
    target = E.ALIASES.get(canon, canon)
    if target in HAND:
        # Aliases onto a hand-written issuer go to its canonical directly.
        rows.setdefault("__aliases__", {"aliases": {}})["aliases"].update(
            {s: target for s in strings})
        continue
    put(canon, nm.split(" - ")[0] if canon != "rtx" else "RTX Corporation", local(tk, ex),
        ex, cc, parent, strings, src, "; ".join(ev.get(s, "") for s in strings if ev.get(s)))

alias_only = dict(existing.get("aliases") or {})
alias_only.update(rows.pop("__aliases__", {"aliases": {}})["aliases"])

# Guard 1: a rejected string wins over any accepted row it shares a normalised key with.
# Guard 2: report every corpus string each accepted key sweeps in, for review.
corpus = json.load(open("corpus.json", encoding="utf-8"))
by_norm = {}
for c, n in corpus:
    if n > 0:
        by_norm.setdefault(E.normalize(c), []).append((c, n))
rejected_keys = {E.normalize(s) for s in REJECT} | {E.normalize(s) for s in DROP}
for canon in list(rows):
    keys = {canon} | {E.normalize(a) for a in rows[canon]["aliases"]}
    if keys & rejected_keys:
        print("DROPPED (shares a rejected key):", canon, keys & rejected_keys)
        del rows[canon]
        continue
    swept = [x for k in keys for x in by_norm.get(k, [])]
    if len(swept) > 1:
        print("SWEEPS", canon, rows[canon]["ticker"], swept)
out = {"generated": DATE if cands or not existing else existing.get("generated", DATE),
       "method": "Exact normalised-name matches to index constituents, each reviewed against "
                 "the employer's board, plus curated identifications; every ticker looked up "
                 "in that day's index or exchange listing data. See entities.py.",
       "issuers": sorted(rows.values(), key=lambda r: r["canonical"]),
       "rejected": {s: REJECT.get(s) or "generic normalised key" for s in sorted(set(REJECT) | DROP)},
       "aliases": dict(sorted(alias_only.items()))}
OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8",
               newline="\n")
print(len(out["issuers"]), "issuers,", len(out["aliases"]), "aliases to hand-written issuers")

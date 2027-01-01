"""Entity resolution: company strings -> canonical issuers and tickers.

WHY
---
`jobs.company` is free text scraped from career sites. The corpus holds 4,100 distinct
strings, and the same issuer appears as many of them:

    Bosch | Bosch India (RBEI) | Bosch Global Software Technologies
    NVIDIA | NVIDIA AI | NVIDIA Corporation
    Harman | HARMAN | HARMAN India | Harman International | Harman International Industries Incorporated

Until these collapse to one entity with a ticker, nothing here joins to a portfolio, and
a fund cannot ask "what is my position's hiring doing" at all.

THE RULE: NEVER GUESS A MERGE
-----------------------------
Everything in this module is either a mechanical, meaning-preserving transform (case,
whitespace, legal suffix) or an EXPLICIT curated mapping. There is no fuzzy matching, no
shared-prefix rollup, no edit distance. The corpus is full of pairs that any similarity
metric merges and a human never would:

    Bank of America        vs  Bank of Ireland          (different issuers)
    Applied Intuition      vs  Applied Materials        (different issuers)
    The Cigna Group        vs  The Bike Club            (29 unrelated "The X" companies)

and - the subtle one that matters most for an investment product -

    GE Aerospace (GE)  vs  GE HealthCare (GEHC)  vs  GE Vernova (GEV)

which share a name, a history and a stem, and are three separately listed issuers. A
rollup that folded GEHC into GE would silently mis-attribute another company's hiring to
your position. This is the same discipline `target_resolver.stems_match` already enforces
for a different reason ("a typo is one edit away, so edit-distance matching passes exactly
the cases this must reject") - here the cost of a wrong merge is a wrong trade.

Unmapped is a first-class, honest outcome: `ticker` is None and `method` says why. An
unresolved company is a coverage gap you can measure and fix. A wrongly-resolved one is
a number nobody can audit.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Optional

# Legal forms and corporate suffixes. Stripping these is meaning-preserving: "Magna
# International Inc" and "Magna International" are the same issuer by any reading.
_SUFFIXES = (
    r"incorporated", r"inc", r"corporation", r"corp", r"company", r"co",
    r"limited", r"ltd", r"llc", r"llp", r"plc", r"lp",
    r"gmbh", r"ag", r"nv", r"bv", r"sa", r"se", r"srl", r"spa", r"oyj", r"ab", r"as",
    r"pvt", r"private", r"pte", r"pty", r"kk", r"kg",
    r"holdings?", r"group", r"technologies", r"technology",
)
_SUFFIX_RE = re.compile(
    r"[\s,]+(?:" + "|".join(_SUFFIXES) + r")\.?$", re.I)

# Regional arms. "Bosch India" and "Bosch" are the same issuer; the geography is already
# captured per-posting in `location`, so keeping it in the entity name only fragments it.
# The negative lookbehind is load-bearing. Without it "Bank of Ireland" normalises to
# "bank of" - the country is part of the NAME, not a regional arm. Same for "Bank of
# America", "University of Texas", "Government of Singapore". A grammatical connector
# before the country means the country is the subject, not a suffix.
#
# "of" and "the" are protected; "in" deliberately is NOT, and the difference is the whole
# rule. "Bank of Ireland" and "University of Texas" put the place in the subject, so the
# country is part of the name. "Accenture in India" puts it in a prepositional phrase,
# which is how a regional arm is written - so the optional `\s+in` is consumed with it.
_REGION_RE = re.compile(
    r"(?<!\bof)(?<!\bthe)(?:\s+in)?\s+"
    r"(?:india|usa|uk|emea|apac|americas|europe|china|japan|korea|singapore|"
    r"germany|france|israel|canada|australia|mexico|brazil|poland|ireland)$", re.I)

# Trailing business-unit parentheticals: "Cisco (Silicon One)", "Intel India (AI SoC /
# Compiler)", "MongoDB (WiredTiger)". The unit is useful signal but it is not a separate
# issuer, and it is preserved separately by `business_unit()`.
_PAREN_RE = re.compile(r"\s*\(([^)]*)\)\s*$")


def business_unit(name: str) -> str:
    """The parenthetical, kept rather than discarded - 'Cisco (Silicon One)' says which
    part of Cisco is hiring, which is exactly the granularity a sector analyst wants."""
    m = _PAREN_RE.search(name or "")
    return m.group(1).strip() if m else ""


def normalize(name: str) -> str:
    """Mechanical normalisation only. Never merges two different issuers.

    Repeated suffix stripping, because real strings stack them: "Harman International
    Industries Incorporated" -> "harman international industries".
    """
    s = (name or "").strip()
    if not s:
        return ""
    s = _PAREN_RE.sub("", s)
    s = re.sub(r"[’']", "", s)          # O'Reilly -> OReilly
    s = re.sub(r"[.,]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    s = _REGION_RE.sub("", s).strip()
    for _ in range(4):                        # bounded: suffixes genuinely stack
        new = _SUFFIX_RE.sub("", s).strip()
        if new == s:
            break
        s = new
    s = re.sub(r"[\s,&]+$", "", s).strip()
    return s.lower().strip()


# ---------------------------------------------------------------------------
# Curated issuer registry. Hand-maintained on purpose - every row is a claim that
# somebody could be asked to defend, which is the standard a fund holds this to.
#
# canonical -> (ticker, exchange, country, parent_canonical or None)
# parent is for genuine subsidiaries only, NOT for separately listed spin-offs.
# ---------------------------------------------------------------------------
ENTITIES: dict[str, tuple[Optional[str], str, str, Optional[str]]] = {
    "nvidia":                  ("NVDA", "NASDAQ", "US", None),
    "intel":                   ("INTC", "NASDAQ", "US", None),
    "advanced micro devices":  ("AMD", "NASDAQ", "US", None),
    "qualcomm":                ("QCOM", "NASDAQ", "US", None),
    "broadcom":                ("AVGO", "NASDAQ", "US", None),
    "micron":                  ("MU", "NASDAQ", "US", None),
    "texas instruments":       ("TXN", "NASDAQ", "US", None),
    "analog devices":          ("ADI", "NASDAQ", "US", None),
    "marvell":                 ("MRVL", "NASDAQ", "US", None),
    "nxp semiconductors":      ("NXPI", "NASDAQ", "NL", None),
    "infineon":                ("IFX", "XETRA", "DE", None),
    "renesas electronics":     ("6723", "TSE", "JP", None),
    "arm":                     ("ARM", "NASDAQ", "GB", None),
    "cadence design systems":  ("CDNS", "NASDAQ", "US", None),
    "synopsys":                ("SNPS", "NASDAQ", "US", None),
    "applied materials":       ("AMAT", "NASDAQ", "US", None),
    "kla":                     ("KLAC", "NASDAQ", "US", None),
    "asml":                    ("ASML", "AMS", "NL", None),
    "tsmc":                    ("TSM", "NYSE", "TW", None),

    "microsoft":               ("MSFT", "NASDAQ", "US", None),
    "alphabet":                ("GOOGL", "NASDAQ", "US", None),
    "google":                  ("GOOGL", "NASDAQ", "US", "alphabet"),
    "amazon":                  ("AMZN", "NASDAQ", "US", None),
    "amazon web services":     ("AMZN", "NASDAQ", "US", "amazon"),
    "apple":                   ("AAPL", "NASDAQ", "US", None),
    "meta":                    ("META", "NASDAQ", "US", None),
    "netflix":                 ("NFLX", "NASDAQ", "US", None),
    "cisco":                   ("CSCO", "NASDAQ", "US", None),
    "oracle":                  ("ORCL", "NYSE", "US", None),
    "salesforce":              ("CRM", "NYSE", "US", None),
    "sap":                     ("SAP", "XETRA", "DE", None),
    "ibm":                     ("IBM", "NYSE", "US", None),
    "accenture":               ("ACN", "NYSE", "IE", None),
    "snowflake":               ("SNOW", "NYSE", "US", None),
    "databricks":              (None, "PRIVATE", "US", None),
    "mongodb":                 ("MDB", "NASDAQ", "US", None),
    "datadog":                 ("DDOG", "NASDAQ", "US", None),
    "crowdstrike":             ("CRWD", "NASDAQ", "US", None),
    "palo alto networks":      ("PANW", "NASDAQ", "US", None),
    "zscaler":                 ("ZS", "NASDAQ", "US", None),
    "okta":                    ("OKTA", "NASDAQ", "US", None),
    "servicenow":              ("NOW", "NYSE", "US", None),
    "workday":                 ("WDAY", "NASDAQ", "US", None),
    "adobe":                   ("ADBE", "NASDAQ", "US", None),
    "uber":                    ("UBER", "NYSE", "US", None),
    "airbnb":                  ("ABNB", "NASDAQ", "US", None),
    "stripe":                  (None, "PRIVATE", "US", None),
    "openai":                  (None, "PRIVATE", "US", None),
    "anthropic":               (None, "PRIVATE", "US", None),
    "akamai":                  ("AKAM", "NASDAQ", "US", None),
    "cohesity":                (None, "PRIVATE", "US", None),
    "trimble":                 ("TRMB", "NASDAQ", "US", None),
    "hewlett packard enterprise": ("HPE", "NYSE", "US", None),
    "dell":                    ("DELL", "NYSE", "US", None),

    # The GE split. Three SEPARATELY LISTED issuers - deliberately NOT parented to one
    # another. Folding GEHC or GEV into GE would attribute another company's hiring to a
    # GE position, which is precisely the error this module exists to prevent.
    "ge aerospace":            ("GE", "NYSE", "US", None),
    "ge healthcare":           ("GEHC", "NASDAQ", "US", None),
    "ge vernova":              ("GEV", "NYSE", "US", None),

    "bosch":                   (None, "PRIVATE", "DE", None),
    "bosch global software":   (None, "PRIVATE", "DE", "bosch"),
    "continental":             ("CON", "XETRA", "DE", None),
    "harman international":    ("005930", "KRX", "KR", "samsung electronics"),
    "samsung electronics":     ("005930", "KRX", "KR", None),
    "siemens":                 ("SIE", "XETRA", "DE", None),
    "philips":                 ("PHIA", "AMS", "NL", None),
    "hitachi":                 ("6501", "TSE", "JP", None),
    "magna international":     ("MGA", "NYSE", "CA", None),

    "jpmorgan chase":          ("JPM", "NYSE", "US", None),
    "goldman sachs":           ("GS", "NYSE", "US", None),
    "morgan stanley":          ("MS", "NYSE", "US", None),
    "bank of america":         ("BAC", "NYSE", "US", None),
    "capital one":             ("COF", "NYSE", "US", None),
    "citigroup":               ("C", "NYSE", "US", None),
    "wells fargo":             ("WFC", "NYSE", "US", None),
    "barclays":                ("BARC", "LSE", "GB", None),
    "hsbc":                    ("HSBA", "LSE", "GB", None),
    "geico":                   ("BRK.B", "NYSE", "US", "berkshire hathaway"),
    "berkshire hathaway":      ("BRK.B", "NYSE", "US", None),

    "infosys":                 ("INFY", "NSE", "IN", None),
    "tata consultancy services": ("TCS", "NSE", "IN", None),
    "wipro":                   ("WIPRO", "NSE", "IN", None),
    "hcltech":                 ("HCLTECH", "NSE", "IN", None),
    "reliance industries":     ("RELIANCE", "NSE", "IN", None),
    "hindustan aeronautics":   ("HAL", "NSE", "IN", None),
    "bharat electronics":      ("BEL", "NSE", "IN", None),
    "bharat heavy electricals": ("BHEL", "NSE", "IN", None),
    "steel authority of india": ("SAIL", "NSE", "IN", None),
    "indian oil":              ("IOC", "NSE", "IN", None),
    "oil and natural gas":     ("ONGC", "NSE", "IN", None),
    "ntpc":                    ("NTPC", "NSE", "IN", None),
    "general dynamics":        ("GD", "NYSE", "US", None),

    # Curated from the resolver's own backlog, which ranks unresolved employers by
    # postings - so the list is worked in order of how much coverage each row buys.
    "airbus":                  ("AIR", "EPA", "FR", None),
    "deutsche post dhl":       ("DHL", "XETRA", "DE", None),
    "northrop grumman":        ("NOC", "NYSE", "US", None),
    "medtronic":               ("MDT", "NYSE", "US", None),
    "royal bank of canada":    ("RY", "NYSE", "CA", None),
    "caterpillar":             ("CAT", "NYSE", "US", None),
    "citigroup inc":           ("C", "NYSE", "US", None),
    "thermo fisher scientific": ("TMO", "NYSE", "US", None),
    "jones lang lasalle":      ("JLL", "NYSE", "US", None),
    "spacex":                  (None, "PRIVATE", "US", None),
    "abbott":                  ("ABT", "NYSE", "US", None),
    "abbvie":                  ("ABBV", "NYSE", "US", None),
    "cvs health":              ("CVS", "NYSE", "US", None),
    "anduril":                 (None, "PRIVATE", "US", None),
    "abb":                     ("ABBN", "SIX", "CH", None),
    "h&m":                     ("HM-B", "STO", "SE", None),
    "jabil":                   ("JBL", "NYSE", "US", None),
    "hp":                      ("HPQ", "NYSE", "US", None),
    "genuine parts":           ("GPC", "NYSE", "US", None),
    "caci":                    ("CACI", "NYSE", "US", None),
    "eiffage":                 ("FGR", "EPA", "FR", None),
    "bae systems":             ("BA", "LSE", "GB", None),
    "genpact":                 ("G", "NYSE", "US", None),
    "target":                  ("TGT", "NYSE", "US", None),
    "bbva":                    ("BBVA", "BME", "ES", None),
    "dicks sporting goods":    ("DKS", "NYSE", "US", None),
    "iqvia":                   ("IQV", "NYSE", "US", None),
    "thales":                  ("HO", "EPA", "FR", None),
    "sysco":                   ("SYY", "NYSE", "US", None),
    "takeda":                  ("4502", "TSE", "JP", None),
    "flex":                    ("FLEX", "NASDAQ", "US", None),
    "alten":                   ("ATE", "EPA", "FR", None),
    "astrazeneca":             ("AZN", "LSE", "GB", None),
    "blue origin":             (None, "PRIVATE", "US", None),
    "trane":                   ("TT", "NYSE", "IE", None),
    "state street":            ("STT", "NYSE", "US", None),
    "stryker":                 ("SYK", "NYSE", "US", None),
    "carrier":                 ("CARR", "NYSE", "US", None),
    "kion":                    ("KGX", "XETRA", "DE", None),

    # --- Indian listed issuers (NSE) --------------------------------------------------
    # The primary B2B buyers are Indian quant shops, and NSE tickers are what their
    # books are denominated in. IT services matter most here: for TCS/Infosys/Wipro/HCL
    # headcount IS the product, so posting volume is a far more direct revenue proxy
    # than it is for a product company.
    "infosys bpm":             ("INFY", "NSE", "IN", "infosys"),
    # NSE symbol LTIM -> LTM from 2026-02-27; the company is LTM Limited from 2026-04-17.
    "ltimindtree":             ("LTM", "NSE", "IN", None),
    "ltm":                     ("LTM", "NSE", "IN", None),
    "l&t":                     ("LT", "NSE", "IN", None),
    "tech mahindra":           ("TECHM", "NSE", "IN", None),
    "mphasis":                 ("MPHASIS", "NSE", "IN", None),
    "coforge":                 ("COFORGE", "NSE", "IN", None),
    "persistent systems":      ("PERSISTENT", "NSE", "IN", None),
    "birlasoft":               ("BSOFT", "NSE", "IN", None),
    "zensar":                  ("ZENSARTECH", "NSE", "IN", None),
    "hexaware":                ("HEXT", "NSE", "IN", None),
    "cyient":                  ("CYIENT", "NSE", "IN", None),
    "kpit":                    ("KPITTECH", "NSE", "IN", None),
    "tata elxsi":              ("TATAELXSI", "NSE", "IN", None),
    # Demerged 2025-10-01. The old listing became Tata Motors Passenger Vehicles (TMPV,
    # from 2025-10-24: PV, EV, JLR); the CV business listed separately as TMCV and took
    # the name "Tata Motors Limited". A bare "Tata Motors" posting can be either company,
    # so it gets no ticker (rejected in data/listed_issuers.json): one company's hiring on
    # the other's position is worse than none.
    "tata motors passenger vehicles": ("TMPV", "NSE", "IN", None),
    "tata passenger electric mobility": ("TMPV", "NSE", "IN", "tata motors passenger vehicles"),
    "jaguar land rover":       ("TMPV", "NSE", "IN", "tata motors passenger vehicles"),
    "tata motors commercial vehicles": ("TMCV", "NSE", "IN", None),
    "tata steel":              ("TATASTEEL", "NSE", "IN", None),
    "tata power":              ("TATAPOWER", "NSE", "IN", None),
    "mahindra & mahindra":     ("M&M", "NSE", "IN", None),
    "maruti suzuki":           ("MARUTI", "NSE", "IN", None),
    "bajaj auto":              ("BAJAJ-AUTO", "NSE", "IN", None),
    "bajaj finserv":           ("BAJAJFINSV", "NSE", "IN", None),
    "hdfc bank":               ("HDFCBANK", "NSE", "IN", None),
    "icici bank":              ("ICICIBANK", "NSE", "IN", None),
    "axis bank":               ("AXISBANK", "NSE", "IN", None),
    "kotak mahindra bank":     ("KOTAKBANK", "NSE", "IN", None),
    "state bank of india":     ("SBIN", "NSE", "IN", None),
    "indusind bank":           ("INDUSINDBK", "NSE", "IN", None),
    "yes bank":                ("YESBANK", "NSE", "IN", None),
    "idfc first bank":         ("IDFCFIRSTB", "NSE", "IN", None),
    "bharti airtel":           ("BHARTIARTL", "NSE", "IN", None),
    "jio platforms":           ("RELIANCE", "NSE", "IN", "reliance industries"),
    "adani enterprises":       ("ADANIENT", "NSE", "IN", None),
    "adani ports":             ("ADANIPORTS", "NSE", "IN", None),
    "asian paints":            ("ASIANPAINT", "NSE", "IN", None),
    "hindustan unilever":      ("HINDUNILVR", "NSE", "IN", None),
    "itc":                     ("ITC", "NSE", "IN", None),
    "nestle india":            ("NESTLEIND", "NSE", "IN", None),
    "sun pharmaceutical":      ("SUNPHARMA", "NSE", "IN", None),
    "dr reddys laboratories":  ("DRREDDY", "NSE", "IN", None),
    "cipla":                   ("CIPLA", "NSE", "IN", None),
    "divis laboratories":      ("DIVISLAB", "NSE", "IN", None),
    "biocon":                  ("BIOCON", "NSE", "IN", None),
    "larsen & toubro infotech": ("LTM", "NSE", "IN", None),
    # Zomato Ltd renamed Eternal Ltd in 2025; NSE symbol ZOMATO -> ETERNAL. Blinkit is wholly owned.
    "zomato":                  ("ETERNAL", "NSE", "IN", None),
    "blinkit":                 ("ETERNAL", "NSE", "IN", "zomato"),
    "swiggy":                  ("SWIGGY", "NSE", "IN", None),
    "paytm":                   ("PAYTM", "NSE", "IN", None),
    "policybazaar":            ("POLICYBZR", "NSE", "IN", None),
    "nykaa":                   ("NYKAA", "NSE", "IN", None),
    "zerodha":                 (None, "PRIVATE", "IN", None),
    "groww":                   (None, "PRIVATE", "IN", None),
    "razorpay":                (None, "PRIVATE", "IN", None),
    "phonepe":                 (None, "PRIVATE", "IN", None),
    "flipkart":                (None, "PRIVATE", "IN", "walmart"),
    "walmart":                 ("WMT", "NYSE", "US", None),
    "meesho":                  ("MEESHO", "NSE", "IN", None),   # listed on NSE/BSE in Dec 2025
    "dream11":                 (None, "PRIVATE", "IN", None),
    "hindustan aeronautics ltd": ("HAL", "NSE", "IN", "hindustan aeronautics"),

    # --- Quant / HFT: the buyers' own talent market -------------------------------------
    # An Indian quant shop's most immediate question is who else is bidding for the same
    # engineers in Bengaluru, Mumbai and Gurugram. Almost all of these are private, so
    # ticker is None - that is an identification, not a gap.
    "jane street":             (None, "PRIVATE", "US", None),
    "optiver":                 (None, "PRIVATE", "NL", None),
    "imc trading":             (None, "PRIVATE", "NL", None),
    "jump trading":            (None, "PRIVATE", "US", None),
    "tower research capital":  (None, "PRIVATE", "US", None),
    "worldquant":              (None, "PRIVATE", "US", None),
    "quadeye securities":      (None, "PRIVATE", "IN", None),
    "graviton research capital": (None, "PRIVATE", "IN", None),
    "alphagrep securities":    (None, "PRIVATE", "IN", None),
    "de shaw":                 (None, "PRIVATE", "US", None),
    "squarepoint capital":     (None, "PRIVATE", "GB", None),
    "millennium management":   (None, "PRIVATE", "US", None),
    "citadel securities":      (None, "PRIVATE", "US", None),
    "citadel":                 (None, "PRIVATE", "US", None),
    "hudson river trading":    (None, "PRIVATE", "US", None),
    "qube research & technologies": (None, "PRIVATE", "GB", None),
    "dolat capital":           (None, "PRIVATE", "IN", None),
    "irage capital":           (None, "PRIVATE", "IN", None),
    "mastercard":              ("MA", "NYSE", "US", None),
    "dbs bank":                ("D05", "SGX", "SG", None),
    "kyndryl":                 ("KD", "NYSE", "US", None),
    "cigna":                   ("CI", "NYSE", "US", None),
    "valeo":                   ("FR", "EPA", "FR", None),
    # NTT Data (9613) was taken private by its parent NTT (tender offer closed 2025-06-19,
    # delisted from TSE Prime 2025-09-26). Its hiring now belongs to NTT, Inc. (9432).
    "ntt":                     ("9432", "TSE", "JP", None),
    "ntt data":                ("9432", "TSE", "JP", "ntt"),
}

# Variant -> canonical. Only strings a person has confirmed; never generated.
ALIASES: dict[str, str] = {
    "nvidia ai": "nvidia",
    "amd": "advanced micro devices",
    "aws": "amazon web services",
    "alphabet inc": "alphabet",
    "google deepmind": "alphabet",
    "deepmind": "alphabet",
    "harman": "harman international",
    "harman international industries": "harman international",
    "bosch global software technologies": "bosch global software",
    "rbei": "bosch global software",
    "tcs": "tata consultancy services",
    "hcl technologies": "hcltech",
    "ongc": "oil and natural gas",
    "iocl": "indian oil",
    "hal": "hindustan aeronautics",
    "bel": "bharat electronics",
    "hpe": "hewlett packard enterprise",
    "hewlett packard": "hewlett packard enterprise",
    "ge": "ge aerospace",            # bare "GE" is the aerospace issuer post-split
    "general electric": "ge aerospace",
    "jpmc": "jpmorgan chase",
    "jpmorgan": "jpmorgan chase",
    "jpmorganchase": "jpmorgan chase",
    "jp morgan chase": "jpmorgan chase",
    "j p morgan": "jpmorgan chase",
    "jpm": "jpmorgan chase",
    "micron technology": "micron",
    "cadence": "cadence design systems",
    "arm holdings": "arm",
    "meta platforms": "meta",
    "palo alto": "palo alto networks",
    "kla tencor": "kla",
    "imc": "imc trading",
    "worldquant llc": "worldquant",
    "tower research capital india": "tower research capital",
    "tower research capital india private limited": "tower research capital",
    "d e shaw": "de shaw",
    "the d e shaw": "de shaw",
    "qube research and technologies": "qube research & technologies",
    "irage": "irage capital",
    "larsen and toubro": "l&t",
    "mahindra and mahindra": "mahindra & mahindra",
    "dr reddys": "dr reddys laboratories",
    "the cigna": "cigna",
    "cigna healthcare": "cigna",
    "dbs": "dbs bank",
    "jio": "jio platforms",
    "infosys limited": "infosys",
    "lti": "ltimindtree",
    "ltm limited": "ltimindtree",
    "eternal": "zomato",
    "tml commercial vehicles": "tata motors commercial vehicles",
    "larsen & toubro infotech ": "ltimindtree",
    "dhl": "deutsche post dhl",
    "northrop": "northrop grumman",
    "rbc": "royal bank of canada",
    "citi": "citigroup",
    "citigroup inc": "citigroup",
    "jll": "jones lang lasalle",
    "bae": "bae systems",
    "gpc": "genuine parts",
    "gdit": "general dynamics",
    "general dynamics information technology": "general dynamics",
    "h&m group": "h&m",
    "samsung": "samsung electronics",
    "trane technologies": "trane",
    "kion group": "kion",
    "magna": "magna international",
    "accenture services": "accenture",
    "accenture in": "accenture",
    "taiwan semiconductor manufacturing": "tsmc",
}


# ---------------------------------------------------------------------------
# Index-constituent registry (data/listed_issuers.json)
#
# The hand-written registry above covered 148 tickers. The file adds the issuers of the
# S&P 500/400/600, Nifty 500, FTSE 350, STOXX 600, TSX, ASX 200, Hang Seng, KOSPI 200 and
# the main European indices that the corpus actually contains. It is built the same way
# a person would build it: an exact normalised-name match, or a curated identification,
# REVIEWED against the employer's own careers board, with the ticker read from that day's
# index or exchange listing data rather than from memory (Marsh McLennan is MRSH now, not
# MMC). The rejected matches are the point of the review: "Tata" normalises onto Tata
# Technologies, "Air India" and "Air Canada" both normalise to "air", careers.sig.com is
# Susquehanna rather than SIG Group, and "Brunswick Group" is a PR firm. Entries written
# above win over the file.
# ---------------------------------------------------------------------------
_LISTED_FILE = Path(os.environ.get("LISTED_ISSUERS_FILE") or Path(__file__).parent / "data" / "listed_issuers.json")


def exact_key(name: str) -> str:
    """Lowercase, punctuation-free form of a full legal name, with no region or suffix
    stripping. Exact-only registry rows (a separately listed subsidiary whose normalised name
    is the parent's, 'Siemens Limited' vs 'Siemens') resolve only through this."""
    return re.sub(r"[^a-z0-9&]+", " ", (name or "").lower().replace("&amp;", "&")).strip()


# exact_key(legal-name form) -> canonical, from the "exact" lists in listed_issuers.json.
EXACT: dict[str, str] = {}


def _load_listed() -> int:
    try:
        doc = json.loads(_LISTED_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    added = 0
    for r in doc.get("issuers", []):
        canon = r["canonical"]
        if canon in ENTITIES:
            continue
        ENTITIES[canon] = (r.get("ticker"), r.get("exchange") or "", r.get("country") or "",
                           r.get("parent"))
        added += 1
        for x in r.get("exact", []):
            EXACT.setdefault(x, canon)
        for a in r.get("aliases", []):
            ALIASES.setdefault(normalize(a), canon)
    for a, canon in (doc.get("aliases") or {}).items():
        ALIASES.setdefault(normalize(a), canon)
    REJECTED.update(normalize(s) for s in (doc.get("rejected") or {}))
    QUARANTINE.update(doc.get("quarantine") or {})
    for r in doc.get("issuers", []):
        if r.get("ticker"):
            tags = _index_tags(r)
            if tags:
                _TAG_ROWS.append((r["ticker"], r.get("exchange"), tags, str(r.get("source") or "")))
    return added


# Normalised names a reviewer looked at and refused to identify ("tata", "compass",
# "air"). resolve() leaves them unresolved even if a later row shares the key.
REJECTED: set[str] = set()

# Indian-exchange tickers whose employer mapping is switched off until a board verified for
# the issuer backs it ({"IOC": reason}, from listed_issuers.json "quarantine"; the rule and
# the audit are in docs/india-listed-coverage.md). The name resolves to nothing, not to a guess.
QUARANTINE: dict[str, str] = {}

# Index membership as the registry's source line states it ("S&P 500, 2026-10-14"), one row per
# listing. A symbol directory or an exchange's full list is a source, not an index.
_TAG_ROWS: list[tuple] = []
_NOT_AN_INDEX = re.compile(r"symbol directory|US listing|main board|Emerge|all listed", re.I)


def _index_tags(r: dict) -> list[dict]:
    m = re.match(r"^(?:NSE )?(.+), (\d{4}-\d{2}-\d{2})$", str(r.get("source") or ""))
    if not m:
        return []
    names = r.get("indices") or m.group(1).split(", ")
    return [{"index": n, "as_of": m.group(2)} for n in names if not _NOT_AN_INDEX.search(n)]


LISTED_LOADED = _load_listed()


# ---------------------------------------------------------------------------
# Symbols: one string per listing, unique across exchanges
#
# A local ticker is not an identity. HAL is Halliburton on the NYSE and Hindustan
# Aeronautics on the NSE; BA is Boeing and BAE Systems; SAN is Santander in Madrid and
# Sanofi in Paris; DG, MC, AI, FR, TOM collide the same way. company_entities.ticker is
# the key every ticker view groups on (intel's T:XYZ, Movers by ticker, sector baskets),
# so two issuers under one string would add one company's hiring to another's position.
#
# The convention is Yahoo's, because it is the one quants already type: US and NSE
# listings are bare (the two markets the buyers trade, and market-os's own format), every
# other exchange carries its suffix (BARC.L, SIE.DE, AIR.PA, 0700.HK, 005930.KS). Where a
# US and an NSE symbol coincide, the NSE issuer keeps the bare symbol and the US one is
# written SYMBOL.US; tests/test_entities_symbols.py fails on any collision.
# ---------------------------------------------------------------------------
_BARE_EXCHANGES = {"NASDAQ", "NYSE", "NYSE American", "NYSE Arca", "Cboe BZX", "NSE"}
_SUFFIX = {"LSE": "L", "XETRA": "DE", "EPA": "PA", "AMS": "AS", "SIX": "SW", "STO": "ST",
           "BME": "MC", "BIT": "MI", "CPH": "CO", "HEL": "HE", "OSL": "OL", "EBR": "BR",
           "VIE": "VI", "ELI": "LS", "WSE": "WA", "ISE": "IR", "TSX": "TO", "TSE": "T",
           "KRX": "KS", "SGX": "SI", "HKEX": "HK", "ASX": "AX"}
_US_EXCHANGES = _BARE_EXCHANGES - {"NSE"}


def symbol(ticker: Optional[str], exchange: Optional[str]) -> Optional[str]:
    """The unique symbol for a listing (see above), or None for an unlisted issuer."""
    if not ticker:
        return None
    if exchange in _BARE_EXCHANGES:
        if exchange in _US_EXCHANGES and ticker in _NSE_BARE:
            return f"{ticker}.US"
        return ticker
    suffix = _SUFFIX.get(exchange or "")
    return f"{ticker}.{suffix}" if suffix else ticker


_NSE_BARE = {t for t, ex, _c, _p in ENTITIES.values() if ex == "NSE" and t}
SYMBOLS = {symbol(t, ex) for t, ex, _c, _p in ENTITIES.values() if t}
# {unique symbol: [{"index", "as_of", "source"}]}. Keyed on the listing, never on the letters before
# the suffix: RACE.MI is Ferrari and RACE is Race Eco Chain on the NSE.
INDEX_TAGS: dict[str, list] = {}
for _t, _ex, _tags, _src in _TAG_ROWS:
    _have = INDEX_TAGS.setdefault(symbol(_t, _ex), [])          # one listing can have two registry rows
    _have.extend({**x, "source": _src} for x in _tags if x["index"] not in [h["index"] for h in _have])
INDICES: dict[str, list] = {s: [x["index"] for x in tags] for s, tags in INDEX_TAGS.items()}


def resolve_symbol(text: str) -> Optional[str]:
    """What a person typed ('sie', 'SIE.DE', 'hal') -> a known symbol, or None.

    Exact symbols first; a bare local ticker is accepted only when exactly one listing has
    it, so 'SAN' (Madrid and Paris) stays ambiguous instead of picking one."""
    t = (text or "").strip().upper()
    if not t:
        return None
    if t in SYMBOLS:
        return t
    hits = [s for s in SYMBOLS if s.rsplit(".", 1)[0] == t]
    return hits[0] if len(hits) == 1 else None


def _quarantined(row) -> bool:
    return row[1] in ("NSE", "BSE") and row[0] in QUARANTINE


def resolve(name: str) -> dict:
    """Resolve a raw company string to an issuer.

    Returns canonical/ticker/exchange/country/parent/business_unit/method. `method` is
    part of the answer: a consumer must be able to tell a curated identification from a
    string we merely tidied up, because only the first can be traded on.
    """
    raw = (name or "").strip()
    if not raw:
        return {"raw": raw, "canonical": "", "ticker": None, "method": "empty",
                "business_unit": "", "exchange": None, "country": None, "parent": None}

    unit = business_unit(raw)
    norm = normalize(raw)
    exact = EXACT.get(exact_key(raw))
    if exact in ENTITIES and _quarantined(ENTITIES[exact]):
        exact = None
    if exact in ENTITIES:           # a full legal name beats a rejected or shared normalised key
        ticker, exchange, country, parent = ENTITIES[exact]
        return {"raw": raw, "canonical": exact, "ticker": symbol(ticker, exchange),
                "local_ticker": ticker, "exchange": exchange, "country": country,
                "parent": parent, "business_unit": unit, "method": "exact"}
    canonical = ALIASES.get(norm, norm)

    if canonical in ENTITIES and norm not in REJECTED and not _quarantined(ENTITIES[canonical]):
        ticker, exchange, country, parent = ENTITIES[canonical]
        return {"raw": raw, "canonical": canonical, "ticker": symbol(ticker, exchange),
                "local_ticker": ticker,
                "exchange": exchange, "country": country, "parent": parent,
                "business_unit": unit,
                "method": "alias" if norm in ALIASES else "registry"}

    # Normalised but unknown. Deliberately NOT guessed: an unresolved company is a
    # measurable coverage gap, a wrongly-resolved one is an unauditable number.
    return {"raw": raw, "canonical": canonical, "ticker": None, "exchange": None,
            "country": None, "parent": None, "business_unit": unit,
            "method": "normalized_only"}


def rollup_key(name: str) -> str:
    """What to group by for a portfolio view: the ticker if we have one, else the
    canonical string. Never the raw string, which fragments an issuer across variants."""
    r = resolve(name)
    return r["ticker"] or r["canonical"] or (name or "").strip().lower()


CANONICAL_DISPLAY: dict[str, str] = {
    "tata consultancy services": "Tata Consultancy Services",
    "jpmorgan chase": "JPMorgan Chase",
    "bank of america": "Bank of America",
    "goldman sachs": "Goldman Sachs",
    "morgan stanley": "Morgan Stanley",
    "amazon web services": "Amazon Web Services",
    "hewlett packard enterprise": "Hewlett Packard Enterprise",
    "hindustan aeronautics": "Hindustan Aeronautics",
    "bharat electronics": "Bharat Electronics",
    "bharat heavy electricals": "Bharat Heavy Electricals",
    "steel authority of india": "Steel Authority of India",
    "oil and natural gas": "Oil and Natural Gas",
    "indian oil": "Indian Oil",
    "l&t": "L&T",
    "hcltech": "HCLTech",
    "infosys": "Infosys",
    "wipro": "Wipro",
    "accenture": "Accenture",
    "microsoft": "Microsoft",
    "google": "Google",
    "meta": "Meta",
    "apple": "Apple",
    "nvidia": "NVIDIA",
    "intel": "Intel",
    "advanced micro devices": "AMD",
    "cisco": "Cisco",
    "oracle": "Oracle",
    "salesforce": "Salesforce",
    "ibm": "IBM",
    "sap": "SAP",
    "netflix": "Netflix",
    "qualcomm": "Qualcomm",
    "broadcom": "Broadcom",
    "micron": "Micron",
    "texas instruments": "Texas Instruments",
    "analog devices": "Analog Devices",
    "marvell": "Marvell",
    "nxp semiconductors": "NXP Semiconductors",
    "infineon": "Infineon",
    "arm": "Arm",
    "cadence design systems": "Cadence Design Systems",
    "synopsys": "Synopsys",
    "applied materials": "Applied Materials",
    "kla": "KLA",
    "asml": "ASML",
    "tsmc": "TSMC",
    "snowflake": "Snowflake",
}


def canonical_display_name(name: str) -> str:
    """Return the human-facing canonical display name for an entity or raw company string.
    Maps acronyms and raw variants ('tcs', 'jpmc', 'jpmorganchase') to their canonical
    proper-case display name ('Tata Consultancy Services', 'JPMorgan Chase').
    """
    raw = (name or "").strip()
    if not raw:
        return ""
    res = resolve(raw)
    canon = (res.get("canonical") or "").strip()
    if canon in CANONICAL_DISPLAY:
        return CANONICAL_DISPLAY[canon]
    if raw.lower() == canon:
        return raw
    return canon.title() if canon else raw


SCHEMA_SQL = """
-- Resolution cached per raw string, so the mapping is inspectable and correctable in
-- place rather than living only in code. `method` travels with the row: a consumer must
-- be able to tell a curated identification from a string we merely tidied.
CREATE TABLE IF NOT EXISTS company_entities (
    raw_company   TEXT PRIMARY KEY,
    canonical     TEXT NOT NULL,
    ticker        TEXT,
    exchange      TEXT,
    country       TEXT,
    parent        TEXT,
    business_unit TEXT,
    method        TEXT NOT NULL,
    postings      INTEGER DEFAULT 0,
    reviewed_by   TEXT,          -- set when a human confirms or corrects a row
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_company_entities_ticker ON company_entities (ticker)
    WHERE ticker IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_company_entities_canonical ON company_entities (canonical);
-- Sector/industry (#78). sector_source says where it came from: GICS, ICB, NSE or index
-- (a constituent list), parent:<scheme> (a listed parent's), inferred:name or
-- inferred:roles (a rule, never presented as a classification). NULL = unclassified.
ALTER TABLE company_entities ADD COLUMN IF NOT EXISTS sector TEXT;
ALTER TABLE company_entities ADD COLUMN IF NOT EXISTS industry TEXT;
ALTER TABLE company_entities ADD COLUMN IF NOT EXISTS sector_source TEXT;
CREATE INDEX IF NOT EXISTS idx_company_entities_sector ON company_entities (sector)
    WHERE sector IS NOT NULL;
-- Firm size for listed issuers (data/issuer_size.json, built by
-- scripts/audits/ticker_registry/build_size.py): market cap in USD and its band, employees
-- and their band, founding year, and the date the source was read. NULL for unlisted.
ALTER TABLE company_entities ADD COLUMN IF NOT EXISTS market_cap_usd BIGINT;
ALTER TABLE company_entities ADD COLUMN IF NOT EXISTS cap_band TEXT;
ALTER TABLE company_entities ADD COLUMN IF NOT EXISTS employees INTEGER;
ALTER TABLE company_entities ADD COLUMN IF NOT EXISTS employee_band TEXT;
ALTER TABLE company_entities ADD COLUMN IF NOT EXISTS founded_year INTEGER;
ALTER TABLE company_entities ADD COLUMN IF NOT EXISTS size_as_of DATE;
CREATE INDEX IF NOT EXISTS idx_company_entities_cap_band ON company_entities (cap_band)
    WHERE cap_band IS NOT NULL;
-- Funding stage for unlisted employers (data/startup_funding.json, built by
-- scripts/audits/ticker_registry/build_funding.py from a vendor export; funding_source
-- names the vendor). NULL for listed issuers and for employers the vendor row was not
-- verified against.
ALTER TABLE company_entities ADD COLUMN IF NOT EXISTS funding_stage TEXT;
ALTER TABLE company_entities ADD COLUMN IF NOT EXISTS funding_last_round TEXT;
ALTER TABLE company_entities ADD COLUMN IF NOT EXISTS funding_last_round_on DATE;
ALTER TABLE company_entities ADD COLUMN IF NOT EXISTS funding_total_usd BIGINT;
ALTER TABLE company_entities ADD COLUMN IF NOT EXISTS funding_source TEXT;
ALTER TABLE company_entities ADD COLUMN IF NOT EXISTS funding_as_of DATE;

-- What we believed about an employer, and since when. company_entities holds today's answer
-- only, so a dataset built from it put today's ticker into past days. Rows are appended when an
-- answer changes and never updated: `knowledge_ts` is when we first believed it, and it holds
-- until the employer's next row (`valid_to` in company_entity_history).
CREATE TABLE IF NOT EXISTS company_entity_versions (
    raw_company   TEXT NOT NULL,
    knowledge_ts  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    canonical TEXT, ticker TEXT, exchange TEXT, country TEXT, parent TEXT, business_unit TEXT,
    method TEXT, sector TEXT, industry TEXT, sector_source TEXT, market_cap_usd BIGINT,
    cap_band TEXT, employees INTEGER, employee_band TEXT, founded_year INTEGER, size_as_of DATE,
    funding_stage TEXT, funding_last_round TEXT, funding_last_round_on DATE,
    funding_total_usd BIGINT, funding_source TEXT, funding_as_of DATE, reviewed BOOLEAN,
    PRIMARY KEY (raw_company, knowledge_ts)
);
CREATE OR REPLACE VIEW company_entity_history AS
SELECT (knowledge_ts AT TIME ZONE 'UTC')::date AS valid_from,
       (LEAD(knowledge_ts) OVER (PARTITION BY raw_company ORDER BY knowledge_ts) AT TIME ZONE 'UTC')::date AS valid_to,
       v.*          -- last: a replaced view may only gain columns at the end
FROM company_entity_versions v;
"""

VERSIONED = ("canonical", "ticker", "exchange", "country", "parent", "business_unit", "method", "sector",
             "industry", "sector_source", "market_cap_usd", "cap_band", "employees", "employee_band",
             "founded_year", "size_as_of", "funding_stage", "funding_last_round", "funding_last_round_on",
             "funding_total_usd", "funding_source", "funding_as_of", "reviewed")


def record_versions(conn) -> int:
    """Append a row for every employer whose answer differs from the last one stored."""
    now = [f"e.{c}" if c != "reviewed" else "(e.reviewed_by IS NOT NULL)" for c in VERSIONED]
    with conn.cursor() as cur:
        cur.execute(f"""
            INSERT INTO company_entity_versions (raw_company, {", ".join(VERSIONED)})
            SELECT e.raw_company, {", ".join(now)}
            FROM company_entities e
            LEFT JOIN (SELECT DISTINCT ON (raw_company) * FROM company_entity_versions
                       ORDER BY raw_company, knowledge_ts DESC) v USING (raw_company)
            WHERE v.raw_company IS NULL
               OR ({", ".join(now)}) IS DISTINCT FROM ({", ".join("v." + c for c in VERSIONED)})""")
        return cur.rowcount


# ---------------------------------------------------------------------------
# Sectors. Sourced first (scraper/data/issuer_sectors.json, built from index constituent
# pages by scripts/audits/ticker_registry/build_sectors.py), then a listed parent's, then
# two conservative inference rules. An inferred sector is labelled as such everywhere it
# is shown; a consumer filtering on "sourced only" drops every inferred:* row.
# ---------------------------------------------------------------------------
_SECTORS_FILE = Path(__file__).parent / "data" / "issuer_sectors.json"


def _load_sectors() -> dict:
    try:
        return json.loads(_SECTORS_FILE.read_text(encoding="utf-8")).get("issuers", {})
    except (OSError, ValueError):
        return {}


SECTORS: dict = _load_sectors()


def _load_size() -> dict:
    try:
        return json.loads((Path(__file__).parent / "data" / "issuer_size.json")
                          .read_text(encoding="utf-8")).get("issuers", {})
    except (OSError, ValueError):
        return {}


# {symbol: {market_cap_usd, cap_band, employees, employee_band, founded_year, ...}}
SIZE: dict = _load_size()
CAP_BANDS = ("mega", "large", "mid", "small", "micro", "nano")
def _load_funding() -> tuple:
    try:
        doc = json.loads((Path(__file__).parent / "data" / "startup_funding.json")
                         .read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}, None, None
    return doc.get("companies", {}), doc.get("source"), doc.get("as_of")


# {employer name, lower-cased exactly as the board writes it: {funding_stage, ...}}. Keyed
# by the raw name, not normalize(): a generic name must not lend funding to a namesake.
FUNDING, FUNDING_SOURCE, FUNDING_AS_OF = _load_funding()
FUNDING_STAGES = ("Seed", "Early-stage venture", "Late-stage venture", "Private equity")
EMPLOYEE_BANDS = ("10,001+", "5,001-10,000", "1,001-5,000", "501-1,000", "201-500", "51-200",
                  "11-50", "1-10")

# Name rules: a word in the employer's own name that names its line of business. Only
# words that are rarely used for anything else. "health" alone is NOT here (Health Catalyst
# is software); neither is "energy" or "consulting".
_NAME_RULES = [
    (re.compile(r"\b(bank|bancorp|banco|banque|bankshares)\b", re.I), "Financials", "Banks"),
    (re.compile(r"\b(insurance|assurance|reinsurance)\b", re.I), "Financials", "Insurance"),
    (re.compile(r"\b(hospitals?|clinics?|medical cent(er|re)s?|health ?systems?|healthcare)\b", re.I),
     "Health Care", "Health Care Providers & Services"),
    (re.compile(r"\b(pharma|pharmaceuticals?|therapeutics|biotech|biosciences?|biologics|biopharma)\b", re.I),
     "Health Care", "Pharmaceuticals, Biotechnology & Life Sciences"),
    (re.compile(r"\b(universit(y|ies)|college|school district|academy)\b", re.I),
     "Education & Research", "Education"),
    (re.compile(r"\b(hotels?|resorts?|hospitality)\b", re.I),
     "Consumer Discretionary", "Hotels, Restaurants & Leisure"),
    (re.compile(r"\b(airlines?|airways)\b", re.I), "Industrials", "Passenger Airlines"),
    # Not a bare "LLP": in India it is the default legal form for any small business (events,
    # gadget repair, IT services); on prod 260 of 312 name-inferred Industrials were that.
    # "& Co LLP" / "& Associates LLP" is the accounting and law partnership pattern.
    (re.compile(r"\b(law firm|law offices?|attorneys|solicitors|advocates|legal)\b"
                r"|&\s*(co\b\.?|associates\b).*\bLLP$", re.I),
     "Industrials", "Professional Services"),
    (re.compile(r"\b(government|ministry|county of|city of|state of|department of|federal)\b", re.I),
     "Government & Public Sector", "Government"),
]
# Role rule: most of what an employer posts sits in one domain that implies an industry.
_ROLE_RULES = {"life_sciences": ("Health Care", "Pharmaceuticals, Biotechnology & Life Sciences"),
               "law_policy": ("Industrials", "Professional Services")}
ROLE_RULE_SHARE, ROLE_RULE_MIN = 0.7, 20


def sector_for(r: dict, raw: str = "", domain_mix: Optional[dict] = None) -> tuple:
    """(sector, industry, sector_source) for a resolve() result, or (None, None, None)."""
    if r.get("ticker") and r["ticker"] in SECTORS:
        x = SECTORS[r["ticker"]]
        return x["sector"], x.get("industry"), x.get("scheme")
    parent = r.get("parent")
    if parent and parent in ENTITIES and ENTITIES[parent][0]:
        sym = symbol(ENTITIES[parent][0], ENTITIES[parent][1])
        if sym in SECTORS:
            x = SECTORS[sym]
            return x["sector"], x.get("industry"), "parent:" + str(x.get("scheme"))
    name = raw or r.get("canonical") or ""
    for rx, sector, industry in _NAME_RULES:
        if rx.search(name):
            return sector, industry, "inferred:name"
    if domain_mix:
        total = sum(domain_mix.values())
        if total >= ROLE_RULE_MIN:
            dom, n = max(domain_mix.items(), key=lambda kv: kv[1])
            if dom in _ROLE_RULES and n >= ROLE_RULE_SHARE * total:
                return (*_ROLE_RULES[dom], "inferred:roles")
    return None, None, None



def refresh(conn, limit: int = 0) -> dict:
    """Resolve every distinct company in the corpus into company_entities.

    A human correction (reviewed_by set) is never overwritten by the automatic pass -
    curation has to survive the next run or nobody will invest the effort.
    """
    with conn.cursor() as cur:
        cur.execute("""
            SELECT company, COUNT(*) FROM jobs
            WHERE is_active AND company IS NOT NULL AND company <> ''
            GROUP BY company ORDER BY COUNT(*) DESC
        """ + (" LIMIT %s" % int(limit) if limit else "") + ";")
        rows = cur.fetchall()
        if not limit:
            # Companies with no live postings today still have company_daily history that
            # every series reads. Skipping them left 41 rows on the old ticker format
            # (ASML beside ASML.AS) after the symbol change, so re-resolve them too.
            live = [c for c, _ in rows]
            cur.execute("SELECT raw_company, 0 FROM company_entities "
                        "WHERE NOT (raw_company = ANY(%s));", (live,))
            rows += cur.fetchall()

        cur.execute("""
            SELECT company, industry_domain, COUNT(*) FROM jobs
            WHERE is_active AND company IS NOT NULL GROUP BY 1, 2;""")
        mix: dict = {}
        for co, dom, n in cur.fetchall():
            mix.setdefault(co, {})[dom or "unspecified"] = n
        stats = {"seen": len(rows), "with_ticker": 0, "normalized_only": 0, "with_sector": 0,
                 "with_size": 0, "with_funding": 0}
        for company, postings in rows:
            r = resolve(company)
            sector, industry, sector_source = sector_for(r, company, mix.get(company))
            if sector:
                stats["with_sector"] += 1
            z = SIZE.get(r["ticker"] or "", {})
            if z:
                stats["with_size"] += 1
            f = {} if r["ticker"] else FUNDING.get(company.strip().lower(), {})
            if f:
                stats["with_funding"] += 1
            if r["ticker"]:
                stats["with_ticker"] += 1
            if r["method"] == "normalized_only":
                stats["normalized_only"] += 1
            cur.execute("""
                INSERT INTO company_entities (raw_company, canonical, ticker, exchange,
                    country, parent, business_unit, method, postings, sector, industry,
                    sector_source, market_cap_usd, cap_band, employees, employee_band,
                    founded_year, size_as_of, funding_stage, funding_last_round,
                    funding_last_round_on, funding_total_usd, funding_source, funding_as_of,
                    updated_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                        %s,%s,%s,%s,%s,%s, NOW())
                ON CONFLICT (raw_company) DO UPDATE SET
                    canonical = CASE WHEN company_entities.reviewed_by IS NULL
                                     THEN EXCLUDED.canonical ELSE company_entities.canonical END,
                    ticker    = CASE WHEN company_entities.reviewed_by IS NULL
                                     THEN EXCLUDED.ticker ELSE company_entities.ticker END,
                    exchange  = CASE WHEN company_entities.reviewed_by IS NULL
                                     THEN EXCLUDED.exchange ELSE company_entities.exchange END,
                    method    = CASE WHEN company_entities.reviewed_by IS NULL
                                     THEN EXCLUDED.method ELSE company_entities.method END,
                    -- Without these a company that became resolved kept the NULL country
                    -- and parent of its first, unresolved pass, so P:<parent> missed it.
                    country   = CASE WHEN company_entities.reviewed_by IS NULL
                                     THEN EXCLUDED.country ELSE company_entities.country END,
                    parent    = CASE WHEN company_entities.reviewed_by IS NULL
                                     THEN EXCLUDED.parent ELSE company_entities.parent END,
                    business_unit = EXCLUDED.business_unit,
                    postings  = EXCLUDED.postings,
                    -- A reviewer's sector survives; otherwise it follows the sources. An
                    -- inferred one always follows them (reviewed_by can be a ticker review).
                    sector    = CASE WHEN company_entities.reviewed_by IS NULL
                                     OR company_entities.sector IS NULL
                                     OR company_entities.sector_source LIKE 'inferred:%%'
                                     THEN EXCLUDED.sector ELSE company_entities.sector END,
                    industry  = CASE WHEN company_entities.reviewed_by IS NULL
                                     OR company_entities.sector IS NULL
                                     OR company_entities.sector_source LIKE 'inferred:%%'
                                     THEN EXCLUDED.industry ELSE company_entities.industry END,
                    sector_source = CASE WHEN company_entities.reviewed_by IS NULL
                                     OR company_entities.sector IS NULL
                                     OR company_entities.sector_source LIKE 'inferred:%%'
                                     THEN EXCLUDED.sector_source ELSE company_entities.sector_source END,
                    -- Size always follows the source file: it is a market reading, not a
                    -- judgement a reviewer makes.
                    market_cap_usd = EXCLUDED.market_cap_usd, cap_band = EXCLUDED.cap_band,
                    employees = EXCLUDED.employees, employee_band = EXCLUDED.employee_band,
                    founded_year = EXCLUDED.founded_year, size_as_of = EXCLUDED.size_as_of,
                    funding_stage = EXCLUDED.funding_stage,
                    funding_last_round = EXCLUDED.funding_last_round,
                    funding_last_round_on = EXCLUDED.funding_last_round_on,
                    funding_total_usd = EXCLUDED.funding_total_usd,
                    funding_source = EXCLUDED.funding_source, funding_as_of = EXCLUDED.funding_as_of,
                    updated_at = NOW();
            """, (company, r["canonical"], r["ticker"], r["exchange"], r["country"],
                  r["parent"], r["business_unit"], r["method"], postings, sector, industry,
                  sector_source, z.get("market_cap_usd"), z.get("cap_band"), z.get("employees"),
                  z.get("employee_band"), z.get("founded_year"), z.get("market_cap_as_of"),
                  f.get("funding_stage"), f.get("last_round"), f.get("last_round_on"),
                  f.get("funding_total_usd"), FUNDING_SOURCE if f else None,
                  FUNDING_AS_OF if f else None))
    stats["changed"] = record_versions(conn)
    conn.commit()
    return stats

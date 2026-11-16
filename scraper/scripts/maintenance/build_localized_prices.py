"""Build scraper/localized_prices.json: one price per country, in that country's currency.

Every country Dodo sells to gets its own currency and a PPP-adjusted price:

  * the price is set by the World Bank income group of the country:
      low income            INR 199 / 799 per month, converted at the live rate
      lower middle income   USD 6 / 25
      upper middle income   USD 12 / 50
      high income           USD 19 / 79
  * the USD target is converted into the country's currency at a live rate
    (open.er-api.com), then rounded to three significant figures, so 199 INR stays 199 INR;
  * the currency is the country's legal tender (CLDR, via Babel), restricted to the
    currencies Dodo accepts. A country with no such currency is listed under "skipped" and
    falls back to the USD base price.

Usage (network required; Babel is needed for currency data only at build time):

    python scripts/maintenance/build_localized_prices.py --countries countries.json

`countries.json` is Dodo's GET /checkout/supported_countries response (a list of ISO codes).
The output is committed. dodo_payments.py reads it and never calls these services at runtime.
"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..")); from crawl_policy import BOT_UA  # noqa: E402,E401
import argparse
import datetime
import json
import math
import os
import re
import ssl
import sys
import urllib.request

from babel.numbers import get_currency_precision, get_territory_currencies  # build-time only

HERE = os.path.dirname(os.path.abspath(__file__))
SCRAPER_DIR = os.path.abspath(os.path.join(HERE, "..", ".."))
OUT = os.path.join(SCRAPER_DIR, "localized_prices.json")

# Dodo's Currency type (dodopayments SDK 2.53.0, types/shared). Anything outside it cannot be
# charged, so it cannot be a localized currency.
DODO_CURRENCIES = set("""AED ALL AMD ANG AOA ARS AUD AWG AZN BAM BBD BDT BGN BHD BIF BMD BND BOB BRL BSD
BWP BYN BZD CAD CHF CLP CNY COP CRC CUP CVE CZK DJF DKK DOP DZD EGP ETB EUR FJD FKP GBP GEL GHS GIP GMD
GNF GTQ GYD HKD HNL HRK HTG HUF IDR ILS INR IQD JMD JOD JPY KES KGS KHR KMF KRW KWD KYD KZT LAK LBP LKR
LRD LSL LYD MAD MDL MGA MKD MMK MNT MOP MRU MUR MVR MWK MXN MYR MZN NAD NGN NIO NOK NPR NZD OMR PAB PEN
PGK PHP PKR PLN PYG QAR RON RSD RUB RWF SAR SBD SCR SEK SGD SHP SLE SLL SOS SRD SSP STN SVC SZL THB TND
TOP TRY TTD TWD TZS UAH UGX USD UYU UZS VES VND VUV WST XAF XCD XOF XPF YER ZAR ZMW""".split())

# USD targets per month for (pro, ultimate), by World Bank income group. Low income is not a
# number here: it is INR 199 / 799 converted at the live rate, as the product asks.
USD_TARGETS = {
    "LMC": (6.0, 25.0),    # lower middle income
    "UMC": (12.0, 50.0),   # upper middle income
    "HIC": (19.0, 79.0),   # high income
}
LOW_INR = (199.0, 799.0)
TIER_NAME = {"LIC": "low", "LMC": "lower_middle", "UMC": "upper_middle", "HIC": "high"}

# The low tier is the product's developing-economy list, which the codebase has carried since
# the first pricing (dodo_payments.py LOW_BAND_COUNTRIES). The World Bank puts India in
# "lower middle income", but the product sells India at INR 199 / 799, so the list wins.
LOW_TIER_COUNTRIES = {
    "IN", "PK", "BD", "LK", "NP", "ID", "PH", "VN", "TH", "MY", "MM", "KH",
    "BR", "AR", "CO", "PE", "CL", "MX", "EC", "BO", "PY", "UY", "VE",
    "NG", "KE", "GH", "ZA", "EG", "MA", "TZ", "UG", "ET", "DZ", "TN",
    "TR", "UA", "RS", "RO", "BG", "GE", "AM", "AZ", "KZ", "UZ", "MD",
    "MN", "IQ", "JO", "LB", "IR", "BY", "AL", "MK", "BA",
}
# Currencies Dodo accepts in its SDK but refuses for localized prices (UNSUPPORTED_CURRENCY,
# seen on every product, 2026-10-06). These countries are left out and billed at the USD base.
DODO_REJECTED_LOCALIZED = set("AG AO AR BB BG CO CV DM DZ GD GH GI JM KE KG KH KN KY LA LB LC MD MN MR MZ NI PA PK SL SR ST TT UG UZ VC".split())
# Not in the World Bank's country list, and a high-income economy in every other source.
INCOME_OVERRIDES = {"TW": "HIC"}

UA = BOT_UA


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60, context=ssl.create_default_context()) as r:
        return json.loads(r.read().decode("utf-8"))


def sig3(x: float) -> float:
    """Round to three significant figures: 199.4 -> 199, 304123 -> 304000, 0.0183 -> 0.0183."""
    if x <= 0:
        raise ValueError("price must be positive")
    return round(x, 2 - int(math.floor(math.log10(x))))


def currency_for(cc: str):
    """The first legal tender of the country that Dodo can charge in."""
    for code in get_territory_currencies(cc, tender=True):
        if code in DODO_CURRENCIES:
            return code
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--countries", required=True, help="JSON list of ISO codes from Dodo")
    ap.add_argument("--out", default=OUT)
    args = ap.parse_args(argv)

    with open(args.countries, encoding="utf-8") as f:
        dodo_countries = sorted({c.upper() for c in json.load(f)})

    fx_doc = _get("https://open.er-api.com/v6/latest/USD")
    if fx_doc.get("result") != "success":
        raise SystemExit("FX rates unavailable")
    rates = fx_doc["rates"]
    fx_date = fx_doc.get("time_last_update_utc", "")

    wb = _get("https://api.worldbank.org/v2/country?format=json&per_page=400")[1]
    income = {c["iso2Code"]: c["incomeLevel"]["id"] for c in wb if c.get("incomeLevel")}

    inr_per_usd = rates["INR"]
    countries, skipped = {}, {}
    for cc in dodo_countries:
        if not re.fullmatch(r"[A-Z]{2}", cc):
            continue
        cur = currency_for(cc)
        if cc in DODO_REJECTED_LOCALIZED:
            skipped[cc] = "Dodo rejects this currency for localized prices; billed at the USD base"
            continue
        if cur is None or cur not in rates:
            skipped[cc] = "no Dodo-supported local currency with a live rate"
            continue
        inc = "LIC" if cc in LOW_TIER_COUNTRIES else INCOME_OVERRIDES.get(cc, income.get(cc))
        if inc is None:
            skipped[cc] = "no World Bank income group"
            continue
        if inc == "LIC":
            usd_pro, usd_ult = LOW_INR[0] / inr_per_usd, LOW_INR[1] / inr_per_usd
        else:
            usd_pro, usd_ult = USD_TARGETS[inc]
        rate = rates[cur]
        precision = get_currency_precision(cur)
        pro_major = sig3(usd_pro * rate)
        ult_major = sig3(usd_ult * rate)
        countries[cc] = {
            "currency": cur,
            "tier": TIER_NAME[inc],
            "precision": precision,
            "pro": int(round(pro_major * 10 ** precision)),
            "ultimate": int(round(ult_major * 10 ** precision)),
        }

    doc = {
        "generated": datetime.date.today().isoformat(),
        "fx_source": "open.er-api.com",
        "fx_time": fx_date,
        "income_source": "World Bank incomeLevel",
        "usd_targets_per_month": {"low": "INR 199/799 at the live rate", **{TIER_NAME[k]: list(v) for k, v in USD_TARGETS.items()}},
        "countries": dict(sorted(countries.items())),
        "skipped": dict(sorted(skipped.items())),
    }
    with open(args.out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
        f.write("\n")
    print(f"{len(countries)} countries priced, {len(skipped)} skipped -> {args.out}")
    for cc, why in skipped.items():
        print(f"  skipped {cc}: {why}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

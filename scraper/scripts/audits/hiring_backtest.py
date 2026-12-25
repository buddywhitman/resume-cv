"""Every price test we run on the hiring signals, against market-os prices. Read-only on prices.

    docker exec -i job-scraper-dashboard python - < scripts/audits/hiring_backtest.py
    ... python - --no-ledger < ...     # look without recording

Joins marketos.features family `employed_hiring` (signals, with the time each row was computed) to
family `ohlcv` and runs market_export.price_tests: entry after the signal was known, weekly dates
that do not overlap, back-filled rows left out, one correction across every signal, horizon and
event type, and the smallest effect the sample could have found. Each run is recorded in
`research_ledger` (kind `price_test`) with its hypotheses and stop date, nulls included, and the
output lists the runs so far: a run nobody mentions is how a null becomes a finding.
"""
import hashlib
import json
import os
import sys
from collections import defaultdict

import psycopg2

import market_export as M
import research_ledger

SIGNALS = ("chg_7d_pct", "chg_28d_pct")
HORIZONS = (1, 5, 10)
# Written down before the data can answer them. Runs before the stop are interim looks.
HYPOTHESES = [
    "H1: names whose advertised roles grew more in 7 days return more over the next 1, 5 and 10 sessions.",
    "H2: the same for the 28-day change.",
    "H3: after a 7-day rise (fall) of 20% or more, a name's return beats (lags) the median of the other priced names.",
]
STOP = "2027-09-30, or 52 independent weekly dates, whichever comes first"


def load(cur) -> tuple[dict, dict, list, dict]:
    cur.execute("SELECT symbol, (asof_ts AT TIME ZONE 'UTC')::date, knowledge_ts, features FROM marketos.features "
                "WHERE family = 'employed_hiring' AND symbol NOT LIKE '\\_%%' ORDER BY asof_ts")
    signals, events, last, old_rule = {k: [] for k in SIGNALS}, [], {}, 0
    for sym, d, known, f in cur.fetchall():
        old_rule += "change_rule" not in f
        for k in SIGNALS:
            if f.get(k) is not None:
                signals[k].append({"symbol": sym, "asof": d, "known": known, "value": float(f[k]),
                                   "backfilled": bool(f.get("backfilled"))})
        v = f.get("chg_7d_pct")
        kind = None if v is None else "rise_20" if v >= 20 else "fall_20" if v <= -20 else None
        if kind and ((sym, kind) not in last or (d - last[(sym, kind)]).days >= 14):
            events.append({"symbol": sym, "asof": d, "known": known, "type": kind, "backfilled": bool(f.get("backfilled"))})
            last[(sym, kind)] = d
    names = sorted({r["symbol"] for rows in signals.values() for r in rows})
    cur.execute("SELECT symbol, asof_ts::date, (features->>'open')::float, (features->>'close')::float, "
                "(features->>'volume')::float FROM marketos.features WHERE family = 'ohlcv' AND symbol = ANY(%s)", (names,))
    raw = defaultdict(dict)
    for sym, d, o, c, v in cur.fetchall():
        raw[sym][d] = (o, c, v)
    return signals, raw, events, {"old_rule_rows": old_rule}


def main() -> None:
    db = os.getenv("DATABASE_URL")
    c = psycopg2.connect(M.marketos_url(db, os.getenv("MARKETOS_DATABASE_URL")), options="-c default_transaction_read_only=on")
    signals, raw, events, extra = load(c.cursor())
    c.close()
    bars, dropped = {}, {}
    for sym, series in raw.items():
        bars[sym], dropped[sym] = M.clean_bars(series)
    jobs = psycopg2.connect(db)
    with jobs.cursor() as cur:
        cur.execute("SELECT upper(ticker), MIN(country) FROM company_entities WHERE ticker IS NOT NULL GROUP BY 1")
        listed = {M.to_market_symbol(t): ("IN" if str(co).upper() in ("IN", "INDIA") else "US") for t, co in cur.fetchall()}
    out = M.price_tests(signals, bars, events, HORIZONS, min_names=4, markets=listed)
    out.update({"hypotheses": HYPOTHESES, "stop": STOP, "priced_symbols": len(bars), "events_total": len(events),
                "price_rows_dropped": dropped, **extra,
                # research_ledger's own hash covers tagging and ranking, not the test itself.
                "method_code": hashlib.sha1(open(M.__file__, "rb").read()).hexdigest()[:12]})
    if "--no-ledger" not in sys.argv:
        research_ledger.append("price_test", out, conn=jobs)
    with jobs.cursor() as cur:
        cur.execute("SELECT at::date, payload->'payload'->>'n_tests', payload->'payload'->>'effects' FROM research_ledger "
                    "WHERE kind = 'price_test' ORDER BY at")
        out["runs"] = [{"date": str(d), "tests": n, "effects": e} for d, n, e in cur.fetchall()]
    jobs.close()
    print(json.dumps(out, indent=1, default=str))


if __name__ in ("__main__", "<stdin>"):
    main()

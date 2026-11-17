"""Hiring-signal sanity backtest against market-os prices (read-only unless --write).

Joins marketos.features family `employed_hiring` (signal) with family `ohlcv` (closes) and
reports the top-third minus bottom-third forward-return spread per horizon. The panel is
weeks old and prices cover about twenty names, so this is a pipeline and ranking check,
never evidence of alpha. Run inside job-scraper-dashboard:

    docker exec -i job-scraper-dashboard python - < scripts/audits/hiring_backtest.py
    ... python - --write < ...     # also record in marketos.backtest_results
"""
import json
import os
import sys
from collections import defaultdict

import psycopg2

import market_export as M

SIGNALS = ("chg_7d_pct", "chg_28d_pct")
HORIZONS = (1, 5, 10)


def main() -> None:
    dsn = M.marketos_url(os.getenv("DATABASE_URL"), os.getenv("MARKETOS_DATABASE_URL"))
    c = psycopg2.connect(dsn, options="-c default_transaction_read_only=on")
    cur = c.cursor()
    cur.execute("SELECT symbol, asof_ts::date, features FROM marketos.features "
                "WHERE family = 'employed_hiring'")
    sig = {k: defaultdict(dict) for k in SIGNALS}
    n_rows = 0
    for sym, d, f in cur.fetchall():
        n_rows += 1
        for k in SIGNALS:
            if f.get(k) is not None and not f.get("coverage_step_today"):
                sig[k][d][sym] = float(f[k])
    cur.execute("SELECT symbol, asof_ts::date, features->>'close', features->>'volume' "
                "FROM marketos.features "
                "WHERE family = 'ohlcv' AND symbol = ANY(%s)",
                (sorted({s for k in SIGNALS for d in sig[k] for s in sig[k][d]}),))
    raw = defaultdict(dict)
    for sym, d, px, vol in cur.fetchall():
        if px is not None:
            raw[sym][d] = (float(px), float(vol) if vol is not None else None)
    closes, dropped = {}, {}
    for sym, series in raw.items():
        closes[sym], dropped[sym] = M.clean_closes(series)
    out = {"signal_rows": n_rows, "priced_symbols": len(closes), "price_rows_dropped": dropped,
           "results": []}
    for k in SIGNALS:
        for h in HORIZONS:
            r = M.forward_spread(sig[k], closes, horizon=h, min_names=4)
            r["signal"] = k
            out["results"].append(r)
    print(json.dumps(out, indent=1, default=str))
    if "--write" in sys.argv:
        w = psycopg2.connect(dsn)
        with w, w.cursor() as wc:
            for r in out["results"]:
                if r["mean_spread_pct"] is None:
                    continue
                wc.execute("INSERT INTO marketos.backtest_results "
                           "(strategy_name, params, expectancy) VALUES (%s, %s::jsonb, %s)",
                           (f"employed_hiring_{r['signal']}_h{r['horizon']}", json.dumps(r),
                            r["mean_spread_pct"]))
        w.close()


main()

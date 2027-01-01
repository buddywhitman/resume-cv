"""The public-markets Evidence page: how, when and how completely the data was collected.

    build(conn, ...)          read quality by day, our own changes by date, coverage of each index, the datasets
                              with the day their first row was known, every price test we ran (nulls included)
                              and what we say about conduct
    check(conn, names)        a verdict for each line of a pasted universe
    provenance()              statements about conduct. Each one is printed from a setting the code uses, or has a
                              test that fails when it stops being true, and names it. tests/test_market_evidence.py
                              refuses a statement with neither.
"""
from __future__ import annotations

import datetime as _dt
import importlib
import re
from typing import Optional

import hiring_signals as hs
import intel
from market_panel import panel_health

E = intel.E
MAX_CHECK = 1000
READ_MEMORY_DAYS = 45       # an employer with no read at all for this long has no board we can speak for

# ------------------------------------------------------------------------------- what we say about conduct
OWNER = "Guaq AI, support@guaqai.me"
REVIEWED = "2026-12-31"     # the day each statement was last read against the code behind it
# (id, text with {value}, setting the code uses or None, how to print it, the test that fails when it stops being true)
STATEMENTS = (
    ("identity", "We read careers pages under our own name, {value}, never as a browser.", "crawl_policy.BOT_UA", str,
     "tests.test_crawl_policy.Conduct.test_no_browser_spoofing_ua_in_ingestion_code"),
    ("robots", "A host's robots.txt is checked before a page is requested, and a path it forbids is not requested. The only hosts read "
     "without that check are documented APIs: {value}.", "crawl_policy.ROBOTS_ALLOWLIST", lambda v: ", ".join(sorted(v)),
     "tests.test_crawl_policy.Robots.test_httpx_hook_raises_before_sending"),
    ("pace", "A crawl delay a host asks for is kept, up to {value} seconds.", "crawl_policy.MAX_CRAWL_DELAY", lambda v: f"{v:g}",
     "tests.test_crawl_policy.Robots.test_crawl_delay_spaces_requests"),
    ("load", "One reader has at most {value} requests open to one host at a time.", "crawl_policy.HOST_CONCURRENCY", str,
     "tests.test_crawl_policy.Robots.test_host_concurrency_cap"),
    ("whole", "A board counts as read completely only when at least {value} of the postings its own system reports were fetched.",
     "market_panel.WHOLE_BOARD", lambda v: f"{v:.0%}", "tests.test_read_ledger.Ledger.test_a_capped_or_short_read_is_partial_whatever_the_reader_said"),
    ("final", "The file of a finished day is never rewritten. A correction is a second file with its reason.", None, None,
     "tests.test_dataset_vintages.TestMappingAndFiles.test_a_correction_is_a_second_file"),
    ("mapping", "A past day keeps the company-to-ticker mapping we held on that day.", None, None,
     "tests.test_dataset_vintages.TestMappingAndFiles.test_a_day_built_late_uses_the_mapping_of_that_day"),
    ("stated", "Visa sponsorship is only what a posting states. A posting that refuses it is never counted as offering it.", None, None,
     "tests.test_visa_detection.Refusals.test_refusals_are_false"),
    ("unusual", "A week is called unusual only after every listed name was tested together, at a false discovery rate of {value}.",
     "hiring_signals.Q_FLAG", lambda v: f"{v:.0%}", "tests.test_one_change.OneChange.test_an_unusual_week_reaches_the_screener_and_the_mail"),
    ("prices", "A price test enters after the number was known, leaves out rows computed later for earlier days, and is recorded whether or "
     "not it found anything.", None, None, "tests.test_market_export.TestPriceTests.test_backfilled_rows_are_left_out_and_counted"),
)


def provenance() -> dict:
    out = []
    for sid, text, setting, show, test in STATEMENTS:
        value = None
        if setting:
            mod, name = setting.rsplit(".", 1)
            value = show(getattr(importlib.import_module(mod), name))
        out.append({"id": sid, "text": text.format(value=value), "setting": setting, "value": value, "test": test})
    return {"owner": OWNER, "reviewed": REVIEWED, "statements": out}


# ------------------------------------------------------------------------------- the page
def _days(conn, days: int) -> list:
    out = []
    for r in panel_health(conn, days):
        s = r.get("read_states") or {}
        n = sum(int(v or 0) for v in s.values())
        out.append({"date": str(r["snapshot_date"])[:10], "employers": n or r["companies_observed"], "read": r["companies_observed"],
                    "complete": s.get("complete") if s else None, "partial": s.get("partial", 0) if s else None,
                    "failed": s.get("failed", 0) if s else None, "not_read": s.get("not_read", 0) if s else None,
                    "complete_share": round(s.get("complete", 0) / n, 4) if n else None,
                    "boards": r["targets_total"], "boards_tried": r["targets_attempted"], "boards_ok": r["targets_ok"], "open_roles": r["jobs_active"]})
    return out


def _datasets() -> list:
    import datasets
    cat = datasets.read_catalog().get("datasets", {})
    return [{"name": n, "kind": kind, "description": d, "built": n in cat,
             **{k: (cat.get(n) or {}).get(k) for k in ("first_date", "last_date", "first_knowledge_date", "rows")},
             "corrections": len((cat.get(n) or {}).get("revisions") or [])} for n, (kind, _b, d) in datasets.DATASETS.items()]


def price_tests(conn) -> dict:
    """Every recorded run of scripts/audits/hiring_backtest.py, and the whole of the newest one."""
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass('research_ledger')")
        rows = []
        if cur.fetchone()[0]:
            cur.execute("SELECT at::date, payload -> 'payload' FROM research_ledger WHERE kind = 'price_test' ORDER BY at")
            rows = [(d, p or {}) for d, p in cur.fetchall()]
    last = rows[-1][1] if rows else {}
    keep = ("signal", "horizon", "effect", "lo", "hi", "p", "q", "dates", "names", "detectable", "type", "verdict")
    return {"runs": [{"date": d.isoformat(), "tests": p.get("n_tests"), "effects": p.get("effects"), "left_out": p.get("backfilled_rows_left_out")}
                     for d, p in reversed(rows)],
            "latest": [{k: t.get(k) for k in keep if k in t} for t in last.get("tests") or []],
            "hypotheses": last.get("hypotheses") or [], "stop": last.get("stop"), "method": last.get("method")}


def build(conn, days=30, history_days: Optional[int] = None, mkt=None) -> dict:
    try:
        days = max(7, min(int(days or 30), history_days or intel.MAX_DAYS, intel.MAX_DAYS))
    except (TypeError, ValueError):
        raise ValueError("days must be a number.") from None
    day = intel.latest_day(conn)
    return {"as_of": day.isoformat() if day else None, "days": days, "read": _days(conn, days),
            "changes": [{"date": d.isoformat(), "kind": k, "affects": a, "what": w} for d, k, a, w in reversed(intel.change_log(conn, mkt))],
            "indices": intel.index_coverage(conn) if day else [], "datasets": _datasets(), "price_tests": price_tests(conn), "provenance": provenance()}


# ------------------------------------------------------------------------------- a pasted universe
VERDICTS = {"complete": "Read completely", "partial": "Partly read", "no_board": "No board", "not_listed": "Not listed", "ambiguous": "Ambiguous"}
_EXCHANGE = {E.symbol(t, ex): ex for t, ex, _c, _p in E.ENTITIES.values() if t}
_LOCAL: dict = {}
for _s in E.SYMBOLS:
    _LOCAL.setdefault(_s.rsplit(".", 1)[0], []).append(_s)
_DESK = re.compile(r"^(?P<sym>[A-Z0-9&./-]+)\s+(?P<ex>US|UN|UW|UQ|UR|IN|IS|IB)(?:\s+EQUITY)?$")     # NVDA US Equity, INFY IN


def _symbol(text: str) -> tuple[Optional[str], list]:
    """(the listing a line names, or None; the listings it could be when that is more than one)."""
    t = re.sub(r"\s+", " ", text.strip().upper())
    t = t[2:] if t.startswith("T:") else t
    market = None
    if m := re.match(r"^(NSE|BSE|NASDAQ|NYSE|NYSEARCA|AMEX):\s*(.+)$", t):
        market, t = ("IN" if m[1] in ("NSE", "BSE") else "US"), m[2]
    elif m := _DESK.match(t):
        market, t = ("IN" if m["ex"] in ("IN", "IS", "IB") else "US"), m["sym"]
    elif t.endswith((".NS", ".BO")):
        market, t = "IN", t[:-3]
    t = t.replace("/", ".")
    hits = [s for s in _LOCAL.get(t, []) if market is None or (_EXCHANGE[s] == "NSE") == (market == "IN") and (market == "IN" or _EXCHANGE[s] in E._US_EXCHANGES)]
    if market:
        exact = t in E.SYMBOLS and ((_EXCHANGE[t] == "NSE") if market == "IN" else _EXCHANGE[t] in E._US_EXCHANGES)
        return (t if exact else hits[0] if len(hits) == 1 else None), []
    if t in E.SYMBOLS:
        # US and NSE listings are both written bare. Where the letters are one of each, a pasted line does not say which.
        return (None, [t, t + ".US"]) if t + ".US" in E.SYMBOLS else (t, [])
    return (hits[0], []) if len(hits) == 1 else (None, sorted(hits))


def check(conn, names: list) -> dict:
    """One verdict per line: read completely, partly read, no board, not listed, ambiguous."""
    lines = list(dict.fromkeys(n.strip() for n in names if n.strip()))
    if not lines:
        raise ValueError("Give at least one ticker or name.")
    if len(lines) > MAX_CHECK:
        raise ValueError(f"A check covers {MAX_CHECK} lines at most.")
    u = intel.universe(conn)
    day = u["day"]
    if not day:
        raise LookupError("No measured day yet.")
    out, want, plain = [], set(), []
    for text in lines:
        sym, many = _symbol(text[2:] if text[:2].upper() == "C:" else text)
        if sym is None and not many:
            sym = E.resolve(text[2:] if text[:2].upper() == "C:" else text)["ticker"]
        row = {"input": text, "key": "T:" + sym if sym else None, "ticker": sym, "verdict": None, "detail": None}
        if many:
            row.update(verdict="ambiguous", detail="could be " + " or ".join(f"{s} ({_EXCHANGE[s]})" for s in many))
        elif sym:
            want.update(u["groups"].get(sym, []))
        else:
            plain.append(text)
        out.append(row)
    with conn.cursor() as cur:
        cur.execute("SELECT upper(ticker), MIN(canonical) FROM company_entities WHERE ticker IS NOT NULL GROUP BY 1")
        named = dict(cur.fetchall())
        cur.execute("SELECT DISTINCT ON (lower(raw_company)) lower(raw_company), raw_company FROM company_entities WHERE lower(raw_company) = ANY(%s) ORDER BY 1, postings DESC NULLS LAST",
                    ([p.lower() for p in plain],))
        unlisted = dict(cur.fetchall())
        cur.execute("SELECT company, MAX(snapshot_date) FILTER (WHERE observed AND " + intel.WHOLE_READ + "), "
                    "       (ARRAY_AGG(open_roles ORDER BY snapshot_date DESC) FILTER (WHERE observed))[1] "
                    "FROM company_daily WHERE company = ANY(%s) AND snapshot_date > %s::date - %s AND (observed OR read_state = 'partial') GROUP BY 1",
                    (sorted(want | set(unlisted.values())), day, READ_MEMORY_DAYS))
        reads = {co: (last, int(n or 0)) for co, last, n in cur.fetchall()}
    floor = day - _dt.timedelta(days=hs.TOL_DAYS)
    for r in out:
        if r["verdict"]:
            continue
        cos = u["groups"].get(r["ticker"], []) if r["ticker"] else []
        known = [c for c in cos if c in reads]
        r["name"] = named.get(r["ticker"])
        r["roles"] = sum(reads[c][1] for c in known) if known else None
        if not r["ticker"]:
            co = unlisted.get(r["input"].lower())
            r.update(verdict="not_listed", name=co, key=co, roles=reads[co][1] if co in reads else None,
                     detail="an employer in the index that is not a listed name" if co else "no listing we know has this symbol or name")
        elif not known:
            r.update(verdict="no_board", detail="no careers board is mapped to it" if not cos else f"its boards have not been read for {READ_MEMORY_DAYS} days")
        else:
            whole = [c for c in known if reads[c][0] and reads[c][0] >= floor]
            ok = len(whole) == len(known)
            r.update(verdict="complete" if ok else "partial", detail=None if ok else f"{len(whole)} of {len(known)} employers behind it were read completely")
    counts = {v: sum(r["verdict"] == v for r in out) for v in VERDICTS}
    return {"as_of": day.isoformat(), "names": len(out), "counts": counts, "rows": out, "verdicts": VERDICTS,
            "note": (f"Read completely means every employer behind the name was read to the end on {day.isoformat()} or up to {hs.TOL_DAYS} days before. "
                     "A bare symbol that is both a US and an Indian listing is ambiguous: write NVDA US or INFY IN.")}

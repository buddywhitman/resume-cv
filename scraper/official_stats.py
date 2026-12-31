"""Official vacancy figures, kept beside ours and never mixed with them (docs/b2b-personas.md, "Official figures").

A statistical office counts vacancies by asking a sample of employers, including those with no careers page.
We count what employers advertise on their own careers pages. The two are shown side by side, each on its own
axis: no ratio, no combined index.

    python official_stats.py                         # read the sources, report what would change
    python official_stats.py --apply                 # weekly, from ops/edge-node/bin/maintenance.sh
    python official_stats.py --file figures.csv --apply   # figures read by a person (a source that refuses robots)

Rules:
- A figure is stored as published. A revised one is a new row: the earlier one stays, with the day we read it.
- A source that does not answer changes nothing. The last figure stays, with the day it was last checked.
- robots.txt is read first and we say who we are. EPFO and DPIIT (India) refuse automated requests, so they
  are not here; `--file` is the only way in for them.
- The US state series (JOLTS) ended in December 2025, so a US state has no current official figure.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import logging
import os
import re
import sys
import urllib.request
import zipfile

import crawl_policy

log = logging.getLogger("official_stats")
YEARS = 3                 # how far back a page shows, and so how far back we store
TIMEOUT = 60
MAX_BYTES = 60_000_000    # a source that sends more than this has changed
COLS = ("source", "series", "region", "period", "value", "rse", "flag", "unit", "url")

# What a reader needs to judge a figure: who says so, what it counts, how it differs from ours, the credit its licence asks for.
SOURCES = {
    "bls_jolts": {
        "name": "US Bureau of Labor Statistics, JOLTS", "every": "month", "adjusted": True,
        "counts": "Job openings on the last business day of the month, estimated from a survey of employers of every size. Government jobs included.",
        "credit": "Source: US Bureau of Labor Statistics, Job Openings and Labor Turnover Survey."},
    "statcan_jvws": {
        "name": "Statistics Canada, Table 14-10-0432-01", "every": "month", "adjusted": True,
        "counts": "Jobs vacant on the first day of the month or falling vacant during it, estimated from a survey of employers of every size.",
        "credit": 'Source: Statistics Canada, Table 14-10-0432-01, {period}. Reproduced and distributed on an "as is" basis with the permission of Statistics Canada.'},
    "eurostat_jvs": {
        "name": "Eurostat, jvs_q_r21", "every": "quarter", "adjusted": False,
        "counts": "Job vacancies in industry, construction and services, estimated by the national statistics office. Farming is left out, and some countries leave out small employers.",
        "credit": "Source: Eurostat, dataset jvs_q_r21, CC BY 4.0."},
}
BLS_FILE = "https://download.bls.gov/pub/time.series/jt/jt.data.2.JobOpenings"
BLS_PAGE = "https://www.bls.gov/jlt/"
BLS_NATION = "JTS000000000000000JOL"
STATCAN_FILE = "https://www150.statcan.gc.ca/n1/tbl/csv/14100432-eng.zip"
STATCAN_PAGE = "https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=1410043201"
EUROSTAT_API = ("https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/jvs_q_r21?format=JSON&lang=EN"
                "&freq=Q&nace_r2_1=B-T&sizeclas=TOTAL&s_adj=NSA&indic_em=JOBVAC&sinceTimePeriod={year}-Q1")
EUROSTAT_PAGE = "https://ec.europa.eu/eurostat/databrowser/view/jvs_q_r21/default/table?lang=en"
EUROSTAT_SCOPE = {"EL": "gr", "UK": "uk"}       # the rest are our two-letter codes in capitals


def _read(url: str) -> bytes:
    crawl_policy.check_sync(url)
    req = urllib.request.Request(url, headers={"User-Agent": crawl_policy.BOT_UA})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        body = r.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        raise ValueError(f"{url}: more than {MAX_BYTES} bytes")
    return body


def _row(source, series, region, period, value, flag, url, rse=None, unit="vacancies"):
    return dict(zip(COLS, (source, series, region, period, value, rse, flag, unit, url)))


# ---- one parser per source: bytes in, rows out, no network -------------------------------------------------
def parse_bls(body: bytes, since: int) -> list:
    out = []
    for line in body.decode("latin-1").splitlines():
        p = [x.strip() for x in line.split("\t")]
        # M13 is the year's average.
        if len(p) < 4 or p[0] != BLS_NATION or not re.fullmatch(r"M(0[1-9]|1[0-2])", p[2]) or int(p[1]) < since:
            continue
        flag = "provisional" if "P" in (p[4] if len(p) > 4 else "") else None
        out.append(_row("bls_jolts", BLS_NATION, "country:us", f"{p[1]}-{p[2][1:]}", float(p[3]) * 1000, flag, BLS_PAGE))   # published in thousands
    return out


def parse_statcan(body: bytes, since: int) -> list:
    z = zipfile.ZipFile(io.BytesIO(body))
    name = next(n for n in z.namelist() if n.endswith(".csv") and "MetaData" not in n)
    out = []
    for r in csv.DictReader(io.StringIO(z.read(name).decode("utf-8-sig"))):
        if r["GEO"] != "Canada" or r["Statistics"].strip().lower() != "job vacancies" or int(r["REF_DATE"][:4]) < since or not r["VALUE"].strip():
            continue
        if r["UOM"] != "Number" or r["SCALAR_FACTOR"].strip() != "units":
            raise ValueError(f"unit changed: {r['UOM']} {r['SCALAR_FACTOR']}")
        out.append(_row("statcan_jvws", r["VECTOR"], "country:ca", r["REF_DATE"][:7], float(r["VALUE"]),
                        "use with caution" if r["STATUS"].strip() == "E" else None, STATCAN_PAGE))
    return out


def parse_eurostat(body: bytes, since: int) -> list:
    d = json.loads(body)
    ids, size = d["id"], d["size"]
    if any(n != 1 for i, n in zip(ids, size) if i not in ("geo", "time")) or ids[-2:] != ["geo", "time"]:
        raise ValueError(f"unexpected shape: {dict(zip(ids, size))}")
    times, geos = d["dimension"]["time"]["category"]["index"], d["dimension"]["geo"]["category"]["index"]
    words = {"p": "provisional", "e": "estimated", "u": "low reliability", "b": "break in series", "d": "definition differs"}
    out = []
    for g, gi in geos.items():
        if not re.fullmatch(r"[A-Z]{2}", g):          # EU27_2020, EA20: not places in our index
            continue
        for t, ti in times.items():
            k = str(gi * len(times) + ti)
            v = d["value"].get(k)
            if v is None or int(t[:4]) < since:
                continue
            flag = ", ".join(words[c] for c in (d.get("status") or {}).get(k, "") if c in words) or None
            out.append(_row("eurostat_jvs", "JOBVAC.B-T.NSA", "country:" + EUROSTAT_SCOPE.get(g, g.lower()), t, float(v), flag, EUROSTAT_PAGE))
    return out


READERS = {
    "bls_jolts": (lambda y: BLS_FILE, parse_bls),
    "statcan_jvws": (lambda y: STATCAN_FILE, parse_statcan),
    "eurostat_jvs": (lambda y: EUROSTAT_API.format(year=y), parse_eurostat),
}


def parse_file(text: str) -> list:
    """Figures a person read from a publication: a CSV with COLS as its header (`rse` and `flag` may be empty)."""
    out = []
    for n, r in enumerate(csv.DictReader(io.StringIO(text)), 2):
        missing = [c for c in COLS if c not in ("rse", "flag") and not (r.get(c) or "").strip()]
        if missing:
            raise ValueError(f"line {n}: no {', '.join(missing)}")
        if not re.fullmatch(r"\d{4}(-(0[1-9]|1[0-2])|-Q[1-4])?", r["period"].strip()) or ":" not in r["region"] or not r["url"].startswith("https://"):
            raise ValueError(f"line {n}: period like 2026-10, 2026-Q3 or 2026; region like state:in-ka; an https url")
        if r["source"].strip().startswith("plfs") and not (r.get("rse") or "").strip():
            raise ValueError(f"line {n}: a survey (PLFS) figure needs its relative standard error")
        row = {c: (r.get(c) or "").strip() or None for c in COLS}
        out.append(dict(row, value=float(row["value"]), rse=float(row["rse"]) if row["rse"] else None))
    return out


# ---- storing ----------------------------------------------------------------------------------------------
LATEST = """SELECT DISTINCT ON (source, series, region, period) source, series, region, period, value, rse, flag, unit, url, retrieved_at, checked_at
            FROM official_stats {where} ORDER BY source, series, region, period, retrieved_at DESC"""


def store(conn, rows: list) -> dict:
    """Add new figures and revisions; mark the unchanged ones as checked now. One transaction."""
    n = {"new": 0, "revised": 0, "unchanged": 0}
    if not rows:
        return n
    with conn.cursor() as cur:
        cur.execute(LATEST.format(where="WHERE source = ANY(%s)"), ([*{r["source"] for r in rows}],))
        have = {r[:4]: r[4:7] for r in cur.fetchall()}
        same = []
        for r in rows:
            key = tuple(r[c] for c in COLS[:4])
            old = have.get(key)
            if old == (r["value"], r["rse"], r["flag"]):
                same.append(key)
                continue
            n["revised" if old else "new"] += 1
            cur.execute(f"INSERT INTO official_stats ({', '.join(COLS)}) VALUES ({', '.join(['%s'] * len(COLS))})", [r[c] for c in COLS])
            have[key] = (r["value"], r["rse"], r["flag"])
        if same:
            cur.execute("""UPDATE official_stats o SET checked_at = clock_timestamp()
                           FROM unnest(%s::text[], %s::text[], %s::text[], %s::text[]) AS k(source, series, region, period)
                           WHERE (o.source, o.series, o.region, o.period) = (k.source, k.series, k.region, k.period)
                             AND o.retrieved_at = (SELECT MAX(x.retrieved_at) FROM official_stats x
                                 WHERE (x.source, x.series, x.region, x.period) = (o.source, o.series, o.region, o.period))""",
                        [list(c) for c in zip(*same)])
        n["unchanged"] = len(same)
    conn.commit()
    return n


# ---- reading ----------------------------------------------------------------------------------------------
def for_regions(conn, regions: list, countries) -> dict | None:
    """What an office publishes for a region: {level, at_this_level, figures: [...]}, or None with no country.
    A state or city with nothing of its own gets its country's figures, marked as such."""
    own = [f"{k}:{v}" for k, v in regions]
    wide = [f"country:{c}" for c in sorted(countries)]
    if not wide:
        return None
    with conn.cursor() as cur:
        cur.execute(LATEST.format(where="WHERE region = ANY(%s)"), (own + wide,))
        rows = cur.fetchall()
        cur.execute("SELECT source, series, region, period, value, retrieved_at FROM official_stats WHERE region = ANY(%s) ORDER BY retrieved_at", (own + wide,))
        every = cur.fetchall()
    here = {r[2] for r in rows} & set(own)
    use = here or {r[2] for r in rows}
    first = {}
    for s, se, rg, p, v, at in every:
        first.setdefault((s, se, rg, p), (v, at))
    figures = []
    for s, se, rg in sorted({r[:3] for r in rows if r[2] in use}):
        pts = sorted((r for r in rows if r[:3] == (s, se, rg)), key=lambda r: r[3])
        last, src = pts[-1], SOURCES.get(s, {})
        was, at = first[last[:4]]
        figures.append({
            "source": s, "name": src.get("name", s), "series": se, "region": rg, "unit": last[7], "period": last[3], "value": last[4],
            "rse": last[5], "flag": last[6], "url": last[8], "retrieved_at": last[9].date().isoformat(), "checked_at": last[10].date().isoformat(),
            "earlier": {"value": was, "retrieved_at": at.date().isoformat()} if was != last[4] else None,
            "every": src.get("every"), "seasonally_adjusted": src.get("adjusted"), "counts": src.get("counts"),
            "credit": src.get("credit", "Source: " + s + ".").replace("{period}", last[3]),
            "points": [{"period": r[3], "value": r[4]} for r in pts]})
    return {"at_this_level": bool(here) if own else False, "figures": figures}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--source", choices=sorted(READERS), action="append")
    ap.add_argument("--file", help="a CSV of figures read by a person")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    since, got, failed = dt.date.today().year - YEARS, {}, []
    if a.file:
        with open(a.file, encoding="utf-8-sig") as f:
            got["file"] = parse_file(f.read())
    else:
        for name in a.source or READERS:
            url, parse = READERS[name]
            try:
                got[name] = parse(_read(url(since)), since)
                if not got[name]:
                    raise ValueError("no figures in the answer")
            except Exception as e:                       # one office's bad day is not the others'
                got.pop(name, None)
                failed.append(name)
                log.error("%s: not read (%s: %s); the figures we have stay", name, type(e).__name__, e)
    conn = None
    if a.apply:
        import psycopg2
        conn = psycopg2.connect(os.environ["DATABASE_URL"])
    for name, rows in got.items():
        newest = max((r["period"] for r in rows), default="-")
        log.info("%s: %d figures, newest %s, %d places%s", name, len(rows), newest, len({r["region"] for r in rows}),
                 " " + json.dumps(store(conn, rows)) if conn else " (nothing written)")
    if conn:
        conn.close()
    return 1 if failed else 0            # what was read is stored; the job still says one office did not answer


if __name__ == "__main__":
    sys.exit(main())

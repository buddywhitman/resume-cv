"""The Employed Hiring Index: a public, daily-refreshed market page at /index.

Built from the same company_daily panel and intel.py functions the B2B portal uses, so a
number here is never different from the one a customer sees. Everything is same-store (only
employers read on both dates), says "advertised roles" and never "layoffs" or "predicts",
and carries its method. Commentary is deterministic text over the numbers, no LLM.

The snapshot is built off the request path (get_snapshot, stale-while-refresh) and the page
renders from it, so a crawler never waits on an aggregation.
"""
from __future__ import annotations

import html
import json
import logging
import os
import threading
import time

import index_chart
import intel
import job_hubs
from vendors import skill_label

log = logging.getLogger("job_scraper.hiring_index")

REFRESH_HOUR_UTC = int(os.getenv("HIRING_INDEX_REFRESH_HOUR_UTC", "3"))
WINDOWS = (7, 30)
CHANGE_WINDOWS = (7, 30, 90)
BASE_SLACK_DAYS = 3      # how far before the target day a base may sit when that day is missing
# The published series must reach the longest window's base even when a day is missing at that
# end or today's row is not in yet, or nobody could recompute the 90-day change from /index.json.
HISTORY_DAYS = max(CHANGE_WINDOWS) + BASE_SLACK_DAYS + 4
# Every correction to a published number, dated, newest first. Printed in the method text and
# in /index.json. Stored daily rows keep what was published that day.
CORRECTIONS = [{
    "date": "2026-12-25",
    "text": ("Changes published before this date used too short a window: the 7, 30 and 90 day "
             "changes were measured over 1, 23 and 83 days. They are now measured from the newest "
             "reading on or before 7, 30 and 90 days earlier. The index itself did not change, and the "
             "daily headlines already published are kept as they were."),
}]
_SNAP = {"data": None, "at": 0.0}
_lock = threading.Lock()


def _e(s) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


def _safe(fn, default):
    try:
        return fn()
    except Exception:
        return default


# --------------------------------------------------------------------------- data
def _adoption(rows: list) -> dict:
    """Products (or skills) in one stack: those taking a bigger share of the stack's mentions
    and those losing it, each ranked by the size of the move in share points."""
    keep = ("skill", "share_now_pct", "share_then_pct", "share_change_pts", "share_index",
            "mentions_now", "mentions_then")
    slim = [{k: r.get(k) for k in keep} for r in rows]
    up = sorted([r for r in slim if (r["share_change_pts"] or 0) > 0], key=lambda r: -r["share_change_pts"])
    dn = sorted([r for r in slim if (r["share_change_pts"] or 0) < 0], key=lambda r: r["share_change_pts"])
    return {"adopting": up[:8], "moving_away": dn[:8]}


def change_over(points: list, days: int) -> dict:
    """The change from the newest reading on or before `days` days ago to the last reading.

    {"change_pct", "base_date", "base_index"}. The base may sit up to BASE_SLACK_DAYS early when
    the exact day is missing, never late: a "7-day" change over fewer than 7 days is a different
    number. With no such reading every value is None."""
    blank = {"change_pct": None, "base_date": None, "base_index": None}
    if not points:
        return blank
    last = points[-1]
    base = next((p for p in reversed(points[:-1]) if _gap(p["d"], last["d"]) >= days), None)
    if not base or not base.get("index") or _gap(base["d"], last["d"]) > days + BASE_SLACK_DAYS:
        return blank
    return {"change_pct": round((last["index"] / base["index"] - 1) * 100, 2),
            "base_date": str(base["d"]), "base_index": base["index"]}


def changes(points: list) -> dict:
    """The snapshot's `chg` (window -> percent) and `chg_base` (window -> base date and value)."""
    got = {str(w): change_over(points, w) for w in CHANGE_WINDOWS}
    return {"chg": {w: c["change_pct"] for w, c in got.items()},
            "chg_base": {w: {"d": c["base_date"], "index": c["base_index"]} for w, c in got.items()}}


def build_snapshot(conn) -> dict | None:
    """Every number the page and its feeds show, from one consistent read."""
    ser = intel.series(conn, days=HISTORY_DAYS)
    points = ser.get("series") or []
    if len(points) < 2:
        return None
    # A day whose row exists but that no scrape has reached yet has no level: it is not a reading.
    while len(points) > 2 and points[-1].get("level") is None:
        points = points[:-1]
    last = points[-1]
    snap = {
        "as_of": str(last["d"]), "index": last["index"], "level": last["level"],
        **changes(points),
        "series": [{"d": str(p["d"]), "index": p["index"], "level": p["level"]} for p in points],
        "method": ser.get("method"),
        "companies_movers": {}, "sectors": {}, "countries": {}, "cities": {}, "skills": {}, "vendors": {}, "stacks": {}, "roles": {}, "levels": {}, "visa_movers": {}, "visa_leaders": [],
    }
    for w in WINDOWS:
        m = _safe(lambda: intel.movers(conn, days=w, group="company", min_base=30, limit=60), {})
        snap["companies_movers"][str(w)] = {"held_back": m.get("held_back") or {}, "shared_moves": m.get("shared_moves") or [],
                                            "since": m.get("since"), "surges": m.get("surges", []), "declines": m.get("declines", [])}
        c = _safe(lambda: intel.movers(conn, kind="country", days=w, group="market", min_base=50, limit=30), {})
        snap["countries"][str(w)] = {"since": c.get("since"), "surges": c.get("surges", []), "declines": c.get("declines", [])}
        ct = _safe(lambda: intel.movers(conn, kind="city", days=w, group="market", min_base=40, limit=40), {})
        snap["cities"][str(w)] = {"since": ct.get("since"), "surges": ct.get("surges", []), "declines": ct.get("declines", []),
                                  "appeared": ct.get("appeared", [])[:8]}
        fn = _safe(lambda: intel.movers(conn, kind="function", days=w, group="market", min_base=50, limit=30), {})
        snap["roles"][str(w)] = {"since": fn.get("since"), "surges": fn.get("surges", []), "declines": fn.get("declines", [])}
        se = _safe(lambda: intel.movers(conn, kind="seniority", days=w, group="market", min_base=50, limit=12), {})
        snap["levels"][str(w)] = {"since": se.get("since"), "surges": se.get("surges", []), "declines": se.get("declines", [])}
        vi = _safe(lambda: intel.movers(conn, kind="visa", days=w, group="company", key="stated_yes",
                                        min_base=10, limit=40), {})
        snap["visa_movers"][str(w)] = {"since": vi.get("since"), "surges": vi.get("surges", []), "declines": vi.get("declines", [])}
        sk = _safe(lambda: intel.skill_trends(conn, days=w, limit=120, min_mentions=150), {})
        snap["skills"][str(w)] = {
            "emerging": sorted(sk.get("emerging", []), key=lambda r: -r["share_change_pts"])[:40],
            "declining": sorted(sk.get("declining", []), key=lambda r: r["share_change_pts"])[:40],
            "new": sk.get("new", [])[:12], "since": sk.get("since")}
        snap["skills"][str(w)]["warning"] = sk.get("warning")
    snap["flow"] = _safe(lambda: flow_snapshot(conn), [])
    snap["visa_leaders"] = [r for r in (_safe(lambda: intel.visa(conn, group="company", min_roles=50, limit=40), {})
                                        or {}).get("rows", []) if r.get("stated_yes")][:25]
    snap["sectors"] = (_safe(lambda: intel.sectors(conn, days=30), {}) or {}).get("rows", [])[:40]
    try:
        from vendors import CATEGORY_MEMBERS
        for cat in list(CATEGORY_MEMBERS)[:12]:
            v = _safe(lambda: intel.skill_trends(conn, days=30, category=cat, min_mentions=20), {})
            if v.get("vendors"):
                snap["vendors"][cat] = v["vendors"][:6]
        for cat in list(CATEGORY_MEMBERS):
            snap["stacks"][cat] = {}
            for w in WINDOWS:
                v = _safe(lambda: intel.skill_trends(conn, days=w, category=cat, min_mentions=20), {})
                snap["stacks"][cat][str(w)] = _adoption(v.get("vendors") or [])
    except Exception:
        pass
    snap["built_at"] = int(time.time())
    return snap


def _gap(d0, d1) -> int:
    from datetime import date
    a = d0 if isinstance(d0, date) else date.fromisoformat(str(d0))
    b = d1 if isinstance(d1, date) else date.fromisoformat(str(d1))
    return (b - a).days


MIN_MONTH_DAYS = 20


def month_issue(series: list, month: str) -> dict | None:
    """The frozen issue for a completed month ('2026-11') from the index series alone: opening
    and closing value, change, high and low, and the days we have. None under MIN_MONTH_DAYS."""
    days = [p for p in series if str(p["d"]).startswith(month)]
    if len(days) < MIN_MONTH_DAYS:
        return None
    prior = [p for p in series if str(p["d"]) < month + "-01"]
    base = (prior[-1] if prior else days[0])["index"]
    close = days[-1]["index"]
    hi = max(days, key=lambda p: p["index"])
    lo = min(days, key=lambda p: p["index"])
    chg = round((close / base - 1) * 100, 2) if base else None
    word = "rose" if chg is not None and chg > 0.2 else "fell" if chg is not None and chg < -0.2 else "was flat"
    return {"month": month, "days": len(days), "open": base, "close": close, "change_pct": chg,
            "high": {"d": str(hi["d"]), "index": hi["index"]}, "low": {"d": str(lo["d"]), "index": lo["index"]},
            "commentary": (f"Advertised roles on the same employers {word} in {month} ({_signed(chg)}): the "
                           f"index went from {base:.1f} to {close:.1f}, between a low of {lo['index']:.1f} on "
                           f"{lo['d']} and a high of {hi['index']:.1f} on {hi['d']}. {len(days)} days of data."),
            "series": [{"d": str(p["d"]), "index": p["index"]} for p in days]}


def publish(conn, snap: dict) -> None:
    """Write today's headline and every completed month's issue, once each (never rewritten),
    then load the published record back into the snapshot."""
    import datetime as _dt
    this_month = snap["as_of"][:7]
    months = sorted({str(p["d"])[:7] for p in snap["series"]} - {this_month})
    with conn.cursor() as cur:
        cur.execute("INSERT INTO hiring_index_published (kind, key, payload) VALUES ('daily', %s, %s) "
                    "ON CONFLICT DO NOTHING;",
                    (snap["as_of"], json.dumps({"as_of": snap["as_of"], "index": snap["index"],
                                                "change_pct": snap["chg"], "commentary": commentary(snap)})))
        for m in months:
            issue = month_issue(snap["series"], m)
            if issue:
                cur.execute("INSERT INTO hiring_index_published (kind, key, payload) VALUES ('month', %s, %s) "
                            "ON CONFLICT DO NOTHING;", (m, json.dumps(issue)))
        cur.execute("SELECT kind, key, payload FROM hiring_index_published ORDER BY key DESC;")
        rows = cur.fetchall()
    conn.commit()
    snap["issues"] = {r[1]: (r[2] if isinstance(r[2], dict) else json.loads(r[2])) for r in rows if r[0] == "month"}
    snap["daily"] = [(r[1], (r[2] if isinstance(r[2], dict) else json.loads(r[2]))) for r in rows if r[0] == "daily"][:60]


def _jsonable(o):
    import decimal
    import datetime as _dt
    if isinstance(o, decimal.Decimal):
        return float(o)
    if isinstance(o, (_dt.date, _dt.datetime)):
        return o.isoformat()
    return str(o)


def _refresh_moment(now: float | None = None) -> float:
    """The most recent REFRESH_HOUR_UTC o'clock, as epoch seconds: the page changes once a day,
    at this hour, when traffic is lowest."""
    import datetime as _dt
    n = _dt.datetime.fromtimestamp(now or time.time(), tz=_dt.timezone.utc)
    m = n.replace(hour=REFRESH_HOUR_UTC, minute=0, second=0, microsecond=0)
    if m > n:
        m -= _dt.timedelta(days=1)
    return m.timestamp()


def _due(snap: dict, now: float | None = None) -> bool:
    return snap.get("built_at", 0) < _refresh_moment(now)


def _persist(conn, snap: dict) -> None:
    """The latest snapshot, kept in the database so a restart serves it at once instead of
    rebuilding. The one row that is overwritten; daily and month rows never are."""
    with conn.cursor() as cur:
        cur.execute("INSERT INTO hiring_index_published (kind, key, payload) VALUES ('snapshot', 'latest', %s) "
                    "ON CONFLICT (kind, key) DO UPDATE SET payload = EXCLUDED.payload, published_at = NOW();",
                    (json.dumps(snap, default=_jsonable),))
    conn.commit()


def _load(conn) -> dict | None:
    with conn.cursor() as cur:
        cur.execute("SELECT payload FROM hiring_index_published WHERE kind = 'snapshot' AND key = 'latest';")
        row = cur.fetchone()
    if not row:
        return None
    snap = row[0] if isinstance(row[0], dict) else json.loads(row[0])
    # Changes are derived from the series, so a snapshot saved by older code shows today's rule
    # as soon as it is loaded instead of a day later.
    return {**snap, **changes(snap.get("series") or [])}


_FAILED_AT = {"t": 0.0}
RETRY_AFTER_S = 300      # a failed build is not retried by every request, only every few minutes


def _load_or_build(pool, force: bool = False) -> None:
    """Fill the in-memory snapshot: from the database if it has one (serving it even when it is
    due), then rebuild if due. The caller holds _lock; it is released here."""
    t0 = time.time()
    try:
        conn = pool.getconn()
        try:
            if not force:
                saved = _load(conn)
                if saved:
                    _SNAP["data"], _SNAP["at"] = saved, time.time()
                    log.info("hiring index: loaded the saved snapshot built %s", saved.get("as_of"))
                    if not _due(saved):
                        return
            snap = build_snapshot(conn)
            conn.rollback()
            if not snap:
                log.warning("hiring index: no snapshot (the panel has fewer than 2 days)")
                _FAILED_AT["t"] = time.time()
            else:
                try:
                    publish(conn, snap)
                    _persist(conn, snap)
                except Exception as e:      # noqa: BLE001
                    conn.rollback()
                    log.warning("hiring index: could not save the snapshot: %s", e)
                _SNAP["data"], _SNAP["at"] = snap, time.time()
                log.info("hiring index: built %s in %.1fs", snap.get("as_of"), time.time() - t0)
                threading.Thread(target=announce, args=(snap,), daemon=True).start()
        finally:
            pool.putconn(conn)
    except Exception as e:      # noqa: BLE001
        _FAILED_AT["t"] = time.time()
        log.warning("hiring index: build failed after %.1fs: %s", time.time() - t0, e)
    finally:
        _lock.release()


def get_snapshot(pool, wait: bool = True) -> dict | None:
    """The in-memory snapshot. Never refreshes it (refresh_if_due does, once a day, from the cache
    warmer). Cold: wait=False (request handlers) starts a background load and returns None, so
    a request right after a restart gets a 503 with Retry-After instead of hanging."""
    data = _SNAP["data"]
    if data is not None:
        return data
    if not wait:
        if time.time() - _FAILED_AT["t"] < RETRY_AFTER_S:
            return None
        if _lock.acquire(blocking=False):
            threading.Thread(target=_load_or_build, args=(pool,), daemon=True).start()
        return None
    if _lock.acquire(blocking=True):
        if _SNAP["data"] is None:
            _load_or_build(pool)
        else:
            _lock.release()
    return _SNAP["data"]


def refresh_if_due(pool) -> None:
    """Rebuild once a day after REFRESH_HOUR_UTC. Called from the cache warmer, never a request."""
    data = _SNAP["data"]
    if data is not None and not _due(data):
        return
    if _lock.acquire(blocking=False):
        _load_or_build(pool, force=data is not None)


# --------------------------------------------------------------------------- commentary
def _signed(p) -> str:
    return "n/a" if p is None else f"{p:+.1f}%"


def _tone(p, flat: str = "was flat") -> str:
    return "rose" if p > 0.2 else "fell" if p < -0.2 else flat


def _since(s: dict, window: int, brackets: bool = False) -> str:
    """The base date of a change, as text: every published change says what it is measured from."""
    d = ((s.get("chg_base") or {}).get(str(window)) or {}).get("d")
    if not d:
        return ""
    return f" (since {d})" if brackets else f" since {d}"


def _base_text(s: dict) -> str:
    first = (s.get("series") or [{}])[0].get("d")
    return f" (100 on {first})" if first else " against a base of 100"


def method_text(s: dict) -> str:
    return " ".join(x for x in [
        s.get("method") or "",
        "The 7, 30 and 90 day changes run from the newest reading on or before that many days earlier, at "
        f"most {BASE_SLACK_DAYS} days before it; without one the change is n/a."] if x)


_HELD_WHY = (("our_change", "we changed how we read their board"), ("checking", "of an overnight jump nobody has confirmed"),
             ("partial", "their board was not read to the end"))


def held_back_text(s: dict, w) -> str:
    """How many employers the lists leave out for our reasons, and the sources that moved as one."""
    m = (s.get("companies_movers") or {}).get(str(w)) or {}
    held = m.get("held_back") or {}
    out = []
    parts = [f"{held[k]:,} because {why}" for k, why in _HELD_WHY if held.get(k)]
    if parts:
        out.append(f"Left out of the {w} day list: " + ", ".join(parts) + ".")
    for g in m.get("shared_moves") or []:
        out.append(f"{g['employers']:,} employers read from one source ({g['source']}) moved together by {_signed(g['median_pct'])}: "
                   "one season or one reading, so it is counted once here and their changes are shown net of it.")
    return " ".join(out)


def corrections_text() -> str:
    return " ".join(f"Correction, {c['date']}: {c['text']}" for c in CORRECTIONS)


def place(key) -> str:
    """'us' -> 'United States'; anything that is not a known scope is shown as is."""
    hit = job_hubs.PLACES.get(str(key or "").strip().lower())
    return hit[1] if hit else str(key or "")


def _name(r) -> str:
    return str(r.get("key") or r.get("group") or "").strip()


def commentary(s: dict) -> list[str]:
    """Plain sentences over the numbers. Advertised roles, never layoffs; no forecasts."""
    out = []
    c7, c30 = s["chg"].get("7"), s["chg"].get("30")
    if c7 is not None:
        out.append(f"Advertised roles on the same employers {_tone(c7)} over the last 7 days "
                   f"({_signed(c7)}{_since(s, 7)})"
                   + (f" and moved {_signed(c30)} over 30 days{_since(s, 30, True)}" if c30 is not None else "")
                   + f". The index reads {s['index']:.1f}{_base_text(s)}.")
    cm = s["companies_movers"].get("7", {})
    if cm.get("surges"):
        t = cm["surges"][0]
        out.append(f"{t['group']} added the most advertised roles by weight: {t['before']:,} to "
                   f"{t['after']:,} ({_signed(t.get('pct'))}).")
    if cm.get("declines"):
        t = cm["declines"][0]
        out.append(f"{t['group']} advertised the fewest: {t['before']:,} to {t['after']:,} "
                   f"({_signed(t.get('pct'))}). A lower count of advertised roles is not a layoff.")
    sk = s["skills"].get("30", {})
    if sk.get("emerging"):
        names = ", ".join(skill_label(r["skill"]) for r in sk["emerging"][:3])
        out.append(f"Skills gaining share of job-post mentions over 30 days: {names}.")
    if sk.get("declining"):
        names = ", ".join(skill_label(r["skill"]) for r in sk["declining"][:3])
        out.append(f"Skills losing share: {names}.")
    ro = (s.get("roles") or {}).get("30", {})
    if ro.get("surges"):
        t = max(ro["surges"], key=lambda r: r.get("delta") or 0)
        out.append(f"{_role_name(t['key'])} roles grew the most over 30 days: {t['before']:,} to {t['after']:,} "
                   f"({_signed(t.get('pct'))}).")
    if ro.get("declines"):
        t = min(ro["declines"], key=lambda r: r.get("delta") or 0)
        out.append(f"{_role_name(t['key'])} roles fell the most: {t['before']:,} to {t['after']:,} "
                   f"({_signed(t.get('pct'))}).")
    co = s["countries"].get("30", {})
    if co.get("surges"):
        out.append(f"{place(co['surges'][0]['key'])} saw the largest rise in advertised roles by country "
                   f"over 30 days ({_signed(co['surges'][0].get('pct'))}).")
    return out


# --------------------------------------------------------------------------- rendering
def _spark(points, w=640, h=140) -> str:
    vals = [p["index"] for p in points]
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1.0
    xs = [i * (w - 8) / max(len(vals) - 1, 1) + 4 for i in range(len(vals))]
    ys = [h - 14 - (v - lo) / span * (h - 28) for v in vals]
    pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in zip(xs, ys))
    return (f'<svg class="ix-chart" viewBox="0 0 {w} {h}" role="img" aria-label="Hiring index, last '
            f'{len(vals)} days: {vals[0]:.1f} to {vals[-1]:.1f}"><polyline points="{pts}" fill="none" '
            f'stroke="currentColor" stroke-width="2.5"/>'
            f'<text x="4" y="12" font-size="11" fill="currentColor">{hi:.1f}</text>'
            f'<text x="4" y="{h-2}" font-size="11" fill="currentColor">{lo:.1f}</text></svg>')


def _mover_table(rows, label="Employer", key="group", names=False) -> str:
    if not rows:
        return '<p class="hub-meta">No qualifying moves in this window.</p>'
    rows = sorted(rows, key=lambda r: -abs(r.get("delta") if r.get("delta") is not None else (r.get("after", 0) - r.get("before", 0))))
    body = "".join(
        f'<tr><td>{_e(place(r.get(key) or r.get("key")) if names else (r.get(key) or r.get("key")))}</td><td class="n">{r["before"]:,}</td>'
        f'<td class="n">{r["after"]:,}</td><td class="n">{_signed(r.get("pct"))}</td></tr>' for r in rows)
    return (f'<div class="ix-scroll"><table class="ix-t"><thead><tr><th>{label}</th><th class="n">Then</th><th class="n">Now</th>'
            f'<th class="n">Change</th></tr></thead><tbody>{body}</tbody></table></div>')


def _skill_table(rows) -> str:
    if not rows:
        return '<p class="hub-meta">Nothing clears the minimum volume today.</p>'
    body = "".join(
        f'<tr><td>{_e(skill_label(r["skill"]))}</td><td class="n">{r["share_now_pct"]:.2f}%</td>'
        f'<td class="n">{r["share_change_pts"]:+.2f} pts</td></tr>' for r in rows)
    return ('<div class="ix-scroll"><table class="ix-t"><thead><tr><th>Skill</th><th class="n">Share of mentions</th>'
            f'<th class="n">Change</th></tr></thead><tbody>{body}</tbody></table></div>')


IX_CSS = """
[hidden]{display:none!important}
main.hub-doc{max-width:1400px;width:100%;box-sizing:border-box}
.ix-chart{width:100%;height:auto;color:var(--accent,#0B5FFF)}
.ix-scroll{overflow-x:auto;max-width:100%;-webkit-overflow-scrolling:touch}
.ix-t{width:100%;min-width:0;border-collapse:collapse;font-size:14px;margin:8px 0 18px;color:var(--text)}
.ix-t th,.ix-t td{padding:7px 9px;border-bottom:1px solid var(--line,rgba(127,127,127,.35));text-align:left;color:var(--text);white-space:nowrap}
@media (max-width:640px){.ix-t th,.ix-t td{padding:7px 6px}}
.ix-t td:first-child{white-space:normal;min-width:160px}
.ix-t .n{text-align:right;font-variant-numeric:tabular-nums}
.ix-t th[data-s]{cursor:pointer;user-select:none}
.ix-t th[data-s]:hover{text-decoration:underline}
.ix-t th[aria-sort=ascending]::after{content:" \\25B2";font-size:10px}
.ix-t th[aria-sort=descending]::after{content:" \\25BC";font-size:10px}
.ix-up{color:var(--ix-up,#0a7d33)}.ix-dn{color:var(--ix-dn,#c4251c)}
:root[data-theme=dark]{--ix-up:#5ee08a;--ix-dn:#ff7b72}
.ix-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,340px),1fr));gap:18px}
.ix-grid>*{min-width:0}
.ix-tldr{border-left:4px solid currentColor;padding:6px 14px;margin:14px 0}
.ix-ctl{display:flex;flex-wrap:wrap;gap:10px;align-items:end;margin:12px 0}
.ix-ctl label{display:flex;flex-direction:column;font-size:12px;gap:3px;color:var(--text)}
.ix-ctl input,.ix-ctl select{font:inherit;font-size:14px;padding:8px 10px;min-height:40px;border:2px solid var(--text);background:var(--surface,var(--bg));color:var(--text);border-radius:8px}
.ix-ctl button{font:inherit;font-weight:700;padding:8px 14px;min-height:40px;border:2px solid var(--text);background:transparent;color:var(--text);border-radius:8px;cursor:pointer}
.ix-count{font-size:13px;margin:4px 0 0}
.ix-seg{display:inline-flex;gap:0;margin:14px 0 4px;border:2px solid var(--text);border-radius:10px;overflow:hidden}
.ix-seg button{font:inherit;font-weight:700;padding:8px 18px;min-height:40px;border:0;background:transparent;color:var(--text);cursor:pointer}
.ix-seg button[aria-pressed=true]{background:var(--text);color:var(--bg)}
.ix-stacks{display:contents}
.ix-stack{border:2px solid var(--text);border-radius:12px;padding:12px 14px;min-width:0}
.ix-stack h3{margin:0 0 4px;font-size:17px}.ix-stack h4{margin:10px 0 2px;font-size:13px;text-transform:uppercase;letter-spacing:.04em}
.ix-stack ol,.ix-cards ol{margin:0;padding:0;list-style:none}
.ix-stack li{display:flex;justify-content:space-between;gap:10px;padding:4px 0;border-bottom:1px solid var(--line,rgba(127,127,127,.35));font-size:14px}
.ix-stack li small{opacity:.75}
.ix-jump{display:flex;flex-wrap:wrap;gap:8px;margin:14px 0 0}
.ix-jump a{font-size:13px;font-weight:700;padding:6px 10px;border:2px solid var(--text);border-radius:999px;color:var(--text);text-decoration:none}
.ix-cta{border:2px solid var(--text);border-radius:14px;padding:16px 18px;margin:28px 0;box-shadow:4px 4px 0 var(--text)}
.ix-cta h2{margin-top:0}.ix-cta .btn{margin:4px 6px 4px 0;display:inline-block}
.ix-cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:16px;margin:10px 0 6px}
.ix-cards ol{margin:6px 0 0;padding:0;list-style:none}
.ix-cards li{display:flex;justify-content:space-between;gap:10px;padding:6px 0;border-bottom:1px solid var(--line,rgba(127,127,127,.35))}
.ix-cards li span:first-child{overflow-wrap:anywhere}
"""


def board_rows(s: dict) -> list:
    """Every mover the snapshot holds as one flat list the page can filter and sort: employers,
    countries, cities, skills and sectors, each with a window, a direction and before/after."""
    rows = []

    def add(kind, name, w, b, a, pct, d=None, extra=None):
        if not name:
            return
        d = (a - b) if (d is None and a is not None and b is not None) else d
        dirn = "up" if (pct or 0) > 0 else "down" if (pct or 0) < 0 else "flat"
        rows.append({"kind": kind, "name": str(name), "w": int(w), "before": b, "after": a,
                     "delta": d, "pct": pct, "dir": dirn, **(extra or {})})

    for w in WINDOWS:
        k = str(w)
        for lst in ("surges", "declines"):
            for r in (s.get("companies_movers", {}).get(k, {}) or {}).get(lst, []):
                add("employer", r.get("group") or r.get("key"), w, r.get("before"), r.get("after"),
                    r.get("pct"), r.get("delta"))
            for r in (s.get("countries", {}).get(k, {}) or {}).get(lst, []):
                add("country", place(r.get("key")), w, r.get("before"), r.get("after"), r.get("pct"), r.get("delta"),
                    {"cc": str(r.get("key") or "")})
            for r in (s.get("cities", {}).get(k, {}) or {}).get(lst, []):
                nm = r.get("key") or r.get("group")
                add("city", str(nm).title(), w, r.get("before"), r.get("after"),
                    r.get("pct"), r.get("delta"), {"cc": _city_country(nm)})
            for r in (s.get("roles", {}).get(k, {}) or {}).get(lst, []):
                add("role", _role_name(r.get("key")), w, r.get("before"), r.get("after"), r.get("pct"), r.get("delta"))
            for r in (s.get("levels", {}).get(k, {}) or {}).get(lst, []):
                add("level", LEVEL_LABEL.get(r.get("key"), str(r.get("key"))), w, r.get("before"), r.get("after"),
                    r.get("pct"), r.get("delta"))
            for r in (s.get("visa_movers", {}).get(k, {}) or {}).get(lst, []):
                add("visa", r.get("group"), w, r.get("before"), r.get("after"), r.get("pct"), r.get("delta"))
        sk = s.get("skills", {}).get(k, {}) or {}
        for r in list(sk.get("emerging", [])) + list(sk.get("declining", [])):
            add("skill", skill_label(r.get("skill")), w, r.get("mentions_then"), r.get("mentions_now"),
                round((r.get("share_index") or 100) - 100, 1))
    for cat, per in stacks_view(s).items():
        for w, side in per.items():
            for r in (side.get("adopting") or []) + (side.get("moving_away") or []):
                add("vendor", skill_label(r.get("skill")), int(w), r.get("mentions_then"), r.get("mentions_now"),
                    round((r.get("share_index") or 100) - 100, 1), None, {"cat": cat})
    for r in s.get("sectors") or []:
        for w, key in ((7, "chg_7_pct"), (30, "chg_30_pct")):
            if r.get(key) is not None:
                add("sector", r.get("name"), w, None, int(r.get("open_roles") or 0), r[key], None)
    rows.sort(key=lambda r: (-abs(r["delta"]) if r["delta"] is not None else 0, -abs(r.get("pct") or 0)))
    seen, out = set(), []
    for r in rows:
        key = (r["kind"], r["name"], r["w"])
        if key not in seen:
            seen.add(key)
            # The day this row's "before" was read, where the snapshot kept it.
            since = ((s.get(_KIND_SECTION.get(r["kind"], "")) or {}).get(str(r["w"])) or {}).get("since")
            out.append({**r, "since": since} if since else r)
    return out


_KIND_SECTION = {"employer": "companies_movers", "country": "countries", "city": "cities", "role": "roles",
                 "level": "levels", "visa": "visa_movers", "skill": "skills"}
STACK_LABEL = {"data_platform": "Data platforms", "data_eng": "Data engineering", "bi": "BI and analytics",
               "database": "Databases", "infra": "Cloud and infrastructure", "observability": "Observability",
               "security": "Security", "enterprise_app": "Enterprise apps", "ai_ml": "AI and ML",
               "fintech": "Fintech", "eda": "Chip design (EDA)", "language": "Languages and frameworks"}


def stacks_view(s: dict) -> dict:
    """{stack: {window: {adopting, moving_away}}}. Older saved snapshots only carry a 30-day
    list per stack, so they show that window until the next daily build."""
    if s.get("stacks"):
        return s["stacks"]
    out = {}
    for cat, rows in (s.get("vendors") or {}).items():
        out[cat] = {"30": _adoption(rows)}
    return out


LEVEL_LABEL = {"internship": "Internship", "new_grad": "New grad", "junior": "Junior", "mid": "Mid-level",
               "senior": "Senior", "lead_exec": "Lead and executive", "founding_engineer": "Founding engineer",
               "unclassified": "Unclassified"}
ROLE_LABEL = {"data_ai": "Data and AI", "people": "People and HR", "trades": "Skilled trades",
              "media": "Media and content", "environment": "Agriculture, environment and energy",
              "unclassified": "Unclassified"}


def _role_name(k) -> str:
    k = str(k or "")
    return ROLE_LABEL.get(k, k.replace("_", " ").capitalize())


def _city_country(name: str) -> str:
    try:
        import city_resolver
        return city_resolver.resolve(name).get("country") or ""
    except Exception:
        return ""


KIND_LABEL = {"vendor": "Product", "skill": "Skill", "role": "Role family", "level": "Experience level",
              "employer": "Employer", "visa": "Visa sponsor", "country": "Country", "city": "City", "sector": "Sector"}


# --------------------------------------------------------------------------- new-postings flow
# company_daily snapshots only six dimensions. Every other field the tagger writes (role
# subfamily, work setup, employment type, education, industry, years of experience, stated
# sponsorship) is measured as FLOW: postings dated by the employer in this window against the
# window before, overall, per country and per experience level. One scan of the jobs posted in
# the last 60 days, once a day at the refresh hour.
FLOW_DIMS = {
    "subrole": ("Role", "CASE WHEN category_path LIKE '%/%' THEN split_part(category_path, '/', 1) || '/' "
                        "|| split_part(category_path, '/', 2) END"),
    "arrangement": ("Work setup", "NULLIF(work_arrangement, '')"),
    "employment": ("Employment type", "NULLIF(employment_type, '')"),
    "education": ("Education asked", "NULLIF(education_req, '')"),
    "domain": ("Industry", "NULLIF(industry_domain, '')"),
    "experience": ("Years of experience", "CASE WHEN yoe_min IS NULL THEN NULL WHEN yoe_min <= 0 THEN '0 years' "
                                          "WHEN yoe_min <= 2 THEN '1-2 years' WHEN yoe_min <= 5 THEN '3-5 years' "
                                          "WHEN yoe_min <= 9 THEN '6-9 years' ELSE '10+ years' END"),
    "sponsorship": ("Stated sponsorship", "CASE visa_supported WHEN TRUE THEN 'states it sponsors' "
                                          "WHEN FALSE THEN 'states it does not sponsor' END"),
}
FLOW_TOP_COUNTRIES = 12


def flow_snapshot(conn) -> list:
    from signals import _POSTED_AT_TS
    dims = ", ".join(f"('{k}', {expr})" for k, (_, expr) in FLOW_DIMS.items())
    sql = f"""
        WITH j AS (
            SELECT ({_POSTED_AT_TS})::date AS d, category_path, work_arrangement, employment_type,
                   education_req, industry_domain, yoe_min, visa_supported,
                   COALESCE(NULLIF(location_scope, ''), 'unspecified') AS cc,
                   COALESCE(role_type, 'unclassified') AS lv
            FROM jobs
            WHERE posted_at IS NOT NULL AND scraped_at >= now() - interval '75 days'
        ), t AS (SELECT MAX(d) AS d1 FROM j WHERE d <= current_date)
        SELECT x.dim, x.v, j.cc, j.lv,
               COUNT(*) FILTER (WHERE j.d >  t.d1 - 7)                         AS n7,
               COUNT(*) FILTER (WHERE j.d <= t.d1 - 7  AND j.d > t.d1 - 14)    AS p7,
               COUNT(*) FILTER (WHERE j.d >  t.d1 - 30)                        AS n30,
               COUNT(*) FILTER (WHERE j.d <= t.d1 - 30 AND j.d > t.d1 - 60)    AS p30,
               GROUPING(j.cc) AS gcc, GROUPING(j.lv) AS glv
        FROM j CROSS JOIN t CROSS JOIN LATERAL (VALUES {dims}) x(dim, v)
        WHERE x.v IS NOT NULL AND j.d > t.d1 - 60 AND j.d <= t.d1
        GROUP BY GROUPING SETS ((x.dim, x.v), (x.dim, x.v, j.cc), (x.dim, x.v, j.lv));
    """
    with conn.cursor() as cur:
        cur.execute("SET LOCAL statement_timeout = '120s'")
        cur.execute(sql)
        raw = cur.fetchall()
    conn.rollback()
    # Only the biggest countries get a per-country breakdown, so the board stays readable.
    vol: dict = {}
    for dim, v, cc, lv, n7, p7, n30, p30, gcc, glv in raw:
        if not gcc and glv and dim == "domain":
            vol[cc] = vol.get(cc, 0) + n30 + p30
    top = set([c for c, _ in sorted(vol.items(), key=lambda kv: -kv[1])
               if c not in ("unspecified", "multiple")][:FLOW_TOP_COUNTRIES])
    out = []
    for dim, v, cc, lv, n7, p7, n30, p30, gcc, glv in raw:
        scope_cc = None if gcc else cc
        scope_lv = None if glv else lv
        if scope_cc is not None and scope_cc not in top:
            continue
        out.append({"dim": dim, "v": str(v), "cc": scope_cc, "lv": scope_lv,
                    "n7": int(n7), "p7": int(p7), "n30": int(n30), "p30": int(p30)})
    return out


def _flow_rows(flow: list) -> list:
    """Flow records as board rows, keeping moves big enough to mean something and capping
    each scope (overall, one country, one level) to its largest moves."""
    picked: dict = {}
    for r in flow or []:
        for w, n, p, floor in ((7, r["n7"], r["p7"], 15), (30, r["n30"], r["p30"], 40)):
            if max(n, p) < floor or n == p:
                continue
            key = (r["dim"], r["cc"], r["lv"], w)
            picked.setdefault(key, []).append((r, w, n, p))
    rows = []
    for (dim, cc, lv, w), items in picked.items():
        cap = 40 if cc is None and lv is None else 15
        for r, w, n, p in sorted(items, key=lambda it: -abs(it[2] - it[3]))[:cap]:
            rows.append({"kind": dim, "name": _flow_name(dim, r["v"]), "w": w, "before": p, "after": n,
                         "delta": n - p, "pct": round((n / p - 1) * 100, 1) if p else None,
                         "dir": "up" if n > p else "down", "bcc": cc or "", "blv": lv or ""})
    return rows


def _flow_name(dim: str, v: str) -> str:
    if dim == "subrole":
        a, _, b = v.partition("/")
        return f"{_role_name(a)}: {b.replace('_', ' ')}"
    return v.replace("_", " ").replace("-", " ").strip().capitalize()


# --------------------------------------------------------------------------- the /index dashboard
KIND_LABEL.update({"subrole": "Role", "arrangement": "Work setup", "employment": "Employment type",
                   "education": "Education asked", "domain": "Industry", "experience": "Years of experience",
                   "sponsorship": "Stated sponsorship"})
FLOW_KINDS = set(FLOW_DIMS)
SHARE_KINDS = {"skill", "vendor"}
# One view per question a reader brings; "all" is the whole board.
VIEWS = [("overview", "Overview", []),
         ("tech", "Tech stacks", ["vendor"]),
         ("skills", "Skills", ["skill"]),
         ("roles", "Roles", ["subrole", "role"]),
         ("experience", "Experience", ["level", "experience"]),
         ("work", "Work setup", ["arrangement", "employment"]),
         ("education", "Education", ["education"]),
         ("locations", "Locations", ["country", "city"]),
         ("employers", "Employers", ["employer"]),
         ("visa", "Visa", ["visa", "sponsorship"]),
         ("industries", "Industries", ["sector", "domain"]),
         ("all", "All movers", list(KIND_LABEL))]


def measure(kind: str) -> str:
    if kind in FLOW_KINDS:
        return "new postings"
    if kind in SHARE_KINDS:
        return "share of mentions"
    if kind == "sector":
        return "open roles"
    return "open roles, same employers"


def all_rows(s: dict) -> list:
    return board_rows(s) + _flow_rows(s.get("flow") or [])


def board_json(s: dict) -> str:
    """The whole board as compact rows for the explorer: [kind, name, window, before, after,
    delta, pct, stack, country, scope_country, scope_level]. Rebuilt with the snapshot."""
    rows = all_rows(s)
    ccs = {r.get("cc") for r in rows if r.get("cc")} | {r.get("bcc") for r in rows if r.get("bcc")}
    return json.dumps({
        "as_of": s["as_of"],
        "kinds": {k: [KIND_LABEL[k], measure(k)] for k in KIND_LABEL},
        "views": {v: kinds for v, _, kinds in VIEWS},
        "stacks": STACK_LABEL, "levels": LEVEL_LABEL,
        "places": {c: place(c) for c in sorted(ccs)},
        "rows": [[r["kind"], r["name"], r["w"], r.get("before"), r.get("after"), r.get("delta"), r.get("pct"),
                  r.get("cat", ""), r.get("cc", ""), r.get("bcc", ""), r.get("blv", "")] for r in rows],
    }, separators=(",", ":"), default=str)


def _fmt_n(v) -> str:
    return "" if v is None else f"{int(v):,}"


def _rank_val(r, by):
    return r.get("pct") if by == "pct" else r.get("delta")


def _mini(rows, up, by, top) -> str:
    if not rows:
        return '<li class="mk-none">Nothing qualifies in this window.</li>'
    out = []
    for r in rows:
        v = _rank_val(r, by) or 0
        width = max(4, round(abs(v) / top * 100)) if top else 4
        val = _signed(r.get("pct")) if by == "pct" or r.get("delta") is None else f'{int(r["delta"]):+,}'
        ctx = ""
        if r.get("cat"):
            ctx = f'<small>{_e(STACK_LABEL.get(r["cat"], r["cat"]))}</small>'
        out.append(f'<li><span class="mk-n">{_e(r["name"])}{ctx}</span>'
                   f'<span class="mk-v {"up" if up else "dn"}">{val}</span>'
                   f'<span class="mk-b {"up" if up else "dn"}"><i style="width:{width}%"></i></span></li>')
    return "".join(out)


def _tile(view, title, rows, kinds, by="delta", note="") -> str:
    blocks = []
    for w in (7, 30):
        pool = [r for r in rows if r["kind"] in kinds and r["w"] == w and not r.get("bcc") and not r.get("blv")
                and _rank_val(r, by) is not None]
        up = sorted([r for r in pool if _rank_val(r, by) > 0], key=lambda r: -_rank_val(r, by))[:3]
        dn = sorted([r for r in pool if _rank_val(r, by) < 0], key=lambda r: _rank_val(r, by))[:3]
        top = max([abs(_rank_val(r, by)) for r in up + dn] or [0])
        blocks.append(f'<div data-sw="{w}"{"" if w == 7 else " hidden"}>'
                      f'<h4 class="up">Rising</h4><ol>{_mini(up, True, by, top)}</ol>'
                      f'<h4 class="dn">Falling</h4><ol>{_mini(dn, False, by, top)}</ol></div>')
    return (f'<section class="mk-tile"><header><h3>{_e(title)}</h3>'
            f'<button type="button" class="mk-more" data-go="{view}">See all</button></header>'
            f'<p class="mk-note">{_e(note)}</p>{"".join(blocks)}</section>')


def _stack_cards(s: dict) -> str:
    out = []
    for cat, per in stacks_view(s).items():
        for w in ("7", "30"):
            side = per.get(w)
            if not side or not (side["adopting"] or side["moving_away"]):
                continue

            def lst(rows, up):
                if not rows:
                    return '<li class="mk-none">None clear the minimum volume.</li>'
                top = max(abs(r["share_change_pts"]) for r in rows) or 1
                return "".join(
                    f'<li><span class="mk-n">{_e(skill_label(r["skill"]))}<small>{r["share_now_pct"]:.1f}% of the stack</small></span>'
                    f'<span class="mk-v {"up" if up else "dn"}">{r["share_change_pts"]:+.2f} pts</span>'
                    f'<span class="mk-b {"up" if up else "dn"}"><i style="width:{max(4, round(abs(r["share_change_pts"]) / top * 100))}%"></i></span></li>'
                    for r in rows[:5])
            out.append(f'<section class="mk-tile mk-stack" data-sw="{w}"{"" if w == "7" else " hidden"} data-c="{cat}">'
                       f'<header><h3>{_e(STACK_LABEL.get(cat, cat))}</h3>'
                       f'<button type="button" class="mk-more" data-go="tech" data-stack="{cat}">Filter</button></header>'
                       f'<h4 class="up">Adopting</h4><ol>{lst(side["adopting"], True)}</ol>'
                       f'<h4 class="dn">Moving away</h4><ol>{lst(side["moving_away"], False)}</ol></section>')
    return f'<div class="mk-grid">{"".join(out)}</div>' if out else '<p class="mk-note">Stack data fills in with the next daily build.</p>'


def _visa_leaders(rows) -> str:
    if not rows:
        return '<p class="mk-note">No employer states sponsorship on enough roles today.</p>'
    body = "".join(
        f'<tr><td>{_e(r.get("g"))}</td><td class="n">{int(r.get("roles") or 0):,}</td>'
        f'<td class="n">{int(r.get("stated_yes") or 0):,}</td><td class="n">{r.get("stated_yes_pct", 0):.1f}%</td></tr>'
        for r in sorted(rows, key=lambda r: -(r.get("stated_yes") or 0)))
    return ('<div class="ix-scroll"><table class="ix-t"><thead><tr><th>Employer</th><th class="n">Open roles</th>'
            '<th class="n">State they sponsor</th><th class="n">Share</th></tr></thead>'
            f'<tbody>{body}</tbody></table></div>')


MK_CSS = """
.mk-faq{margin:28px 0 0}.mk-faq h3{font-size:16px;margin:16px 0 4px}.mk-faq p{margin:0;max-width:110ch}
.mk{--up:#0a7a35;--dn:#c0281f;--up-bg:rgba(10,122,53,.14);--dn-bg:rgba(192,40,31,.14);--chip:var(--surface-2,#F3EFE3)}
:root[data-theme=dark] .mk{--up:#5fe08c;--dn:#ff8078;--up-bg:rgba(95,224,140,.16);--dn-bg:rgba(255,128,120,.16)}
.mk h1{font-size:clamp(28px,4.4vw,46px);line-height:1.05;margin:6px 0 8px}
.mk-eyebrow{font-size:13px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;margin:14px 0 0;color:var(--muted)}
.mk-sub{font-size:17px;margin:0 0 14px;color:var(--muted)}
.mk-kpis{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}
.mk-kpi{border:var(--bd);background:var(--surface);border-radius:12px;padding:12px 14px;min-width:0}
.mk-kpi b{display:block;font-family:'Bricolage Grotesque',sans-serif;font-size:28px;line-height:1.1}
.mk-kpi span{font-size:13px;color:var(--muted)}
.mk-kpi .ix-chart{height:56px;margin-top:4px}
.mk-kpi b.up{color:var(--up)}.mk-kpi b.dn{color:var(--dn)}
.mk-tldr{font-size:16px;margin:14px 0 0}
.mk-b2b{font-size:13px;margin:8px 0 0;padding:8px 12px;border-left:4px solid var(--lime,#CCFF33);background:var(--surface-2)}
.mk-b2b a{color:inherit;font-weight:700}
.mk-bar{position:sticky;top:var(--top-h,64px);z-index:20;background:var(--bg);border-bottom:var(--bd);
  margin:18px -18px 0;padding:10px 18px;display:flex;gap:12px;align-items:center}
.mk-tabs{display:flex;gap:6px;overflow-x:auto;scrollbar-width:none;flex:1;min-width:0}
.mk-tabs::-webkit-scrollbar{display:none}
.mk-tabs button{font:inherit;font-size:14px;font-weight:700;white-space:nowrap;padding:8px 12px;border-radius:999px;
  border:var(--bd);background:transparent;color:var(--text);cursor:pointer}
.mk-tabs button[aria-selected=true]{background:var(--text);color:var(--bg);border-color:var(--text)}
.mk-seg{display:inline-flex;border:2px solid var(--text);border-radius:10px;overflow:hidden;flex:none}
.mk-seg button{font:inherit;font-size:13px;font-weight:700;padding:7px 12px;border:0;background:transparent;color:var(--text);cursor:pointer}
.mk-seg button[aria-pressed=true]{background:var(--text);color:var(--bg)}
.mk-panel{padding-top:16px}
.mk-panel>h2{margin:8px 0 4px}
.mk-lede{color:var(--muted);margin:0 0 12px}
.mk .hub-lede,.mk p{max-width:none}
.mk-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,300px),1fr));gap:14px}
.mk-tile{border:var(--bd);background:var(--surface);border-radius:12px;padding:12px 14px;min-width:0}
.mk-tile header{display:flex;justify-content:space-between;align-items:center;gap:8px}
.mk-tile h3{margin:0;font-size:16px}
.mk-tile h4{margin:10px 0 4px;font-size:11px;letter-spacing:.06em;text-transform:uppercase}
.mk-tile h4.up{color:var(--up)}.mk-tile h4.dn{color:var(--dn)}
.mk-note{font-size:13px;color:var(--muted);margin:2px 0 0}
.mk-more{white-space:nowrap;flex:none;font:inherit;font-size:12px;font-weight:700;padding:4px 10px;border-radius:999px;border:var(--bd);background:transparent;color:var(--text);cursor:pointer}
.mk-tile ol{list-style:none;margin:0;padding:0}
.mk-tile li{display:grid;grid-template-columns:minmax(0,1fr) auto;grid-template-areas:"n v" "b b";gap:2px 10px;padding:5px 0}
.mk-tile li+li{border-top:1px solid var(--line-soft)}
.mk-n{grid-area:n;font-size:14px;overflow-wrap:anywhere}.mk-n small{display:block;font-size:11px;color:var(--muted)}
.mk-v{grid-area:v;font-size:13px;font-weight:700;font-variant-numeric:tabular-nums;white-space:nowrap}
.mk-v.up{color:var(--up)}.mk-v.dn{color:var(--dn)}
.mk-b{grid-area:b;height:4px;border-radius:4px;background:var(--chip)}.mk-b i{display:block;height:100%;border-radius:4px}
.mk-b.up i{background:var(--up)}.mk-b.dn i{background:var(--dn)}
.mk-none{color:var(--muted);font-size:13px}
.mk-ctl{display:flex;flex-wrap:wrap;gap:8px;align-items:end;margin:4px 0 8px}
.mk-ctl label{display:flex;flex-direction:column;gap:3px;font-size:11px;font-weight:700;letter-spacing:.04em;text-transform:uppercase;color:var(--muted)}
.mk-ctl input,.mk-ctl select{font:inherit;font-size:14px;text-transform:none;letter-spacing:0;padding:7px 9px;min-height:38px;
  border:var(--bd);background:var(--surface);color:var(--text);border-radius:8px;max-width:220px}
.mk-ctl input[type=search]{width:220px}.mk-ctl input[type=number]{width:96px}
.mk-ctl .mk-seg{align-self:end}
.mk-btn{font:inherit;font-size:13px;font-weight:700;padding:8px 12px;min-height:38px;border-radius:8px;border:var(--bd);background:transparent;color:var(--text);cursor:pointer}
.mk-morefilters{display:none}
.mk-count{font-size:13px;color:var(--muted);margin:4px 0}
.mk-t{width:100%;min-width:0;border-collapse:collapse;font-size:14px;color:var(--text)}
.mk-t th{font-size:11px;letter-spacing:.05em;text-transform:uppercase;color:var(--muted);text-align:left;padding:8px;border-bottom:2px solid var(--line);white-space:nowrap;position:sticky;top:0;background:var(--bg)}
.mk-t th[data-s]{cursor:pointer}.mk-t th[aria-sort=ascending]::after{content:" \\25B2"}.mk-t th[aria-sort=descending]::after{content:" \\25BC"}
.mk-t td{padding:7px 8px;border-bottom:1px solid var(--line-soft);vertical-align:middle}
.mk-t td.n,.mk-t th.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.mk-t td.nm small{display:block;font-size:11px;color:var(--muted)}
.mk-t td.up{color:var(--up);font-weight:700}.mk-t td.dn{color:var(--dn);font-weight:700}
.mk-t .rk{color:var(--muted);width:2.5em}
.mk-t .tag{font-size:11px;color:var(--muted)}
.dv{display:grid;grid-template-columns:1fr 1fr;width:140px;height:10px;background:var(--chip);border-radius:5px;overflow:hidden}
.dv i{display:block;height:100%}.dv .neg{justify-self:end;background:var(--dn)}.dv .pos{background:var(--up)}
.mk-cta{border:2px solid var(--text);border-radius:14px;padding:16px 18px;margin:28px 0;box-shadow:4px 4px 0 var(--text)}
.mk-cta h2{margin-top:0}.mk-cta .btn{margin:4px 6px 4px 0;display:inline-block}
.mk.js [data-only]{display:none}
.mk.js [data-only].on{display:block}
@media(max-width:900px){.mk-kpis{grid-template-columns:repeat(2,minmax(0,1fr))}
  .mk-bar{margin:12px -12px 0;padding:8px 12px;flex-wrap:wrap}.mk-tabs{flex-basis:100%}}
@media(max-width:640px){.mk-t .c-b,.mk-t .c-t,.mk-t .rk,.mk-t .c-a,.mk-t .c-bar{display:none}
  .mk-ctl .mk-opt{display:none}.mk-ctl.open .mk-opt{display:flex}.mk-morefilters{display:inline-block}
  .mk-ctl input[type=search]{width:100%}.mk-ctl label.mk-q{flex:1 1 100%}}
"""

MK_JS = r"""
(function(){var root=document.getElementById('mk');if(!root)return;root.classList.add('js');
function $(i){return document.getElementById(i)}
var D=null,ROWS=[],shown=50;
function def(){return {v:'overview',w:'7',q:'',k:'',dir:'',by:'d',min:0,c:'',cc:'',lv:'',s:'',desc:1}}
var st=def();
(location.hash.slice(1)||'').split('&').forEach(function(p){if(!p)return;var kv=p.split('='),k=decodeURIComponent(kv[0]),v=decodeURIComponent(kv[1]||'');
 if(k in st)st[k]=(k==='min'||k==='desc')?(+v||0):v});
function save(){var d=def(),out=[];for(var k in st)if(st[k]!==d[k])out.push(k+'='+encodeURIComponent(st[k]));
 history.replaceState(null,'',out.length?'#'+out.join('&'):location.pathname+location.search)}
function views(){return D?D.views:JSON.parse(root.dataset.views)}
function kinds(){return views()[st.v]||[]}
function fmt(n){return n===null||n===undefined?'':Math.round(n).toLocaleString('en')}
function sg(n,pc){if(n===null||n===undefined)return '';var s=pc?(Math.round(n*10)/10).toFixed(1)+'%':fmt(Math.abs(n));return (n>0?'+':n<0?'−':'')+(pc?s.replace('-',''):s)}
function esc(s){return String(s).replace(/[&<>"]/g,function(c){return{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]})}
function chrome(){
 [].forEach.call(root.querySelectorAll('.mk-tabs button'),function(b){b.setAttribute('aria-selected',b.dataset.view===st.v?'true':'false')});
 [].forEach.call(root.querySelectorAll('.mk-seg[data-g=w] button'),function(b){b.setAttribute('aria-pressed',b.dataset.w===st.w?'true':'false')});
 [].forEach.call(root.querySelectorAll('.mk-seg[data-g=dir] button'),function(b){b.setAttribute('aria-pressed',b.dataset.dir===st.dir?'true':'false')});
 [].forEach.call(root.querySelectorAll('.mk-seg[data-g=by] button'),function(b){b.setAttribute('aria-pressed',b.dataset.by===st.by?'true':'false')});
 [].forEach.call(root.querySelectorAll('[data-only]'),function(el){el.classList.toggle('on',el.dataset.only.split(' ').indexOf(st.v)>-1)});
 [].forEach.call(root.querySelectorAll('[data-sw]'),function(el){el.hidden=el.dataset.sw!==st.w||(st.c&&el.dataset.c&&el.dataset.c!==st.c)});
 var ks=kinds(),hasFlow=ks.some(function(k){return D&&D.kinds[k]&&D.kinds[k][1]==='new postings'}),
     hasLoc=ks.indexOf('country')>-1||ks.indexOf('city')>-1;
 $('fStackL').hidden=ks.indexOf('vendor')<0;$('fLevelL').hidden=!hasFlow;$('fCountryL').hidden=!(hasFlow||hasLoc);
 $('fTypeL').hidden=ks.length<2;
 if(D){var t=$('fType'),cur=st.k;t.innerHTML='<option value="">All types</option>'+ks.map(function(k){return '<option value="'+k+'">'+esc(D.kinds[k][0])+'</option>'}).join('');t.value=cur}
 ['q','min','c','cc','lv'].forEach(function(k){var el=$('f'+{q:'Q',min:'Min',c:'Stack',cc:'Country',lv:'Level'}[k]);if(el&&document.activeElement!==el)el.value=st[k]||''});
}
function val(r){return st.by==='p'?r[6]:r[5]}
function rows(){var ks=kinds(),q=st.q.toLowerCase(),out=[];
 ROWS.forEach(function(r){var k=r[0];if(ks.indexOf(k)<0)return;if(st.k&&k!==st.k)return;if(String(r[2])!==st.w)return;
  var v=r[5]!==null?r[5]:r[6];if(st.dir==='up'&&!(v>0))return;if(st.dir==='down'&&!(v<0))return;
  if(q&&r[1].toLowerCase().indexOf(q)<0)return;if(st.min&&!(r[4]>=st.min))return;if(st.c&&r[7]!==st.c)return;
  if(st.cc){if(!((r[8]===st.cc&&!r[9])||r[9]===st.cc))return}else if(r[9])return;
  if(st.lv){if(r[10]!==st.lv)return}else if(r[10])return;
  out.push(r)});
 var f={n:1,t:0,b:3,a:4,d:5,p:6}[st.s];
 out.sort(function(x,y){var a,b;
  if(st.s==='n'||st.s==='t'){a=st.s==='n'?x[1]:D.kinds[x[0]][0];b=st.s==='n'?y[1]:D.kinds[y[0]][0];return st.desc?b.localeCompare(a):a.localeCompare(b)}
  if(f){a=x[f];b=y[f]}else{a=val(x);b=val(y)}
  if(a===null&&b===null)return 0;if(a===null)return 1;if(b===null)return -1;
  if(!f||f===5||f===6){a=Math.abs(a);b=Math.abs(b)}
  return st.desc?b-a:a-b});
 return out}
function ctx(r){var p=[];if(r[7])p.push(D.stacks[r[7]]||r[7]);if(r[0]==='city'&&r[8])p.push(D.places[r[8]]||r[8]);
 if(r[9])p.push('in '+(D.places[r[9]]||r[9]));if(r[10])p.push(D.levels[r[10]]||r[10]);return p.join(' · ')}
function table(){if(!D)return;var list=rows(),top=0;list.slice(0,shown).forEach(function(r){var v=val(r);if(v!==null)top=Math.max(top,Math.abs(v))});
 var body=list.slice(0,shown).map(function(r,i){var v=val(r),w=top&&v!==null?Math.max(3,Math.round(Math.abs(v)/top*100)):0,
  cls=(r[5]!==null?r[5]:r[6])>0?'up':'dn',c=ctx(r);
  return '<tr><td class="n rk">'+(i+1)+'</td><td class="nm">'+esc(r[1])+(c?'<small>'+esc(c)+'</small>':'')+'</td>'+
   '<td class="c-t">'+esc(D.kinds[r[0]][0])+'<br><span class="tag">'+esc(D.kinds[r[0]][1])+'</span></td>'+
   '<td class="n c-b">'+fmt(r[3])+'</td><td class="n c-a">'+fmt(r[4])+'</td><td class="n '+cls+'">'+sg(r[5])+'</td>'+
   '<td class="n '+cls+'">'+sg(r[6],1)+'</td><td class="c-bar"><div class="dv" aria-hidden="true"><i class="neg" style="width:'+(v<0?w:0)+'%"></i><i class="pos" style="width:'+(v>0?w:0)+'%"></i></div></td></tr>'}).join('');
 $('mkBody').innerHTML=body||'<tr><td colspan="8" class="mk-none">Nothing matches these filters. Try another window, country or level.</td></tr>';
 $('mkCount').textContent=list.length.toLocaleString('en')+' movers · '+(st.w==='7'?'last 7 days':'last 30 days')+' · ranked by '+(st.by==='p'?'% change':'size of change')+', largest first';
 $('mkMore').hidden=list.length<=shown;
 [].forEach.call(root.querySelectorAll('.mk-t th[data-s]'),function(th){th.removeAttribute('aria-sort');if(th.dataset.s===st.s)th.setAttribute('aria-sort',st.desc?'descending':'ascending')})}
function run(){chrome();table();save()}
function load(){if(D||st.v==='overview')return run();$('mkCount').textContent='Loading today’s board…';
 fetch('/index/board.json').then(function(r){return r.json()}).then(function(d){D=d;ROWS=d.rows;
  var cs=$('fCountry');cs.innerHTML='<option value="">All countries</option>'+Object.keys(d.places).sort(function(a,b){return d.places[a].localeCompare(d.places[b])}).map(function(c){return '<option value="'+c+'">'+esc(d.places[c])+'</option>'}).join('');
  var ls=$('fLevel');ls.innerHTML='<option value="">All levels</option>'+Object.keys(d.levels).map(function(l){return '<option value="'+l+'">'+esc(d.levels[l])+'</option>'}).join('');
  run()}).catch(function(){$('mkCount').textContent='Could not load the board. The same data is at /index.json.'})}
function go(v){var w=st.w,by=st.by;st=def();st.v=v;st.w=w;st.by=by;shown=50;load();var bar=root.querySelector('.mk-bar');if(bar&&bar.getBoundingClientRect().top<0)bar.scrollIntoView()}
root.addEventListener('click',function(e){var b=e.target.closest('button');if(!b||!root.contains(b))return;
 if(b.dataset.view){go(b.dataset.view);return}
 if(b.dataset.go){if(b.dataset.stack)st.c=b.dataset.stack;go(b.dataset.go);if(b.dataset.stack){st.c=b.dataset.stack;run()}return}
 var g=b.parentNode&&b.parentNode.dataset&&b.parentNode.dataset.g;
 if(g==='w'){st.w=b.dataset.w;shown=50;run();return}
 if(g==='dir'){st.dir=b.dataset.dir;run();return}
 if(g==='by'){st.by=b.dataset.by;st.s='';st.desc=1;run();return}
 if(b.id==='mkMore'){shown+=50;table();return}
 if(b.id==='mkReset'){var v=st.v,w=st.w;st=def();st.v=v;st.w=w;run();return}
 if(b.id==='mkFilters'){var c=b.closest('.mk-ctl');c.classList.toggle('open');b.setAttribute('aria-expanded',c.classList.contains('open'))}});
[['fQ','q'],['fMin','min'],['fType','k'],['fStack','c'],['fCountry','cc'],['fLevel','lv']].forEach(function(p){var el=$(p[0]);
 el.addEventListener('input',function(){st[p[1]]=p[1]==='min'?(parseInt(el.value,10)||0):el.value;shown=50;run()})});
[].forEach.call(root.querySelectorAll('.mk-t th[data-s]'),function(th){th.addEventListener('click',function(){var f=th.dataset.s;
 if(st.s===f)st.desc=st.desc?0:1;else{st.s=f;st.desc=(f==='n'||f==='t')?0:1}table();save()})});
load();})();
"""


def render(s: dict, base_url: str) -> dict:
    url = f"{base_url}/index"
    c7, c30, c90 = s["chg"].get("7"), s["chg"].get("30"), s["chg"].get("90")
    lines = commentary(s)
    title = job_hubs.fit_title("Job market today: daily movers and losers")
    desc = job_hubs.fit_description(
        "The live job market today: which roles, skills, tech, places, employers and visa sponsors are rising "
        f"and falling. Hiring Index {s['index']:.1f} ({_signed(c30)} in 30 days).",
        "Updated daily from employer job boards.")
    rows = all_rows(s)
    views = {v: kinds for v, _, kinds in VIEWS}

    def _bd(w):
        return ((s.get("chg_base") or {}).get(w) or {}).get("d")

    def kpi(val, label, base=None):
        cls = "" if val is None else (" up" if val > 0 else " dn" if val < 0 else "")
        return f'<div class="mk-kpi"><b class="{cls.strip()}">{_signed(val)}</b><span>{label}{f"<br><small>since {_e(base)}</small>" if base else ""}</span></div>'
    tabs = "".join(f'<button type="button" role="tab" data-view="{v}" aria-selected="{"true" if v == "overview" else "false"}">{_e(l)}</button>'
                   for v, l, _ in VIEWS)
    tiles = "".join([
        _tile("tech", "Tech being adopted and dropped", rows, ["vendor"], "pct", "Change in share of mentions within each stack."),
        _tile("skills", "Skills", rows, ["skill"], "pct", "Change in share of all skill mentions."),
        _tile("roles", "Roles", rows, ["subrole"], "delta", "New postings against the window before."),
        _tile("experience", "Experience levels", rows, ["level"], "delta", "Open roles on the same employers."),
        _tile("work", "Work setup and contract", rows, ["arrangement", "employment"], "delta", "New postings."),
        _tile("locations", "Countries", rows, ["country"], "delta", "Open roles on the same employers."),
        _tile("locations", "Cities", rows, ["city"], "delta", "Open roles on the same employers."),
        _tile("employers", "Employers", rows, ["employer"], "delta", "Open roles; fewer is not a layoff."),
        _tile("visa", "Visa sponsorship", rows, ["sponsorship", "visa"], "delta", "Only what postings state."),
        _tile("education", "Education asked", rows, ["education"], "delta", "New postings."),
        _tile("industries", "Industries", rows, ["domain", "sector"], "delta", "New postings and open roles."),
        _tile("experience", "Years of experience asked", rows, ["experience"], "delta", "New postings."),
    ])
    level = s.get("level")
    body = f"""
<div class="mk" id="mk" data-views='{_e(json.dumps(views))}'>
<nav class="hub-crumbs"><a href="/">Employed</a> / Job market today</nav>
<p class="mk-eyebrow">Live · updated daily · as of <time datetime="{_e(s['as_of'])}">{_e(s['as_of'])}</time></p>
<h1>The job market today</h1>
<p class="mk-sub">Which roles, skills, tech, places, employers and visa sponsors are rising and falling, read every day from employers' own job boards.</p>
{index_chart.render(s['series'])}
<div class="mk-kpis">
{kpi(c7, "7 days", _bd("7"))}{kpi(c30, "30 days", _bd("30"))}{kpi(c90, "90 days", _bd("90"))}
<div class="mk-kpi"><b>{len(rows):,}</b><span>movers tracked today</span></div>
</div>
<p class="mk-tldr">{_e(lines[0] if lines else '')}</p>
<p class="mk-b2b">For investors, recruiters and strategy teams: every number here is available per employer, peer set, ticker and market by <a href="/intel">API, MCP and daily datasets</a>, self-serve.</p>
<div class="mk-bar"><div class="mk-tabs" role="tablist" aria-label="Views">{tabs}</div>
<div class="mk-seg" data-g="w" role="group" aria-label="Window"><button type="button" data-w="7" aria-pressed="true">7 days</button><button type="button" data-w="30" aria-pressed="false">30 days</button></div></div>

<section class="mk-panel" data-only="overview">
<div class="mk-grid">{tiles}</div>
<h2>What changed</h2>
{''.join(f'<p class="hub-lede">{_e(x)}</p>' for x in lines)}
</section>

<section class="mk-panel" data-only="tech"><h2>What companies are adopting and moving away from</h2>
<p class="mk-lede">Each product's share of its stack's mentions in live job postings, on employers read on both dates.</p>{_stack_cards(s)}</section>
<section class="mk-panel" data-only="skills"><h2>Skills employers ask for more and less</h2><p class="mk-lede">Change in each skill's share of all skill mentions, on employers read on both dates.</p></section>
<section class="mk-panel" data-only="roles"><h2>Roles in vogue and going out of fashion</h2><p class="mk-lede">Role families by open roles on the same employers, and specific roles by new postings against the window before. Narrow by country or experience level.</p></section>
<section class="mk-panel" data-only="experience"><h2>Experience levels</h2><p class="mk-lede">Seniority by open roles on the same employers, and years of experience asked by new postings.</p></section>
<section class="mk-panel" data-only="work"><h2>Work setup and contract type</h2><p class="mk-lede">Remote, hybrid and on-site, and full-time, contract and internship postings, against the window before.</p></section>
<section class="mk-panel" data-only="education"><h2>Education asked</h2><p class="mk-lede">The minimum education postings ask for, against the window before.</p></section>
<section class="mk-panel" data-only="locations"><h2>Locations</h2><p class="mk-lede">Countries and cities by open roles on the same employers. Pick a country to see only its cities.</p></section>
<section class="mk-panel" data-only="employers"><h2>Employers</h2><p class="mk-lede">Employers with at least 30 advertised roles at the start of the window. Fewer advertised roles is not a layoff.</p>
{"".join(f'<p class="mk-note">{_e(t)}</p>' for t in (held_back_text(s, w) for w in WINDOWS) if t)}</section>
<section class="mk-panel" data-only="visa"><h2>Visa sponsorship</h2><p class="mk-lede">Only what postings state. Inferred sponsorship is never counted here.</p>
<h3>Employers stating sponsorship on the most roles today</h3>{_visa_leaders(s.get('visa_leaders') or [])}</section>
<section class="mk-panel" data-only="industries"><h2>Industries</h2><p class="mk-lede">Sectors by open roles, and industries by new postings.</p></section>
<section class="mk-panel" data-only="all"><h2>Every mover</h2><p class="mk-lede">Everything on this page in one list. Filter by type, country, level or stack.</p></section>

<section class="mk-panel" data-only="tech skills roles experience work education locations employers visa industries all" id="mkExplorer">
<form class="mk-ctl" onsubmit="return false">
<label class="mk-q">Search<input id="fQ" type="search" placeholder="Filter by name" autocomplete="off"></label>
<div class="mk-seg" data-g="dir" role="group" aria-label="Direction"><button type="button" data-dir="" aria-pressed="true">All</button><button type="button" data-dir="up" aria-pressed="false">Rising</button><button type="button" data-dir="down" aria-pressed="false">Falling</button></div>
<button type="button" class="mk-btn mk-morefilters" id="mkFilters" aria-expanded="false">Filters</button>
<label class="mk-opt" id="fTypeL">Type<select id="fType"><option value="">All types</option></select></label>
<label class="mk-opt" id="fStackL">Stack<select id="fStack"><option value="">All stacks</option>{''.join(f'<option value="{c}">{_e(l)}</option>' for c, l in STACK_LABEL.items())}</select></label>
<label class="mk-opt" id="fCountryL">Country<select id="fCountry"><option value="">All countries</option></select></label>
<label class="mk-opt" id="fLevelL">Level<select id="fLevel"><option value="">All levels</option></select></label>
<label class="mk-opt">Min now<input id="fMin" type="number" min="0" inputmode="numeric" placeholder="0"></label>
<div class="mk-seg mk-opt" data-g="by" role="group" aria-label="Rank by"><button type="button" data-by="d" aria-pressed="true">By size</button><button type="button" data-by="p" aria-pressed="false">By %</button></div>
<button type="button" class="mk-btn mk-opt" id="mkReset">Reset</button>
</form>
<p class="mk-count" id="mkCount" aria-live="polite"></p>
<div class="ix-scroll"><table class="mk-t"><thead><tr><th class="n rk">#</th><th data-s="n">Name</th><th class="c-t" data-s="t">Type</th>
<th class="n c-b" data-s="b">Then</th><th class="n c-a" data-s="a">Now</th><th class="n" data-s="d">Change</th><th class="n" data-s="p">%</th><th class="c-bar"><span class="sr-only">Change bar</span></th></tr></thead>
<tbody id="mkBody"></tbody></table></div>
<p><button type="button" class="mk-btn" id="mkMore" hidden>Show 50 more</button></p>
<p class="mk-note">Need this for one employer, a peer set or a ticker, with history? <a href="/intel">Hiring intelligence</a> gives the same panel by API and MCP.</p>
<noscript><p>The full board is at <a href="/index/board.json">/index/board.json</a>.</p></noscript>
</section>

<section class="mk-cta"><h2>Want this for your market, competitors or portfolio?</h2>
<p>Everything here comes from the same daily panel behind Employed's hiring intelligence: per-employer series, peers, stacks, locations and visa signals, by API, MCP and bulk datasets. Try it yourself, no demo call needed.</p>
<p><a class="btn primary" href="/intel">Explore hiring intelligence</a> <a class="btn" href="/docs">API docs</a> <a class="btn" href="/index/board.json">Today's board (JSON)</a></p></section>
<h2>Method</h2>
<p class="hub-lede" id="method">{_e(method_text(s))} Open roles are advertised roles on the same employers on both dates, read from
employers' own applicant-tracking systems; a drop is fewer postings, never a layoff. New postings count roles by the employer's
own posted date in this window against the window before. Skill and product shares are of all mentions on employers read on both
dates. Everything here is rebuilt once a day.</p>
<p class="hub-lede" id="corrections">{_e(corrections_text())}</p>
<p class="hub-meta" id="licence">Licence: the data on this page is <a rel="license" href="{LICENSE_URL}">{LICENSE_NAME}</a>. Reuse it freely, including commercially, with the attribution "{_e(ATTRIBUTION)}" and a link.</p>
<p class="hub-meta">Data: <a href="/index.json">/index.json</a> · <a href="/index/board.json">/index/board.json</a> · <a href="/index.csv">/index.csv</a> · <a href="/index.md">/index.md</a> · <a href="/index/feed.xml">RSS</a> · <a href="/index/archive">Monthly issues</a> · <a href="/index/skills">Skills</a> · <a href="/index/sectors">Sectors</a> · <a href="/index/vendors">Vendors</a>.</p>
</div>
<script>{MK_JS}{index_chart.JS}</script>
"""
    faq = quick_answers(s)
    first = s["series"][0]["d"] if s.get("series") else s["as_of"]
    dataset = {
        "@context": "https://schema.org", "@type": "Dataset", "@id": url + "#dataset",
        "name": "Employed Hiring Index",
        "alternateName": ["Job market today", "Daily hiring index", "Job postings index"],
        "description": desc + " A same-store index (base 100) of advertised roles on employers' own job boards, "
                       "with daily movers by role, skill, technology, country, city, employer, education, "
                       "work setup and stated visa sponsorship.",
        "url": url, "dateModified": s["as_of"], "temporalCoverage": f"{first}/{s['as_of']}",
        "spatialCoverage": {"@type": "Place", "name": "Worldwide"},
        "isAccessibleForFree": True,
        "license": LICENSE_URL,
        "usageInfo": url + "#licence",
        "inLanguage": "en",
        "keywords": ["job market", "hiring trends", "job postings", "labour market", "in-demand skills",
                     "visa sponsorship", "tech hiring", "hiring index"],
        "measurementTechnique": "Same-store count of advertised roles read daily from employers' applicant-tracking systems",
        "variableMeasured": [
            {"@type": "PropertyValue", "name": "Hiring Index (base 100)", "value": round(float(s["index"]), 2)},
            *({"@type": "PropertyValue", "name": f"Change over {w} days", "value": s["chg"][w], "unitText": "percent"}
              for w in ("7", "30", "90") if s["chg"].get(w) is not None)],
        "creator": {"@type": "Organization", "name": "Employed by Guaq AI", "url": base_url + "/"},
        "publisher": {"@type": "Organization", "name": "Employed by Guaq AI", "url": base_url + "/"},
        "citation": cite(s, base_url),
        "distribution": [
            {"@type": "DataDownload", "encodingFormat": "application/json", "contentUrl": f"{base_url}/index.json"},
            {"@type": "DataDownload", "encodingFormat": "application/json", "contentUrl": f"{base_url}/index/board.json"},
            {"@type": "DataDownload", "encodingFormat": "text/csv", "contentUrl": f"{base_url}/index.csv"},
            {"@type": "DataDownload", "encodingFormat": "text/markdown", "contentUrl": f"{base_url}/index.md"},
            {"@type": "DataDownload", "encodingFormat": "application/rss+xml", "contentUrl": f"{base_url}/index/feed.xml"}]}
    jsonld = [
        dataset,
        {"@context": "https://schema.org", "@type": "WebPage", "@id": url, "url": url, "name": title,
         "dateModified": s["as_of"], "mainEntity": {"@id": url + "#dataset"},
         "speakable": {"@type": "SpeakableSpecification", "cssSelector": [".mk-tldr", ".mk-faq"]}},
        {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Employed", "item": base_url + "/"},
            {"@type": "ListItem", "position": 2, "name": "Hiring Index", "item": url}]},
        {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]},
    ]
    body = body.replace("<h2>Method</h2>", _answers_html(faq) + "\n<h2>Method</h2>", 1)
    head = (f'<link rel="alternate" type="text/markdown" href="{base_url}/index.md" title="Hiring Index as Markdown">'
            f'<link rel="alternate" type="application/json" href="{base_url}/index.json">'
            f'<link rel="alternate" type="application/rss+xml" href="{base_url}/index/feed.xml" title="Employed Hiring Index">'
            f'<link rel="alternate" type="text/csv" href="{base_url}/index.csv">'
            f'<link rel="license" href="{LICENSE_URL}">'
            # Highwire Press tags: what Google Scholar and reference managers read to cite a page.
            f'<meta name="citation_title" content="Employed Hiring Index ({_e(s["as_of"])})">'
            '<meta name="citation_author" content="Employed by Guaq AI">'
            f'<meta name="citation_publication_date" content="{_e(s["as_of"].replace("-", "/"))}">'
            f'<meta name="citation_public_url" content="{url}">'
            '<meta name="citation_publisher" content="Employed by Guaq AI">'
            f'<meta name="dc.rights" content="{LICENSE_NAME}">')
    return {"title": title, "description": desc, "canonical": url, "jsonld": jsonld, "head_extra": head,
            "body": f"<style>{IX_CSS}{MK_CSS}{index_chart.CSS}</style>" + body}


# --------------------------------------------------------------------------- discovery
# Answer engines (ChatGPT search, Perplexity, Copilot, Google's AI answers) quote a page when
# it holds a short, dated, self-contained sentence that answers the question asked, and they
# find it through Bing (IndexNow), the sitemap, llms.txt and schema.org. So every number a
# searcher might ask about ("is hiring slowing", "which skills are in demand") is written
# out here once, with its date and source in the sentence, and reused by the page's visible
# answers, its FAQPage schema, /index.md and llms.txt. Only what the snapshot holds; a
# question with no data today is left out, never filled with a guess.
SOURCE = "the Employed Hiring Index (jobs.guaqai.me/index)"
# The data is published under CC BY 4.0: anyone may reuse it, including commercially, with
# attribution and a link. Said on the page, in every machine format and in the schema, because
# answer engines and dataset indexes cite what they are told they may cite.
LICENSE_URL = "https://creativecommons.org/licenses/by/4.0/"
LICENSE_NAME = "CC BY 4.0"
ATTRIBUTION = "Employed Hiring Index by Employed by Guaq AI, jobs.guaqai.me/index"
WEBSUB_HUB = "https://pubsubhubbub.appspot.com/"


def _names(rows, key, n=3, fmt=None) -> str:
    out = [(fmt or (lambda r: str(r.get(key))))(r) for r in (rows or [])[:n] if r.get(key)]
    if len(out) > 1:
        return ", ".join(out[:-1]) + " and " + out[-1]
    return out[0] if out else ""


def quick_answers(s: dict) -> list[tuple[str, str]]:
    d, c7, c30 = s["as_of"], s["chg"].get("7"), s["chg"].get("30")
    out = []
    if c7 is not None:
        out.append(("Is hiring going up or down right now?",
                    f"As of {d}, advertised roles on the same employers {_tone(c7, 'held flat')} {_signed(c7)} over 7 days{_since(s, 7, True)}"
                    + (f" and moved {_signed(c30)} over 30 days{_since(s, 30, True)}" if c30 is not None else "")
                    + f", according to {SOURCE}, which reads {s['index']:.1f}{_base_text(s)}. "
                    "It counts roles on employers' own job boards, so a fall means fewer postings, not layoffs."))
    sk = (s.get("skills") or {}).get("30") or (s.get("skills") or {}).get("7") or {}
    up = _names(sk.get("emerging"), "skill")
    if up:
        out.append(("Which skills are employers asking for more?",
                    f"Over the last 30 days to {d}, the skills gaining the most share of job-posting mentions were "
                    f"{up}, according to {SOURCE}."))
    down = _names(sk.get("declining"), "skill")
    if down:
        out.append(("Which skills are employers asking for less?",
                    f"Over the last 30 days to {d}, the skills losing the most share of job-posting mentions were "
                    f"{down}, according to {SOURCE}."))
    ro = ((s.get("roles") or {}).get("30") or {}).get("surges") or []
    if ro:
        ro = sorted(ro, key=lambda r: -(r.get("delta") or 0))
        names = _names(ro, "key", fmt=lambda r: f"{_role_name(r['key'])} ({_signed(r.get('pct'))})")
        out.append(("Which jobs are growing fastest?",
                    f"Over the last 30 days to {d}, the role families adding the most advertised roles were {names}, "
                    f"according to {SOURCE}."))
    co = ((s.get("countries") or {}).get("30") or {}).get("surges") or []
    if co:
        names = _names(co, "key", fmt=lambda r: f"{place(r['key'])} ({_signed(r.get('pct'))})")
        out.append(("Which countries are hiring more?",
                    f"Over the last 30 days to {d}, the countries with the largest rise in advertised roles were "
                    f"{names}, according to {SOURCE}."))
    cm = ((s.get("companies_movers") or {}).get("30") or (s.get("companies_movers") or {}).get("7") or {}).get("surges") or []
    if cm:
        names = _names(cm, "group", fmt=lambda r: f"{r['group']} ({int(r.get('before') or 0):,} to {int(r.get('after') or 0):,})")
        out.append(("Which companies are hiring the most right now?",
                    f"As of {d}, the employers adding the most advertised roles were {names}, according to {SOURCE}."))
    vl = sorted(s.get("visa_leaders") or [], key=lambda r: -(r.get("stated_yes") or 0))
    if vl:
        names = _names(vl, "g", fmt=lambda r: f"{r['g']} ({int(r.get('stated_yes') or 0):,} roles)")
        out.append(("Which companies sponsor visas?",
                    f"As of {d}, the employers whose job postings state visa sponsorship on the most roles were "
                    f"{names}, according to {SOURCE}. Only postings that say so are counted, never an estimate."))
    out += [("What is the Employed Hiring Index?",
             "A same-store index (base 100) of advertised roles on employers' own job boards and applicant-tracking "
             "systems, rebuilt every day by Employed by Guaq AI. Same-store means only employers read on both dates "
             "are compared, so adding new employers never moves it."),
            ("Does a falling index mean layoffs?",
             "No. It counts advertised roles. A lower count means fewer postings, which is not a headcount measure."),
            ("How do I cite this data?", cite(s))]
    return out


def cite(s: dict, base_url: str = "https://jobs.guaqai.me") -> str:
    return (f"Employed Hiring Index, {s['as_of']}. Employed by Guaq AI. {base_url}/index. "
            f"Licensed {LICENSE_NAME} ({LICENSE_URL}): free to reuse, including commercially, "
            "with this attribution and a link.")


def _answers_html(qa) -> str:
    return ('<section class="mk-faq" id="answers"><h2>Quick answers</h2>'
            + "".join(f'<h3>{_e(q)}</h3><p>{_e(a)}</p>' for q, a in qa) + "</section>")


INDEXNOW_TARGET: dict = {}   # {"base": ..., "key": ...}, set by dashboard.py
_INDEXNOW_SENT = {"as_of": None}


def index_urls(s: dict) -> list:
    return ["/index", "/index.md", "/index.json", "/index.csv"] + issue_urls(s)


def submit_indexnow(s: dict, post=None) -> int:
    """Tell Bing (and so ChatGPT search and Copilot), Yandex, Seznam and Naver that today's
    index is out, once per build day and only from production. The job and map hubs submit
    their own URLs; the index pages change on a different clock (once a day) and were never
    in that list."""
    import urllib.request
    if not INDEXNOW_TARGET or _INDEXNOW_SENT["as_of"] == s.get("as_of"):
        return 0
    if post is None and not job_hubs._indexnow_enabled():
        return 0
    _INDEXNOW_SENT["as_of"] = s.get("as_of")
    base, key = INDEXNOW_TARGET["base"], INDEXNOW_TARGET["key"]
    host = base.split("://", 1)[-1].split("/", 1)[0]
    urls = [base + u for u in index_urls(s)]
    body = json.dumps({"host": host, "key": key, "keyLocation": f"{base}/{key}.txt", "urlList": urls}).encode("utf-8")
    req = urllib.request.Request("https://api.indexnow.org/indexnow", data=body, method="POST",
                                 headers={"Content-Type": "application/json; charset=utf-8"})
    try:
        (post or urllib.request.urlopen)(req, timeout=30)
        return len(urls)
    except Exception as e:      # noqa: BLE001
        log.warning("hiring index: IndexNow submit failed: %s", e)
        return 0


def to_csv(s: dict) -> str:
    """Today's board as CSV: what spreadsheet users and dataset indexes take most readily."""
    import csv
    import io
    # The licence rides in a column, not a "#" comment line: spreadsheets and pandas take a
    # comment line for the header row.
    cols = ["as_of", "kind", "name", "window_days", "direction", "before", "after", "change", "change_pct",
            "license", "base_date"]
    lic = f"{LICENSE_NAME}; cite: {ATTRIBUTION}"
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(cols)
    for n in CHANGE_WINDOWS:       # the headline index itself: base value, value now, percent, base date
        b, c = (s.get("chg_base") or {}).get(str(n)) or {}, s["chg"].get(str(n))
        w.writerow([s["as_of"], "index", "Employed Hiring Index", n,
                    "" if c is None else "up" if c > 0 else "down" if c < 0 else "flat", b.get("index"), s["index"],
                    None if b.get("index") is None else round(s["index"] - b["index"], 2), c, lic, b.get("d")])
    for r in board_rows(s):
        w.writerow([s["as_of"], r["kind"], r["name"], r["w"], r["dir"], r.get("before"), r.get("after"),
                    r.get("delta"), r.get("pct"), lic, r.get("since")])
    return out.getvalue()


_WEBSUB_SENT: dict = {}


def ping_websub(feeds: list, post=None, day: str = "") -> int:
    """WebSub (PubSubHubbub) publish ping: Google and other feed readers fetch a feed within
    minutes of the ping instead of on their own schedule. Google ignores IndexNow, so this is
    the push that reaches Google (and so Gemini). Production only, like IndexNow."""
    import urllib.parse
    import urllib.request
    if post is None and not job_hubs._indexnow_enabled():
        return 0
    sent = 0
    for f in feeds:
        if _WEBSUB_SENT.get(f) == day:
            continue
        _WEBSUB_SENT[f] = day
        body = urllib.parse.urlencode({"hub.mode": "publish", "hub.url": f}).encode()
        req = urllib.request.Request(WEBSUB_HUB, data=body, method="POST",
                                     headers={"Content-Type": "application/x-www-form-urlencoded"})
        try:
            (post or urllib.request.urlopen)(req, timeout=20)
            sent += 1
        except Exception as e:      # noqa: BLE001
            log.warning("hiring index: WebSub ping failed for %s: %s", f, e)
    return sent


def announce(s: dict) -> None:
    """Once per build day: IndexNow for Bing-family engines, WebSub for Google."""
    submit_indexnow(s)
    if INDEXNOW_TARGET:
        ping_websub([INDEXNOW_TARGET["base"] + "/index/feed.xml"], day=s.get("as_of") or "")


def to_json(s: dict) -> str:
    return json.dumps({"license": LICENSE_URL, "attribution": ATTRIBUTION, "as_of": s["as_of"], "index": s["index"], "change_pct": s["chg"], "change_base": s.get("chg_base") or {},
                       "corrections": CORRECTIONS, "series": s["series"], "commentary": commentary(s),
                       "movers": s["companies_movers"], "countries": s["countries"],
                       "skills": s["skills"], "stacks": stacks_view(s), "flow": s.get("flow", []), "roles": s.get("roles", {}), "levels": s.get("levels", {}), "visa_movers": s.get("visa_movers", {}), "visa_leaders": s.get("visa_leaders", []), "board": board_rows(s), "method": method_text(s)}, default=str)


def to_markdown(s: dict, base_url: str = "https://jobs.guaqai.me") -> str:
    """The page as Markdown for answer engines and LLM tools: the headline, the dated quick
    answers (the same sentences as the page and its FAQ schema), the top movers and how to cite."""
    out = [f"# Employed Hiring Index ({s['as_of']})", "",
           f"Index {s['index']:.1f}{_base_text(s)}. "
           + ", ".join(f"{w}d {_signed(s['chg'].get(str(w)))}{_since(s, w)}" for w in CHANGE_WINDOWS) + ".", ""]
    out += [f"- {x}" for x in commentary(s)]
    out += ["", "## Quick answers", ""]
    for q, a in quick_answers(s):
        out += [f"### {q}", "", a, ""]
    cm = (s.get("companies_movers") or {}).get("7") or {}
    for label, rows in (("Employers adding the most advertised roles (7 days)", cm.get("surges")),
                        ("Employers advertising fewer roles (7 days)", cm.get("declines"))):
        if rows:
            out += [f"## {label}", "", *([held_back_text(s, 7), ""] if held_back_text(s, 7) else []), "| Employer | Then | Now | Change |", "|---|---:|---:|---:|"]
            out += [f"| {r.get('group')} | {int(r.get('before') or 0):,} | {int(r.get('after') or 0):,} | {_signed(r.get('pct'))} |"
                    for r in rows[:10]]
            out.append("")
    out += ["## Method", "", "Advertised roles on employer career boards; a drop is not a layoff. " + method_text(s), "",
            corrections_text(), "",
            "## Cite and reuse", "", cite(s, base_url), "",
            f"Data: {base_url}/index.json · {base_url}/index/board.json · {base_url}/index.csv · {base_url}/index/feed.xml"]
    return "\n".join(out) + "\n"


def llms_lines(base_url: str, s: dict | None = None) -> str:
    out = (f"- [Employed Hiring Index]({base_url}/index.md): daily same-store index of advertised roles "
           f"on employer career boards, with movers by role, skill, technology, country, employer and stated "
           f"visa sponsorship ({base_url}/index.json, {base_url}/index.csv). Data licensed {LICENSE_NAME}: "
           f"reuse and cite with \"{ATTRIBUTION}\".\n")
    if s:
        out += "".join(f"  - {q} {a}\n" for q, a in quick_answers(s)[:4])
    return out


def to_rss(s: dict, base_url: str) -> str:
    """One item per build day is enough for a reader; the body is today's commentary."""
    from email.utils import format_datetime
    import datetime as _dt
    d = _dt.datetime.fromisoformat(s["as_of"]).replace(tzinfo=_dt.timezone.utc)
    items = (f"<item><title>Hiring Index {_e(s['as_of'])}: {s['index']:.1f}</title>"
             f"<link>{base_url}/index</link><guid isPermaLink=\"false\">hiring-index-{_e(s['as_of'])}</guid>"
             f"<pubDate>{format_datetime(d)}</pubDate>"
             f"<description>{_e(' '.join(commentary(s)))}</description></item>")
    return ('<?xml version="1.0" encoding="UTF-8"?><rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel>'
            f"<title>Employed Hiring Index</title><link>{base_url}/index</link>"
            f'<atom:link rel="self" type="application/rss+xml" href="{base_url}/index/feed.xml"/>'
            f'<atom:link rel="hub" href="{WEBSUB_HUB}"/>'
            f"<copyright>{LICENSE_NAME}: {_e(ATTRIBUTION)}</copyright>"
            "<description>Daily same-store index of advertised roles.</description>" + items +
            "</channel></rss>")


def teaser(s: dict) -> str:
    """A compact live block for /intel: the index, its changes and a sparkline, linking to /index."""
    c7, c30 = s["chg"].get("7"), s["chg"].get("30")
    return (f'<section class="hx-teaser"><h2>The Employed Hiring Index, today</h2>'
            f'<p><b>{s["index"]:.1f}</b> (base 100) &middot; 7 days {_signed(c7)} &middot; 30 days {_signed(c30)} '
            f'&middot; as of {_e(s["as_of"])}</p>{_spark(s["series"][-60:], 640, 90)}'
            f'<p><a href="/index">Movers, countries, skills and commentary &rarr;</a></p></section>')


# --------------------------------------------------------------------------- archive pages
SECTIONS = ("skills", "sectors", "vendors")


def issue_urls(s: dict) -> list:
    return (["/index/archive"] + [f"/index/{x}" for x in SECTIONS]
            + [f"/index/{m}" for m in sorted((s.get("issues") or {}), reverse=True)] + vs_urls(s))


def render_archive(s: dict, base_url: str) -> dict:
    issues = s.get("issues") or {}
    rows = "".join(
        f'<tr><td><a href="/index/{_e(m)}">{_e(m)}</a></td><td class="n">{i["open"]:.1f}</td>'
        f'<td class="n">{i["close"]:.1f}</td><td class="n">{_signed(i.get("change_pct"))}</td></tr>'
        for m, i in sorted(issues.items(), reverse=True))
    daily = "".join(
        f'<tr><td>{_e(d)}</td><td class="n">{p["index"]:.1f}</td></tr>' for d, p in (s.get("daily") or []))
    body = (f"<style>{IX_CSS}</style>"
            '<nav class="hub-crumbs"><a href="/">Employed</a> / <a href="/index">Hiring Index</a> / Archive</nav>'
            "<h1>Hiring Index archive: every published issue</h1>"
            '<p class="hub-lede">Each month is published once, after it ends, and never rewritten. '
            "Each day's headline is the value we published that day.</p>"
            "<h2>Monthly issues</h2>"
            + (f'<div class="ix-scroll"><table class="ix-t"><thead><tr><th>Month</th><th class="n">Open</th><th class="n">Close</th>'
               f'<th class="n">Change</th></tr></thead><tbody>{rows}</tbody></table>' if rows else
               '<p class="hub-meta">The first monthly issue is published when a full month of data exists.</p>')
            + "<h2>Daily headlines</h2>"
            + (f'<div class="ix-scroll"><table class="ix-t"><thead><tr><th>Date</th><th class="n">Index</th></tr></thead>'
               f"<tbody>{daily}</tbody></table>" if daily else ""))
    url = f"{base_url}/index/archive"
    return {"title": job_hubs.fit_title("Hiring Index archive: monthly issues"),
            "description": job_hubs.fit_description(
                "Every published issue of the Employed Hiring Index, one per month, never rewritten.",
                "Daily headline values included."),
            "canonical": url, "body": body,
            "jsonld": [{"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Employed", "item": base_url + "/"},
                {"@type": "ListItem", "position": 2, "name": "Hiring Index", "item": base_url + "/index"},
                {"@type": "ListItem", "position": 3, "name": "Archive", "item": url}]}]}


def render_issue(s: dict, month: str, base_url: str) -> dict | None:
    i = (s.get("issues") or {}).get(month)
    if not i:
        return None
    url = f"{base_url}/index/{month}"
    body = (f"<style>{IX_CSS}</style>"
            f'<nav class="hub-crumbs"><a href="/">Employed</a> / <a href="/index">Hiring Index</a> / '
            f'<a href="/index/archive">Archive</a> / {_e(month)}</nav>'
            f"<h1>Hiring Index, {_e(month)}: advertised roles {_signed(i.get('change_pct'))}</h1>"
            f'<p class="ix-tldr">{_e(i["commentary"])}</p>'
            f'<div class="hub-stats"><div class="hub-stat"><b>{i["open"]:.1f}</b><span>Open</span></div>'
            f'<div class="hub-stat"><b>{i["close"]:.1f}</b><span>Close</span></div>'
            f'<div class="hub-stat"><b>{i["high"]["index"]:.1f}</b><span>High, {_e(i["high"]["d"])}</span></div>'
            f'<div class="hub-stat"><b>{i["low"]["index"]:.1f}</b><span>Low, {_e(i["low"]["d"])}</span></div></div>'
            f"{_spark(i['series'])}"
            '<p class="hub-lede">This issue was published once after the month ended and is not revised. '
            'It counts advertised roles on the same employers, not headcount; a fall is not a layoff. '
            'See <a href="/blogs/how-the-employed-hiring-index-works">how the index works</a>.</p>')
    return {"title": job_hubs.fit_title(f"Hiring Index {month}: monthly issue"),
            "description": job_hubs.fit_description(
                f"Employed Hiring Index for {month}: {_signed(i.get('change_pct'))}, from {i['open']:.1f} to "
                f"{i['close']:.1f}.", "Same-store advertised roles on employer career boards."),
            "canonical": url, "body": body,
            "jsonld": [{"@context": "https://schema.org", "@type": "Article",
                        "headline": f"Employed Hiring Index, {month}", "url": url,
                        "datePublished": i["series"][-1]["d"],
                        "author": {"@type": "Organization", "name": "Employed by Guaq AI"}},
                       {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
                           {"@type": "ListItem", "position": 1, "name": "Employed", "item": base_url + "/"},
                           {"@type": "ListItem", "position": 2, "name": "Hiring Index", "item": base_url + "/index"},
                           {"@type": "ListItem", "position": 3, "name": month, "item": url}]}]}


# --------------------------------------------------------------------------- section pages
def _sector_table(rows) -> str:
    if not rows:
        return '<p class="hub-meta">No sector data today.</p>'
    body = "".join(
        f'<tr><td>{_e(r.get("name") or "")}</td><td class="n">{int(r.get("open_roles") or 0):,}</td>'
        f'<td class="n">{_signed(r.get("chg_7_pct"))}</td><td class="n">{_signed(r.get("chg_30_pct"))}</td></tr>'
        for r in rows)
    return ('<div class="ix-scroll"><table class="ix-t"><thead><tr><th>Sector</th><th class="n">Open roles</th>'
            '<th class="n">7 days</th><th class="n">30 days</th></tr></thead>'
            f"<tbody>{body}</tbody></table></div>")


def _vendor_table(rows) -> str:
    body = "".join(
        f'<tr><td>{_e(skill_label(r["skill"]))}</td><td class="n">{r["share_now_pct"]:.1f}%</td>'
        f'<td class="n">{r["share_change_pts"]:+.2f} pts</td></tr>' for r in rows)
    return ('<div class="ix-scroll"><table class="ix-t"><thead><tr><th>Product</th><th class="n">Share</th>'
            f'<th class="n">30-day change</th></tr></thead><tbody>{body}</tbody></table></div>')


def render_section(s: dict, kind: str, base_url: str) -> dict | None:
    if kind not in SECTIONS:
        return None
    url = f"{base_url}/index/{kind}"
    if kind == "skills":
        h1 = "Skills employers are asking for more and less"
        k7, k30 = s["skills"]["7"], s["skills"]["30"]
        main = (f'<div class="ix-grid"><section><h2>Gaining share, 30 days</h2>{_skill_table(k30["emerging"])}</section>'
                f'<section><h2>Losing share, 30 days</h2>{_skill_table(k30["declining"])}</section>'
                f'<section><h2>Gaining share, 7 days</h2>{_skill_table(k7["emerging"])}</section>'
                f'<section><h2>Losing share, 7 days</h2>{_skill_table(k7["declining"])}</section></div>'
                f'<h2>Newly appearing in postings, 30 days</h2>{_skill_table(k30.get("new") or [])}')
        lede = ("Share of all skill mentions in advertised roles, on the employers we read on both dates. "
                "A rising share means employers are naming the skill more often relative to everything else.")
        desc = job_hubs.fit_description("Which skills employers are asking for more and less, by share of mentions.",
                                        "Daily from live job boards.")
    elif kind == "sectors":
        h1 = "Hiring by sector: where advertised roles are rising and falling"
        main = (_sector_table(s.get("sectors") or [])
                + '<p class="hub-meta">Same-store change in advertised roles. A sector whose employers are '
                  "classified by a name or role-mix rule rather than a published index is marked inferred in the API.</p>")
        lede = "Open roles and same-store change over 7 and 30 days for each sector."
        desc = job_hubs.fit_description("Advertised roles by sector with 7 and 30 day same-store change.",
                                        "Updated daily from employer career boards.")
    else:
        h1 = "Vendor and product share of hiring demand"
        cats = s.get("vendors") or {}
        pairs = vs_pairs(s)

        def compare_links(c):
            ls = [p for p in pairs if p[1] == c][:4]
            return ('<p class="hub-meta">Compare: ' + " · ".join(
                f'<a href="/index/vs/{_e(p[0])}">{_e(skill_label(p[2]["skill"]))} vs {_e(skill_label(p[3]["skill"]))}</a>'
                for p in ls) + "</p>") if ls else ""
        main = "".join(f"<section><h2>{_e(c.replace('_', ' ').title())}</h2>{_vendor_table(v)}{compare_links(c)}</section>"
                       for c, v in cats.items()) or '<p class="hub-meta">No vendor categories clear the minimum volume today.</p>'
        lede = ("How often job postings name each product within its category, and how that share moved over 30 days. "
                "This is share of hiring demand, not of revenue.")
        desc = job_hubs.fit_description("Which products employers name in job postings, by share within category.",
                                        "30 day change, updated daily.")
    nav = " · ".join(f'<a href="/index/{x}">{x.title()}</a>' for x in SECTIONS)
    body = (f"<style>{IX_CSS}</style>"
            '<nav class="hub-crumbs"><a href="/">Employed</a> / <a href="/index">Hiring Index</a> / '
            f"{_e(kind.title())}</nav><h1>{_e(h1)}</h1>"
            f'<p class="hub-lede">As of {_e(s["as_of"])}. {_e(lede)}</p>{main}'
            f'<p class="hub-meta">More: {nav} · <a href="/index">Index</a> · <a href="/index.json">JSON</a></p>')
    return {"title": job_hubs.fit_title(f"Hiring Index: {kind} trends"), "description": desc,
            "canonical": url, "body": body,
            "jsonld": [{"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Employed", "item": base_url + "/"},
                {"@type": "ListItem", "position": 2, "name": "Hiring Index", "item": base_url + "/index"},
                {"@type": "ListItem", "position": 3, "name": kind.title(), "item": url}]}]}


# --------------------------------------------------------------------------------------
# Head-to-head product pages: /index/vs/<a>-vs-<b>
# --------------------------------------------------------------------------------------
VS_MIN_MENTIONS = 50          # both products need this many mentions today, or the page is noise


def _vs_slug(skill: str) -> str:
    import re as _re
    return _re.sub(r"[^a-z0-9]+", "-", (skill or "").lower().replace("+", "p").replace("#", "sharp")).strip("-")


def _cat_label(cat: str) -> str:
    from vendors import category_label
    return category_label(cat)


def vs_pairs(s: dict) -> list:
    """(slug, category, leader row, other row): every pair in one category with enough mentions,
    the product with the larger share first, so each pair has exactly one URL."""
    out = []
    for cat, rows in (s.get("vendors") or {}).items():
        ok = [r for r in rows if (r.get("mentions_now") or 0) >= VS_MIN_MENTIONS and _vs_slug(r.get("skill"))]
        ok.sort(key=lambda r: -(r.get("share_now_pct") or 0))
        for i, a in enumerate(ok):
            for b in ok[i + 1:]:
                out.append((f"{_vs_slug(a['skill'])}-vs-{_vs_slug(b['skill'])}", cat, a, b))
    return out


def vs_lookup(s: dict, slug: str):
    """(canonical slug, category, a, b) for a slug in either order, else None."""
    for canon, cat, a, b in vs_pairs(s):
        if slug == canon or slug == f"{_vs_slug(b['skill'])}-vs-{_vs_slug(a['skill'])}":
            return canon, cat, a, b
    return None


def vs_urls(s: dict) -> list:
    return [f"/index/vs/{p[0]}" for p in vs_pairs(s)]


def _vs_sentence(s: dict, cat: str, a: dict, b: dict) -> str:
    la, lb = skill_label(a["skill"]), skill_label(b["skill"])
    gap = (a.get("share_now_pct") or 0) - (b.get("share_now_pct") or 0)
    return (f"On {s['as_of']}, job postings named {la} in {a['share_now_pct']:.1f}% of {_cat_label(cat)} "
            f"mentions and {lb} in {b['share_now_pct']:.1f}%, a gap of {gap:.1f} points. Over 30 days {la} moved "
            f"{a['share_change_pts']:+.2f} points and {lb} {b['share_change_pts']:+.2f}.")


VS_CSS = """
.vs-pair{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;margin:18px 0 8px}
.vs-card{border:2px solid var(--text);background:var(--surface);padding:16px 18px}
.vs-card .k{font:700 12px/1.2 'JetBrains Mono',monospace;text-transform:uppercase;letter-spacing:.06em;color:var(--muted)}
.vs-card b{display:block;font:800 clamp(30px,4vw,46px)/1.05 'Bricolage Grotesque',sans-serif;margin:6px 0}
.vs-card .m{color:var(--muted);font-size:14px}
.vs-card .up{color:#11823B}.vs-card .dn{color:#C2261C}
:root[data-theme=dark] .vs-card .up{color:#5FE08C}:root[data-theme=dark] .vs-card .dn{color:#FF8078}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]) .vs-card .up{color:#5FE08C}:root:not([data-theme=light]) .vs-card .dn{color:#FF8078}}
.vs-ans{font-size:17px;line-height:1.55;max-width:110ch}
.vs-more{display:flex;flex-wrap:wrap;gap:8px;padding:0;list-style:none}
.vs-more a{display:inline-block;padding:6px 10px;border:1px solid color-mix(in srgb,currentColor 35%,transparent);text-decoration:none}
.vs-more a:hover{border-color:currentColor}
@media (max-width:640px){.vs-pair{grid-template-columns:1fr}}
"""


def render_vs(s: dict, slug: str, base_url: str) -> dict | None:
    hit = vs_lookup(s, slug)
    if not hit:
        return None
    canon, cat, a, b = hit
    la, lb = skill_label(a["skill"]), skill_label(b["skill"])
    url = f"{base_url}/index/vs/{canon}"

    def card(r, label):
        ch = r.get("share_change_pts") or 0
        cls = "up" if ch > 0 else "dn" if ch < 0 else ""
        return (f'<div class="vs-card"><div class="k">{_e(label)}</div><b>{r["share_now_pct"]:.1f}%</b>'
                f'<div class="m">of {_e(_cat_label(cat))} mentions · <span class="{cls}">{ch:+.2f} pts</span> in 30 days · '
                f'{int(r.get("mentions_now") or 0):,} mentions</div></div>')

    answer = _vs_sentence(s, cat, a, b)
    others = [p for p in vs_pairs(s) if p[1] == cat and p[0] != canon][:12]
    more = "".join(f'<li><a href="/index/vs/{_e(p[0])}">{_e(skill_label(p[2]["skill"]))} vs '
                   f'{_e(skill_label(p[3]["skill"]))}</a></li>' for p in others)
    q = f"Is {la} or {lb} more in demand in job postings?"
    body = (f"<style>{IX_CSS}{VS_CSS}</style>"
            '<nav class="hub-crumbs"><a href="/">Employed</a> / <a href="/index">Hiring Index</a> / '
            f'<a href="/index/vendors">Vendors</a> / {_e(la)} vs {_e(lb)}</nav>'
            f"<h1>{_e(la)} vs {_e(lb)}: who employers are hiring for</h1>"
            f'<div class="vs-pair">{card(a, la)}{card(b, lb)}</div>'
            f'<p class="vs-ans">{_e(answer)}</p>'
            f'<h2>All of {_e(_cat_label(cat))}</h2>{_vendor_table((s.get("vendors") or {}).get(cat, []))}'
            '<p><a class="btn primary" href="/intel">See which companies are switching</a> '
            f'<a class="btn" href="/jobs">Find roles that ask for {_e(la)}</a></p>'
            + (f'<h2>More {_e(_cat_label(cat))} comparisons</h2><ul class="vs-more">{more}</ul>' if more else "")
            + '<p class="hub-meta">Share of mentions within the category, on the same employers on both dates, '
              'read from employers\' own job boards. Share of hiring demand, not of revenue or installs.</p>')
    return {"title": job_hubs.fit_title(f"{la} vs {lb}: hiring demand {s['as_of'][:7]}", f"{la} vs {lb} hiring demand"),
            "description": job_hubs.fit_description(answer),
            "canonical": url, "body": body,
            "jsonld": [{"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Employed", "item": base_url + "/"},
                {"@type": "ListItem", "position": 2, "name": "Hiring Index", "item": base_url + "/index"},
                {"@type": "ListItem", "position": 3, "name": "Vendors", "item": base_url + "/index/vendors"},
                {"@type": "ListItem", "position": 4, "name": f"{la} vs {lb}", "item": url}]},
                {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
                    {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": answer}}]}]}

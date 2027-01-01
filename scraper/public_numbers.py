"""One source for every public headline number.

Two kinds of number reach a visitor, and they were drifting apart: the landing page read
live counts, while the blog hub said "460k+ live jobs", the MCP server and every plugin
listing said "about 5,000 employers", the marquee said "4,962+ career pages", and the
investor pages said 13,853 boards. All four were true once. None of them said when.

- build(cur) is the LIVE set, read from the database behind /api/stats/live. Anything
  rendered at request time uses it.
- SNAPSHOT is the DATED set, for copy that cannot query anything: package descriptions
  shipped to marketplaces, the stdlib-only MCP client, server-rendered pages that must not
  block on a COUNT. Every sentence built from it carries its as-of date, so a reader can
  tell a dated figure from a live one. Refresh it from build() when the copy is re-cut.

Definitions (docs/dashboard.md, "Public numbers", repeats them):
  live_postings  active rows in jobs
  employers      distinct employer names among those rows
  boards_live    distinct employer boards (target_id, aggregators excluded) with a live posting
  ats_families   distinct scrape methods among those boards (Greenhouse, Workday, ...)
  countries      distinct country codes in the active rows' location_scopes
  checked_24h    active rows confirmed on their board in the last 24 hours
"""
from __future__ import annotations

import datetime
import time

SNAPSHOT = {
    "as_of": "2026-12-02",
    "as_of_label": "December 2026",
    "live_postings": 682_152,
    "boards": 13_853,
    "employers": 21_927,
}


def _round_down(n: int, step: int = 1000) -> int:
    return (n // step) * step if n >= step else n


def boards_phrase(snapshot: dict | None = None) -> str:
    """'over 13,000 employer boards (December 2026)': rounded down, so it never overstates."""
    s = snapshot or SNAPSHOT
    return f"over {_round_down(s['boards']):,} employer boards ({s['as_of_label']})"


BOARDS_SQL = "SELECT COUNT(DISTINCT target_id) FROM jobs WHERE is_active = TRUE AND is_aggregator IS NOT TRUE"
_BOARDS = {"n": None, "at": 0.0}
BOARDS_TTL_S = 6 * 3600


def boards_live(cur) -> int:
    """Employer boards holding a live posting. The feed index does not carry target_id, so this
    is one scan, kept for six hours: boards are added weekly, not by the minute."""
    if _BOARDS["n"] is None or time.time() - _BOARDS["at"] > BOARDS_TTL_S:
        cur.execute(BOARDS_SQL)
        _BOARDS["n"], _BOARDS["at"] = cur.fetchone()[0], time.time()
    return _BOARDS["n"]


def build(cur, ix=None) -> dict:
    """The live set. Raises on a failed read: the caller reports absent, never a number.
    With the feed index (`ix`) the counts come from memory (live_query.py), not a table scan."""
    if ix is not None:
        import live_query
        h = live_query.headline(ix, time.time())
        cur.execute("SELECT COUNT(DISTINCT scrape_method) FROM target_health "
                    "WHERE last_ok_at >= NOW() - INTERVAL '7 days'")
        families = cur.fetchone()[0]
        return {"as_of": datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat(),
                "live_postings": h["live_postings"], "employers": h["employers"],
                "checked_24h": h["checked_24h"], "boards_live": boards_live(cur),
                "ats_families": families, "countries": h["countries"],
                "fresh_24h": h["fresh_24h"], "new_direct_24h": h["new_direct_24h"]}
    out = {"as_of": datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()}
    cur.execute(
        "SELECT COUNT(*), COUNT(DISTINCT company), "
        "       COUNT(*) FILTER (WHERE COALESCE(last_seen_at, scraped_at) >= NOW() - INTERVAL '24 hours'), "
        # boards = employer boards (target_id, aggregators excluded) that hold a live posting;
        # a board that was read but has no live role is not a "career page" we index.
        "       COUNT(DISTINCT target_id) FILTER (WHERE is_aggregator IS NOT TRUE) "
        "FROM jobs_now WHERE is_active = TRUE")
    out["live_postings"], out["employers"], out["checked_24h"], out["boards_live"] = cur.fetchone()
    cur.execute(
        "SELECT COUNT(DISTINCT scrape_method) FROM target_health "
        "WHERE last_ok_at >= NOW() - INTERVAL '7 days'")
    out["ats_families"] = cur.fetchone()[0]
    cur.execute(
        "SELECT COUNT(DISTINCT c) FROM (SELECT unnest(location_scopes) AS c FROM jobs "
        "WHERE is_active = TRUE AND location_scopes IS NOT NULL) s WHERE c <> ''")
    out["countries"] = cur.fetchone()[0]
    return out


# The distinct days of the panel, one index step per day: COUNT(DISTINCT) read its millions of rows (18 s on 30 Dec 2026).
PANEL_DAYS_SQL = """WITH RECURSIVE d AS (
    (SELECT snapshot_date AS day FROM company_daily ORDER BY snapshot_date LIMIT 1)
    UNION ALL
    SELECT (SELECT snapshot_date FROM company_daily WHERE snapshot_date > d.day ORDER BY snapshot_date LIMIT 1) FROM d WHERE d.day IS NOT NULL)
SELECT COUNT(day) FROM d"""


def build_b2b(cur, ix=None) -> dict:
    """The live-countable figures of the B2B page (b2b_pages.LIVE_KEYS), same definitions as build()
    and the landing page: boards are distinct non-aggregator target_ids with a live posting,
    employers distinct names, location_scopes distinct country codes, panel_days distinct
    company_daily snapshot dates. Raises on a failed read; the caller keeps the dated figures."""
    b = build(cur, ix)
    boards = b["boards_live"] if ix is not None else None
    if boards is None:
        cur.execute(BOARDS_SQL)
        boards = cur.fetchone()[0]
    cur.execute(PANEL_DAYS_SQL)
    days = cur.fetchone()[0]
    # Roles first seen in the last 24 hours (scraped_at is first seen; docs/liveness.md).
    if ix is not None:
        return {"as_of": datetime.datetime.now(datetime.timezone.utc).date().isoformat(),
                "live_postings": b["live_postings"], "employers": b["employers"], "boards": boards,
                "location_scopes": b["countries"], "panel_days": days, "new_24h": b["new_direct_24h"]}
    cur.execute("SELECT COUNT(*) FROM jobs WHERE is_active = TRUE AND is_aggregator IS NOT TRUE "
                "AND scraped_at >= NOW() - INTERVAL '24 hours'")
    new_24h = cur.fetchone()[0]
    return {"as_of": datetime.datetime.now(datetime.timezone.utc).date().isoformat(),
            "live_postings": b["live_postings"], "employers": b["employers"], "boards": boards,
            "location_scopes": b["countries"], "panel_days": days, "new_24h": new_24h}

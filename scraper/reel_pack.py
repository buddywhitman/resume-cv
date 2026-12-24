"""The weekly reel data pack: five short, checkable lists for short-form video and posts.

Each list comes from an intel endpoint the workspace already serves (through the same cache),
and each row carries a one-line `hook` written from the numbers alone, so whoever films the
reel never paraphrases a statistic into something we did not measure:

  pullbacks   biggest same-store cuts in open roles over 7 days (movers, coverage steps removed)
  surges      biggest same-store increases over 7 days, overall and at new-grad level
  skills      skill share winners and losers over 30 days (skill_trends)
  visa        stated-sponsorship breaks by country, p < 0.05 (visa_breaks)
  reposts     the largest employers by repost rate over 90 days (lifecycle), 20+ closed roles

`GET /api/admin/reel-pack` returns it (admin only); `python reel_pack.py` prints it as JSON
for `reel-pack-YYYY-MM-DD.json`. No list ever names a person or a user.
"""
from __future__ import annotations

from datetime import date
from typing import Callable, Optional

Fetch = Callable[[str, dict], tuple]
TOP = 5
MIN_BASE = 50            # a move from 3 to 9 roles is noise on a reel
REPOST_BOARDS = 15       # largest employers checked for reposts (one cached lifecycle each)
REPOST_MIN_CLOSED = 20


def _ok(fetch: Fetch, sub: str, query: dict) -> dict:
    try:
        status, payload = fetch(sub, query)
    except Exception:
        return {}
    return payload if status == 200 and isinstance(payload, dict) else {}


def _pct(v) -> str:
    return f"{v:+.0f}%" if v is not None else ""


def _movers(fetch: Fetch, **q) -> dict:
    query = {"kind": [q.get("kind", "total")], "days": ["7"], "group": ["company"],
             "min_base": [str(MIN_BASE)], "limit": ["25"]}
    if q.get("key"):
        query["key"] = [q["key"]]
    return _ok(fetch, "movers", query)


def _move_rows(rows: list, label: str) -> list:
    out = []
    for r in rows[:TOP]:
        out.append({"company": r.get("group"), "before": r.get("before"), "after": r.get("after"),
                    "pct": r.get("pct"),
                    "hook": f"{r.get('group')} {'added' if (r.get('delta') or 0) > 0 else 'took down'} "
                            f"{abs(int(r.get('delta') or 0))} {label} in 7 days "
                            f"({r.get('before')} → {r.get('after')}{', ' + _pct(r.get('pct')) if r.get('pct') is not None else ''})."})
    return out


def build(fetch: Fetch, largest: Optional[list] = None, today: Optional[date] = None) -> dict:
    """`largest`: the employers to check for reposts (biggest live boards first)."""
    today = today or date.today()
    total = _movers(fetch)
    grads = _movers(fetch, kind="seniority", key="new_grad")
    skills = _ok(fetch, "skill_trends", {"days": ["30"], "limit": [str(TOP)], "min_mentions": ["100"]})
    visa = _ok(fetch, "visa_breaks", {"days": ["120"], "min_roles": ["200"]})
    reposts = []
    for co in (largest or [])[:REPOST_BOARDS]:
        life = _ok(fetch, "lifecycle", {"entity": [co], "days": ["90"]})
        c = life.get("closed") or {}
        if (c.get("n") or 0) >= REPOST_MIN_CLOSED and c.get("repost_rate") is not None \
                and (c.get("share_closed_same_day") or 0) < 0.5:
            reposts.append({"company": co, "repost_rate": c["repost_rate"], "closed": c["n"],
                            "median_days_open": c.get("median_days_open"),
                            "hook": f"{co} reposted {round(100 * c['repost_rate'])}% of the {c['n']} roles it "
                                    f"closed in 90 days: same title, same place, back within a month."})
    reposts.sort(key=lambda r: -r["repost_rate"])

    def skill_rows(rows, up):
        return [{"skill": r["skill"], "share_then_pct": r.get("share_then_pct"), "share_now_pct": r.get("share_now_pct"),
                 "share_index": r.get("share_index"),
                 "hook": f"{r['skill']} went from {r.get('share_then_pct')}% to {r.get('share_now_pct')}% of skill "
                         f"mentions in job postings in 30 days ({'up' if up else 'down'})."}
                for r in (rows or [])[:TOP]]

    visa_rows = []
    for r in visa.get("rows") or []:
        if (r.get("p_value") or 1) < 0.05 and not (r.get("coverage") or {}).get("coincides"):
            visa_rows.append({"country": r.get("country"), "break_date": r.get("break_date"),
                              "before": r.get("before"), "after": r.get("after"), "p_value": r.get("p_value"),
                              "hook": f"Roles in {str(r.get('country')).upper()} that state visa sponsorship went from "
                                      f"{r.get('before'):.1f}% to {r.get('after'):.1f}% around {r.get('break_date')}."})
        if len(visa_rows) >= TOP:
            break
    return {
        "week_of": today.isoformat(),
        "as_of": total.get("as_of"), "since": total.get("since"),
        "pullbacks": _move_rows(total.get("declines") or [], "open roles"),
        "surges": _move_rows(total.get("surges") or [], "open roles"),
        "new_grad_surges": _move_rows(grads.get("surges") or [], "new-grad roles"),
        "skills_up": skill_rows(skills.get("emerging"), True),
        "skills_down": skill_rows(skills.get("declining"), False),
        "visa": visa_rows,
        "reposts": reposts[:TOP],
        "method": ("Same-store: employers read on both days, boards added or repaired in the window left out. "
                   f"Moves need {MIN_BASE}+ roles on one side. Visa breaks at p < 0.05 and not near a coverage "
                   "change. Reposts: the same company, title and place reappearing within 30 days of closing, "
                   "lower bound; employers whose feeds rotate daily are left out."),
    }


def largest_employers(conn, n: int = REPOST_BOARDS) -> list:
    with conn.cursor() as cur:
        cur.execute("""SELECT company FROM company_daily
                       WHERE snapshot_date = (SELECT MAX(snapshot_date) FROM company_daily WHERE observed)
                         AND observed AND open_roles IS NOT NULL
                       ORDER BY open_roles DESC LIMIT %s;""", (n,))
        return [r[0] for r in cur.fetchall()]


if __name__ == "__main__":       # pragma: no cover - prints the pack straight from the database
    import json
    import os

    import psycopg2

    import intel

    with psycopg2.connect(os.environ["DATABASE_URL"]) as c:
        def direct(sub, q):
            one = {k: v[0] for k, v in q.items()}
            if sub == "movers":
                return 200, intel.movers(c, kind=one.get("kind", "total"), days=one.get("days", 7),
                                         min_base=one.get("min_base", MIN_BASE), limit=one.get("limit", 25),
                                         key=one.get("key", ""))
            if sub == "skill_trends":
                return 200, intel.skill_trends(c, days=one["days"], limit=one["limit"], min_mentions=one["min_mentions"])
            if sub == "visa_breaks":
                return 200, intel.visa_breaks(c, days=one["days"], min_roles=one["min_roles"])
            if sub == "lifecycle":
                return 200, intel.lifecycle(c, intel.resolve_entity(c, one["entity"])["companies"], days=one["days"])
            return 404, {}
        print(json.dumps(build(direct, largest_employers(c)), indent=2, default=str))

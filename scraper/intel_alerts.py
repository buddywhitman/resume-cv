"""Watchlist surge alerts for organisation seats (#78 item 5).

Each user's `intel_user_settings` holds watchlists (entities such as `T:NVDA`, `P:Blackstone`
or a company name) and a `surge_threshold_pct`. This module answers, per user, "which
watchlist entities moved by at least the threshold over seven days, on the same-store
chain, with no coverage event in the window", and emails the result.

Delivery rules
- Category `intel_alerts` (notification_prefs); an unsubscribed address is never mailed and
  every message carries List-Unsubscribe for that scope.
- At most one email per user per week, at most MAX_ITEMS entities in it, and an entity is not
  repeated to the same user within REPEAT_DAYS (table intel_alert_sent).
- Dated events from hiring_signals (stopped openings, falls and removals that survived the
  week's test against every listed name; new places; senior hiring; none while our own change
  sits in the window) are mailed as status `event`, once per entity and type per REPEAT_DAYS.
- A private-markets portfolio (`persona_prefs.vc.portfolio`) is covered too, from the stored daily events
  (company_events.py), medium or high confidence, last 7 days. One company and event type is mailed once in
  PORTFOLIO_REPEAT_DAYS. The list is private, so its subject line counts changes and names no company.
- Only status `surge` and `event` are mailed. `suppressed` entities (a coverage event in the window) are
  never sent: an alert we later retract costs more trust than a late one.
- Without RESEND_API_KEY, or without `--send`, nothing is sent and the run reports how many
  users would have been mailed.

Accuracy rules (the same as the workspace):
- a move is `hiring_signals.change`, the number every screen shows, so a board we just added
  cannot raise an alert, and it must be larger than the employer's own turnover explains;
- an entity whose change is withheld is `suppressed` with its mark, so the digest preview can
  say why it was held back.
"""
from __future__ import annotations

import html as _html
import json
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import hiring_signals
import intel
import notification_prefs

log = logging.getLogger("job_scraper.intel_alerts")

DEFAULT_THRESHOLD = 15.0
MAX_ITEMS = 10
REPEAT_DAYS = 7
PORTFOLIO_REPEAT_DAYS = 14
SCOPE = "intel_alerts"
PORTFOLIO_LABEL = {"surge": "hiring jump", "freeze": "hiring stopped", "mass_removal": "postings removed",
                   "new_geography": "new place", "leadership_hiring": "leadership hiring"}
EVENT_LABEL = {"freeze": "new openings stopped", "mass_removal": "large removal of postings",
               "fall": "unusual fall in postings", "new_geography": "hiring in a new place",
               "leadership_hiring": "more senior hiring"}
MIN_NOISE_RATIO = 3.0  # a move must be this many times what the employer's own turnover would cause
EVENT_DAYS = 90        # series length an event needs for its own baseline
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "https://jobs.guaqai.me").rstrip("/")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS intel_alert_sent (
    clerk_id TEXT NOT NULL,
    entity   TEXT NOT NULL,
    sent_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (clerk_id, entity)
);
"""


def portfolio_of(settings: dict) -> list:
    """The private-markets portfolio in a stored settings document."""
    vc = ((settings or {}).get("persona_prefs") or {}).get("vc") or {}
    return [str(n) for n in vc.get("portfolio") or [] if str(n).strip()]


class Names:
    """Portfolio entries (what the person typed, or a picker key such as N:acme) -> the raw employer names
    in the panel, without the live index. Same spelling or same canonical issuer only, never a near match."""

    def __init__(self, conn):
        import entities
        self._norm = entities.resolve
        self.raw, self.canon = {}, {}
        with conn.cursor() as cur:
            cur.execute("SELECT DISTINCT company FROM company_daily WHERE snapshot_date >= (SELECT MAX(snapshot_date) FROM company_daily) - 60")
            for (n,) in cur.fetchall():
                self.raw.setdefault(n.lower(), []).append(n)
                self.canon.setdefault(entities.resolve(n)["canonical"] or n.lower(), []).append(n)
        conn.commit()

    def resolve(self, key: str) -> list:
        k = str(key or "").strip()
        if k[:2].upper() == "N:":
            return list(self.canon.get(k[2:].strip().lower(), []))
        if k[:2].upper() == "C:":
            k = k[2:].strip()
        return list(self.raw.get(k.lower()) or self.canon.get(self._norm(k)["canonical"] or "", []))


def describe(ev: dict) -> str:
    """One stored event in words. Removed postings may have been filled, cancelled or moved: never a layoff."""
    b, t = ev["basis"], ev["type"]
    if t == "surge":
        return f"open roles up {b['chg_7d_pct']:.0f}% in 7 days, to {b['open_roles']:,}"
    if t == "freeze":
        return f"{b['opened_7d']} opened in 7 days, against {b['prior_weekly_opened']:g} a week in the four weeks before"
    if t == "mass_removal":
        return f"{b['closed_7d']:,} of {b['open_roles_start']:,} postings gone in 7 days, {b['opened_7d']:,} opened"
    if t == "new_geography":
        return f"first roles in {str(b['place']).title()}: {b['roles']:,}"
    return f"{b['lead_exec_now']:g} lead and executive roles open, {b['prior_median']:g} in the month before"


def portfolio_items(conn, settings: dict, names: Names, today=None) -> list[dict]:
    """The week's stored events for this person's portfolio as digest items, one per company and type."""
    import company_events
    keys = portfolio_of(settings)
    of = {}
    for k in keys:
        for n in names.resolve(k):
            of.setdefault(n, k)
    if not of:
        return []
    with conn.cursor() as cur:
        cur.execute(intel.LATEST_OBSERVED_SQL)
        d1 = cur.fetchone()[0]
    conn.commit()
    if not d1:
        return []
    out, seen = [], set()
    for e in company_events.recent(conn, sorted(of), d1 - timedelta(days=7)) or []:
        ent = f"PF:{names._norm(e['company'])['canonical'] or e['company'].lower()}#{e['type']}"
        if e["confidence"] == "low" or ent in seen:
            continue
        seen.add(ent)
        out.append({"entity": ent, "label": e["company"], "watchlist": "Portfolio", "status": "event", "event": e["type"],
                    "date": e["date"], "confidence": e["confidence"], "magnitude": e["magnitude"], "text": describe(e), "private": True})
    order = {"freeze": 0, "mass_removal": 0}
    out.sort(key=lambda x: (order.get(x["event"], 1), x["confidence"] != "high", x["label"].lower()))
    return out


def classify(chg: Optional[dict], threshold_pct: float) -> Optional[dict]:
    """One entity's verdict from its 7-day change (hiring_signals.change), or None: too small, under
    the reader's threshold, or no larger than its own ordinary turnover would move it."""
    if not chg:
        return None
    if chg["mark"] in ("our_change", "checking", "partial", "shared_move"):
        return {"chg_7d_pct": None, "open_roles": chg["after"], "status": "suppressed", "mark": chg["mark"],
                "direction": None}
    if chg["chg_pct"] is None or abs(chg["chg_pct"]) < threshold_pct or abs(hiring_signals.noise_ratio(chg)) < MIN_NOISE_RATIO:
        return None
    return {"chg_7d_pct": chg["chg_pct"], "open_roles": chg["after"], "before": chg["before"],
            "direction": "up" if chg["net"] > 0 else "down", "status": "surge", "mark": None}


def event_items(events: list[dict], as_of: str, open_roles: int, ent: dict, watchlist) -> list[dict]:
    """This week's published events (hiring_signals) for one entity as digest items. Rises are left
    to `classify`, which uses the reader's own threshold."""
    last = datetime.fromisoformat(as_of)
    return [{"entity": f"{ent['key']}#{ev['type']}", "label": ent["label"], "watchlist": watchlist, "status": "event",
             "event": ev["type"], "date": ev["date"], "magnitude": ev["magnitude"], "q": ev.get("q"),
             "basis": ev["basis"], "open_roles": open_roles}
            for ev in events if ev["type"] in EVENT_LABEL and (last - datetime.fromisoformat(ev["date"])).days < 7]


def user_digest(conn, settings: dict) -> dict:
    """Evaluate one user's watchlists. Entities that cannot be resolved are listed, not hidden."""
    thr = float(settings.get("surge_threshold_pct") or DEFAULT_THRESHOLD)
    items, unresolved, seen = [], [], set()
    for wl in settings.get("watchlists") or []:
        for ent in wl.get("entities") or []:
            if ent in seen:
                continue
            seen.add(ent)
            try:
                e = intel.resolve_entity(conn, ent)
            except LookupError:
                unresolved.append(ent)
                continue
            sig = intel.signals(conn, e["companies"], EVENT_DAYS, ticker=e["ticker"] if e["key"].startswith("T:") else None)
            m = sig["momentum"]
            if not m:
                continue
            v = classify(m["changes"]["7d"], thr)
            if v:
                items.append({"entity": e["key"], "label": e["label"],
                              "watchlist": wl.get("name"), **v})
            items += event_items(sig["events"], m["as_of"], m["open_roles"], e, wl.get("name"))
    items.sort(key=lambda r: (r["status"] != "surge", -abs(r.get("chg_7d_pct") or 0)))
    return {"threshold_pct": thr, "items": items, "unresolved": unresolved}


def render(items: list[dict], email: str) -> tuple[str, str, str, dict]:
    """(subject, text, html, headers). Every database value is escaped; no em dashes."""
    import email_unsubscribe
    n = len(items)
    top = items[0]
    private = sum(1 for r in items if r.get("private"))
    if private:            # the names of a private list stay out of a subject line
        subject = (f"{private} change{'s' if private != 1 else ''} in your portfolio"
                   + (f" and {n - private} on your watchlists" if n > private else ""))
    elif top["status"] == "event":
        subject = (f"{top['label']}: {EVENT_LABEL[top['event']]} on {top['date']}"
                   + (f" and {n - 1} more on your watchlists" if n > 1 else ""))
    else:
        sign = "+" if top["chg_7d_pct"] > 0 else ""
        subject = (f"{top['label']} hiring {top['direction']} {sign}{top['chg_7d_pct']:.0f}% in 7 days"
                   + (f" and {n - 1} more on your watchlists" if n > 1 else ""))
    manage = f"{PUBLIC_BASE_URL}/?view=intel" + ("#intel/vc_home" if private else "")
    unsub = email_unsubscribe.unsubscribe_url(PUBLIC_BASE_URL, email, SCOPE)
    intro = (("What changed in hiring at the companies you follow over the last 7 days. Read from each employer's own "
              "board. Nothing is reported when our own reading of a board changed.") if private else
             ("Open-role changes on your watchlists over the last 7 days. Same-store: only employers we read on both days "
              "count, so a newly added careers board cannot raise an alert."))
    lines = [intro, ""]
    li = []
    for r in items:
        wl = r.get("watchlist") or "watchlist"
        if r.get("private"):
            what = f"{PORTFOLIO_LABEL[r['event']]}, {r['date']}: {r['text']} ({r['confidence']} confidence)"
        elif r["status"] == "event":
            what = (f"{EVENT_LABEL[r['event']]} in the week to {r['date']} ({r['open_roles']:,} open roles). "
                    "A dated observation, not a forecast")
        else:
            s_ = "+" if r["chg_7d_pct"] > 0 else ""
            what = f"{s_}{r['chg_7d_pct']:.1f}% ({r['open_roles']:,} open roles)"
        lines.append(f"- {r['label']}: {what} [{wl}]")
        li.append(f'<li style="margin:0 0 10px"><strong>{_html.escape(r["label"])}</strong>: '
                  f'{_html.escape(what)} '
                  f'<span style="color:#544F47">in {_html.escape(wl)}</span></li>')
    lines += ["", f"Open the workspace: {manage}", f"Stop these emails: {unsub}"]
    body = ('<!doctype html><html><body style="font-family:Arial,sans-serif;color:#14110F;'
            'background:#FFF9EC;padding:24px">'
            f'<p>{_html.escape(intro)}</p>'
            f'<ul style="padding-left:18px">{"".join(li)}</ul>'
            f'<p><a href="{_html.escape(manage, quote=True)}">Open the workspace</a></p>'
            f'<p style="font-size:13px;color:#544F47"><a href="{_html.escape(unsub, quote=True)}">'
            'Stop these emails</a></p></body></html>')
    return subject, "\n".join(lines), body, email_unsubscribe.mail_headers(PUBLIC_BASE_URL, email, SCOPE)


def deliver(conn, now: Optional[datetime] = None, send: bool = False, sender=None) -> dict:
    """Evaluate every user and (only when `send`) email the ones with new surges."""
    import email_alerts
    import email_unsubscribe
    now = now or datetime.now(timezone.utc)
    sender = sender or email_alerts.send_campaign
    counts = {"users_with_watchlists": 0, "users_with_portfolio": 0, "would_send": 0, "sent": 0, "skipped_no_email": 0,
              "skipped_unsubscribed": 0, "skipped_repeat": 0, "failed": 0}
    if send and sender is email_alerts.send_campaign and not email_alerts.RESEND_API_KEY:
        log.warning("RESEND_API_KEY not set; no surge emails sent")
        send = False
    with conn.cursor() as cur:
        cur.execute(SCHEMA_SQL)
        cur.execute("SELECT clerk_id, settings FROM intel_user_settings;")
        rows = cur.fetchall()
    conn.commit()
    names = None
    for clerk_id, doc in rows:
        try:
            st = intel.clean_settings(doc)
        except ValueError:
            continue
        pf = portfolio_of(st)
        if not st.get("watchlists") and not pf:
            continue
        counts["users_with_watchlists"] += bool(st.get("watchlists"))
        counts["users_with_portfolio"] += bool(pf)
        with conn.cursor() as cur:
            cur.execute("SELECT email FROM users WHERE clerk_id = %s;", (clerk_id,))
            r = cur.fetchone()
            email = r[0] if r else None
            if not email:
                counts["skipped_no_email"] += 1
                continue
            if not notification_prefs.may_email(cur, clerk_id, SCOPE, email):
                counts["skipped_unsubscribed"] += 1
                continue
            cur.execute("SELECT entity, sent_at > %s FROM intel_alert_sent WHERE clerk_id = %s AND sent_at > %s;",
                        (now - timedelta(days=REPEAT_DAYS), clerk_id, now - timedelta(days=PORTFOLIO_REPEAT_DAYS)))
            recent = {e for e, week in cur.fetchall() if week or e.startswith("PF:")}
            cur.execute("SELECT 1 FROM intel_alert_sent WHERE clerk_id = %s AND sent_at > %s LIMIT 1;",
                        (clerk_id, now - timedelta(days=7) - timedelta(hours=3)))
            mailed_today = cur.fetchone() is not None
        if mailed_today:
            counts["skipped_repeat"] += 1
            continue
        d = user_digest(conn, st)
        if pf:
            names = names or Names(conn)
            mine = portfolio_items(conn, st, names)
            have = {(i["label"].lower(), i["event"]) for i in mine}
            d["items"] = mine + [i for i in d["items"] if (str(i["label"]).lower(), i.get("event")) not in have]
        items = [i for i in d["items"] if i["status"] in ("surge", "event") and i["entity"] not in recent][:MAX_ITEMS]
        if not items:
            continue
        counts["would_send"] += 1
        if not send:
            continue
        subject, text, body, headers = render(items, email)
        try:
            sender(email, subject, text, body, headers=headers)
        except Exception as e:      # one bad address must not stop the run
            counts["failed"] += 1
            log.error("surge email failed for %s: %s", clerk_id, e)
            continue
        with conn.cursor() as cur:
            for it in items:
                cur.execute("INSERT INTO intel_alert_sent (clerk_id, entity, sent_at) VALUES (%s,%s,%s) "
                            "ON CONFLICT (clerk_id, entity) DO UPDATE SET sent_at = EXCLUDED.sent_at;",
                            (clerk_id, it["entity"], now))
        conn.commit()
        counts["sent"] += 1
    return counts


def run(conn, dry_run: bool = True) -> dict[str, Any]:
    """{clerk_id: digest} for every user with at least one watchlist. Read-only preview."""
    if not dry_run:
        raise ValueError("use deliver(conn, send=True) to send")
    with conn.cursor() as cur:
        cur.execute("SELECT clerk_id, settings FROM intel_user_settings;")
        rows = cur.fetchall()
    out = {}
    for clerk_id, doc in rows:
        try:
            s = intel.clean_settings(doc)
        except ValueError:
            continue
        if not s.get("watchlists"):
            continue
        d = user_digest(conn, s)
        if d["items"] or d["unresolved"]:
            out[clerk_id] = d
    return out


if __name__ == "__main__":
    import sys
    import psycopg2
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    c = psycopg2.connect(os.getenv("DATABASE_URL"))
    try:
        print(json.dumps(deliver(c, send="--send" in sys.argv)))
    finally:
        c.close()

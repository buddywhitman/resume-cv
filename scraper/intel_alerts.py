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
- Only status `surge` is mailed. `suppressed` entities (a coverage event in the window) are
  never sent: an alert we later retract costs more trust than a late one.
- Without RESEND_API_KEY, or without `--send`, nothing is sent and the run reports how many
  users would have been mailed.

Accuracy rules (the same as the workspace):
- a move is reported from the chained same-store index (`market_export.build_feature_row`),
  never from raw totals, so a board we just added cannot raise an alert;
- an entity with a coverage step or new board in the last seven days is `suppressed`, so the
  digest preview can say why it was held back.
"""
from __future__ import annotations

import html as _html
import json
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import intel
import market_export

log = logging.getLogger("job_scraper.intel_alerts")

DEFAULT_THRESHOLD = 15.0
MAX_ITEMS = 10
REPEAT_DAYS = 7
SCOPE = "intel_alerts"
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "https://jobs.guaqai.me").rstrip("/")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS intel_alert_sent (
    clerk_id TEXT NOT NULL,
    entity   TEXT NOT NULL,
    sent_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (clerk_id, entity)
);
"""


def classify(series: list[dict], threshold_pct: float) -> Optional[dict]:
    """One entity's verdict from its same-store series, or None when it is too small."""
    feat = market_export.build_feature_row(series, None, 0)
    if feat is None:
        return None
    chg = feat.get("chg_7d_pct")
    recent = series[-7:]
    events = sum(int(r.get("coverage_steps") or 0) + int(r.get("new_boards") or 0) for r in recent)
    out = {"chg_7d_pct": chg, "open_roles": feat["open_roles"], "coverage_events_7d": events}
    if chg is None or abs(chg) < threshold_pct:
        return None
    out["direction"] = "up" if chg > 0 else "down"
    out["status"] = "suppressed" if events else "surge"
    return out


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
            ser = intel.series(conn, e["companies"], 14)["series"]
            v = classify(ser, thr)
            if v:
                items.append({"entity": e["key"], "label": e["label"],
                              "watchlist": wl.get("name"), **v})
    items.sort(key=lambda r: (r["status"] != "surge", -abs(r["chg_7d_pct"])))
    return {"threshold_pct": thr, "items": items, "unresolved": unresolved}


def render(items: list[dict], email: str) -> tuple[str, str, str, dict]:
    """(subject, text, html, headers). Every database value is escaped; no em dashes."""
    import email_unsubscribe
    n = len(items)
    top = items[0]
    sign = "+" if top["chg_7d_pct"] > 0 else ""
    subject = (f"{top['label']} hiring {top['direction']} {sign}{top['chg_7d_pct']:.0f}% in 7 days"
               + (f" and {n - 1} more on your watchlists" if n > 1 else ""))
    manage = f"{PUBLIC_BASE_URL}/?view=intel"
    unsub = email_unsubscribe.unsubscribe_url(PUBLIC_BASE_URL, email, SCOPE)
    lines = ["Open-role changes on your watchlists over the last 7 days. Same-store: only "
             "employers we read on both days count, so a newly added careers board cannot "
             "raise an alert.", ""]
    li = []
    for r in items:
        s_ = "+" if r["chg_7d_pct"] > 0 else ""
        wl = r.get("watchlist") or "watchlist"
        lines.append(f"- {r['label']}: {s_}{r['chg_7d_pct']:.1f}% ({r['open_roles']:,} open roles) [{wl}]")
        li.append(f'<li style="margin:0 0 10px"><strong>{_html.escape(r["label"])}</strong>: '
                  f'{s_}{r["chg_7d_pct"]:.1f}% ({r["open_roles"]:,} open roles) '
                  f'<span style="color:#544F47">in {_html.escape(wl)}</span></li>')
    lines += ["", f"Open the workspace: {manage}", f"Stop these emails: {unsub}"]
    body = ('<!doctype html><html><body style="font-family:Arial,sans-serif;color:#14110F;'
            'background:#FFF9EC;padding:24px">'
            '<p>Open-role changes on your watchlists over the last 7 days. Same-store: only '
            'employers we read on both days count, so a newly added careers board cannot raise '
            'an alert.</p>'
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
    counts = {"users_with_watchlists": 0, "would_send": 0, "sent": 0, "skipped_no_email": 0,
              "skipped_unsubscribed": 0, "skipped_repeat": 0, "failed": 0}
    if send and sender is email_alerts.send_campaign and not email_alerts.RESEND_API_KEY:
        log.warning("RESEND_API_KEY not set; no surge emails sent")
        send = False
    with conn.cursor() as cur:
        cur.execute(SCHEMA_SQL)
        cur.execute("SELECT clerk_id, settings FROM intel_user_settings;")
        rows = cur.fetchall()
    conn.commit()
    for clerk_id, doc in rows:
        try:
            st = intel.clean_settings(doc)
        except ValueError:
            continue
        if not st.get("watchlists"):
            continue
        counts["users_with_watchlists"] += 1
        with conn.cursor() as cur:
            cur.execute("SELECT email FROM users WHERE clerk_id = %s;", (clerk_id,))
            r = cur.fetchone()
            email = r[0] if r else None
            if not email:
                counts["skipped_no_email"] += 1
                continue
            if email_unsubscribe.is_unsubscribed(cur, email, SCOPE):
                counts["skipped_unsubscribed"] += 1
                continue
            cur.execute("SELECT entity FROM intel_alert_sent WHERE clerk_id = %s AND sent_at > %s;",
                        (clerk_id, now - timedelta(days=REPEAT_DAYS)))
            recent = {x[0] for x in cur.fetchall()}
            cur.execute("SELECT 1 FROM intel_alert_sent WHERE clerk_id = %s AND sent_at > %s LIMIT 1;",
                        (clerk_id, now - timedelta(days=7) - timedelta(hours=3)))
            mailed_today = cur.fetchone() is not None
        if mailed_today:
            counts["skipped_repeat"] += 1
            continue
        d = user_digest(conn, st)
        items = [i for i in d["items"] if i["status"] == "surge" and i["entity"] not in recent][:MAX_ITEMS]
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

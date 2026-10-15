"""Watchlist surge detection for organisation seats (#78 item 5), DRY-RUN ONLY.

Each user's `intel_user_settings` holds watchlists (entities such as `T:NVDA`, `P:Blackstone`
or a company name) and a `surge_threshold_pct`. This module answers, per user, "which
watchlist entities moved by at least the threshold over seven days, on the same-store
chain, with no coverage event in the window". It RETURNS the digest; nothing is emailed or
sent to Telegram. Delivery needs a decision on copy, a notification category in
notification_prefs.CATEGORIES and a send step, none of which exist yet.

Accuracy rules (the same as the workspace):
- a move is reported from the chained same-store index (`market_export.build_feature_row`),
  never from raw totals, so a board we just added cannot raise an alert;
- an entity with a coverage step or new board in the last seven days is listed as
  `suppressed`, not as a surge, so the digest says why it was held back.
"""
from __future__ import annotations

import json
from typing import Any, Optional

import intel
import market_export

DEFAULT_THRESHOLD = 15.0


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


def run(conn, dry_run: bool = True) -> dict[str, Any]:
    """{clerk_id: digest} for every user with at least one watchlist. Read-only."""
    if not dry_run:
        raise NotImplementedError("delivery is not built: see the module docstring")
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
    import os
    import psycopg2
    c = psycopg2.connect(os.getenv("DATABASE_URL"), options="-c default_transaction_read_only=on")
    print(json.dumps(run(c), indent=1, default=str))

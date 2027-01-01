"""Where applications actually come from: every Apply click, from every surface, first-party.

Why this exists. A user applied to a role and got an interview the next day, and nothing we
stored could say which role, from where, or whether it was an exact match or one of the
"similar jobs". The in-page `apply_clicked` PostHog event only covers the feed (and dies with
an ad blocker), the tracker row it creates says nothing about where the click came from, and
the digest and alert emails link straight to the employer's ATS, so those clicks were never
seen at all.

Three records, all in Postgres so the admin console can answer from them without a vendor key:

  * apply_events: one row per Apply click. Where it happened (`surface`: the feed's exact or
    similar section, search, the tracker, the notifications tab, a digest or alert email or
    Telegram message, the MCP/API), where the card sat (rank, similarity band), how big the
    feed was at that moment (exact matches, total eligible, how many of each had been put on
    screen), and the person's local hour and weekday (from the browser's UTC offset; email
    clicks fall back to the account's last known offset, else IST, the main market).
  * feed_daily: per person per day, how many feeds were served and the largest exact / total
    count seen. Accumulated in memory and flushed in one statement at most once a minute, so
    the feed path never waits on a write (the feed is served from memory in ~100-200 ms and
    must stay that way).
  * the tracker's own history (user_job_applications.history) now carries the `source` of every
    status change, so "did they update the dropdown" is a query, not a guess.

Links in emails and Telegram go through /go/<job_id>, signed per person and surface, which
records the click and redirects to the job's stored URL only (never to a URL from the query
string, so it is not an open redirect).
"""
import hashlib
import hmac
import os
import threading
import time
import urllib.parse
from datetime import datetime, timedelta, timezone

SURFACES = (
    "feed_exact", "feed_similar", "feed_search", "feed_lucky", "feed_newest",
    "tracker", "notifications", "company", "shared_link",
    "digest_email", "digest_telegram", "role_alert_email", "role_alert_telegram", "activation_email",
    "reminder_email",
    "api", "mcp", "instant", "hub", "other",
)
# Surfaces that are the feed itself: the ones "out of how many exact / similar" applies to.
FEED_SURFACES = ("feed_exact", "feed_similar", "feed_search", "feed_lucky", "feed_newest")
# Tracker statuses that mean the person told us they applied (or got further).
APPLIED_STATUSES = ("applied", "oa", "phone_screen", "technical_interview",
                    "behavioral_interview", "onsite", "offer", "rejected", "ghosted", "withdrawn")
INTERVIEW_STATUSES = ("oa", "phone_screen", "technical_interview", "behavioral_interview",
                      "onsite", "offer")
DEFAULT_TZ_OFFSET_MIN = 330   # IST: most accounts are in India; used only when nothing better is known

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS apply_events (
    id               BIGSERIAL PRIMARY KEY,
    clerk_id         TEXT,
    job_id           BIGINT NOT NULL,
    surface          TEXT NOT NULL,
    section          TEXT,
    band             SMALLINT,
    rank             INTEGER,
    match            SMALLINT,
    exact_total      INTEGER,
    feed_total       INTEGER,
    rendered_exact   INTEGER,
    rendered_similar INTEGER,
    searched         BOOLEAN,
    filtered         BOOLEAN,
    tz_offset_min    SMALLINT,
    local_hour       SMALLINT,
    local_dow        SMALLINT,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_apply_events_time ON apply_events (created_at);
CREATE INDEX IF NOT EXISTS idx_apply_events_user ON apply_events (clerk_id, created_at);
CREATE TABLE IF NOT EXISTS feed_daily (
    clerk_id   TEXT NOT NULL,
    day        DATE NOT NULL,
    views      INTEGER NOT NULL DEFAULT 0,
    max_exact  INTEGER,
    max_total  INTEGER,
    tz_offset_min SMALLINT,
    first_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (clerk_id, day)
);
"""


# ---------------------------------------------------------------------------------------
# Signed redirect links (email / Telegram)
# ---------------------------------------------------------------------------------------
# Random per process when nothing is configured, never a constant in source: a known
# fallback would let anyone sign apply links. Links then stop verifying at restart.
_EPHEMERAL_SECRET = os.urandom(32)


def _secret() -> bytes:
    return (os.getenv("APPLY_LINK_SECRET") or os.getenv("EMAIL_UNSUB_SECRET")
            or os.getenv("ADMIN_PASSWORD") or "").encode("utf-8") or _EPHEMERAL_SECRET


def sign(clerk_id: str, job_id, surface: str) -> str:
    msg = f"{clerk_id or ''}:{int(job_id)}:{surface}".encode("utf-8")
    return hmac.new(_secret(), msg, hashlib.sha256).hexdigest()[:24]


def verify(clerk_id: str, job_id, surface: str, candidate: str) -> bool:
    try:
        return hmac.compare_digest(sign(clerk_id, job_id, surface), str(candidate or ""))
    except (TypeError, ValueError):
        return False


def go_url(base_url: str, clerk_id: str, job_id, surface: str, rank: int | None = None) -> str:
    """The tracked link for one role in an email or Telegram message. Falls back to nothing
    (the caller keeps the raw URL) when there is no job id to point at."""
    if job_id in (None, "") or surface not in SURFACES:
        return ""
    q = {"s": surface, "c": clerk_id or "", "t": sign(clerk_id, job_id, surface)}
    if rank is not None:
        q["r"] = int(rank)
    return f"{base_url.rstrip('/')}/go/{int(job_id)}?" + urllib.parse.urlencode(q)


# ---------------------------------------------------------------------------------------
# Recording
# ---------------------------------------------------------------------------------------
def _int(v, lo=None, hi=None):
    try:
        n = int(float(v))
    except (TypeError, ValueError):
        return None
    if lo is not None and n < lo:
        return None
    if hi is not None and n > hi:
        return None
    return n


def local_time(now: datetime, tz_offset_min) -> tuple:
    """(hour 0-23, weekday 0=Mon) in the person's own time. `tz_offset_min` is minutes EAST
    of UTC (IST = 330), i.e. the negative of JavaScript's getTimezoneOffset()."""
    off = _int(tz_offset_min, -840, 840)
    if off is None:
        off = DEFAULT_TZ_OFFSET_MIN
    t = now.astimezone(timezone.utc) + timedelta(minutes=off)
    return t.hour, t.weekday(), off


def normalise(payload: dict) -> dict:
    """The client's apply beacon, reduced to known fields with sane bounds. Anything
    unexpected is dropped rather than stored: this table is read by people deciding what the
    product is for, and a garbage value in it is worse than a missing one."""
    surface = str(payload.get("surface") or "other")[:32]
    if surface not in SURFACES:
        surface = "other"
    section = str(payload.get("section") or "")[:16] or None
    if section not in (None, "exact", "similar"):
        section = None
    if section is None and surface in ("feed_exact", "feed_similar"):
        section = surface.split("_", 1)[1]
    return {
        "job_id": _int(payload.get("job_id"), 1),
        "surface": surface,
        "section": section,
        "band": _int(payload.get("band"), 0, 50),
        "rank": _int(payload.get("rank"), 0, 10_000_000),
        "match": _int(payload.get("match"), 0, 100),
        "exact_total": _int(payload.get("exact_total"), 0),
        "feed_total": _int(payload.get("feed_total"), 0),
        "rendered_exact": _int(payload.get("rendered_exact"), 0),
        "rendered_similar": _int(payload.get("rendered_similar"), 0),
        "searched": bool(payload.get("searched")),
        "filtered": bool(payload.get("filtered")),
        "tz_offset_min": _int(payload.get("tz_offset_min"), -840, 840),
        "swap_k": _int(payload.get("swap_k"), 2, 5),
    }


def last_tz_offset(cur, clerk_id: str):
    """The offset this person's browser last reported, so an email click is placed in their
    own day too. None when they have never sent one."""
    if not clerk_id:
        return None
    cur.execute("SELECT tz_offset_min FROM feed_daily WHERE clerk_id = %s AND tz_offset_min IS NOT NULL "
                "ORDER BY day DESC LIMIT 1;", (clerk_id,))
    row = cur.fetchone()
    return row[0] if row else None


# The app opens these through /go and records the click itself, against the person.
IN_APP_GO = ("feed", "swipe")


def counts_open(signed: bool, surface: str, crawler: bool, fetch_mode: str) -> bool:
    """Whether opening a /go link is somebody's click. A signed link is a person's. An unsigned one
    counts only when the browser says a link was followed: every current browser sends
    Sec-Fetch-Mode, and the bots that pose as one on the public job pages do not."""
    if crawler:
        return False
    return signed or (fetch_mode == "navigate" and surface not in IN_APP_GO)


def record(cur, clerk_id: str, ev: dict, now: datetime | None = None) -> int | None:
    """Insert one apply event. `ev` is normalise()'s output. Returns the new row id."""
    if not ev.get("job_id"):
        return None
    now = now or datetime.now(timezone.utc)
    off = ev.get("tz_offset_min")
    if off is None:
        off = last_tz_offset(cur, clerk_id)
    hour, dow, off = local_time(now, off)
    cur.execute("""
        INSERT INTO apply_events (clerk_id, job_id, surface, section, band, rank, match,
                                  exact_total, feed_total, rendered_exact, rendered_similar,
                                  searched, filtered, tz_offset_min, local_hour, local_dow, created_at, swap_k)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id;
    """, (clerk_id or None, ev["job_id"], ev["surface"], ev.get("section"), ev.get("band"),
          ev.get("rank"), ev.get("match"), ev.get("exact_total"), ev.get("feed_total"),
          ev.get("rendered_exact"), ev.get("rendered_similar"), ev.get("searched"),
          ev.get("filtered"), off, hour, dow, now, ev.get("swap_k")))
    return cur.fetchone()[0]


# ---------------------------------------------------------------------------------------
# Feed impressions, aggregated in memory
# ---------------------------------------------------------------------------------------
class OpenCounts:
    """BL-15's odds proxy: how many people on Employed opened each role (pressed Apply) in
    the last OPEN_WINDOW_DAYS. No ATS tells us how many applied, so this is the closest
    first-party signal we have, and the page labels it a proxy.

    The feed reads get() from memory; refresh() is one GROUP BY run off the request path by
    the dashboard's background loop, at most every `interval` seconds. Only roles with at
    least one open are kept, so the dict stays small.

    Signed-in people only. Each anonymous open used to count as one more person, and bots
    posing as browsers open about 13,000 links a week from the public job pages."""

    WINDOW_DAYS = 14

    def __init__(self, interval: float = 600.0):
        self.interval = interval
        self._counts = {}
        self._last = None

    def due(self) -> bool:
        return self._last is None or time.monotonic() - self._last >= self.interval

    def refresh(self, cur) -> int:
        cur.execute(
            "SELECT job_id, COUNT(DISTINCT clerk_id) "
            "FROM apply_events WHERE created_at > NOW() - make_interval(days => %s) "
            "AND clerk_id <> 'dev_admin' GROUP BY job_id",
            (self.WINDOW_DAYS,))
        self._counts = {int(j): int(n) for j, n in cur.fetchall()}
        self._last = time.monotonic()
        return len(self._counts)

    def get(self, job_id) -> int:
        try:
            return self._counts.get(int(job_id), 0)
        except (TypeError, ValueError):
            return 0


OPENS = OpenCounts()


class FeedDaily:
    """Per person per day: feeds served and the largest exact / total counts seen.

    note() is called on the feed's hot path and only touches a dict under a lock. flush()
    writes everything gathered so far in one statement; the caller decides when (the
    dashboard calls maybe_flush() after responding, which flushes at most once a minute)."""

    def __init__(self, interval: float = 60.0):
        self.interval = interval
        self._lock = threading.Lock()
        self._pending = {}
        self._last_flush = time.monotonic()

    def note(self, clerk_id: str, exact_total, total, tz_offset_min=None, now: datetime | None = None):
        if not clerk_id or clerk_id == "dev_admin":
            return
        now = now or datetime.now(timezone.utc)
        _, _, off = local_time(now, tz_offset_min)
        day = (now + timedelta(minutes=off)).date()
        key = (clerk_id, day)
        with self._lock:
            cur = self._pending.get(key)
            if cur is None:
                cur = self._pending[key] = {"views": 0, "max_exact": None, "max_total": None,
                                            "tz": None, "first": now, "last": now}
            cur["views"] += 1
            e, t = _int(exact_total, 0), _int(total, 0)
            if e is not None:
                cur["max_exact"] = e if cur["max_exact"] is None else max(cur["max_exact"], e)
            if t is not None:
                cur["max_total"] = t if cur["max_total"] is None else max(cur["max_total"], t)
            if _int(tz_offset_min, -840, 840) is not None:
                cur["tz"] = int(tz_offset_min)
            cur["last"] = now

    def due(self) -> bool:
        return bool(self._pending) and time.monotonic() - self._last_flush >= self.interval

    def take(self) -> dict:
        with self._lock:
            out, self._pending = self._pending, {}
            self._last_flush = time.monotonic()
        return out

    def flush(self, cur) -> int:
        rows = self.take()
        if not rows:
            return 0
        values = [(k[0], k[1], v["views"], v["max_exact"], v["max_total"], v["tz"], v["first"], v["last"])
                  for k, v in rows.items()]
        import psycopg2.extras
        psycopg2.extras.execute_values(cur, """
            INSERT INTO feed_daily (clerk_id, day, views, max_exact, max_total, tz_offset_min, first_at, last_at)
            VALUES %s
            ON CONFLICT (clerk_id, day) DO UPDATE SET
                views = feed_daily.views + EXCLUDED.views,
                max_exact = GREATEST(feed_daily.max_exact, EXCLUDED.max_exact),
                max_total = GREATEST(feed_daily.max_total, EXCLUDED.max_total),
                tz_offset_min = COALESCE(EXCLUDED.tz_offset_min, feed_daily.tz_offset_min),
                last_at = GREATEST(feed_daily.last_at, EXCLUDED.last_at);
        """, values)
        return len(values)

    def restore(self, rows: dict):
        """Put rows back after a failed flush, so a database blip loses nothing."""
        with self._lock:
            for k, v in rows.items():
                cur = self._pending.get(k)
                if cur is None:
                    self._pending[k] = v
                else:
                    cur["views"] += v["views"]
                    for f in ("max_exact", "max_total"):
                        if v[f] is not None:
                            cur[f] = v[f] if cur[f] is None else max(cur[f], v[f])
                    cur["first"] = min(cur["first"], v["first"])


FEED_DAILY = FeedDaily()


# ---------------------------------------------------------------------------------------
# The report the admin console reads
# ---------------------------------------------------------------------------------------
def report(cur, days: int = 30, exclude_clerk_ids=()) -> dict:
    """How useful the core loop actually is, over the last `days`:

      * totals: apply clicks, people who clicked, tracker updates, people who confirmed an
        application, interviews, offers;
      * by surface and by section (exact vs similar), and similar clicks by band;
      * by local hour of day and weekday;
      * the funnel visited -> applied -> interview -> offer, from tracker history;
      * per person: clicks from exact and from similar, the largest exact / total feed they
        were shown, feeds served, tracker updates and their furthest status.
    """
    days = max(1, min(int(days or 30), 365))
    since = datetime.now(timezone.utc) - timedelta(days=days)
    excl = list(exclude_clerk_ids or ()) or ["__none__"]

    def rows(sql, params=()):
        cur.execute(sql, params)
        return cur.fetchall()

    out = {"days": days, "since": since.isoformat()}
    t = rows("""
        SELECT COUNT(*), COUNT(DISTINCT clerk_id),
               COUNT(*) FILTER (WHERE section = 'exact'), COUNT(*) FILTER (WHERE section = 'similar'),
               COUNT(*) FILTER (WHERE surface IN ('digest_email','digest_telegram','role_alert_email','role_alert_telegram'))
        FROM apply_events WHERE created_at >= %s AND COALESCE(clerk_id,'') <> ALL(%s);
    """, (since, excl))[0]
    out["totals"] = {"apply_clicks": t[0], "clickers": t[1], "exact_clicks": t[2],
                     "similar_clicks": t[3], "message_clicks": t[4]}
    out["by_surface"] = [{"key": r[0], "n": r[1]} for r in rows("""
        SELECT surface, COUNT(*) FROM apply_events WHERE created_at >= %s AND COALESCE(clerk_id,'') <> ALL(%s)
        GROUP BY 1 ORDER BY 2 DESC;""", (since, excl))]
    out["by_band"] = [{"key": f"band {r[0]}", "n": r[1]} for r in rows("""
        SELECT COALESCE(band, 0), COUNT(*) FROM apply_events
        WHERE created_at >= %s AND section = 'similar' AND COALESCE(clerk_id,'') <> ALL(%s)
        GROUP BY 1 ORDER BY 1;""", (since, excl))]
    hours = dict(rows("""
        SELECT local_hour, COUNT(*) FROM apply_events WHERE created_at >= %s AND COALESCE(clerk_id,'') <> ALL(%s)
        GROUP BY 1;""", (since, excl)))
    out["by_hour"] = [{"key": f"{h:02d}:00", "n": hours.get(h, 0)} for h in range(24)]
    dows = dict(rows("""
        SELECT local_dow, COUNT(*) FROM apply_events WHERE created_at >= %s AND COALESCE(clerk_id,'') <> ALL(%s)
        GROUP BY 1;""", (since, excl)))
    names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    out["by_weekday"] = [{"key": names[d], "n": dows.get(d, 0)} for d in range(7)]
    rk = rows("""
        SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY rank),
               percentile_cont(0.9) WITHIN GROUP (ORDER BY rank)
        FROM apply_events WHERE created_at >= %s AND rank IS NOT NULL AND COALESCE(clerk_id,'') <> ALL(%s);
    """, (since, excl))[0]
    out["rank"] = {"p50": rk[0], "p90": rk[1]}

    # Tracker: what people told us after the click. history entries carry `source` from now on;
    # older entries have none and count as "unknown".
    f = rows("""
        SELECT COUNT(DISTINCT a.user_id) FILTER (WHERE h->>'status' = 'visited'),
               COUNT(DISTINCT (a.user_id, a.job_id)) FILTER (WHERE h->>'status' = 'visited'),
               COUNT(DISTINCT (a.user_id, a.job_id)) FILTER (WHERE h->>'status' = ANY(%s)),
               COUNT(DISTINCT (a.user_id, a.job_id)) FILTER (WHERE h->>'status' = ANY(%s)),
               COUNT(DISTINCT (a.user_id, a.job_id)) FILTER (WHERE h->>'status' = 'offer'),
               COUNT(DISTINCT (a.user_id, a.job_id)) FILTER (WHERE h->>'status' = 'not_applied'),
               COUNT(*) FILTER (WHERE COALESCE(h->>'source','') NOT IN ('apply_click','') ),
               COUNT(DISTINCT a.user_id) FILTER (WHERE COALESCE(h->>'source','') NOT IN ('apply_click',''))
        FROM user_job_applications a
        JOIN users u ON u.id = a.user_id
        CROSS JOIN LATERAL jsonb_array_elements(a.history) h
        WHERE COALESCE((h->>'at')::timestamptz, a.updated_at) >= %s AND u.clerk_id <> ALL(%s);
    """, (list(APPLIED_STATUSES), list(INTERVIEW_STATUSES), since, excl))[0]
    out["funnel"] = [
        {"key": "opened (apply click)", "n": f[1]},
        {"key": "confirmed applied", "n": f[2]},
        {"key": "interview stage", "n": f[3]},
        {"key": "offer", "n": f[4]},
        {"key": "decided not to apply", "n": f[5]},
    ]
    out["tracker"] = {"manual_updates": f[6], "people_updating": f[7]}

    out["people"] = [{
        "clerk_id": r[0], "email": r[1], "plan": r[2], "clicks": r[3], "exact": r[4], "similar": r[5],
        "messages": r[6], "max_exact": r[7], "max_total": r[8], "feeds": r[9], "updates": r[10],
        "furthest": r[11], "last_click": r[12].isoformat() if r[12] else None,
    } for r in rows("""
        WITH clicks AS (
            SELECT clerk_id, COUNT(*) n,
                   COUNT(*) FILTER (WHERE section = 'exact') ex,
                   COUNT(*) FILTER (WHERE section = 'similar') si,
                   COUNT(*) FILTER (WHERE surface LIKE 'digest%%' OR surface LIKE 'role_alert%%') msg,
                   MAX(created_at) last
            FROM apply_events WHERE created_at >= %s GROUP BY 1),
        feeds AS (
            SELECT clerk_id, SUM(views) v, MAX(max_exact) me, MAX(max_total) mt
            FROM feed_daily WHERE day >= %s::date GROUP BY 1),
        upd AS (
            SELECT u.clerk_id,
                   COUNT(*) FILTER (WHERE COALESCE(h->>'source','') NOT IN ('apply_click','')) n,
                   MAX(CASE h->>'status'
                         WHEN 'offer' THEN 6 WHEN 'onsite' THEN 5 WHEN 'technical_interview' THEN 4
                         WHEN 'behavioral_interview' THEN 4 WHEN 'phone_screen' THEN 3 WHEN 'oa' THEN 3
                         WHEN 'applied' THEN 2 WHEN 'visited' THEN 1 ELSE 0 END) furthest
            FROM user_job_applications a JOIN users u ON u.id = a.user_id
            CROSS JOIN LATERAL jsonb_array_elements(a.history) h
            WHERE COALESCE((h->>'at')::timestamptz, a.updated_at) >= %s GROUP BY 1)
        SELECT ids.clerk_id, u.email, COALESCE(u.plan_tier,'free'), COALESCE(c.n,0), COALESCE(c.ex,0),
               COALESCE(c.si,0), COALESCE(c.msg,0), f.me, f.mt, COALESCE(f.v,0), COALESCE(p.n,0),
               p.furthest, c.last
        FROM (SELECT clerk_id FROM clicks UNION SELECT clerk_id FROM upd) ids(clerk_id)
        LEFT JOIN clicks c USING (clerk_id) LEFT JOIN feeds f USING (clerk_id) LEFT JOIN upd p USING (clerk_id)
        LEFT JOIN users u ON u.clerk_id = ids.clerk_id
        WHERE ids.clerk_id IS NOT NULL AND ids.clerk_id <> ALL(%s)
        ORDER BY COALESCE(c.n,0) DESC, COALESCE(p.n,0) DESC LIMIT 200;
    """, (since, since, since, excl))]
    stage = {6: "offer", 5: "onsite", 4: "interview", 3: "screen / OA", 2: "applied", 1: "opened", 0: "-"}
    for p in out["people"]:
        p["furthest"] = stage.get(p["furthest"] or 0, "-")
    return out

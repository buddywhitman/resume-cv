"""A small randomised swap on the feed's first page, so position bias can be measured.

Why. The intent ranker (personabench/intent.py) learns from Apply clicks, but a click at rank 1
is partly "it was at rank 1". apply_events stores the rank of each click and nothing else, so
the effect of position cannot be separated from the effect of the role. The standard fix is a
tiny randomised intervention: for a few people, on the first page only, the role at rank 1 and
the role at rank k trade places. Then the same role is seen at two positions by comparable
people, and the click rate at each position, per feed served, gives the examination curve.

Rules, because this changes what a person sees:
  * Off unless POSITION_SWAP_RATE is set above 0 (a fraction of people, default 0).
  * Paid feeds only: the free ten are a ledger shared with the map, and are not touched.
  * First page, default sort, no search, and only inside the exact matches (never moves a
    similar role above an exact one).
  * Swaps rank 1 with one of ranks 2 to 5, chosen from a hash of the person and the day, so
    the same person sees the same order all day (no flicker, no refresh shopping).
  * The response says it happened (`swap_k`) and the Apply beacon echoes it, so the arm is
    recorded with every click; feeds served per arm are counted too, which is the denominator.
"""
import hashlib
import os
import threading
from datetime import date

MAX_K = 5   # ranks 2..5


def rate() -> float:
    try:
        r = float(os.getenv("POSITION_SWAP_RATE", "0") or 0)
    except ValueError:
        return 0.0
    return min(max(r, 0.0), 0.5)


def _h(clerk_id: str, day: date, salt: str) -> float:
    d = hashlib.sha256(f"{salt}:{clerk_id}:{day.isoformat()}".encode("utf-8")).digest()
    return int.from_bytes(d[:8], "big") / float(1 << 64)


def choose(clerk_id: str, day: date, fraction: float | None = None) -> int | None:
    """The rank (2..MAX_K) that rank 1 trades with for this person today, or None."""
    f = rate() if fraction is None else fraction
    if not clerk_id or clerk_id == "dev_admin" or f <= 0:
        return None
    if _h(clerk_id, day, "in") >= f:
        return None
    return 2 + int(_h(clerk_id, day, "k") * (MAX_K - 1))


def apply(jobs: list, k: int | None, exact_total: int | None = None) -> bool:
    """Swap jobs[0] and jobs[k-1] in place. False (and no change) when the list is too short
    or either role would cross the line between exact and similar matches."""
    if not k or k < 2 or len(jobs) < k:
        return False
    if exact_total is not None and exact_total < k:
        return False
    if jobs[0].get("exact") is False or jobs[k - 1].get("exact") is False:
        return False
    jobs[0], jobs[k - 1] = jobs[k - 1], jobs[0]
    return True


class Views:
    """Feeds served per (day, k): the denominator for clicks per position. In memory, flushed
    with the other per-day counts."""

    def __init__(self):
        self._lock = threading.Lock()
        self._n = {}

    def note(self, day: date, k: int):
        with self._lock:
            self._n[(day, k)] = self._n.get((day, k), 0) + 1

    def take(self) -> dict:
        with self._lock:
            out, self._n = self._n, {}
        return out

    def restore(self, rows: dict):
        with self._lock:
            for key, n in rows.items():
                self._n[key] = self._n.get(key, 0) + n


VIEWS = Views()

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS swap_views (
    day   DATE NOT NULL,
    k     SMALLINT NOT NULL,
    views INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, k)
);
ALTER TABLE apply_events ADD COLUMN IF NOT EXISTS swap_k SMALLINT;
"""


def flush(cur, rows: dict) -> int:
    for (day, k), n in rows.items():
        cur.execute("INSERT INTO swap_views (day, k, views) VALUES (%s,%s,%s) "
                    "ON CONFLICT (day, k) DO UPDATE SET views = swap_views.views + EXCLUDED.views;",
                    (day, k, n))
    return len(rows)


def report(cur, days: int = 30) -> dict:
    """Clicks and feeds served by arm. Arm 0 is everyone who was not swapped. Click rate for the
    rank-1 role at rank 1 versus rank k, per feed served, is what the examination curve is."""
    days = max(1, min(int(days or 30), 365))
    cur.execute("SELECT COALESCE(swap_k,0), rank, COUNT(*) FROM apply_events "
                "WHERE created_at >= NOW() - (%s || ' days')::interval AND rank IS NOT NULL AND rank <= %s "
                "GROUP BY 1,2 ORDER BY 1,2;", (str(days), MAX_K))
    clicks = [{"arm": a, "rank": r, "clicks": n} for a, r, n in cur.fetchall()]
    cur.execute("SELECT k, SUM(views) FROM swap_views WHERE day >= CURRENT_DATE - %s GROUP BY 1 ORDER BY 1;", (days,))
    views = {k: int(v) for k, v in cur.fetchall()}
    return {"days": days, "clicks": clicks, "views_by_arm": views}

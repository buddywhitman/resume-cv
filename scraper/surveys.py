"""BL-20: what people tell us about price, and which unbuilt features they reach for.

Three things, all first-party and stored in Postgres so the answers survive an ad blocker and
a declined cookie banner (the person typed them in on purpose):

  * the exit question, asked once when someone closes the plans sheet with "Maybe later":
    "What stopped you today?" with five answers, the last with its own text;
  * the Van Westendorp price questions (four monthly prices), offered after the exit
    question. The intro line depends on the market the person is in;
  * fake doors: a tile for a feature we have not built (sponsor history for people in the
    US, introductions for working people in India), shown at one of a few prices after the
    person's first confirmed application. Clicking it records interest at that price, says
    plainly that the feature does not exist yet and that nothing was charged, and puts the
    account's own email on the waitlist. No new email is collected.

Rules for the fake doors (the backlog's BL-20): at most one tile per person per week, a run
of three weeks from FAKE_DOOR_START, never for Ultimate holders. The price cell is a
deterministic hash of the account id, so the same person always sees the same price.
"""
import hashlib
import json
import os
from datetime import date, timedelta

EXIT_REASONS = ("price", "not_yet", "no_trust", "could_not_pay", "other")
PRICE_KEYS = ("too_cheap", "cheap", "expensive", "too_expensive")
SURVEYS = ("exit", "price")

FAKE_DOORS = {
    # feature: (segment it is shown to, currency, price cells)
    "sponsor_history": ("us", "USD", (19, 29, 39)),
    "introductions": ("in_professional", "INR", (399, 499)),
}
FAKE_DOOR_START = os.environ.get("FAKE_DOOR_START", "2027-01-11")
FAKE_DOOR_DAYS = int(os.environ.get("FAKE_DOOR_DAYS", "21") or 21)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS user_surveys (
    id          BIGSERIAL PRIMARY KEY,
    clerk_id    TEXT NOT NULL,
    survey      TEXT NOT NULL,
    answers     JSONB NOT NULL,
    segment     TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS user_surveys_survey_idx ON user_surveys (survey, created_at);
CREATE TABLE IF NOT EXISTS feature_waitlist (
    clerk_id    TEXT NOT NULL,
    feature     TEXT NOT NULL,
    price_shown INTEGER,
    currency    TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (clerk_id, feature)
);
"""


def _window(start=None, days=None):
    try:
        s = date.fromisoformat(start or FAKE_DOOR_START)
    except ValueError:
        return None, None
    return s, s + timedelta(days=days if days is not None else FAKE_DOOR_DAYS)


def fake_door_open(today=None, start=None, days=None):
    """True while the three-week run is on."""
    s, e = _window(start, days)
    if s is None:
        return False
    t = today or date.today()
    return s <= t < e


def price_cell(clerk_id, feature):
    """The price this account sees for this feature: the same every time."""
    cells = FAKE_DOORS[feature][2]
    h = int(hashlib.sha256(f"{feature}:{clerk_id}".encode("utf-8")).hexdigest()[:8], 16)
    return cells[h % len(cells)]


def fake_door_config(clerk_id, today=None):
    """What the browser needs to decide on a tile: whether the run is on and this account's
    price per feature. Who sees which tile (segment, first apply, weekly cap, Ultimate) is
    decided in the page, which knows the profile and the tracker."""
    if not fake_door_open(today):
        return {"open": False}
    out = {"open": True, "features": {}}
    for f, (segment, currency, _) in FAKE_DOORS.items():
        out["features"][f] = {"segment": segment, "currency": currency,
                              "price": price_cell(clerk_id or "anon", f)}
    return out


def _price(v):
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    if n < 0 or n > 1_000_000:
        return None
    return round(n, 2)


def normalise(body):
    """The answer the page sent, cut down to what we keep. Returns (survey, answers, error)."""
    survey = str(body.get("survey") or "").strip().lower()
    if survey not in SURVEYS:
        return None, None, "Unknown survey."
    segment = str(body.get("segment") or "")[:20]
    if survey == "exit":
        reason = str(body.get("reason") or "").strip().lower()
        if reason not in EXIT_REASONS:
            return None, None, "Pick one answer."
        ans = {"reason": reason, "trigger": str(body.get("trigger") or "")[:40]}
        if reason == "other":
            ans["text"] = str(body.get("text") or "").strip()[:300]
        return survey, dict(ans, segment=segment), None
    prices = {k: _price(body.get(k)) for k in PRICE_KEYS}
    if all(v is None for v in prices.values()):
        return None, None, "Enter at least one price."
    vals = [prices[k] for k in PRICE_KEYS]
    ordered = all(a is not None and b is not None and a <= b for a, b in zip(vals, vals[1:]))
    ans = dict(prices, currency=str(body.get("currency") or "")[:3].upper(),
               consistent=ordered, segment=segment)
    return survey, ans, None


def record(cur, clerk_id, survey, answers):
    cur.execute("INSERT INTO user_surveys (clerk_id, survey, answers, segment) VALUES (%s, %s, %s, %s)",
                (clerk_id, survey, json.dumps(answers), answers.get("segment") or None))


def join_waitlist(cur, clerk_id, feature):
    """Interest at the price this account was shown. Idempotent per account and feature."""
    if feature not in FAKE_DOORS:
        raise ValueError("unknown feature")
    currency = FAKE_DOORS[feature][1]
    price = price_cell(clerk_id, feature)
    cur.execute("INSERT INTO feature_waitlist (clerk_id, feature, price_shown, currency) "
                "VALUES (%s, %s, %s, %s) ON CONFLICT (clerk_id, feature) DO NOTHING",
                (clerk_id, feature, price, currency))
    return price, currency

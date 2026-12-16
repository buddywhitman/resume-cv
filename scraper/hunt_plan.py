"""BL-16: the Weekly Hunt Plan, and BL-13's remainder (roles opened but not confirmed).

One plan a week, built from what we already hold, nothing invented:

  * apply: the best exact matches not yet in the tracker (PAID_APPLY for Pro and Ultimate);
  * confirm: roles the person opened from Apply but never said they applied to (tracker status
    "visited"). BL-13 asks for these to appear in the weekly plan;
  * follow up: applications marked "applied" FOLLOW_UP_DAYS or more ago with no change since;
  * one résumé line: for the field most of this week's matches are in.

Free accounts see a three-step version (FREE_STEPS); the steps after it are named, unpriced.
The tracker draws the same plan in the browser (src/app.js, buildPlan); the digest email
carries it as a block above its roles (digest.render). Constants are checked against the
browser's in tests/test_hunt_plan.py so the two cannot drift.
"""
from collections import Counter
from datetime import datetime, timezone

PAID_APPLY = 5
FREE_APPLY = 3
FREE_STEPS = 3
FOLLOW_UP_DAYS = 7
STEPS = ("apply", "confirm", "follow_up", "resume")


def week_key(now: datetime | None = None) -> str:
    y, w, _ = (now or datetime.now(timezone.utc)).isocalendar()
    return f"{y}-W{w:02d}"


def _days(ts, now):
    if not ts:
        return None
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return (now - ts).days


def load_apps(cur, clerk_id: str) -> list[dict]:
    """The person's tracker rows with the role's title and company."""
    cur.execute("""
        SELECT a.job_id, a.status, a.updated_at, j.title, j.company
        FROM user_job_applications a
        JOIN users u ON u.id = a.user_id
        LEFT JOIN jobs j ON j.id = a.job_id
        WHERE u.clerk_id = %s
        ORDER BY a.updated_at DESC LIMIT 500;""", (clerk_id,))
    return [{"job_id": r[0], "status": r[1], "updated_at": r[2], "title": r[3] or "", "company": r[4] or ""}
            for r in cur.fetchall()]


def build(roles: list[dict], apps: list[dict], plan_tier: str = "free",
          now: datetime | None = None) -> dict:
    """The week's plan. `roles` are ranked feed rows (id, title, company, exact, category);
    `apps` are tracker rows (job_id, status, updated_at, title, company)."""
    now = now or datetime.now(timezone.utc)
    paid = plan_tier in ("pro", "ultimate")
    tracked = {a.get("job_id") for a in apps}
    exact = [r for r in roles if r.get("exact") is not False]
    apply = [r for r in exact if r.get("id") not in tracked][:PAID_APPLY if paid else FREE_APPLY]
    confirm = [a for a in apps if a.get("status") == "visited"]
    follow = [dict(a, days=_days(a.get("updated_at"), now)) for a in apps
              if a.get("status") == "applied" and (_days(a.get("updated_at"), now) or 0) >= FOLLOW_UP_DAYS]
    cats = Counter(str(r.get("category") or "").split(">")[-1].strip() for r in exact if r.get("category"))
    field = cats.most_common(1)[0][0] if cats else ""
    steps = []
    if apply:
        steps.append({"k": "apply", "roles": apply})
    if confirm:
        steps.append({"k": "confirm", "apps": confirm})
    if follow:
        steps.append({"k": "follow_up", "apps": follow})
    if field:
        steps.append({"k": "resume", "field": field})
    locked = []
    if not paid and len(steps) > FREE_STEPS:
        locked = [s["k"] for s in steps[FREE_STEPS:]]
        steps = steps[:FREE_STEPS]
    return {"week": week_key(now), "steps": steps, "locked": locked}


def step_line(step: dict) -> str:
    k = step["k"]
    if k == "apply":
        n = len(step["roles"])
        return f"Apply to {n} role{'s' if n != 1 else ''} that fit you"
    if k == "confirm":
        n = len(step["apps"])
        return f"Tell us whether you applied to {n} role{'s' if n != 1 else ''} you opened"
    if k == "follow_up":
        n = len(step["apps"])
        return f"Follow up on {n} application{'s' if n != 1 else ''} from more than a week ago"
    return f"Update one résumé line for {step['field']} roles"


def text_block(plan: dict) -> str:
    if not plan or not plan.get("steps"):
        return ""
    lines = ["This week:"] + [f"{i}. {step_line(s)}" for i, s in enumerate(plan["steps"], 1)]
    return "\n".join(lines)

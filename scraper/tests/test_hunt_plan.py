"""BL-16: the Weekly Hunt Plan (hunt_plan.py, the tracker and the digest email)."""
import re
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import digest
import hunt_plan

ROOT = Path(__file__).resolve().parent.parent
APP = (ROOT / "src" / "app.js").read_text(encoding="utf-8")
NOW = datetime(2026, 12, 16, 12, tzinfo=timezone.utc)


def roles(n, exact=True, cat="Data Science"):
    return [{"id": i, "title": f"Role {i}", "company": f"Co {i}", "exact": exact, "category": cat}
            for i in range(1, n + 1)]


class Build(unittest.TestCase):
    def test_paid_plan_has_every_step(self):
        apps = [{"job_id": 1, "status": "applied", "updated_at": NOW - timedelta(days=9)},
                {"job_id": 2, "status": "visited", "updated_at": NOW - timedelta(days=1)},
                {"job_id": 3, "status": "applied", "updated_at": NOW - timedelta(days=2)}]
        p = hunt_plan.build(roles(10), apps, "pro", NOW)
        self.assertEqual([s["k"] for s in p["steps"]], ["apply", "confirm", "follow_up", "resume"])
        self.assertEqual([r["id"] for r in p["steps"][0]["roles"]], [4, 5, 6, 7, 8])   # tracked ones left out
        self.assertEqual([a["job_id"] for a in p["steps"][2]["apps"]], [1])            # only a week or older
        self.assertEqual(p["steps"][3]["field"], "Data Science")
        self.assertEqual(p["locked"], [])
        self.assertEqual(p["week"], "2026-W51")

    def test_free_plan_is_three_steps(self):
        apps = [{"job_id": 1, "status": "applied", "updated_at": NOW - timedelta(days=9)},
                {"job_id": 2, "status": "visited", "updated_at": NOW}]
        p = hunt_plan.build(roles(10), apps, "free", NOW)
        self.assertEqual(len(p["steps"]), hunt_plan.FREE_STEPS)
        self.assertEqual(len(p["steps"][0]["roles"]), hunt_plan.FREE_APPLY)
        self.assertEqual(p["locked"], ["resume"])

    def test_only_exact_matches_are_suggested(self):
        p = hunt_plan.build(roles(4, exact=False), [], "pro", NOW)
        self.assertEqual(p["steps"], [])

    def test_text_block(self):
        p = hunt_plan.build(roles(2), [], "pro", NOW)
        self.assertEqual(hunt_plan.text_block(p),
                         "This week:\n1. Apply to 2 roles that fit you\n2. Update one résumé line for Data Science roles")
        self.assertEqual(hunt_plan.text_block({"steps": []}), "")


class Email(unittest.TestCase):
    def test_digest_carries_the_plan(self):
        p = hunt_plan.build(roles(2), [], "ultimate", NOW)
        _, text, body = digest.render([{"title": "Role 1", "company": "Co 1", "url": "https://x.test/1"}],
                                      "ultimate", hunt=p)
        self.assertIn("This week:", text)
        self.assertIn("Your plan this week", body)
        self.assertIn("utm_content=plan", body)
        _, text, body = digest.render([], "ultimate")
        self.assertNotIn("Your plan this week", body)


class SameRulesInTheBrowser(unittest.TestCase):
    def test_constants_match(self):
        for js, py in (("PLAN_PAID_APPLY", hunt_plan.PAID_APPLY), ("PLAN_FREE_APPLY", hunt_plan.FREE_APPLY),
                       ("PLAN_FREE_STEPS", hunt_plan.FREE_STEPS), ("PLAN_FOLLOW_UP_DAYS", hunt_plan.FOLLOW_UP_DAYS)):
            self.assertEqual(int(re.search(js + r" = (\d+)", APP).group(1)), py, js)

    def test_steps_and_events(self):
        body = APP[APP.index("function buildPlan("):APP.index("function appTitle(")]
        for k in hunt_plan.STEPS:
            self.assertIn(f'k: "{k}"', body)
        self.assertIn('a.status === "visited"', body)   # BL-13: opened, not confirmed
        for ev in ("plan_viewed", "plan_step_done"):
            self.assertIn(f'track("{ev}"', APP)
        self.assertIn("renderPlan();", APP[APP.index("function renderSaved(){"):][:60])


if __name__ == "__main__":
    unittest.main()

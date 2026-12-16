"""BL-17: the deadline and US work-status questions (master plan 3.2 and 3.3)."""
import datetime
import re
import unittest
from pathlib import Path

import dashboard as d

APP = (Path(__file__).resolve().parent.parent / "src" / "app.js").read_text(encoding="utf-8")


class PersonProps(unittest.TestCase):
    def test_only_answered_keys(self):
        self.assertEqual(d.onboarding_person_props(None, None, {}), {})
        self.assertEqual(d.onboarding_person_props("", "", {"in": ["citizen"]}), {})

    def test_deadline_and_us_status(self):
        p = d.onboarding_person_props("3_months", "", {"us": ["f1_opt", "authorised"], "in": ["citizen"]})
        self.assertEqual(p, {"job_deadline": "3_months", "us_work_status": "f1_opt"})

    def test_months_left(self):
        t = datetime.date.today()
        y, m = (t.year + 1, t.month)
        p = d.onboarding_person_props(None, f"{y}-{m:02d}", {"us": ["h1b"]})
        self.assertEqual(p["permission_months_left"], 12)
        self.assertEqual(p["permission_end"], f"{y}-{m:02d}")


class Wiring(unittest.TestCase):
    def test_vocabulary_matches_the_client(self):
        block = re.search(r"var JOB_DEADLINES = (\[.*?\]);", APP, re.S).group(1)
        self.assertEqual(tuple(re.findall(r'\["(\w+)",', block)), d.JOB_DEADLINES)

    def test_step_is_a_real_url_and_asked_after_kind_of_work(self):
        self.assertIn("/onboarding/deadline", d.ONBOARDING_STEP_PATHS)
        self.assertIn('{ k: "categories" }, { k: "deadline" }, { k: "workauth" }', APP)
        keys = re.search(r"var ONBOARDING_STEP_KEYS = \[(.*?)\];", APP, re.S).group(1)
        self.assertIn('"deadline"', keys)

    def test_events_and_payload(self):
        for ev in ("deadline_selected", "visa_status_selected", "clock_end_set"):
            self.assertIn(f'track("{ev}"', APP)
        self.assertIn("job_deadline: p.job_deadline", APP)
        self.assertIn("permission_end: hasUsClock()", APP)

    def test_schema_and_upsert_keep_an_answer_an_old_client_did_not_send(self):
        src = (Path(d.__file__)).read_text(encoding="utf-8")
        self.assertIn("ADD COLUMN IF NOT EXISTS job_deadline TEXT", src)
        self.assertIn("ADD COLUMN IF NOT EXISTS permission_end TEXT", src)
        self.assertIn("COALESCE(EXCLUDED.job_deadline, user_preferences.job_deadline)", src)


class ExperimentExposure(unittest.TestCase):
    def test_exposure_points(self):
        self.assertIn('expProps("paywall")', APP)
        self.assertIn('expProps("onboarding")', APP)
        self.assertIn('"$feature/" + f', APP)


if __name__ == "__main__":
    unittest.main()

"""scripts/hosted_budget.py: the arithmetic that keeps scheduled work inside the free tier."""
import datetime as dt
import importlib.util
import sys
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "hosted_budget", Path(__file__).resolve().parents[2] / "scripts" / "hosted_budget.py")
HB = importlib.util.module_from_spec(SPEC)
sys.modules["hosted_budget"] = HB
SPEC.loader.exec_module(HB)


def job(start, end, labels=("ubuntu-latest",)):
    return {"started_at": start, "completed_at": end, "labels": list(labels)}


class TestJobMinutes(unittest.TestCase):
    def test_rounds_up_per_job(self):
        self.assertEqual(HB.job_minutes(job("2026-12-01T10:00:00Z", "2026-12-01T10:00:05Z")), 1)
        self.assertEqual(HB.job_minutes(job("2026-12-01T10:00:00Z", "2026-12-01T10:01:01Z")), 2)
        self.assertEqual(HB.job_minutes(job("2026-12-01T10:00:00Z", "2026-12-01T10:05:00Z")), 5)

    def test_self_hosted_and_unfinished_are_free(self):
        self.assertEqual(HB.job_minutes(job("2026-12-01T10:00:00Z", "2026-12-01T11:00:00Z",
                                            ("self-hosted", "edge-node"))), 0)
        self.assertEqual(HB.job_minutes({"started_at": "2026-12-01T10:00:00Z", "completed_at": None, "labels": []}), 0)
        self.assertEqual(HB.job_minutes(job("2026-12-01T10:00:00Z", "2026-12-01T09:00:00Z")), 0)

    def test_skipped_jobs_with_zero_duration_cost_nothing(self):
        self.assertEqual(HB.job_minutes(job("2026-12-01T10:00:00Z", "2026-12-01T10:00:00Z")), 0)


class TestDecide(unittest.TestCase):
    def test_allows_under_the_ceiling(self):
        d = HB.decide(used=900, need=8, quota=2000, ceiling=1200)
        self.assertTrue(d["allow"])
        self.assertEqual(d["remaining_for_scheduled"], 300)

    def test_scheduled_work_yields_to_ci_above_the_ceiling(self):
        self.assertFalse(HB.decide(used=1195, need=8, quota=2000, ceiling=1200)["allow"])
        self.assertFalse(HB.decide(used=1500, need=1, quota=2000, ceiling=1200)["allow"])

    def test_ceiling_never_exceeds_quota(self):
        self.assertEqual(HB.decide(used=0, need=0, quota=1000, ceiling=5000)["ceiling"], 1000)

    def test_month_start(self):
        self.assertEqual(HB.month_start(dt.datetime(2026, 12, 17, tzinfo=dt.timezone.utc)), "2026-12-01")


if __name__ == "__main__":
    unittest.main()

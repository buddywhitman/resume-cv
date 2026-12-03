"""liveness.py: what counts as a taken-down posting, and what never does."""
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import liveness as L  # noqa: E402


class TestAtsProbe(unittest.TestCase):
    def test_greenhouse_lever_smartrecruiters_workday(self):
        self.assertEqual(L.ats_probe("https://boards.greenhouse.io/acme/jobs/123456")[1], "greenhouse")
        self.assertIn("boards-api.greenhouse.io/v1/boards/acme/jobs/123456",
                      L.ats_probe("https://job-boards.greenhouse.io/acme/jobs/123456")[0])
        self.assertIn("api.lever.co/v0/postings/acme/",
                      L.ats_probe("https://jobs.lever.co/acme/0b2c6a8e-1111-2222-3333-444455556666")[0])
        self.assertIn("api.smartrecruiters.com/v1/companies/Acme/postings/744000012345",
                      L.ats_probe("https://jobs.smartrecruiters.com/Acme/744000012345-data-analyst")[0])
        self.assertEqual(L.ats_probe("https://nvidia.wd5.myworkdayjobs.com/en-US/NVIDIAExternalCareerSite/job/"
                                     "US-CA-Santa-Clara/Engineer_JR123")[0],
                         "https://nvidia.wd5.myworkdayjobs.com/wday/cxs/nvidia/NVIDIAExternalCareerSite/job/"
                         "US-CA-Santa-Clara/Engineer_JR123")
        self.assertIsNone(L.ats_probe("https://careers.acme.com/jobs/123"))


class TestNotEvidence(unittest.TestCase):
    """Throttling, server errors and refusals must never read as 'closed'."""

    def test_throttle_and_server_errors_are_unknown(self):
        for code in (403, 429, 500, 502, 503):
            self.assertEqual(L.classify_page("https://x.com/jobs/1", code, "", "")[0], L.UNKNOWN)
            self.assertEqual(L.classify_api("greenhouse", code, "")[0], L.UNKNOWN)

    def test_workday_api_404_needs_confirmation(self):
        self.assertEqual(L.classify_api("workday", 404, "")[0], L.SUSPECT)


class TestClosed(unittest.TestCase):
    def test_api_and_page_404_close_at_once(self):
        self.assertEqual(L.classify_api("greenhouse", 404, "")[0], L.CLOSED)
        self.assertEqual(L.classify_api("lever", 404, "")[0], L.CLOSED)
        self.assertEqual(L.classify_page("https://x.com/jobs/1", 410, "", "")[0], L.CLOSED)

    def test_wording_and_redirects_are_suspect_until_seen_twice(self):
        st, why = L.classify_page("https://x.com/jobs/123", 200, "https://x.com/jobs/123",
                                  "<h1>Sorry, this position has been filled.</h1>")
        self.assertEqual(st, L.SUSPECT)
        st, _ = L.classify_page("https://x.com/careers/job/123", 200, "https://x.com/careers", "<h1>Careers</h1>")
        self.assertEqual(st, L.SUSPECT)
        now = time.time()
        self.assertEqual(L.resolve(None, L.SUSPECT, why, now)[0], L.SUSPECT)
        self.assertEqual(L.resolve({"state": L.SUSPECT, "checked_ts": now - 3600}, L.SUSPECT, why, now)[0], L.SUSPECT)
        self.assertEqual(L.resolve({"state": L.SUSPECT, "checked_ts": now - 7 * 3600}, L.SUSPECT, why, now)[0],
                         L.CLOSED)

    def test_expired_valid_through(self):
        body = '{"@type": "JobPosting", "validThrough": "2020-01-31T00:00"}'
        self.assertEqual(L.classify_page("https://x.com/jobs/1", 200, "https://x.com/jobs/1", body)[0], L.SUSPECT)

    def test_live_page_is_open(self):
        body = "<h1>Data Analyst</h1><button>Apply now</button>"
        self.assertEqual(L.classify_page("https://x.com/jobs/1", 200, "https://x.com/jobs/1", body)[0], L.OPEN)
        self.assertEqual(L.classify_api("greenhouse", 200, "{}")[0], L.OPEN)

    def test_live_posting_text_mentioning_closure_elsewhere_is_open(self):
        # A role description that happens to say "no longer" in another sense.
        body = "You will make sure customers are no longer waiting. Apply now."
        self.assertEqual(L.classify_page("https://x.com/jobs/1", 200, "https://x.com/jobs/1", body)[0], L.OPEN)


class TestScheduling(unittest.TestCase):
    def test_next_check(self):
        self.assertEqual(L.next_check_hours(L.SUSPECT, False), L.SUSPECT_GAP_H)
        self.assertEqual(L.next_check_hours(L.UNKNOWN, False), L.RECHECK_UNKNOWN_H)
        self.assertLess(L.next_check_hours(L.OPEN, True), L.next_check_hours(L.OPEN, False))

    def test_decide_folds_in_previous_check(self):
        now = time.time()
        out = L.decide([{"id": 1, "url": "u", "state": L.SUSPECT, "reason": "closed_wording", "checked_ts": now,
                         "prev_state": L.SUSPECT, "prev_ts": now - 8 * 3600}])
        self.assertEqual(out[0]["final"], L.CLOSED)


if __name__ == "__main__":
    unittest.main()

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


class TestProbeBudget(unittest.TestCase):
    """A budget keeps what finished instead of losing everything to a runner timeout."""

    def _run(self, rows, budget, delay):
        import asyncio
        calls = []

        async def fake_check(client, url):
            calls.append(url)
            d = delay.get(url.split("/")[2], 0) if isinstance(delay, dict) else delay
            await asyncio.sleep(d)
            return {"state": "open", "reason": "ok", "http_status": 200}

        class _C:
            async def __aenter__(self): return self
            async def __aexit__(self, *a): return False

        orig_check, orig_client = L.check, L._client
        L.check, L._client = fake_check, lambda t: _C()
        try:
            return asyncio.run(L.probe_many(rows, concurrency=2, per_host=2, budget_s=budget)), calls
        finally:
            L.check, L._client = orig_check, orig_client

    def test_budget_stops_new_probes_and_keeps_finished_ones(self):
        rows = [{"id": i, "url": f"https://h{i}.example/j/{i}"} for i in range(40)]
        out, calls = self._run(rows, budget=0.15, delay=0.05)
        self.assertGreater(len(out), 0)
        self.assertLess(len(out), 40)
        # a probe still running at the deadline is cut, so it may have been called without
        # a result; every result comes from a call
        self.assertLessEqual(len(out), len(calls))
        # priority order survives: the first rows were the ones probed
        self.assertEqual(sorted(r["id"] for r in out), list(range(len(out))))

    def test_budget_cuts_a_probe_that_would_overrun_it(self):
        # A crawl-delay sleep inside the request hook can outlast the budget by minutes; the
        # sweep must still return at the deadline with what finished.
        import time
        rows = [{"id": 0, "url": "https://fast.example/j/0"},
                {"id": 1, "url": "https://slow.example/j/1"}]
        delays = {"fast.example": 0.01, "slow.example": 30}
        t0 = time.monotonic()
        out, calls = self._run(rows, budget=0.3, delay=delays)
        self.assertLess(time.monotonic() - t0, 2)
        self.assertEqual([r["id"] for r in out], [0])
        self.assertEqual(len(calls), 2)

    def test_cap_marks_a_hung_probe_unknown_without_a_budget(self):
        orig = L.CHECK_CAP_S
        L.CHECK_CAP_S = 0.1
        try:
            out, _ = self._run([{"id": 7, "url": "https://slow.example/j/7"}], budget=None,
                               delay={"slow.example": 30})
        finally:
            L.CHECK_CAP_S = orig
        self.assertEqual([(r["id"], r["state"], r["reason"]) for r in out], [(7, "unknown", "timeout")])

    def test_no_budget_probes_everything(self):
        rows = [{"id": i, "url": f"https://h{i}.example/j/{i}"} for i in range(6)]
        out, _ = self._run(rows, budget=None, delay=0.001)
        self.assertEqual(len(out), 6)

    def test_one_host_does_not_park_the_global_slots(self):
        # 20 rows from one host (per_host=2) followed by 4 from other hosts: with the host slot
        # taken before the global one, the others are not stuck behind the first host's queue.
        rows = [{"id": i, "url": f"https://same.example/j/{i}"} for i in range(20)]
        rows += [{"id": 100 + i, "url": f"https://o{i}.example/j/{i}"} for i in range(4)]
        out, calls = self._run(rows, budget=0.12, delay=0.05)
        self.assertTrue(any(r["id"] >= 100 for r in out))

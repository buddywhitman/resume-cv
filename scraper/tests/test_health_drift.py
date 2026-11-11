"""Tests for the drift-detection half of self-healing: telling "still works" apart from
"ran without throwing but doesn't mean what it used to".

Regression case: Microsoft's careers page moved to a different ATS and the configured
target kept returning `status='ok'` with exactly one row (a stray Bing search URL) for
weeks, because `ok` used to mean only "the scraper didn't raise".
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scraper import classify_health_status, dominant_apply_host, DEGRADED_JOB_COUNT_RATIO


class TestSmallBoardNoise(unittest.TestCase):
    """2,236 targets were `degraded` on 2026-10-15; ~1,200 had a peak under 10 roles."""

    def test_small_board_going_quiet_is_ok(self):
        status, _ = classify_health_status("ok", 1, 1, 6, "x.com", "x.com")
        self.assertEqual(status, "ok")

    def test_real_collapse_above_the_floor_still_degrades(self):
        status, reason = classify_health_status("ok", 3, 3, 120, "x.com", "x.com")
        self.assertEqual(status, "degraded")
        self.assertIn("historical max 120", reason)

    def test_peak_is_the_gated_count_not_the_raw_one(self):
        """A target returning 70 links and keeping 2 must not look degraded because an
        earlier run saw 185 raw rows: history is recorded as jobs_kept."""
        src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "scraper.py"), encoding="utf-8").read()
        self.assertIn("max(prev_max, jobs_kept)", src)
        self.assertNotIn("max(prev_max, jobs_found)", src)


class TestHostDriftIsAboutTheSite(unittest.TestCase):
    def test_country_subdomain_is_not_a_migration(self):
        """linkedin-early-gurugram/mumbai read degraded on linkedin.com -> in.linkedin.com."""
        status, _ = classify_health_status("ok", 300, 300, 330, "in.linkedin.com", "linkedin.com")
        self.assertEqual(status, "ok")

    def test_a_different_site_is_still_drift(self):
        status, reason = classify_health_status("ok", 300, 300, 330, "ats.rippling.com", "thoughtspot.com")
        self.assertEqual(status, "degraded")
        self.assertIn("apply host changed", reason)

    def test_two_level_country_domains(self):
        from scraper import _registrable
        self.assertEqual(_registrable("careers.acme.co.uk"), "acme.co.uk")
        self.assertEqual(_registrable("jobs.in.linkedin.com"), "linkedin.com")


class TestWorkdayTransportRetry(unittest.TestCase):
    def test_transport_errors_are_retried_before_a_page_is_dropped(self):
        src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "scraper.py"), encoding="utf-8").read()
        self.assertIn("isinstance(e, httpx.TransportError) and _net_tries < 2", src)


class TestInactiveJazzhrBoard(unittest.TestCase):
    def test_lapsed_tenant_warns_but_does_not_fall_back_to_a_page_read(self):
        src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "scraper.py"), encoding="utf-8").read()
        i = src.index("board is an inactive career page")
        self.assertIn("no_fallback_ctx.set(True)", src[i:i + 900])
        self.assertIn("not no_fallback_ctx.get()", src)


class FakeJob:
    def __init__(self, url):
        self.url = url


class TestClassifyHealthStatus(unittest.TestCase):
    def test_non_ok_status_passes_through_unchanged(self):
        for s in ("empty", "error", "timeout"):
            status, reason = classify_health_status(s, 0, 0, 500, "", "")
            self.assertEqual(status, s)
            self.assertEqual(reason, "")

    def test_first_ever_run_is_never_degraded(self):
        """No history yet (jobs_found_max == 0) - nothing to compare against."""
        status, _ = classify_health_status("ok", 5, 5, 0, "boards.greenhouse.io", "")
        self.assertEqual(status, "ok")

    def test_the_microsoft_regression(self):
        """2,053 historical roles collapsing to 1 stray URL must not read as ok."""
        status, reason = classify_health_status(
            "ok", jobs_found=1, jobs_kept=1, jobs_found_max=2053,
            apply_host="www.bing.com", prev_apply_host="jobs.careers.microsoft.com")
        self.assertEqual(status, "degraded")
        self.assertIn("apply host changed", reason)

    def test_ordinary_week_to_week_noise_is_not_degraded(self):
        """A hiring slowdown, not a vendor migration: same host, count within range."""
        status, _ = classify_health_status(
            "ok", jobs_found=720, jobs_kept=700, jobs_found_max=800,
            apply_host="boards.greenhouse.io", prev_apply_host="boards.greenhouse.io")
        self.assertEqual(status, "ok")

    def test_job_count_collapse_flags_even_with_the_same_host(self):
        """A source can degrade without migrating anywhere - pagination silently breaking
        on the same board is exactly this shape."""
        status, reason = classify_health_status(
            "ok", jobs_found=50, jobs_kept=50, jobs_found_max=800,
            apply_host="boards.greenhouse.io", prev_apply_host="boards.greenhouse.io")
        self.assertEqual(status, "degraded")
        self.assertIn("jobs_kept", reason)

    def test_small_board_hiring_dip_is_not_a_collapse(self):
        """A board that peaked at 30 roles and now lists 4 is a hiring cycle, not a broken source."""
        status, _ = classify_health_status("ok", 4, 4, 30, "h", "h")
        self.assertEqual(status, "ok")
        status, _ = classify_health_status("ok", 4, 4, 60, "h", "h")
        self.assertEqual(status, "degraded")

    def test_small_targets_dont_flag_on_host_drift_alone(self):
        """Below DEGRADED_HOST_DRIFT_MIN_JOBS, a host change is too little history to call
        a migration rather than one job posted through a partner board."""
        status, _ = classify_health_status(
            "ok", jobs_found=3, jobs_kept=3, jobs_found_max=3,
            apply_host="partner-boards.example.com", prev_apply_host="jobs.acme.com")
        self.assertEqual(status, "ok")

    def test_ratio_boundary_is_exclusive_at_the_threshold(self):
        maxed = 1000
        at_threshold = int(maxed * DEGRADED_JOB_COUNT_RATIO)
        status, _ = classify_health_status("ok", at_threshold, at_threshold, maxed, "h", "h")
        self.assertEqual(status, "ok")
        status, _ = classify_health_status("ok", at_threshold - 1, at_threshold - 1, maxed, "h", "h")
        self.assertEqual(status, "degraded")

    def test_no_apply_host_recorded_yet_does_not_flag_drift(self):
        """A target's first classification after this feature shipped has no prior host
        to compare against - must not read as drift."""
        status, _ = classify_health_status(
            "ok", jobs_found=500, jobs_kept=500, jobs_found_max=500,
            apply_host="boards.greenhouse.io", prev_apply_host="")
        self.assertEqual(status, "ok")


class TestDominantApplyHost(unittest.TestCase):
    def test_empty_batch(self):
        self.assertEqual(dominant_apply_host([]), "")

    def test_single_host(self):
        jobs = [FakeJob("https://boards.greenhouse.io/acme/jobs/1"),
                FakeJob("https://boards.greenhouse.io/acme/jobs/2")]
        self.assertEqual(dominant_apply_host(jobs), "boards.greenhouse.io")

    def test_www_is_normalised_away(self):
        jobs = [FakeJob("https://www.acme.com/careers/1"),
                FakeJob("https://acme.com/careers/2")]
        self.assertEqual(dominant_apply_host(jobs), "acme.com")

    def test_one_outlier_does_not_win(self):
        jobs = ([FakeJob("https://boards.greenhouse.io/acme/jobs/%d" % i) for i in range(20)]
                + [FakeJob("https://unrelated-partner.example.com/x")])
        self.assertEqual(dominant_apply_host(jobs), "boards.greenhouse.io")

    def test_malformed_urls_are_skipped_not_fatal(self):
        jobs = [FakeJob(""), FakeJob(None), FakeJob("https://boards.greenhouse.io/acme/1")]
        self.assertEqual(dominant_apply_host(jobs), "boards.greenhouse.io")


if __name__ == "__main__":
    unittest.main(verbosity=2)

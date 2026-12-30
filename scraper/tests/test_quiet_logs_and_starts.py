"""What tonight's alerts were about (30 Dec 2026): a profile in the server log, scans while the app is only being imported,
mail jobs beside the web server, and map pages that lost their roles."""
import os
import re
import sys
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.environ.setdefault("SKIP_DB_POOL", "true")

import axiom_sink
import db_timing
import live_query
import telemetry

HERE = os.path.dirname(os.path.abspath(__file__))
FEED = ("/api/jobs?clerk_id=user_1&user_prefs=%7B%22_resumeImport%22%3A%7B%22filename%22%3A%22Jane%20Doe.pdf%22%7D%7D"
        "&sort_by=match&tz=330")


class NoProfileInLogs(unittest.TestCase):
    def test_a_feed_address_keeps_its_settings_and_loses_the_person(self):
        for text in (telemetry.redact_params(FEED), axiom_sink.redact_text(f"slow query 900 ms on {FEED}: SELECT"),
                     telemetry._redact_text("https://jobs.example" + FEED), telemetry.redact_params(f'"GET {FEED} HTTP/1.1" 200 -')):
            self.assertNotIn("Doe", text)
            self.assertNotIn("user_1", text)
            self.assertIn("sort_by=match", text)

    def test_a_query_string_on_its_own_too(self):
        self.assertNotIn("Doe", telemetry._redact_text(FEED.split("?")[1].split("&", 1)[1]))

    def test_other_settings_stay_readable(self):
        self.assertEqual(telemetry.redact_params("/api/jobs?cities=pune&company_name=Acme"), "/api/jobs?cities=pune&company_name=Acme")

    def test_a_slow_query_names_the_route_only(self):
        db_timing.begin(FEED)
        self.assertEqual(db_timing._local.path, "/api/jobs")
        db_timing.begin("")


class ImportingIsCheap(unittest.TestCase):
    def test_nothing_is_counted_while_the_app_is_imported(self):
        import dashboard
        self.assertFalse(dashboard._importing)          # over by now
        with mock.patch.object(dashboard, "_importing", True), mock.patch.object(dashboard, "db_pool", mock.Mock()) as pool:
            dashboard.refresh_b2b_facts()
            pool.getconn.assert_not_called()


class Sitemap(unittest.TestCase):
    def test_a_list_that_could_not_be_read_is_asked_for_again_and_never_sent_short(self):
        import dashboard as d
        for jobs, maps, sent in (({"x": 1}, {"x": 1}, True), (None, {"x": 1}, False), ({"x": 1}, None, False)):
            h = mock.Mock()
            with mock.patch.object(d, "db_pool", object()), mock.patch.dict(d.job_hubs._INDEX, {"data": jobs}), \
                    mock.patch.dict(d.map_hubs._INDEX, {"data": maps}):
                d.DashboardHandler._send_sitemap(h, "<urlset/>")
            self.assertEqual(h.send_text.called, sent)
            if not sent:
                h.send_response.assert_called_with(503)


class MailJobs(unittest.TestCase):
    def test_no_mail_job_runs_beside_the_web_server(self):
        cron = open(os.path.join(HERE, "..", "..", "ops", "edge-node", "crontab"), encoding="utf-8").read()
        for job in ("digest_runner", "email_alerts", "reminder_email", "activation_email", "campus_report"):
            line = next(x for x in cron.splitlines() if f"/app/{job}.py" in x)
            self.assertIn(" job-scraper-worker ", line, job)
        for job in ("digest_runner", "activation_email", "reconcile_subscriptions"):       # these import dashboard.py
            line = next(x for x in cron.splitlines() if f"/app/{job}.py" in x)
            self.assertIn("-e DASHBOARD_SCHEMA_INIT=0", line, job)

    def test_the_worker_has_what_they_read(self):
        compose = open(os.path.join(HERE, "..", "deployment", "docker-compose.yml"), encoding="utf-8").read()
        worker = compose[compose.index("\n  scraper:\n"):]
        for name in ("RESEND_API_KEY", "BREVO_API_KEY", "ALERTS_FROM", "ADMIN_PASSWORD", "PUBLIC_BASE_URL", "DATABASE_URL"):
            self.assertRegex(worker, rf"- {name}=")


class NewerPlaces(unittest.TestCase):
    def test_a_place_first_seen_after_the_snapshot_has_no_rows_in_it(self):
        ix = mock.Mock(spec=["loc", "v_loc"])
        ix.loc, ix.v_loc.values = np.array([0, 1, 1, 2]), ["a", "b", "c"]
        self.assertEqual(sorted(live_query._rows_at(ix, np.array([1]))), [1, 2])
        ix.v_loc.values += ["d", "e"]                   # a delta read two new towns
        self.assertEqual(sorted(live_query._rows_at(ix, np.array([1, 3, 4]))), [1, 2])


if __name__ == "__main__":
    unittest.main()

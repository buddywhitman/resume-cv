"""apply_tracking.py: the first-party record of every Apply click, the per-day feed sizes it is
measured against, and the signed /go links in emails and Telegram. Pure functions only here;
the HTTP routes and the report's SQL are exercised in test_application_tracking_e2e."""
import os
import sys
import unittest
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import apply_tracking as at  # noqa: E402


class CountsOpen(unittest.TestCase):
    def test_who_counts(self):
        c = at.counts_open
        self.assertTrue(c(True, "digest_email", False, None))        # a person's own link, any mail app
        self.assertTrue(c(False, "hub", False, "navigate"))          # a visitor on a public job page
        self.assertFalse(c(False, "hub", False, None))               # a bot dressed as a browser
        self.assertFalse(c(False, "hub", False, "cors"))             # fetched, not followed
        self.assertFalse(c(True, "hub", True, "navigate"))           # a named crawler
        for surface in ("feed", "swipe"):                            # the app records these itself
            self.assertFalse(c(False, surface, False, "navigate"))


class SignedLinks(unittest.TestCase):
    def test_signature_round_trips(self):
        t = at.sign("user_1", 42, "digest_email")
        self.assertTrue(at.verify("user_1", 42, "digest_email", t))

    def test_signature_is_bound_to_person_job_and_surface(self):
        t = at.sign("user_1", 42, "digest_email")
        self.assertFalse(at.verify("user_2", 42, "digest_email", t))
        self.assertFalse(at.verify("user_1", 43, "digest_email", t))
        self.assertFalse(at.verify("user_1", 42, "digest_telegram", t))
        self.assertFalse(at.verify("user_1", 42, "digest_email", ""))
        self.assertFalse(at.verify("user_1", "x", "digest_email", t))

    def test_go_url_carries_surface_person_signature_and_rank(self):
        u = at.go_url("https://jobs.guaqai.me/", "user_1", 42, "role_alert_email", 3)
        p = urllib.parse.urlparse(u)
        self.assertEqual(p.path, "/go/42")
        q = urllib.parse.parse_qs(p.query)
        self.assertEqual(q["s"], ["role_alert_email"])
        self.assertEqual(q["c"], ["user_1"])
        self.assertEqual(q["r"], ["3"])
        self.assertTrue(at.verify("user_1", 42, "role_alert_email", q["t"][0]))

    def test_go_url_refuses_unknown_surface_or_missing_job(self):
        self.assertEqual(at.go_url("https://x", "u", None, "digest_email"), "")
        self.assertEqual(at.go_url("https://x", "u", 5, "not_a_surface"), "")

    def test_the_destination_never_comes_from_the_link(self):
        # No parameter of the link can name where it goes: only the job id.
        u = at.go_url("https://jobs.guaqai.me", "u", 7, "digest_email")
        self.assertNotIn("http", urllib.parse.urlparse(u).query)


class Normalise(unittest.TestCase):
    def test_feed_click_keeps_known_fields_in_bounds(self):
        ev = at.normalise({"job_id": "123", "surface": "feed_similar", "band": 2, "rank": 57,
                           "match": 81, "exact_total": 2244, "feed_total": 89469,
                           "rendered_exact": 200, "rendered_similar": 30, "searched": 0,
                           "filtered": 1, "tz_offset_min": 330})
        self.assertEqual(ev["job_id"], 123)
        self.assertEqual(ev["surface"], "feed_similar")
        self.assertEqual(ev["section"], "similar")   # implied by the surface
        self.assertEqual(ev["band"], 2)
        self.assertEqual(ev["rank"], 57)
        self.assertEqual(ev["exact_total"], 2244)
        self.assertTrue(ev["filtered"])
        self.assertFalse(ev["searched"])
        self.assertEqual(ev["tz_offset_min"], 330)

    def test_garbage_is_dropped_not_stored(self):
        ev = at.normalise({"job_id": "abc", "surface": "<script>", "section": "weird",
                           "band": 999, "match": 400, "rank": -1, "tz_offset_min": 5000})
        self.assertIsNone(ev["job_id"])
        self.assertEqual(ev["surface"], "other")
        self.assertIsNone(ev["section"])
        self.assertIsNone(ev["band"])
        self.assertIsNone(ev["match"])
        self.assertIsNone(ev["rank"])
        self.assertIsNone(ev["tz_offset_min"])

    def test_every_surface_the_page_sends_is_known(self):
        template = (Path(__file__).resolve().parent.parent / "dashboard_template.html").read_text(encoding="utf-8")
        for s in ("feed_exact", "feed_similar", "feed_search", "feed_lucky", "feed_newest", "tracker"):
            self.assertIn(f'"{s}"', template)
            self.assertIn(s, at.SURFACES)


class LocalTime(unittest.TestCase):
    NOON_UTC = datetime(2026, 10, 7, 12, 0, tzinfo=timezone.utc)   # a Wednesday

    def test_ist(self):
        self.assertEqual(at.local_time(self.NOON_UTC, 330)[:2], (17, 2))

    def test_us_pacific_crosses_back_a_day(self):
        h, dow, off = at.local_time(datetime(2026, 10, 7, 3, 0, tzinfo=timezone.utc), -420)
        self.assertEqual((h, dow, off), (20, 1, -420))

    def test_unknown_offset_defaults_to_ist(self):
        self.assertEqual(at.local_time(self.NOON_UTC, None)[2], at.DEFAULT_TZ_OFFSET_MIN)
        self.assertEqual(at.local_time(self.NOON_UTC, "nonsense")[2], at.DEFAULT_TZ_OFFSET_MIN)


class FeedDaily(unittest.TestCase):
    def test_counts_views_and_keeps_the_largest_feed(self):
        fd = at.FeedDaily(interval=0)
        now = datetime(2026, 10, 7, 4, 0, tzinfo=timezone.utc)
        fd.note("u1", 10, 500, 330, now)
        fd.note("u1", 2244, 89469, 330, now)
        fd.note("u1", 0, 0, 330, now)
        rows = fd.take()
        (key, v), = rows.items()
        self.assertEqual(key[0], "u1")
        self.assertEqual(v["views"], 3)
        self.assertEqual(v["max_exact"], 2244)
        self.assertEqual(v["max_total"], 89469)
        self.assertEqual(fd.take(), {})

    def test_day_is_the_persons_own(self):
        fd = at.FeedDaily()
        # 20:00 UTC on the 6th is 01:30 on the 7th in India.
        fd.note("u1", 1, 1, 330, datetime(2026, 10, 6, 20, 0, tzinfo=timezone.utc))
        (key, _), = fd.take().items()
        self.assertEqual(str(key[1]), "2026-10-07")

    def test_anonymous_feeds_are_not_counted(self):
        fd = at.FeedDaily()
        fd.note("dev_admin", 1, 1)
        fd.note("", 1, 1)
        self.assertEqual(fd.take(), {})

    def test_restore_after_a_failed_flush_loses_nothing(self):
        fd = at.FeedDaily()
        now = datetime(2026, 10, 7, 4, 0, tzinfo=timezone.utc)
        fd.note("u1", 5, 50, 330, now)
        taken = fd.take()
        fd.note("u1", 7, 40, 330, now)
        fd.restore(taken)
        (_, v), = fd.take().items()
        self.assertEqual(v["views"], 2)
        self.assertEqual(v["max_exact"], 7)
        self.assertEqual(v["max_total"], 50)

    def test_due_waits_for_the_interval(self):
        fd = at.FeedDaily(interval=3600)
        fd.note("u1", 1, 1)
        self.assertFalse(fd.due())
        self.assertTrue(at.FeedDaily(interval=0).due() is False)   # nothing pending


class MessageLinks(unittest.TestCase):
    """Digest and alert emails / Telegram messages link through /go so their clicks count."""

    def test_digest_email_and_telegram_links_are_tracked(self):
        import digest
        roles = [{"id": 11, "title": "Graduate Engineer Trainee", "company": "Acme",
                  "url": "https://boards.greenhouse.io/acme/jobs/1", "match": 72}]
        _, text, html_body = digest.render(roles, "pro", to_email="a@b.co", clerk_id="user_9")
        self.assertIn("/go/11?", html_body)
        self.assertIn("s=digest_email", html_body)
        self.assertIn("/go/11?", text)
        tg = digest.render_telegram(roles, "pro", "user_9")
        self.assertIn("s=digest_telegram", tg)
        self.assertNotIn("boards.greenhouse.io", html_body)

    def test_digest_without_an_account_or_id_keeps_the_raw_link(self):
        import digest
        roles = [{"title": "Role", "company": "Acme", "url": "https://acme.example/jobs/1"}]
        _, text, html_body = digest.render(roles, "free", to_email="a@b.co")
        self.assertIn("https://acme.example/jobs/1", html_body)
        self.assertNotIn("/go/", html_body)

    def test_role_alert_links_are_tracked(self):
        import role_alerts
        roles = [{"id": 1, "job_id": 77, "company": "Acme", "role": "Production Associate",
                  "url": "https://acme.example/jobs/77", "location": "Pune"}]
        text, body, _ = role_alerts.email_parts(roles, "a@b.co", "user_9")
        self.assertIn("/go/77?", body)
        self.assertIn("s=role_alert_email", text)
        self.assertIn("s=role_alert_telegram", role_alerts.telegram_text(roles, "user_9"))

    def test_role_alert_without_a_job_row_keeps_the_feed_link(self):
        import role_alerts
        roles = [{"id": 1, "job_id": None, "company": "Acme", "role": "R",
                  "url": "https://jobs.guaqai.me/feed", "location": ""}]
        self.assertNotIn("/go/", role_alerts.telegram_text(roles, "user_9"))


class Wiring(unittest.TestCase):
    """The pieces that only work together: the schema is applied at boot, the route exists,
    the deploy ships the module, and the tracker sends where each status came from."""
    ROOT = Path(__file__).resolve().parent.parent

    def test_schema_is_in_the_boot_fingerprint_and_applied(self):
        src = (self.ROOT / "dashboard.py").read_text(encoding="utf-8")
        self.assertIn("apply_tracking.SCHEMA_SQL, ADMIN_EMAIL", src)
        self.assertIn("cur.execute(apply_tracking.SCHEMA_SQL)", src)

    def test_routes_exist(self):
        src = (self.ROOT / "dashboard.py").read_text(encoding="utf-8")
        for route in ('"/api/events/apply"', 'path.startswith("/go/")', '"/api/admin/usefulness"'):
            self.assertIn(route, src)

    def test_deploy_ships_the_module(self):
        ps1 = (self.ROOT.parent / "deploy.ps1").read_text(encoding="utf-8")
        self.assertIn('"apply_tracking.py"', ps1)

    def test_tracker_sends_a_source_for_every_status_write(self):
        tpl = (self.ROOT / "dashboard_template.html").read_text(encoding="utf-8")
        for src in ('"apply_click"', '"tracker_dropdown"', '"why_dialog"', '"apply_prompt"', '"apply_return"'):
            self.assertIn(src, tpl)
        import importlib
        os.environ.setdefault("SKIP_DB_POOL", "1")
        dash = importlib.import_module("dashboard")
        for s in ("apply_click", "tracker_dropdown", "why_dialog", "apply_prompt", "apply_return"):
            self.assertIn(s, dash.APPLICATION_SOURCES)


if __name__ == "__main__":
    unittest.main()

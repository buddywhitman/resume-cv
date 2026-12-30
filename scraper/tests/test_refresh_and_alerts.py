"""refresh_postings never makes a row worse; role_alerts sends only exact matches, once."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import dashboard  # noqa: E402
import refresh_postings as rp  # noqa: E402
import role_alerts as ra  # noqa: E402


class Refresh(unittest.TestCase):
    ROW = {"id": 1, "target_id": "t", "company": "Acme", "title": "Backend Engineer",
           "url": "https://x.example/job/1", "location": "5 Locations", "location_scope": "unspecified",
           "location_scopes": None}

    def test_a_page_not_about_the_posting_is_ignored(self):
        self.assertFalse(rp.mentions_title("Welcome to our careers site. " * 20, "Backend Engineer"))
        self.assertTrue(rp.mentions_title("We are hiring a Backend Engineer to build APIs.", "Backend Engineer"))

    def test_nothing_usable_changes_nothing(self):
        self.assertIsNone(rp.derive(dict(self.ROW), "", []))
        self.assertIsNone(rp.derive(dict(self.ROW), "short", []))

    def test_placeholder_places_are_filled_from_the_detail(self):
        new = rp.derive(dict(self.ROW), "", ["Bengaluru, India", "Singapore"])
        self.assertEqual(new["location"], "Bengaluru, India; Singapore")
        self.assertEqual(new["location_scope"], "multiple")
        self.assertEqual(new["location_scopes"], ["india", "sg"])

    def test_an_unknown_never_overwrites_a_known_value(self):
        diff = rp.changes({"org_type": "mnc", "visa_supported": True, "pay_kind": None},
                          {"org_type": "unspecified", "visa_supported": None, "pay_kind": "unpaid"})
        self.assertEqual(list(diff), ["pay_kind"])

    def test_a_stored_field_changes_only_when_the_title_says_so(self):
        row = {"category_path": "data_ai/ai_ml", "industry_domain": "life_sciences", "_title_field": ""}
        new = {"category_path": "people/hr_ops", "industry_domain": "hr_people"}
        self.assertEqual(rp.changes(dict(row), new), {})
        row["_title_field"] = "trades/construction"
        self.assertEqual(rp.changes(dict(row), new)["category_path"][1], "trades/construction")
        self.assertIn("category_path", rp.changes({"category_path": None, "_title_field": ""},
                                                  {"category_path": "people/hr_ops"}))

    def test_throttling_is_retried_and_a_404_is_final(self):
        for code in (0, 429, 503, 403):
            self.assertIn(code, rp.RETRYABLE)
        for code in (200, 404, 410):
            self.assertNotIn(code, rp.RETRYABLE)
        self.assertIn("ORDER BY COALESCE(rr.tries, 0) ASC", rp.PENDING_SQL)

    def test_backoff_follows_retry_after_then_doubles_with_jitter(self):
        self.assertEqual(rp.retry_delay(1, "120"), 120.0)            # the ATS's own schedule
        top = [rp.retry_delay(t, None, lambda: 1.0) for t in (1, 2, 3)]
        self.assertEqual(top, [900, 1800, 3600])                    # doubles
        self.assertLessEqual(rp.retry_delay(20, None, lambda: 1.0), rp.BACKOFF_CAP)
        self.assertGreaterEqual(rp.retry_delay(3, None, lambda: 0.0), rp.BACKOFF_BASE / 2)
        self.assertIn("rr.next_try_at <= NOW()", rp.PENDING_SQL)

    def test_only_real_differences_are_written(self):
        diff = rp.changes({"location_scopes": ["sg", "india"], "pay_kind": None},
                          {"location_scopes": ["india", "sg"], "pay_kind": "unpaid"})
        self.assertEqual(list(diff), ["pay_kind"])


class WorkAuthorisationAcrossCountries(unittest.TestCase):
    def test_a_role_in_any_country_they_may_work_in_is_theirs(self):
        sql, params = dashboard.eligibility_route_sql(["authorized"], ["india"], None)
        self.assertIn("location_scopes && %s::text[]", sql)
        self.assertEqual(sql.count("%s"), len(params))


class NeedsSponsorship(unittest.TestCase):
    """An F-1 student who needs sponsorship in the US has no authorised home, but the routes
    still keep out roles that state they will not sponsor."""

    def test_routes_apply_with_an_empty_home(self):
        p = {"work_auth": {"us": ["need_sponsorship"]}}
        self.assertTrue(dashboard.needs_sponsorship_everywhere(p))
        sql, params = dashboard.eligibility_route_sql(None, dashboard.authorised_scopes(p), None, True)
        self.assertIn("visa_supported IS NOT FALSE", sql)
        self.assertEqual(sql.count("%s"), len(params))

    def test_never_answering_still_restricts_nothing(self):
        self.assertFalse(dashboard.needs_sponsorship_everywhere({}))
        self.assertEqual(dashboard.eligibility_route_sql(None, [], None, False), (None, []))
        self.assertFalse(dashboard.needs_sponsorship_everywhere({"work_auth": {"in": ["citizen"]}}))


class Alerts(unittest.TestCase):
    """New-role alerts: the companies (and fields) a person follows, on every channel they have
    on, after each scrape. Pro and Ultimate only."""

    ROLES = [{"id": 1, "company": "Acme & Co", "role": "TPM <Platform>", "url": "https://x/1", "location": "Pune"},
             {"id": 2, "company": "Acme & Co", "role": "Data Analyst", "url": "https://x/2", "location": ""}]

    def run_one(self, plan, last_sent=None, email="a@b.com", chat="123", tg_on=True):
        import datetime as dt
        from unittest import mock
        now = dt.datetime(2026, 10, 8, tzinfo=dt.timezone.utc)
        cur = mock.MagicMock()
        cur.__enter__.return_value = cur
        cur.fetchall.return_value = [("user_a", plan, email, chat, tg_on, None)]
        cur.fetchone.return_value = (last_sent,) if last_sent else None
        conn = mock.MagicMock()
        conn.cursor.return_value = cur
        sent = {"email": [], "telegram": []}
        with mock.patch("company_alerts.sync_notifications"),              mock.patch.object(ra, "pending", return_value=list(self.ROLES)),              mock.patch("notification_prefs.is_enabled", return_value=True), mock.patch("notification_prefs.may_email", return_value=True):
            report = ra.run(conn, lambda *a: sent["email"].append(a),
                            lambda tok, chat, text: sent["telegram"].append(text) or True, now=now)
        return report, sent, now

    def test_email_waits_for_its_period_while_telegram_does_not(self):
        import datetime as dt
        report, sent, _ = self.run_one("pro", last_sent=dt.datetime(2026, 10, 7, tzinfo=dt.timezone.utc))
        self.assertEqual((report["sent"], len(sent["email"]), len(sent["telegram"])), (1, 0, 1))
        report, sent, _ = self.run_one("pro", chat=None, last_sent=dt.datetime(2026, 10, 7, tzinfo=dt.timezone.utc))
        self.assertEqual((report["sent"], len(sent["email"])), (0, 0))

    def test_paid_hears_on_email_and_telegram_when_due(self):
        import datetime as dt
        report, sent, now = self.run_one("ultimate", last_sent=dt.datetime(2026, 9, 30, tzinfo=dt.timezone.utc))
        self.assertEqual(report["sent"], 1)
        self.assertEqual(len(sent["email"]), 1)
        self.assertIn("TPM &lt;Platform&gt;", sent["telegram"][0])   # escaped Telegram HTML
        self.assertIn("Acme &amp; Co", sent["telegram"][0])

    def test_only_paid_accounts_are_asked_for(self):
        self.assertIn("IN ('pro', 'ultimate')", __import__("inspect").getsource(ra.accounts))

    def test_in_app_only_counts_as_delivered(self):
        report, sent, _ = self.run_one("pro", email=None, chat=None)
        self.assertEqual(report["sent"], 1)
        self.assertFalse(sent["email"] or sent["telegram"])


class FieldChips(unittest.TestCase):
    """The per-company field chips match on category, not on label text."""

    def test_data_and_ai_matches_its_category(self):
        import company_alerts as ca
        self.assertTrue(ca.matches_fields(["Data & AI"], "data_ai/ai_ml/mle"))
        self.assertFalse(ca.matches_fields(["Data & AI"], "engineering/software"))
        self.assertTrue(ca.matches_fields(["Software"], "engineering/software/backend"))
        self.assertTrue(ca.matches_fields([], "anything"))
        self.assertTrue(ca.matches_fields(["Product"], "", "", "Product Manager"))


if __name__ == "__main__":
    unittest.main()

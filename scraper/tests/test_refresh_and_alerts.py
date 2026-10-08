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


class _Cur:
    def __init__(self, accounts, state):
        self.accounts, self.state, self.writes, self._last = accounts, state, [], None

    def execute(self, sql, params=None):
        self._last = (sql, params)
        if sql.lstrip().startswith(("INSERT", "UPDATE")):
            self.writes.append((sql.split()[0], params))

    def fetchone(self):
        sql = self._last[0]
        if "MAX(id)" in sql:
            return (500,)
        if "role_alert_state" in sql:
            v = self.state.get(self._last[1][0])
            return (v,) if v is not None else None
        if "notification_prefs" in sql:
            return None
        return None

    def fetchall(self):
        return self.accounts

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class _Conn:
    def __init__(self, cur):
        self.cur = cur

    def cursor(self):
        return self.cur

    def commit(self):
        pass


class Alerts(unittest.TestCase):
    def test_first_run_starts_from_now_and_sends_nothing(self):
        cur = _Cur([(1, "user_a", "123", None)], {})
        sent = []
        report = ra.run(_Conn(cur), dashboard, lambda *a: sent.append(a) or True)
        self.assertEqual(report["started"], 1)
        self.assertFalse(sent)
        self.assertIn(("INSERT", ("user_a", 500)), cur.writes)

    def test_only_exact_matches_are_sent_and_the_marker_moves(self):
        cur = _Cur([(1, "user_a", "123", None)], {"user_a": 100})
        real = ra.matches
        ra.matches = lambda *a: [{"role": "TPM <Platform>", "co": "Acme", "url": "https://x/1", "city": "Pune"}]
        try:
            sent = []
            report = ra.run(_Conn(cur), dashboard, lambda tok, chat, text: sent.append(text) or True)
        finally:
            ra.matches = real
        self.assertEqual(report["sent"], 1)
        self.assertIn("TPM &lt;Platform&gt;", sent[0])       # escaped for Telegram HTML
        self.assertTrue(any(w[0] == "UPDATE" and w[1][0] == 500 for w in cur.writes))


if __name__ == "__main__":
    unittest.main()

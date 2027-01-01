"""/now (instant_feed.py): the no-onboarding page for reel and Instagram traffic. It must never
ask for anything, never stop short of ten roles while the index has them, and only claim "near
<city>" when the roles listed first are there."""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import instant_feed as F  # noqa: E402
import links  # noqa: E402

NOW = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)


def row(i, company=None, title=None, location="Pune, India"):
    return (i, title or f"Role {i}", company or f"Co{i}", location, "hybrid", "new_grad",
            NOW - timedelta(days=2), NOW - timedelta(hours=3))


class Cursor:
    """Answers each step's SELECT with the next canned list."""

    def __init__(self, answers):
        self.answers, self.queries = list(answers), []
        self.rows = []

    def execute(self, sql, params=None):
        if sql.startswith("SELECT"):
            self.queries.append((sql, params))
            self.rows = self.answers.pop(0) if self.answers else []

    def fetchall(self):
        return self.rows


class Visitor(unittest.TestCase):
    def test_edge_headers_become_a_scope_and_a_city(self):
        self.assertEqual(F.visitor("IN", "Pune"), ("india", "Pune"))
        self.assertEqual(F.visitor("GB", "London"), ("uk", "London"))
        self.assertEqual(F.visitor("XX", "Pune"), (None, None))
        self.assertEqual(F.visitor("", ""), (None, None))
        self.assertEqual(F.visitor("IN", "<script>")[1], None)

    def test_only_known_fields_are_accepted(self):
        self.assertEqual(F.params({"field": ["software"]}), ("software", True))
        self.assertEqual(F.params({"field": ["x' OR 1"], "level": ["any"]}), ("", False))


class Widening(unittest.TestCase):
    def test_it_stops_once_the_page_is_full(self):
        cur = Cursor([[row(i) for i in range(25)]])
        sections = F.fetch(cur, "india", "Pune", "", True)
        self.assertEqual([h for h, _r in sections], ["In Pune"])
        self.assertEqual(len(sections[0][1]), F.WANT_ROLES)
        self.assertEqual(len(cur.queries), 1)

    def test_a_thin_city_widens_until_there_are_at_least_ten(self):
        cur = Cursor([[row(1)], [row(2), row(3)], [], [row(i, location="Delhi") for i in range(4, 20)]])
        sections = F.fetch(cur, "india", "Pune", "software", True)
        self.assertEqual([h for h, _r in sections], ["In Pune", "Elsewhere in India",
                                                     "Outside Software, in India"])
        self.assertGreaterEqual(sum(len(r) for _h, r in sections), F.MIN_ROLES)

    def test_a_step_that_times_out_costs_its_own_section_only(self):
        class Slow(Cursor):
            def execute(self, sql, params=None):
                super().execute(sql, params)
                if sql.startswith("SELECT") and len(self.queries) in self.fail:
                    raise TimeoutError
        cur = Slow([[row(1)], [], [row(i, location="Remote") for i in range(4, 30)]])
        cur.fail = {2}
        self.assertEqual([h for h, _r in F.fetch(cur, "india", "Pune", "", True)], ["In Pune", "Remote"])
        cur = Slow([[row(1)]])
        cur.fail = set(range(2, 20))
        self.assertEqual([h for h, _r in F.fetch(cur, "india", "Pune", "", True)], ["In Pune"])
        self.assertEqual(len(cur.queries), 3)       # the second failure ends it
        cur = Slow([])
        cur.fail = set(range(1, 20))
        with self.assertRaises(TimeoutError):
            F.fetch(cur, "india", "Pune", "", True)

    def test_one_employer_and_one_repost_cannot_fill_the_page(self):
        flood = [row(i, company="Acme") for i in range(1, 10)]
        repost = [row(20, company="Beta", title="Analyst"), row(21, company="Beta", title="Analyst")]
        sections = F.fetch(Cursor([flood + repost]), "india", None, "", True)
        ids = [r[0] for _h, rows in sections for r in rows]
        self.assertEqual(ids, [1, 2, 3, 20])

    def test_queries_are_parameterised_and_skip_aggregators(self):
        cur = Cursor([[], [], [], [], [], [], []])
        F.fetch(cur, "india", "Bengaluru", "data", True)
        self.assertTrue(all("is_aggregator IS NOT TRUE" in q for q, _p in cur.queries))
        self.assertIn("%bangalore%", [x for x in cur.queries[0][1] if isinstance(x, list)][-1])
        for q, p in cur.queries:
            self.assertEqual(q.count("%s"), len(p))


class Page(unittest.TestCase):
    def test_apply_needs_no_account_and_the_page_is_not_indexed(self):
        page = F.render([("In Pune", [row(7)])], "india", "Pune", "", True, "https://x.example",
                        "utm_source=ig_bio", now=NOW)
        self.assertIn('href="/go/7?s=instant"', page["body"])
        self.assertIn("No account needed", page["body"])
        self.assertIn("Fresh early-career jobs near Pune", page["body"])
        self.assertIn("Listed 2d ago", page["body"])
        self.assertIn("Checked 3h ago", page["body"])
        self.assertIn("utm_source=ig_bio", page["body"])
        self.assertIn("noindex", page["head_extra"])
        self.assertNotIn("sign-in", page["body"].lower())

    def test_it_only_says_near_when_the_first_roles_are_there(self):
        page = F.render([("Elsewhere in India", [row(1)])], "india", "Pune", "", True, "https://x", now=NOW)
        self.assertIn("jobs in India", page["body"])
        self.assertNotIn("near Pune", page["body"])

    def test_titles_are_escaped(self):
        page = F.render([("Remote", [row(1, title='<img src=x onerror=1>')])], None, None, "", True,
                        "https://x", now=NOW)
        self.assertNotIn("<img", page["body"])


class Redirect(unittest.TestCase):
    IG = "Mozilla/5.0 (iPhone) AppleWebKit Mobile Instagram 320.0 (iPhone)"

    def wants(self, query=None, ua="Mozilla/5.0", ref="", cookie=""):
        return F.wants_now(query or {}, ua, ref, cookie, links.is_reel)

    def test_reel_and_instagram_visitors_go_to_now(self):
        self.assertTrue(self.wants({"utm_source": ["ig_bio"]}))
        self.assertTrue(self.wants({"utm_medium": ["reel"]}))
        self.assertTrue(self.wants(ua=self.IG))
        self.assertTrue(self.wants(ref="https://l.instagram.com/?u=x"))

    def test_everyone_else_keeps_the_home_page(self):
        self.assertFalse(self.wants())
        self.assertFalse(self.wants({"utm_source": ["blog"]}, ua=self.IG))
        self.assertFalse(self.wants({"full": ["1"]}, ua=self.IG))
        self.assertFalse(self.wants({"ref": ["abc"]}, ua=self.IG))
        self.assertFalse(self.wants(ua=self.IG, cookie="__client_uat=1799999999"))
        self.assertFalse(self.wants(ua=self.IG, cookie="a=1; __session_x=abc"))
        self.assertTrue(self.wants(ua=self.IG, cookie="__client_uat=0"))
        self.assertFalse(self.wants(ref="https://evil-instagram.com/"))


if __name__ == "__main__":
    unittest.main()

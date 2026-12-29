"""/jobs/at/<employer>: routing, the employer's own numbers, the sign-up link and the sitemap. No DB."""
import datetime
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import job_hubs as H  # noqa: E402
import links  # noqa: E402

NOW = datetime.datetime(2026, 12, 20, tzinfo=datetime.timezone.utc)
INDEX = {
    "place": {"india": 500}, "cell": {}, "visa": {}, "entry": {}, "topic": {}, "gfield": {},
    "fresh": {"india": NOW}, "built_at": NOW,
    "company": {"acme-corp": {"name": "Acme Corp", "n": 42, "seen": NOW},
                "globex": {"name": "Globex", "n": 15, "seen": NOW}},
}
DATA = {"n": 42, "companies": 1, "visa_yes": 6, "visa_no": 2, "remote": 4, "hybrid": 9,
        "entry": 7, "paid": 3, "seen": NOW, "top": [("Acme Corp", 42)],
        "rows": [("Backend Engineer", "Acme Corp", "Pune, India", "https://acme.example/jobs/1", NOW,
                  "hybrid", True, None, None, None, None, "new_grad")],
        "opened_7d": 11, "closed_7d": 4, "places": [("india", 30)],
        "fields": [(next(iter(H.FIELDS)), 20)]}


class EmployerHubTests(unittest.TestCase):
    def test_routes_only_known_employers(self):
        spec = H.resolve("/jobs/at/acme-corp", INDEX)
        self.assertEqual(spec, {"kind": "company", "slug": "acme-corp", "company": "Acme Corp"})
        self.assertIsNone(H.resolve("/jobs/at/initech", INDEX))
        self.assertIsNone(H.resolve("/jobs/at", INDEX))
        self.assertEqual(H.url_for(spec), "/jobs/at/acme-corp")

    def test_an_index_built_before_employer_pages_still_routes(self):
        old = {k: v for k, v in INDEX.items() if k != "company"}
        self.assertIsNone(H.resolve("/jobs/at/acme-corp", old))
        self.assertNotIn("/jobs/at/acme-corp", [u for u, _ in H.all_urls(old)])

    def test_every_employer_page_is_served_and_the_smallest_are_left_out_of_the_sitemap(self):
        index = {**INDEX, "company": {**INDEX["company"], "tiny": {"name": "Tiny", "n": 2, "seen": None}}}
        urls = [u for u, _ in H.all_urls(index)]
        self.assertIn("/jobs/at/acme-corp", urls)          # 42 roles
        self.assertIn("/jobs/at/globex", urls)             # 15
        self.assertNotIn("/jobs/at/tiny", urls)
        self.assertEqual(H.resolve("/jobs/at/tiny", index)["kind"], "company")

    def test_query_is_scoped_to_the_employer_and_live_direct_roles(self):
        where, params = H._where({"kind": "company", "slug": "acme-corp", "company": "Acme Corp"})
        self.assertIn("company = %s", where)
        self.assertIn(H.LIVE_DIRECT, where)
        self.assertEqual(params, ["Acme Corp"])

    def test_page_states_the_employers_own_numbers(self):
        spec = H.resolve("/jobs/at/acme-corp", INDEX)
        page = H.render(spec, DATA, INDEX, "https://x.example")
        self.assertEqual(page["canonical"], "https://x.example/jobs/at/acme-corp")
        self.assertIn("Acme Corp jobs", page["title"])
        body = page["body"]
        self.assertIn("<h1>Acme Corp jobs</h1>", body)
        self.assertIn("11 opened and 4 closed in the last 7 days", body)
        self.assertIn("6 say they sponsor a visa", body)
        self.assertIn('href="https://acme.example/jobs/1"', body)
        self.assertIn('href="/jobs/at/globex"', body)            # other employers, for crawl paths
        self.assertNotIn("Which employers are hiring the most", body)
        self.assertLessEqual(len(page["title"]), H.TITLE_MAX)
        types = [b["@type"] for b in page["jsonld"]]
        self.assertEqual(types, ["BreadcrumbList", "FAQPage", "ItemList"])

    def test_sign_up_link_carries_the_employer(self):
        spec = H.resolve("/jobs/at/acme-corp", INDEX)
        self.assertIn("company=acme+corp", H._cta_link(spec))
        # Nothing that could be personal data rides in a link.
        self.assertNotIn("company=", links.intent_query({"company": "jane@example.com"}, {}))

    def test_jobs_root_lists_the_biggest_employers(self):
        root = H.render_root({**INDEX, "place": {"india": 500}}, "https://x.example")
        self.assertIn("Employers hiring the most", root["body"])
        self.assertLess(root["body"].index("acme-corp"), root["body"].index("globex"))


if __name__ == "__main__":
    unittest.main()

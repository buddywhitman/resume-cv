"""/jobs/visa-sponsorship/<place>/<field>: a field's stated-sponsorship roles in one place. No DB."""
import datetime
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import job_hubs as H  # noqa: E402
import links  # noqa: E402

NOW = datetime.datetime(2026, 12, 20, tzinfo=datetime.timezone.utc)
SW = "engineering/software"
INDEX = {
    "place": {"uk": 400, "de": 300},
    "cell": {("uk", SW): 120, ("uk", "healthcare"): 60, ("de", SW): 90},
    "visa": {"uk": 50, "de": 30}, "entry": {},
    "vcell": {("uk", SW): 25, ("uk", "healthcare"): 14, ("de", SW): 11},
    "fresh": {"uk": NOW, "de": NOW}, "built_at": NOW,
}
DATA = {"n": 25, "companies": 9, "visa_yes": 25, "visa_no": 0, "remote": 2, "hybrid": 6,
        "entry": 3, "paid": 10, "seen": NOW, "top": [("Acme", 6)],
        "rows": [("Backend Engineer", "Acme", "London, UK", "https://acme.example/jobs/1", NOW,
                  "hybrid", True, None, None, None, None, "mid")]}


class VisaFieldHubs(unittest.TestCase):
    def test_resolves_only_for_fields_with_enough_sponsored_roles(self):
        sw = H.FIELDS[SW][0]
        spec = H.resolve(f"/jobs/visa-sponsorship/united-kingdom/{sw}", INDEX)
        self.assertEqual(spec, {"kind": "vfield", "scope": "uk", "field": SW})
        self.assertEqual(H.resolve(H.url_for(spec), INDEX), spec)
        self.assertIsNone(H.resolve(f"/jobs/visa-sponsorship/germany/{H.FIELDS['healthcare'][0]}", INDEX))
        self.assertIsNone(H.resolve("/jobs/visa-sponsorship/united-kingdom/not-a-field", INDEX))
        self.assertIsNone(H.resolve(f"/jobs/visa-sponsorship/united-kingdom/{sw}", {**INDEX, "vcell": {}}))

    def test_sitemap_lists_each_page_once(self):
        with mock.patch.object(H, "HUB_INDEX_MIN_SPECIAL", 10):
            urls = [u for u, _m in H.all_urls(INDEX)]
        self.assertIn(f"/jobs/visa-sponsorship/united-kingdom/{H.FIELDS[SW][0]}", urls)
        self.assertEqual(len(urls), len(set(urls)))

    def test_query_keeps_only_stated_sponsorship_in_the_field_and_place(self):
        where, params = H._where({"kind": "vfield", "scope": "uk", "field": SW})
        self.assertIn("visa_supported IS TRUE", where)
        self.assertIn("category_path", where)
        self.assertIn("uk", params)
        self.assertIn(SW, params)

    def test_page_says_what_it_is_and_links_both_ways(self):
        spec = {"kind": "vfield", "scope": "uk", "field": SW}
        page = H.render(spec, DATA, INDEX, "https://jobs.guaqai.me")
        self.assertIn("visa sponsorship", page["body"])
        self.assertIn(H.FIELDS[SW][1], page["body"])
        self.assertNotIn("offer visa sponsorship?", page["body"])   # every role here states it
        self.assertIn("/jobs/visa-sponsorship/united-kingdom\"", page["body"])
        self.assertIn(f"/jobs/visa-sponsorship/germany/{H.FIELDS[SW][0]}", page["body"])
        self.assertLessEqual(len(page["title"]), H.TITLE_MAX)
        crumbs = [u for u, _l in H._crumbs(spec)]
        self.assertEqual(crumbs[-1], H.url_for(spec))

    def test_field_and_country_visa_pages_link_down_to_it(self):
        cell = H.render({"kind": "cell", "scope": "uk", "field": SW}, DATA, INDEX, "https://jobs.guaqai.me")
        visa = H.render({"kind": "visa", "scope": "uk"}, DATA, INDEX, "https://jobs.guaqai.me")
        target = f"/jobs/visa-sponsorship/united-kingdom/{H.FIELDS[SW][0]}"
        self.assertIn(target, cell["body"])
        self.assertIn(target, visa["body"])

    def test_sign_up_link_carries_place_field_and_visa(self):
        q = links.intent_query({"kind": "vfield", "scope": "uk", "field": SW}, H.PLACES, H.FIELDS)
        self.assertIn("visa=1", q)
        self.assertIn("field=", q)
        self.assertIn("place=", q)


if __name__ == "__main__":
    unittest.main()

"""Locations: classifier table, the employer/prefix resolver, and who sees which place."""
import unittest

import place_resolver as pr
import sector_adapters as sa
import feed_index as fi
from tests.test_feed_index import _row, _index, _Companies

CLASSIFY = [
    ("Getafe", "es"), ("Remote (US only)", "us"), ("Remote - India", "india"), ("India Remote", "india"),
    ("Anywhere", "remote"), ("Remote", "remote"), ("Worldwide", "multiple"), ("Remote - EMEA", "multiple"),
    ("Gurgaon", "india"), ("Gurugram", "india"), ("Bombay", "india"), ("Bangalore", "india"),
    ("Bengaluru", "india"), ("Bengaluru, KA", "india"), ("Hyderabad", "india"),
    ("Hyderabad, Pakistan", "pk"), ("Cambridge, MA", "us"), ("Cambridge, UK", "uk"),
    ("London", "uk"), ("London, ON", "ca"), ("Paris", "fr"), ("Paris, TX", "us"),
    ("Mumbai, MH", "india"), ("Noida, UP", "india"), ("Toronto, ON", "ca"), ("Melbourne, VIC", "au"),
    ("Sydney NSW", "au"), ("Springfield, IL", "us"), ("Birmingham, AL", "us"), ("Hawthorne, CA", "us"),
    ("Jamaica, NY", "us"), ("Holland, MI", "us"), ("Magdeburg, SA, Germany", "de"),
    ("Tbilisi, Georgia", "ge"), ("Athens, Georgia", "us"), ("US-CA-San Jose", "us"),
    ("San Francisco (Remote)", "us"), ("5 Locations", "unspecified"), ("", "unspecified"),
    # The feed wrote the country, or the country and state, in front.
    ("USA VA Arlington", "us"), ("USA VA Vienna - 801 Follin Ln (VAC136)", "us"), ("USA HI Schofield", "us"),
    ("USA TX Fort Worth; USA FL Eglin AFB", "us"), ("CHN-Xinjiang-Urumqi", "cn"), ("CAN - Hamilton ON L8H 7P5", "ca"), ("CAN - London ON N6N 1E4", "ca"), ("London N6A 3K7", "ca"), ("London SW1A 1AA", "uk"), ("GBR - Cambridge", "uk"),
    # A state code that is also a country's: the town says which.
    ("CA - Los Angeles - Inglewood", "us"), ("CA - Livermore", "us"), ("CA - Van Nuys", "us"), ("IL - Chicago - Glencoe", "us"), ("IN - Fishers", "us"),
    ("DE - Wilmington", "us"), ("ID - Boise", "us"), ("CA - San Jose; TX - Austin", "us"), ("CA - Toronto", "ca"), ("CA - London", "ca"),
    ("IL - Haifa", "il"), ("IN - Bangalore", "india"), ("IN - Delhi", "india"), ("DE - Berlin", "de"), ("ID - Jakarta", "id"), ("CA - Remote", "ca"),
    ("United States Utah Roy", "us"), ("Washington D.C.", "us"), ("Vienna", "at"), ("Can Tho", "vn"), ("US-IN-Muncie", "us"),
    ("Cambridge", "unspecified"), ("Birmingham", "unspecified"), ("Manchester", "unspecified"),
]
RESOLVE = [
    # (location, employer's country, expected scope, basis)
    ("IND-BLR-Divyasree Technopolis", None, "india", "prefix"),
    ("USA MD Annapolis Junction", None, "us", "prefix"),
    ("US FL JAX 347", "india", "us", "prefix"),
    ("Manchester", "uk", "uk", "ambiguous"),
    ("Manchester", "us", "us", "ambiguous"),
    ("Manchester", None, None, None),
    ("Manchester", "india", None, None),            # employer is in neither candidate country
    ("Cambridge", "uk", "uk", "ambiguous"),
    ("Birmingham", "us", "us", "ambiguous"),
    ("Oberkochen", "de", "de", "company"),
    ("Penn State University Park", "us", "us", "company"),
    ("", "india", "india", "company"),
    ("", None, None, None),
    ("Hybrid", "us", None, None),
    ("International", "us", None, None),
]


class LocationClassifier(unittest.TestCase):
    def test_classifier_table(self):
        bad = [f"{t!r} -> {sa.classify_market_location_scope(t)} (want {w})"
               for t, w in CLASSIFY if sa.classify_market_location_scope(t) != w]
        self.assertFalse(bad, "\n".join(bad))

    def test_multi_location_lists_every_country(self):
        self.assertEqual(sa.location_scopes("Bengaluru; Hyderabad; Singapore"), ["india", "sg"])
        self.assertEqual(sa.location_scopes("Pune or Mumbai"), ["india"])
        self.assertIn("de", sa.location_scopes("Remote - EMEA"))
        self.assertNotIn("us", sa.location_scopes("Remote - EMEA"))

    def test_resolver_table(self):
        bad = []
        for loc, company, scope, basis in RESOLVE:
            got = pr.infer_scope(loc, company)
            if got != (scope, basis):
                bad.append(f"{loc!r} employer={company} -> {got} (want {(scope, basis)})")
        self.assertFalse(bad, "\n".join(bad))

    def test_a_link_names_the_place_when_the_location_does_not(self):
        import scraper
        wd, sf = "https://mbda.wd3.myworkdayjobs.com/en-US/mbda-uk/job/%s/Head-of-Commercial_R39679", "https://careers.veeco.com/job/%s/1447071900/"
        for loc, url, title, want in (
                ("2 Locations", wd % "Stevenage", "Head of Commercial", ("2 Locations", "uk", ["uk"])),
                ("2 Locations", wd % "United-States-Utah-Roy", "Head of Commercial", ("2 Locations", "us", ["us"])),
                ("2 Locations", wd % "2-Locations", "Head of Commercial", ("2 Locations", "unspecified", [])),
                ("Pune, India", wd % "Stevenage", "Head of Commercial", ("Pune, India", "india", ["india"])),
                ("", sf % "San-Jose-Senior-Research-Scientist-CA-95101", "Senior Research Scientist", ("San Jose, CA", "us", ["us"])),
                ("", sf % "Oklahoma-City-Sales-Associate%2C-PT-OK-73127", "Sales Associate, PT", ("Oklahoma City, OK", "us", ["us"])),
                ("", sf % "Austin-Old-Title-TX-78701", "A Reworded Title", ("TX, United States", "us", ["us"])),
                ("", "https://boards.greenhouse.io/x/jobs/1", "Analyst", ("", "unspecified", []))):
            j = scraper.JobPosting(target_id="t", company="Acme", title=title, url=url, location=loc, job_id="1")
            self.assertEqual((j.location, j.location_scope, j.location_scopes), want, url)
        self.assertEqual(pr.infer_scope("2 Locations", "us", wd % "Stevenage"), ("uk", "link"))
        self.assertEqual(pr.infer_scope("2 Locations", "us", wd % "2-Locations"), ("us", "company"))

    def test_company_prior_needs_a_clear_majority(self):
        rows = [("A", "us")] * 9 + [("A", "uk")] + [("B", "us")] * 3 + [("C", "us")] * 5 + [("C", "uk")] * 5
        self.assertEqual(pr.company_scopes(rows), {"A": "us"})


CITY = {"bengaluru": ["bengaluru", "bangalore"], "pune": ["pune"]}
IN = "Bengaluru, India"


class PlaceVisibility(unittest.TestCase):
    ROWS = [
        (1, "Data Analyst", "data_ai/data/analytics", IN, "india", {}),
        (2, "Data Analyst", "data_ai/data/analytics", "Manchester", "unspecified", {}),
        (3, "Data Analyst", "data_ai/data/analytics", "Oberkochen", "india", dict(inferred=("location_scope",))),
        (4, "Data Analyst", "data_ai/data/analytics", "Austin, TX", "us", dict(visa=False)),
        (5, "Data Analyst", "data_ai/data/analytics", "Austin, TX", "us", dict(visa=True, vlik=0.9)),
        (6, "Data Analyst", "data_ai/data/analytics", "Remote (US only)", "us", dict(arr="remote", visa=False)),
        (7, "Data Analyst", "data_ai/data/analytics", "Remote", "remote", dict(arr="remote")),
        (8, "Data Analyst", "data_ai/data/analytics", "London, UK", "uk", dict(visa=False)),
    ]
    base = {"categories": ["data_ai/data"], "education": "bachelors", "stage": "professional",
            "exp": [2, 4], "employment_types": ["full_time"]}

    @classmethod
    def setUpClass(cls):
        cls.ix = _index([_row(i, t, c, l, s, **kw) for i, t, c, l, s, kw in cls.ROWS])
        cls.eng = fi.Engine(CITY, lambda: _Companies(), min_rows=1)

    def run_(self, p):
        r = self.eng.run(self.ix, dict(self.base, **p), {})
        ids = [int(i) for i in self.ix.id[r.order]]
        return ids, {int(i) for i in self.ix.id[r.order[r.exact]]}

    def test_single_country_profile_exact_is_only_that_country(self):
        ids, exact = self.run_({"cities": ["bengaluru"], "location_countries": ["in"], "work_auth": {"in": ["citizen"]}})
        self.assertIn(1, exact)
        self.assertNotIn(2, exact)       # unknown country: never exact
        self.assertNotIn(3, exact)       # guessed from the employer: same country, not exact
        self.assertIn(3, ids)
        self.assertIn(2, ids)            # genuinely unknown stays reachable, far down
        self.assertNotIn(7 + 100, ids)
        for i in (4, 5, 6, 8):
            self.assertNotIn(i, exact)
            self.assertNotIn(i, ids, f"row {i}: a place they cannot work")

    def test_unknown_ranks_below_guessed_country(self):
        ids, _ = self.run_({"cities": ["bengaluru"], "location_countries": ["in"], "work_auth": {"in": ["citizen"]}})
        self.assertLess(ids.index(3), ids.index(2))

    def test_wants_abroad_with_visa_sees_sponsored_roles_only(self):
        ids, _ = self.run_({"cities": ["bengaluru"], "location_countries": ["in", "us"],
                            "work_auth": {"in": ["citizen"]}})
        self.assertIn(5, ids)            # visa-sponsoring US role
        self.assertNotIn(4, ids)         # visa explicitly not offered
        self.assertNotIn(6, ids)         # "Remote (US only)", no sponsorship

    def test_cannot_relocate_profile_gets_no_abroad_route(self):
        ids, _ = self.run_({"cities": ["bengaluru"], "location_countries": ["in"],
                            "work_auth": {"in": ["citizen"]}, "routes": ["authorized"]})
        self.assertNotIn(5, ids)


if __name__ == "__main__":
    unittest.main()

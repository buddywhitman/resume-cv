"""Design brief F3: the card says "Meets N of M asks"; silence is never a miss."""
import pathlib
import unittest

from suitability_scorer import asks_met


class AsksMet(unittest.TestCase):
    def test_counts_only_asks_the_user_set(self):
        self.assertEqual(asks_met({"role_type": "internship"}, {}), {"met": 0, "of": 0, "hit": [], "missed": [], "silent": []})

    def test_met_missed_and_silent(self):
        a = asks_met(
            {"role_type": "internship", "location": "Bengaluru, India", "work_arrangement": "remote",
             "industry_domain": "tech"},
            {"kinds": ["Internship"], "cities": ["Bengaluru"], "modes": ["office"], "fields": ["Software"],
             "needs_sponsorship": True})
        self.assertEqual((a["met"], a["of"]), (3, 4))
        self.assertEqual(a["missed"], ["Work mode"])
        self.assertEqual(a["silent"], ["Sponsorship"])
        self.assertEqual(a["hit"], ["Field", "Level", "Location"])

    def test_silent_posting_is_not_a_miss(self):
        a = asks_met({}, {"modes": ["remote"], "needs_sponsorship": True})
        self.assertEqual((a["met"], a["of"], a["missed"]), (0, 0, []))
        self.assertEqual(sorted(a["silent"]), ["Sponsorship", "Work mode"])

    def test_stated_refusal_is_a_miss(self):
        a = asks_met({"visa_supported": False}, {"needs_sponsorship": True})
        self.assertEqual(a["missed"], ["Sponsorship"])

    def test_country_scope_counts_as_location(self):
        a = asks_met({"location": "Pune", "location_scope": "india"}, {"location_countries": ["India"]})
        self.assertEqual((a["met"], a["of"]), (1, 1))


class CardUsesAsks(unittest.TestCase):
    SRC = (pathlib.Path(__file__).resolve().parent.parent / "dashboard_template.html").read_text(encoding="utf-8")

    def test_every_badge_goes_through_matchBadge(self):
        self.assertNotIn('esc(fmt(t("b_match"), { n: j.match })) + \'</span>\' +', self.SRC)
        self.assertGreaterEqual(self.SRC.count("matchBadge(j) +"), 3)

    def test_every_language_has_the_label(self):
        self.assertEqual(self.SRC.count("b_asks:"), self.SRC.count("b_match:"))


if __name__ == "__main__":
    unittest.main()

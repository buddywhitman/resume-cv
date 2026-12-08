"""Abroad university outreach (#227): the visa claim counts only stated sponsorship and never names MAHE or Amity."""
import unittest

from scripts.audits import institution_report as ir
from scripts.audits import outreach_email as oe

ROW = {"segment": "edu", "country": "GB", "city": "Leeds", "email": "careers@example.ac.uk"}
LOCAL = [{"field": "Engineering and software", "live": 100, "entry": 40, "visa": 7, "tagged": 90,
          "skills": [["python", 30]], "employers": [["Acme", 3]]},
         {"field": "Finance", "live": 50, "entry": 10, "visa": 0, "tagged": 40, "skills": [["sql", 20]], "employers": []}]
DATA = {"as_of": "2026-12-07", "visa_by_country": [{"country": "United States", "entry": 900, "stated": 100},
                                                   {"country": "United Kingdom", "entry": 800, "stated": 90}],
        "orgs": {"gb_all": {"name": "teams in the United Kingdom", "country": "United Kingdom",
                            "area": "United Kingdom", "local": LOCAL, "national": LOCAL}}}


class AbroadTests(unittest.TestCase):
    def test_new_country_slugs_exist(self):
        for s in ("nz_all", "my_all", "qa_all", "sa_all", "om_all"):
            self.assertIn(s, ir.ORGS)
            self.assertIn(ir.ORGS[s][1], ir.COUNTRY)

    def test_expansion_maps_abroad_rows_to_country_report(self):
        self.assertEqual(oe.expansion(ROW), "gb_all")

    def test_message_states_only_posting_visa_text_and_other_countries(self):
        subject, text, body = oe.build(ROW, DATA)
        self.assertIn("7 of them state that the employer sponsors a visa", text)
        self.assertIn("United States 100", text)
        self.assertNotIn("United Kingdom 90", text)       # own country is not repeated as "elsewhere"
        self.assertIn("reply \"no\"", text)
        self.assertNotRegex(text.lower(), r"manipal|amity|guarantee|placement outcome")

    def test_zero_stated_is_said_honestly(self):
        data = {**DATA, "orgs": {"gb_all": {**DATA["orgs"]["gb_all"], "local": [{**LOCAL[0], "visa": 0}]}}}
        self.assertIn("none of them state visa sponsorship", oe.build(ROW, data)[1])

    def test_report_page_has_visa_column_and_table(self):
        page = ir.page(DATA["orgs"]["gb_all"], DATA["as_of"], DATA["visa_by_country"])
        self.assertIn("visa sponsorship stated", page)
        self.assertIn("state visa sponsorship, by country", page)


if __name__ == "__main__":
    unittest.main()

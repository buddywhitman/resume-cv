import unittest

import channel_poster as cp


class FormatTests(unittest.TestCase):
    def role(self, **kw):
        r = {"id": 7, "title": "Backend <Engineer>", "company": "Acme & Co", "location": "Bengaluru",
             "work_arrangement": "hybrid", "role_type": "junior", "employment_type": "full_time",
             "tech_stack": ["Go", "Postgres"], "visa_supported": None, "salary_min": None,
             "salary_max": None, "salary_currency": None, "salary_period": None}
        r.update(kw)
        return r

    def test_escapes_and_links_through_go(self):
        m = cp.format_role(self.role())
        self.assertIn("<b>Backend &lt;Engineer&gt;</b>", m)
        self.assertIn("Acme &amp; Co", m)
        self.assertIn("/go/7", m)
        self.assertIn("📍 Bengaluru · Hybrid", m)

    def test_empty_fields_leave_no_line(self):
        m = cp.format_role(self.role(tech_stack=[], location="", work_arrangement=None, role_type=None, employment_type=None))
        self.assertNotIn("📍", m)
        self.assertNotIn("🧰", m)
        self.assertNotIn("💰", m)
        self.assertNotIn("🎓", m)

    def test_pay_only_when_stated(self):
        self.assertIn("💰 INR 600,000–900,000/yr", cp.format_role(self.role(
            salary_min=600000, salary_max=900000, salary_currency="INR", salary_period="year")))

    def test_under_telegram_limit(self):
        self.assertLessEqual(len(cp.format_role(self.role(title="x" * 9000))), 4000)


if __name__ == "__main__":
    unittest.main()

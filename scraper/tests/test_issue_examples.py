"""The example postings written into the tagging issues (#80, #84 to #88), held as tests."""
import unittest

import inference
import retag_jobs
import taxonomy
from hierarchical_tagger import classify_clearance, classify_work_arrangement, reconcile_domain, tag_job_hierarchical
from scraper import JobPosting
from taxonomy import classify_category


def post(title, desc="", loc="New York, NY", company="Acme"):
    return JobPosting(target_id="x", company=company, title=title, url="https://acme.test/jobs/1", location=loc, description=desc)


class Fields(unittest.TestCase):
    def test_a_title_is_filed_by_the_work(self):
        for title, path in {
            "Silicon Packaging Design Engineer": "engineering/hardware/silicon",
            "Advanced Packaging Engineer": "engineering/hardware/silicon",
            "Packaging Design Engineer": "engineering/hardware/mechanical",
            "Senior Packaging Designer": "design/graphic/packaging_print",
            "Digital IC Account Technology Executive": "business/sales/ae",
            "Pre-Sales Program Lead": "business/sales/technical_sales",
            "Hair Stylist/Colorist": "hospitality/beauty_wellness/hair",
            "Starship Production Coordinator": "operations/manufacturing/production_planning",
        }.items():
            got = classify_category(title)
            self.assertTrue(got == path or path == "engineering/hardware/mechanical" and got.endswith("/mechanical"), (title, got))

    def test_the_software_a_role_uses_is_not_its_field(self):
        for title, domain in {"SAP Accounts Payable Clerk": "finance", "ERP Procurement Officer": "operations",
                              "Salesforce Account Manager": "business", "SAP Buyer": "operations"}.items():
            self.assertEqual(post(title).industry_domain, domain, title)

    def test_building_that_software_is_tech(self):
        for title in ("Salesforce Developer", "Salesforce Administrator", "SAP ABAP Developer", "SAP Consultant"):
            self.assertEqual(post(title).industry_domain, "tech", title)
        self.assertEqual(reconcile_domain("tech", "Software Engineer", "finance/accounting"), "tech")


class Office(unittest.TestCase):
    def test_office_days_in_words(self):
        for text, mode in {
            "Three days a week in the office.": "hybrid", "In-office 3 days per week.": "hybrid",
            "You will be here 2 days a week on site.": "hybrid", "two (2) days per week in our office": "hybrid",
            "In-office 5 days a week.": "on_site", "Five days a week on-site.": "on_site",
            "We have an onsite gym.": "unspecified", "Four days of leave in the first month.": "unspecified",
        }.items():
            self.assertEqual(classify_work_arrangement("Analyst", "", text), mode, text)

    def test_field_service_is_on_the_road(self):
        self.assertEqual(inference.work_arrangement_default("unspecified", "engineering", "Field Service Engineer\nPune"), ("on_site", True))
        self.assertEqual(inference.work_arrangement_default("unspecified", "engineering", "Engineer\nour field service team"),
                         ("unspecified", False))


class Education(unittest.TestCase):
    def test_a_finished_trade_training_is_stated(self):
        for text, level in {
            "Journeyman license required.": "diploma", "Completed apprenticeship required.": "diploma",
            "Abgeschlossene Berufsausbildung im kaufmännischen Bereich.": "diploma",
            "Eine abgeschlossene technische Ausbildung.": "diploma",
            "Formation Bac +2 exigée.": "diploma", "Bac+5 en informatique.": "masters", "De formation Bac +3.": "bachelors",
            "This is an apprenticeship.": "unspecified",
        }.items():
            self.assertEqual(tag_job_hierarchical("Assistant", "", text)["education_req"], level, text)


class Clearance(unittest.TestCase):
    ASKED = ("Active DOE Q clearance required.", "SC clearance required.", "Must hold DV clearance.", "NV1 clearance required.",
             "Baseline clearance required.", "Public Trust clearance.", "TS/SCI with polygraph.",
             "Active Secret clearance required, AWS certification preferred.", "Secret clearance required; TS/SCI preferred.")
    OPEN = ("DBS clearance required.", "Police clearance is required.", "BPSS clearance required.",
            "Must obtain medical clearance.", "Child abuse clearances required.", "Customs clearance required.",
            "No security clearance required.", "Active Secret clearance preferred.", "Security clearance is a plus.",
            "TS/SCI clearance is highly desired.", "Nice to have: active security clearance.")

    def test_every_scheme_rules_out_sponsorship(self):
        for text in self.ASKED:
            j = post("Systems Engineer", text)
            self.assertNotEqual(j.clearance_req, "none", text)
            self.assertEqual((j.visa_likelihood, j.visa_basis), (0.0, "blocked"), text)
            self.assertNotIn("visa", j.inferred_signals)

    def test_other_checks_are_not_a_security_clearance(self):
        for text in self.OPEN:
            j = post("Care Assistant", text, loc="Berlin, Germany")
            self.assertEqual(j.clearance_req, "none", text)
            self.assertGreater(j.visa_likelihood, 0.3, text)

    def row(self, **over):
        return {"title": "Engineer", "location": "Leeds, UK", "company": "Acme", "location_scope": "uk", "role_type": "mid",
                "org_type": "", "employment_type": "full_time", "work_arrangement": "on_site", "hires_globally": None,
                "clearance_req": "secret", "citizenship_req": "none", "visa_supported": None, "visa_likelihood": 0.4, "visa_basis": "country_prior",
                "inferred_signals": ["visa", "seniority"], **over}

    def test_stored_rows_are_corrected(self):
        new = retag_jobs.clearance_row(self.row(), "SC clearance required.")
        self.assertEqual(new, ("secret", "none", None, 0.0, "blocked", ["seniority"]))
        new = retag_jobs.clearance_row(self.row(visa_basis="blocked", visa_likelihood=0.0), "DBS clearance required.")
        self.assertEqual(new[0], "none")
        self.assertGreater(new[3], 0)
        new = retag_jobs.clearance_row(self.row(clearance_req="none"), "Must be a British citizen.")
        self.assertEqual(new, ("none", "citizen", None, 0.0, "blocked", ["seniority"]))

    def test_a_right_or_stated_row_is_left(self):
        self.assertIsNone(retag_jobs.clearance_row(self.row(visa_basis="blocked", visa_likelihood=0.0), None))
        self.assertIsNone(retag_jobs.clearance_row(self.row(visa_supported=True, visa_likelihood=1.0, visa_basis="explicit_yes"), None))



class DomainFollowsTheField(unittest.TestCase):
    def test_unspecified_domain_takes_the_fields_home(self):
        self.assertEqual(reconcile_domain("unspecified", "Hair Stylist/Colorist", "hospitality/beauty_wellness/hair"), "operations")
        self.assertEqual(reconcile_domain("unspecified", "Digital IC Account Technology Executive", "business/sales/ae"), "business")
        self.assertEqual(reconcile_domain("unspecified", "Associate", ""), "unspecified")

    def test_restaurant_name_before_server(self):
        text = "Serve guests food and beverages, handle customer service and point of sale."
        self.assertEqual(classify_category("IHOP Server - Hixson", text), "hospitality/fnb/servers")
        for title in ("Process Server", "Linux Server - Austin", "SQL Server Administrator", "Server Engineer"):
            self.assertFalse(classify_category(title, text).startswith("hospitality/fnb"), title)


class YearsThatAreNotExperience(unittest.TestCase):
    """About 20,000 live openings for guards, drivers and shop staff were filed as senior on 3 January 2027."""
    def test_an_age_a_history_and_a_schooling_are_not_asked_for(self):
        from hierarchical_tagger import extract_yoe
        for text, years in {
                "Must be at least 21 years of age. Prior experience is a plus.": None, "Must be 18 years or older. 2 years of experience required.": 2,
                "Must be 18 years or above, no experience needed": None, "Must be at least 21 years. Requires a valid license": None,
                "We changed the car buying experience over 30 years ago": None, "values that have guided us for more than 90 years. Experience": None,
                "With over 25 years of experience, we help clients grow.": None, "15 years full time education is required": None,
                "Minimum 15 years of full-time education. Minimum 5 years of experience is required": 5,
                "Mindestens 18 Jahre alt, Erfahrung von Vorteil": None, "Ser mayor de 18 años. Experiencia deseable": None,
                "Minimum 20 years of experience in infrastructure": 20, "You must have at least 18 years experience in tunnels": 18,
                "a skilled engineer with over 12+ years of experience to join our team": 12, "We are looking for someone with over 15 years of experience": 15,
                "expérience confirmée en agence, idéalement de 8 ans ou plus": 8, "5 years and above of relevant experience": 5}.items():
            self.assertEqual(extract_yoe(text), years, text)

    def test_a_stored_row_is_put_right_and_a_real_requirement_stays(self):
        from retag_jobs import years_row
        row = lambda *a: (years_row(*a, []) or ())[:2]
        self.assertEqual(row("Class A CDL Driver", "Must be at least 22 years of age. 1 year of driving experience required", "senior", 22), ("junior", 1))
        self.assertEqual(row("Customer Advisor", "We changed the car buying experience over 30 years ago.", "senior", 30), ("mid", 2))
        self.assertEqual(row("Store Associate", None, "senior", 16)[0], "junior")
        for stays in (("Director of Audit", None, "lead_exec", 18), ("Engineer", None, "senior", 15),
                      ("Head of Infrastructure", "Founded 20 years ago. Minimum 20 years of experience", "lead_exec", 20)):
            self.assertEqual(row(*stays), (), stays)


class ClerksOfManyKinds(unittest.TestCase):
    """A clerk is whatever the word before it says; only an unnamed or office clerk is clerical work."""
    def test_each_clerk_goes_where_the_work_is(self):
        for title, path in {"Grocery Night Clerk": "hospitality/retail_ops", "STORE/NIGHT CLERK": "hospitality/retail_ops",
                            "Retail Clerk": "hospitality/retail_ops", "Front End Clerk": "hospitality/retail_ops",
                            "Stock Clerk": "hospitality/retail_ops", "Inventory Clerk": "operations/supply_chain",
                            "Hotel Night Clerk": "hospitality/hotel_ops", "Unit Clerk": "healthcare/health_admin",
                            "Accounting Clerk": "finance/accounting", "Law Clerk": "legal", "City Clerk": "public",
                            "Office Clerk": "operations/admin", "File Clerk": "operations/admin", "Clerk": "operations/admin"}.items():
            got = taxonomy.classify_category(title)
            self.assertTrue(got == path or got.startswith(path + "/"), (title, got))
        self.assertTrue(taxonomy.classify_category("Front End Developer").startswith("engineering/software"))


class FieldFromTheDescription(unittest.TestCase):
    """At a data or AI company every description says data and AI. The title has to agree."""
    ABOUT = ("Our data platform uses machine learning, data analysis, data science and AI software engineering. "
             "SQL, dashboards, analytics, data warehouse.")

    def test_a_title_with_its_own_subject(self):
        for title, path in {"Client Manager": "business/customer", "Associate Client Manager - Retail": "business/customer",
                            "Commission Analyst": "business/sales/sales_ops", "APAC Tax Lead": "finance/tax",
                            "Biosecurity Policy Lead": "public/policy/policy_research", "Head of APAC Recruiting": "people/recruiting/inhouse",
                            "Safeguards Enforcement Analyst, Elections": "operations/trust_safety", "Leak Division Manager": "",
                            "Marketplaces Assistant": "", "Project Management Intern": "product/program"}.items():
            self.assertEqual(taxonomy.classify_category(title, self.ABOUT), path, title)

    def test_a_data_warehouse_is_not_a_building(self):
        for title in ("Data Warehouse Developer", "Senior Data Warehouse Engineer", "Data Warehousing Specialist"):
            self.assertEqual(taxonomy.classify_category(title), "data_ai/data/data_eng", title)
        self.assertEqual(taxonomy.classify_category("Warehouse Associate"), "operations/supply_chain/warehouse")

    def test_a_technical_or_empty_title_still_takes_it(self):
        for title in ("Intern", "Analyst II", "Senior Manager, Insights & Planning", "\u30c7\u30fc\u30bf\u30a2\u30ca\u30ea\u30b9\u30c8"):
            self.assertTrue(taxonomy.classify_category(title, self.ABOUT).startswith("data_ai"), title)


if __name__ == "__main__":
    unittest.main()

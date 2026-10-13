import os
import sys
import json
import unittest
import psycopg2
from pathlib import Path

# Add the scraper/ package directory to sys.path (this file lives in scraper/tests/).
SCRAPER_DIR = Path(__file__).parent.parent
sys.path.insert(0, str(SCRAPER_DIR))

from sector_adapters import classify_primary_domain
from suitability_scorer import score_job_match
from referral_finder import get_referral_contacts_for_job

class TestE2EPlatformFlow(unittest.TestCase):

    def test_1_sector_adapters(self):
        """Verify primary-domain classification across all 8 sectors."""
        test_cases = [
            ("Software Engineer Intern", "tech"),
            ("Quant Trader New Grad", "finance"),
            ("Bioinformatics Scientist", "life_sciences"),
            ("Paralegal Intern", "law_policy"),
            ("UI/UX Designer", "design_media"),
            ("Management Consultant", "consulting"),
            ("Supply Chain Analyst", "operations"),
            ("Growth Analyst", "business"),
        ]
        for title, expected_domain in test_cases:
            self.assertEqual(classify_primary_domain(title), expected_domain, f"Failed for title '{title}'")

    def test_2_suitability_scorer(self):
        """Verify TF-IDF suitability score calculation."""
        resume = "Python C++ PyTorch Machine Learning Algorithms Linux Systems"
        job_title = "Machine Learning Engineer"
        score = score_job_match(resume, job_title, "Deep learning using PyTorch and C++", ["ai_ml"])
        self.assertGreaterEqual(score, 70, "Suitability score should be >= 70 for matching skills")

    def test_3_domain_referral_personas(self):
        """Referral contacts follow the field, the seeker's level, the company's stage and the
        country: three groups, each a search, every domain served."""
        import urllib.parse
        for dom in ["tech", "finance", "life_sciences", "law_policy", "design_media", "consulting",
                    "operations", "business"]:
            res = get_referral_contacts_for_job("Acme Corp", "Role Analyst", "Bengaluru", dom)
            self.assertEqual(res["domain"], dom)
            self.assertEqual(len(res["contacts"]), 3)
            for c in res["contacts"]:
                self.assertIn("Bengaluru", urllib.parse.unquote(c["google_dork_url"]))
        bank = get_referral_contacts_for_job("Big Bank", "Analyst", "", "finance", category_path="finance/ib")
        self.assertIn("Vice President", bank["contacts"][1]["target_role"])      # banking ladder
        student = get_referral_contacts_for_job("Acme", "SWE", "", category_path="engineering/software",
                                                org_type="mnc", seeker={"stage": "in_college"}, open_roles=400)
        self.assertIn("Campus Recruiter", student["contacts"][2]["target_role"])
        self.assertNotIn("CTO", student["contacts"][1]["target_role"])
        founder = get_referral_contacts_for_job("Tiny", "Staff Engineer", "", category_path="engineering/software",
                                                org_type="startup", seeker={"exp": [12, 15]}, open_roles=4)
        self.assertIn("Founder", founder["contacts"][1]["target_role"])
        senior_de = get_referral_contacts_for_job("Acme", "COO", "", category_path="operations", org_type="mnc",
                                                  location_scope="de", seeker={"exp": [18, 25]}, open_roles=500)
        self.assertIn("Geschäftsführer", senior_de["contacts"][1]["target_role"])
        self.assertNotIn("Teamleiter", senior_de["contacts"][1]["target_role"])


if __name__ == "__main__":
    unittest.main()

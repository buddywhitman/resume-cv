import os
import sys
import json
import unittest
import psycopg2
from pathlib import Path

# Add scraper directory to sys.path
SCRAPER_DIR = Path(__file__).parent
sys.path.insert(0, str(SCRAPER_DIR))

from sector_adapters import is_role_eligible_for_domain, SECTOR_ADAPTERS
from suitability_scorer import score_job_match
from referral_finder import get_referral_contacts_for_job

DB_DSN = os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts")

class TestE2EPlatformFlow(unittest.TestCase):

    def test_1_sector_adapters(self):
        """Verify all 8 sector adapters classify roles correctly."""
        test_cases = [
            ("Software Engineer Intern", "tech", True),
            ("Quant Trader New Grad", "finance", True),
            ("Bioinformatics Scientist", "life_sciences", True),
            ("Paralegal Intern", "law_policy", True),
            ("UI/UX Designer", "design_media", True),
            ("Management Consultant", "consulting", True),
            ("Supply Chain Analyst", "operations", True),
            ("Growth Analyst", "business", True),
        ]
        for title, domain, expected in test_cases:
            eligible, _ = is_role_eligible_for_domain(title, "", domain)
            self.assertEqual(eligible, expected, f"Failed for title '{title}' in domain '{domain}'")

    def test_2_suitability_scorer(self):
        """Verify TF-IDF suitability score calculation."""
        resume = "Python C++ PyTorch Machine Learning Algorithms Linux Systems"
        job_title = "Machine Learning Engineer"
        score = score_job_match(resume, job_title, "Deep learning using PyTorch and C++", ["ai_ml"])
        self.assertGreaterEqual(score, 70, "Suitability score should be >= 70 for matching skills")

    def test_3_referral_finder(self):
        """Verify Cold DM referral contact generation."""
        res = get_referral_contacts_for_job("Stripe", "Software Engineer", "Bengaluru", "tech")
        self.assertEqual(res["company"], "Stripe")
        self.assertEqual(len(res["contacts"]), 3)
        self.assertIn("google_dork_url", res["contacts"][0])
        self.assertIn("peer_template", res["templates"])

if __name__ == "__main__":
    unittest.main()

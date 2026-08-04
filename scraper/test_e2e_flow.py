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
from referral_finder import get_referral_contacts_for_job, DOMAIN_PERSONA_MATRIX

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

    def test_3_domain_referral_personas(self):
        """Verify Cold DM referral contact search persona generation across ALL 8 DOMAINS."""
        domains = ["tech", "finance", "life_sciences", "law_policy", "design_media", "consulting", "operations", "business"]
        
        for dom in domains:
            res = get_referral_contacts_for_job("Acme Corp", "Role Analyst", "Bengaluru", dom)
            self.assertEqual(res["domain"], dom)
            self.assertEqual(len(res["contacts"]), 3, f"Failed contacts count for domain {dom}")
            
            peer_contact = res["contacts"][0]
            lead_contact = res["contacts"][1]
            recruiter_contact = res["contacts"][2]

            self.assertIn("google_dork_url", peer_contact)
            self.assertIn("google_dork_url", lead_contact)
            self.assertIn("google_dork_url", recruiter_contact)
            
            # Check domain specific title keywords in dork URL
            if dom == "finance":
                self.assertIn("Quantitative", peer_contact["google_dork_url"])
            elif dom == "life_sciences":
                self.assertIn("Bioinformatics", peer_contact["google_dork_url"])
            elif dom == "law_policy":
                self.assertIn("Paralegal", peer_contact["google_dork_url"])
            elif dom == "design_media":
                self.assertIn("UI", peer_contact["google_dork_url"])
            elif dom == "consulting":
                self.assertIn("Management", peer_contact["google_dork_url"])

if __name__ == "__main__":
    unittest.main()

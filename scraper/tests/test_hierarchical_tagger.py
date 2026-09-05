"""hierarchical_tagger.PRIMARY_DOMAINS now imports its 8 shared domains from
sector_adapters.DOMAIN_MATCHERS instead of an independently hand-copied (and already
drifted) set of the same regexes. These tests pin the behavior across that refactor —
including the two domains (hardware_engineering, hr_people) this file classifies that
sector_adapters deliberately doesn't.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from hierarchical_tagger import tag_job_hierarchical, PRIMARY_DOMAINS
from sector_adapters import DOMAIN_MATCHERS


class TestHierarchicalTaggerDomainSharing(unittest.TestCase):
    def test_shares_all_8_sector_adapters_domains(self):
        for domain in DOMAIN_MATCHERS:
            self.assertIn(domain, PRIMARY_DOMAINS)
            self.assertIs(PRIMARY_DOMAINS[domain], DOMAIN_MATCHERS[domain])

    def test_has_two_extra_domains_sector_adapters_lacks(self):
        self.assertIn("hardware_engineering", PRIMARY_DOMAINS)
        self.assertIn("hr_people", PRIMARY_DOMAINS)
        self.assertNotIn("hardware_engineering", DOMAIN_MATCHERS)
        self.assertNotIn("hr_people", DOMAIN_MATCHERS)


class TestTagJobHierarchical(unittest.TestCase):
    def test_classifies_asic_role_as_tech(self):
        # Regression check: hierarchical_tagger's own "tech" pattern used to lack
        # asic/rtl/digital-verification terms that sector_adapters' had — this title
        # would previously NOT have classified as tech.
        r = tag_job_hierarchical("Senior ASIC Digital Verification Engineer", "Bangalore, India")
        self.assertEqual(r["primary_domain"], "tech")

    def test_classifies_hardware_role(self):
        r = tag_job_hierarchical("Mechanical Design Engineer", "Detroit, USA")
        self.assertEqual(r["primary_domain"], "hardware_engineering")

    def test_classifies_intern_experience_level(self):
        r = tag_job_hierarchical("Quantitative Trading Intern", "Mumbai, India")
        self.assertEqual(r["primary_domain"], "finance")
        self.assertEqual(r["exp_level"], "internship")

    def test_extracts_tech_stack(self):
        r = tag_job_hierarchical("Backend Engineer", "Remote", "We use Python, AWS, and Kubernetes daily.")
        self.assertIn("python", r["tech_stack"])
        self.assertIn("aws", r["tech_stack"])
        self.assertIn("kubernetes", r["tech_stack"])

    def test_benefits_boilerplate_does_not_override_a_real_full_time_title(self):
        """Reported live: real Boeing senior/associate engineering postings were tagged
        employment_type=volunteer because their descriptions mention paid volunteer time
        off — a benefits-blurb word, not the job's engagement shape. The title alone must
        decide when it says something; the description scan is a fallback for titles that
        don't, same precedent as role_type/EXP_LEVELS."""
        r = tag_job_hierarchical(
            "Systems Engineer (Associate, Mid-Level, Senior)", "Seattle, USA",
            "Employees are encouraged to volunteer in the community; paid volunteer time off included.")
        self.assertEqual(r["employment_type"], "full_time")


if __name__ == "__main__":
    unittest.main()

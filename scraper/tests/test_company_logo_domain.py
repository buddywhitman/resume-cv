"""guess_logo_domain() picks which domain to try a real company logo for. It must never
guess an ATS/job-board host (that would fetch the ATS's own icon, not the employer's),
and a company-hosted careers subdomain should resolve to the registrable domain the
logo APIs actually index against.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import dashboard  # noqa: E402


class TestGuessLogoDomain(unittest.TestCase):
    def test_company_hosted_domain_used_directly(self):
        self.assertEqual(dashboard.guess_logo_domain("Stripe", "stripe.com"), "stripe.com")

    def test_careers_subdomain_resolves_to_registrable_domain(self):
        self.assertEqual(dashboard.guess_logo_domain("Stripe", "careers.stripe.com"), "stripe.com")
        self.assertEqual(dashboard.guess_logo_domain("Airbnb", "jobs.airbnb.com"), "airbnb.com")

    def test_ats_hosted_url_falls_back_to_a_name_guess_not_the_ats_domain(self):
        got = dashboard.guess_logo_domain("Acme Robotics", "boards.greenhouse.io")
        self.assertEqual(got, "acmerobotics.com")
        got2 = dashboard.guess_logo_domain("Acme Robotics", "jobs.lever.co")
        self.assertEqual(got2, "acmerobotics.com")

    def test_workday_subdomain_also_treated_as_ats(self):
        got = dashboard.guess_logo_domain("Big Corp", "bigcorp.wd1.myworkdayjobs.com")
        self.assertEqual(got, "bigcorp.com")

    def test_no_name_and_no_usable_host_yields_empty_not_a_bogus_guess(self):
        self.assertEqual(dashboard.guess_logo_domain("", ""), "")


if __name__ == "__main__":
    unittest.main(verbosity=2)


class OracleTenantHosts(unittest.TestCase):
    """Oracle Cloud HCM tenants must not use Oracle's host for the logo (JPMorgan showed Oracle's logo)."""

    def test_tenant_host_falls_back_to_the_employer_name(self):
        import dashboard
        self.assertEqual(dashboard.guess_logo_domain("JPMorgan Chase", "jpmc.fa.oraclecloud.com"),
                         "jpmorganchase.com")

    def test_oracle_host_itself_is_never_the_logo_domain(self):
        import dashboard
        self.assertNotIn("oraclecloud", dashboard.guess_logo_domain("Oracle", "oracle.fa.oraclecloud.com"))

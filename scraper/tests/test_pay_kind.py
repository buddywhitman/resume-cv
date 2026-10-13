"""A posting that is silent about pay is silent, not unpaid.

`detect_pay_kind` exists because a blank salary and "this role is unpaid" look identical on
a feed and are opposite facts - someone spends an evening on an application to find out on
the offer call. The flag accuses an employer of not paying, so the bar is the same as
everywhere else here: a wrong flag is worse than no flag.

Which makes the negatives the real test. "Unpaid" appears far more often in a benefits
section than a pay one, and almost every startup posting mentions equity while also paying
a salary. Each case below is a sentence a real posting would carry.

Pure functions, no DB, no server.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from compensation import PAY_KIND_LABEL, PAY_KINDS, detect_pay_kind


class TestStatedPayKind(unittest.TestCase):
    """Only what the employer wrote."""

    def test_an_unpaid_internship_says_so(self):
        for text in [
            "This is an unpaid internship for university credit.",
            "Note: the internship is unpaid.",
            "No stipend is offered for this position.",
            "You will be working without pay for the first three months.",
            "Volunteer position with our outreach team.",
            # Internship-board phrasings.
            "Stipend: Unpaid. Duration: 3 months.",
            "Stipend - None",
            "This is a remote internship with no stipend.",
            "Interns receive a certificate instead of a stipend.",
            "Perks: only an experience certificate on completion.",
        ]:
            self.assertEqual("unpaid", detect_pay_kind(text), text)

    def test_a_stipend_that_is_paid_is_not_flagged(self):
        for text in [
            "Stipend: INR 15,000 per month. Certificate and letter of recommendation.",
            "Perks: certificate, flexible hours, stipend of 10k.",
        ]:
            self.assertIsNone(detect_pay_kind(text), text)

    def test_equity_in_place_of_a_salary_says_so(self):
        for text in [
            "Compensation is equity-only until we close our seed round.",
            "Founding engineer, sweat equity.",
            "You will be paid solely in shares for the first year.",
            "ESOPs in lieu of salary.",
            # The one a keyword prefilter used to drop: no literal "no salary" anywhere.
            "No cash salary until we raise our Series A.",
            "Compensation: ESOPs only.",
        ]:
            self.assertEqual("equity_only", detect_pay_kind(text), text)

    def test_commission_only_sales_says_so(self):
        for text in [
            "Commission-only sales role, uncapped.",
            "100% commission, no base salary.",
            "This is purely commission.",
        ]:
            self.assertEqual("commission_only", detect_pay_kind(text), text)


class TestSilenceIsNotUnpaid(unittest.TestCase):
    """Every one of these was a posting the badge must not appear on."""

    def test_a_posting_that_never_mentions_pay_is_not_flagged(self):
        # Roughly three quarters of the index. If this ever returns a kind, the badge is on
        # the majority of the feed and means nothing.
        self.assertIsNone(detect_pay_kind(
            "Senior Backend Engineer. You will own our ingestion pipeline. "
            "Requirements: 5+ years with Python and Postgres."))

    def test_equity_on_top_of_a_salary_is_not_equity_only(self):
        for text in [
            "Competitive salary plus meaningful equity.",
            "£90,000 - £110,000 plus stock options and a pension.",
            "We offer equity to every employee.",
        ]:
            self.assertIsNone(detect_pay_kind(text), text)

    def test_a_benefits_section_is_not_a_pay_section(self):
        # "unpaid" lives in benefits copy far more often than in pay copy.
        for text in [
            "Benefits include 25 days holiday, paid and unpaid leave, and private healthcare.",
            "Unpaid parental leave is available in addition to the statutory entitlement.",
            "Employees may request a sabbatical, unpaid, after three years.",
        ]:
            self.assertIsNone(detect_pay_kind(text), text)

    def test_a_job_about_unpaid_invoices_is_not_an_unpaid_job(self):
        for text in [
            "Accounts payable clerk. You will chase unpaid invoices and reconcile the ledger.",
            "Collections agent - recovering unpaid debt for our clients.",
        ]:
            self.assertIsNone(detect_pay_kind(text), text)

    def test_a_posting_that_exists_to_deny_it_is_not_flagged(self):
        # The single most common false positive: the sentence contains the exact phrase.
        self.assertIsNone(detect_pay_kind(
            "This is not an unpaid internship - interns are paid £2,400 per month."))

    def test_a_base_salary_plus_commission_is_not_commission_only(self):
        self.assertIsNone(detect_pay_kind(
            "Base salary of $70,000 plus commission on every closed deal."))

    def test_nothing_at_all(self):
        self.assertIsNone(detect_pay_kind(""))
        self.assertIsNone(detect_pay_kind(None))


class TestTheVocabularyIsClosed(unittest.TestCase):
    def test_every_kind_it_can_return_has_a_label(self):
        # The card renders PAY_KIND_LABEL[kind] and shows nothing for a miss, so a kind
        # added without a label would be silently invisible - the exact failure this
        # whole feature exists to prevent.
        for kind in PAY_KINDS:
            self.assertIn(kind, PAY_KIND_LABEL)


if __name__ == "__main__":
    unittest.main(verbosity=2)

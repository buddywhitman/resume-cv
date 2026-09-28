"""Longer commitments, Indian payment methods, and the RBI mandate floor.

Everything asserted here was measured against the live Dodo test account on 2026-09-23,
not inferred from the docs:

  * checkout renders "Pay in INR" and ₹199.00 natively — INR is enabled, and the older
    comment claiming it was not is gone;
  * settled payments on the account carry `payment_method: upi`,
    `payment_method_type: upi_intent`, so UPI works — but it only APPEARS when the
    session asks for it by name. A session without `allowed_payment_method_types`
    rendered cards only, twice, for an Indian billing address;
  * the products are `tax_inclusive: false`, so the checkout total for Pro monthly is
    ₹234.82 against a ₹199 page price, and for Ultimate 5-year ₹31,113.06 against
    ₹26,367.

The last one is why MANDATE_FLOOR_PAISE exists. RBI e-mandates below ₹15,000 get an
on-demand mandate capped at the floor; at or above it the mandate is for the exact
amount. Ultimate 5-year is the only plan that crosses it, and a mandate registered below
the amount does not fail at checkout — it fails on the first debit, after the customer
believes they have subscribed. That is the worst possible place for it, so the arithmetic
that decides it is pinned here.

No network: every function under test is pure.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import dodo_payments as D  # noqa: E402


class TestTheGrossAmountMatchesWhatCheckoutActuallyShows(unittest.TestCase):
    """Page price is pre-tax; these are the totals the till printed."""

    def test_pro_monthly(self):
        self.assertEqual(D.gross_paise("pro", "monthly"), 23482)      # ₹234.82

    def test_ultimate_five_year(self):
        self.assertEqual(D.gross_paise("ultimate", "5y"), 3111306)    # ₹31,113.06

    def test_the_discounts_are_the_ones_the_page_advertises(self):
        """Net of tax, annual is 20% off twelve months and 5y is 45% off sixty."""
        month = D.PRICE_BANDS["low"]["pro"]
        self.assertEqual(round(D.gross_paise("pro", "annual") / 1.18),
                         round(month * 12 * 0.80))
        self.assertEqual(round(D.gross_paise("pro", "5y") / 1.18),
                         round(month * 60 * 0.55))


class TestOnlyThePlansThatCrossTheFloorGetACeiling(unittest.TestCase):
    def test_everything_under_the_floor_keeps_dodos_default(self):
        """Naming a ceiling below ₹15,000 would SHRINK the authorisation: the default
        on-demand mandate already covers up to the floor, which is far more headroom
        than a ₹235 monthly charge will ever need."""
        for tier, interval in (("pro", "monthly"), ("ultimate", "monthly"),
                               ("pro", "annual"), ("ultimate", "annual"), ("pro", "5y")):
            with self.subTest(tier=tier, interval=interval):
                self.assertLessEqual(D.gross_paise(tier, interval), D.MANDATE_FLOOR_PAISE)
                self.assertIsNone(D.mandate_ceiling_paise(tier, interval))

    def test_the_one_plan_above_the_floor_gets_one(self):
        ceiling = D.mandate_ceiling_paise("ultimate", "5y")
        self.assertIsNotNone(ceiling)
        self.assertGreater(ceiling, D.gross_paise("ultimate", "5y"),
                           "a mandate at or under the charge fails on the first debit")

    def test_the_ceiling_leaves_room_for_a_later_reprice(self):
        """Exactly equal to the charge and any FX re-quote or price change needs a fresh
        authorisation, which is a second checkout the customer has to be asked for."""
        self.assertGreaterEqual(
            D.mandate_ceiling_paise("ultimate", "5y") / D.gross_paise("ultimate", "5y"),
            1.10)


class TestCheckoutRefusesWhatItCannotHonour(unittest.TestCase):
    """A checkout that silently bills something other than what was picked is the worst
    bug this module can have, so both ways of getting there are closed."""

    def test_an_unknown_interval_is_refused(self):
        self.assertIn("error", D.create_checkout("pro", "c1", interval="fortnightly"))

    def test_an_interval_with_no_product_is_refused_not_billed_monthly(self):
        """The whole point: falling back to PRODUCT_IDS[tier] would charge a MONTHLY
        subscription to someone who picked a 5-year one and watched a 5-year total on
        screen. Asserting only "some error" passes vacuously on an unconfigured
        deployment, which is every developer machine — so this pins the exact refusal
        with the account stubbed as configured."""
        real_key, real_pid = D.API_KEY, D.PRODUCT_IDS["pro_annual"]
        D.API_KEY = "sk_test_stub"
        D.PRODUCT_IDS["pro"] = D.PRODUCT_IDS["pro"] or "pdt_pro"
        D.PRODUCT_IDS["ultimate"] = D.PRODUCT_IDS["ultimate"] or "pdt_ult"
        D.PRODUCT_IDS["pro_annual"] = ""
        try:
            self.assertTrue(D.is_configured(), "stub did not take; test proves nothing")
            out = D.create_checkout("pro", "c1", interval="annual")
            self.assertEqual(out.get("error"), "That billing period is not available yet.")
            self.assertNotIn("checkout_url", out)
        finally:
            D.API_KEY, D.PRODUCT_IDS["pro_annual"] = real_key, real_pid

    def test_available_intervals_is_all_or_nothing_per_interval(self):
        """An interval offered for pro but not ultimate renders a table with a hole."""
        real = D.PRODUCT_IDS["ultimate_annual"]
        D.PRODUCT_IDS["pro_annual"] = D.PRODUCT_IDS["pro_annual"] or "pdt_x"
        D.PRODUCT_IDS["ultimate_annual"] = ""
        try:
            self.assertNotIn("annual", D.available_intervals())
        finally:
            D.PRODUCT_IDS["ultimate_annual"] = real


class TestUpiHasToBeAskedForByName(unittest.TestCase):
    def test_upi_is_in_the_india_method_list(self):
        """Measured twice: a session without this list offered cards only to an Indian
        billing address, even though the account settles upi_intent payments.

        It must be `upi_intent`: Dodo's India payment-methods doc says checkout offers
        UPI only as upi_intent, and a list naming upi_collect without it shows no UPI at
        all — every session created with the old upi_collect list stalled at
        requires_payment_method, while every settled UPI payment was upi_intent."""
        self.assertIn("upi_intent", D.INDIA_PAYMENT_METHODS)
        self.assertNotIn("upi_collect", D.INDIA_PAYMENT_METHODS)

    def test_cards_stay_offered_alongside_it(self):
        """Removing cards would strand anyone whose bank blocks e-mandates on UPI."""
        self.assertTrue({"credit", "debit"} <= set(D.INDIA_PAYMENT_METHODS))


class TestThePageSaysTaxIsExtraWhereItIs(unittest.TestCase):
    def test_the_low_band_note_mentions_tax(self):
        """₹199 billing as ₹234.82 with no warning is the most reliable way to lose
        someone who had already decided."""
        self.assertIn("GST", D.pricing_table("low")["note"])

    def test_the_note_no_longer_claims_usd_conversion(self):
        """It said checkout "may show the equivalent in USD". It shows ₹ natively."""
        self.assertNotIn("USD", D.pricing_table("low")["note"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

"""Longer commitments, Indian payment methods, and the RBI mandate floor.

Everything asserted here was measured against the live Dodo test account on 2026-09-23,
not inferred from the docs:

  * checkout renders "Pay in INR" and ₹199.00 natively — INR is enabled, and the older
    comment claiming it was not is gone;
  * settled payments on the account carry `payment_method: upi`,
    `payment_method_type: upi_intent`, so UPI works — but it only APPEARS when the
    session asks for it by name. A session without `allowed_payment_method_types`
    rendered cards only, twice, for an Indian billing address;
  * the products were then `tax_inclusive: false`, which made the checkout total larger
    than the page price. They are now `tax_inclusive: true` (2026-10-06), so the list
    price is the charge: Pro monthly ₹199, Ultimate 5-year ₹26,367.

The Ultimate 5-year figure is why MANDATE_FLOOR_PAISE exists. RBI e-mandates below ₹15,000 get an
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
    """Products are tax inclusive, so the charge is the list price. No tax is added."""

    def test_pro_monthly(self):
        self.assertEqual(D.gross_paise("pro", "monthly"), 19900)      # ₹199

    def test_ultimate_five_year(self):
        self.assertEqual(D.gross_paise("ultimate", "5y"), 2636700)    # ₹26,367

    def test_the_discounts_are_the_ones_the_page_advertises(self):
        """Annual is 20% off twelve months and 5y is 45% off sixty."""
        month = D.PRICE_BANDS["low"]["pro"]
        self.assertEqual(D.gross_paise("pro", "annual"), round(month * 12 * 0.80))
        self.assertEqual(D.gross_paise("pro", "5y"), round(month * 60 * 0.55))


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


class TestThePageSaysTaxIsIncluded(unittest.TestCase):
    def test_every_band_note_says_tax_is_included(self):
        """The products are tax inclusive, so the page must not imply tax is added later."""
        for band in ("low", "high", "eur", "gbp", "cad", "aud"):
            with self.subTest(band=band):
                note = D.pricing_table(band)["note"]
                self.assertIn("include", note)
                self.assertNotIn("exclude", note)

    def test_the_note_no_longer_claims_usd_conversion(self):
        """It said checkout "may show the equivalent in USD". It shows ₹ natively."""
        self.assertNotIn("USD", D.pricing_table("low")["note"])


class TestMultiCurrencyBandResolution(unittest.TestCase):
    """Before this, everything outside LOW_BAND_COUNTRIES fell through to "high" (USD) —
    so a German, French or British visitor saw a USD price. These pin the new eur/gbp/
    cad/aud bands so that regression can't come back silently."""

    def test_eurozone_country_resolves_to_eur(self):
        for cc in ("DE", "FR", "ES", "IT", "NL", "IE"):
            with self.subTest(cc=cc):
                self.assertEqual(D.resolve_price_band(cc), "eur")

    def test_uk_resolves_to_gbp(self):
        self.assertEqual(D.resolve_price_band("GB"), "gbp")

    def test_canada_resolves_to_cad(self):
        self.assertEqual(D.resolve_price_band("CA"), "cad")

    def test_australia_resolves_to_aud(self):
        self.assertEqual(D.resolve_price_band("AU"), "aud")

    def test_low_band_is_unchanged(self):
        self.assertEqual(D.resolve_price_band("IN"), "low")

    def test_a_country_with_no_rule_still_falls_back_to_high(self):
        """Japan, Singapore etc. have no localized-price rule of their own and should
        keep riding the product's own USD base price."""
        self.assertEqual(D.resolve_price_band("JP"), "high")

    def test_datacenter_ip_still_overrides_every_band(self):
        self.assertEqual(D.resolve_price_band("DE", is_datacenter=True), "high")

    def test_pricing_table_shows_the_right_currency_and_symbol_per_band(self):
        for band, currency, symbol in (
                ("eur", "EUR", "€"), ("gbp", "GBP", "£"),
                ("cad", "CAD", "C$"), ("aud", "AUD", "A$")):
            with self.subTest(band=band):
                table = D.pricing_table(band)
                self.assertEqual(table["currency"], currency)
                self.assertEqual(table["symbol"], symbol)
                pro_plan = next(p for p in table["plans"] if p["tier"] == "pro")
                self.assertTrue(pro_plan["display"].startswith(symbol))

    def test_every_localized_band_has_a_country_list_pushed_by_sync(self):
        """Guards sync_products()'s band loop against silently dropping a band
        (e.g. someone adds a band to PRICE_BANDS but forgets LOCALIZED_BANDS)."""
        for band in D.LOCALIZED_BANDS:
            self.assertIn(band, D.PRICE_BANDS)
            self.assertNotEqual(band, "high", "the base price needs no localized rule")


class TestCheckoutDeduplication(unittest.TestCase):
    """Double-click Upgrade, or two tabs open on Pricing: both fire create_checkout()
    within the same second. Without a guard, that's two live Dodo checkout sessions,
    and if a customer completes both, two live subscriptions and two charges. Mocks
    Dodo's HTTP call — this must never hit the live test API."""

    def setUp(self):
        D._RECENT_CHECKOUTS.clear()
        self._real_api = D._api
        self._real_key = D.API_KEY
        self._real_pro, self._real_ult = D.PRODUCT_IDS["pro"], D.PRODUCT_IDS["ultimate"]
        D.API_KEY = "sk_test_stub"
        D.PRODUCT_IDS["pro"] = D.PRODUCT_IDS["pro"] or "pdt_pro_stub"
        D.PRODUCT_IDS["ultimate"] = D.PRODUCT_IDS["ultimate"] or "pdt_ult_stub"
        self._calls = []

        def fake_api(method, path, body=None, timeout=20):
            self._calls.append((method, path, body))
            return {"checkout_url": f"https://test.dodopayments.com/session/{len(self._calls)}",
                    "session_id": f"cs_{len(self._calls)}"}
        D._api = fake_api

    def tearDown(self):
        D._api = self._real_api
        D.API_KEY = self._real_key
        D.PRODUCT_IDS["pro"], D.PRODUCT_IDS["ultimate"] = self._real_pro, self._real_ult
        D._RECENT_CHECKOUTS.clear()

    def test_two_rapid_requests_return_the_same_checkout_and_hit_dodo_once(self):
        first = D.create_checkout("pro", "clerk_1", interval="monthly")
        second = D.create_checkout("pro", "clerk_1", interval="monthly")
        self.assertEqual(first["checkout_url"], second["checkout_url"])
        self.assertTrue(second.get("deduped"))
        self.assertEqual(len(self._calls), 1, "a second identical request must not "
                          "create a second Dodo checkout session")

    def test_a_different_tier_is_not_deduped_against_it(self):
        D.create_checkout("pro", "clerk_1", interval="monthly")
        D.create_checkout("ultimate", "clerk_1", interval="monthly")
        self.assertEqual(len(self._calls), 2)

    def test_a_different_customer_is_not_deduped_against_it(self):
        D.create_checkout("pro", "clerk_1", interval="monthly")
        D.create_checkout("pro", "clerk_2", interval="monthly")
        self.assertEqual(len(self._calls), 2)

    def test_after_the_window_expires_a_fresh_session_is_created(self):
        D.create_checkout("pro", "clerk_1", interval="monthly")
        # Backdate the cached entry past the dedup window instead of sleeping.
        key = D._dedup_key("clerk_1", "pro", "monthly")
        ts, url, sid = D._RECENT_CHECKOUTS[key]
        D._RECENT_CHECKOUTS[key] = (ts - D._CHECKOUT_DEDUP_WINDOW_S - 1, url, sid)
        D.create_checkout("pro", "clerk_1", interval="monthly")
        self.assertEqual(len(self._calls), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)

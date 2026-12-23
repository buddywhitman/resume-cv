"""Longer commitments, Indian payment methods, and the RBI mandate floor.

Everything asserted here was measured against the live Dodo test account on 2026-09-23,
not inferred from the docs:

  * checkout renders "Pay in INR" and ₹199.00 natively - INR is enabled, and the older
    comment claiming it was not is gone;
  * settled payments on the account carry `payment_method: upi`,
    `payment_method_type: upi_intent`, so UPI works - but it only APPEARS when the
    session asks for it by name. A session without `allowed_payment_method_types`
    rendered cards only, twice, for an Indian billing address;
  * the products were then `tax_inclusive: false`, which made the checkout total larger
    than the page price. They are now `tax_inclusive: true` (2026-10-06), so the list
    price is the charge: Pro monthly ₹199.

MANDATE_FLOOR_PAISE: RBI e-mandates below ₹15,000 get an on-demand mandate capped at the
floor; at or above it the mandate is for the exact amount. No plan on sale crosses it since
the 5-year plans were removed (2026-12-22), but a price set in Dodo could, and a mandate
registered below the amount does not fail at checkout - it fails on the first debit, after
the customer believes they have subscribed - so the arithmetic that decides it is pinned here.

No network: every function under test is pure.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import dodo_payments as D  # noqa: E402


class TestTheGrossAmountMatchesWhatCheckoutActuallyShows(unittest.TestCase):
    """Products are tax inclusive, so the charge is the list price. No tax is added."""

    def test_pro_monthly(self):
        self.assertEqual(D.gross_paise("pro", "monthly"), 19900)      # ₹199

    def test_annual_falls_back_to_the_formula_until_dodo_is_read(self):
        """Without a read of Dodo's own annual price, annual is 20% off twelve months."""
        month = D.PRICE_BANDS["in"]["pro"]
        self.assertEqual(D.gross_paise("pro", "annual"), round(month * 12 * 0.80))


class TestOnlyThePlansThatCrossTheFloorGetACeiling(unittest.TestCase):
    def test_everything_under_the_floor_is_capped_at_its_own_price(self):
        """Dodo registers max(floor, charge). Leaving the floor unset made a ₹235 plan
        authorise "up to ₹15,000"; the ceiling is now the plan's own price."""
        for tier, interval in (("pro", "monthly"), ("ultimate", "monthly"),
                               ("pro", "annual"), ("ultimate", "annual")):
            with self.subTest(tier=tier, interval=interval):
                self.assertLessEqual(D.gross_paise(tier, interval), D.MANDATE_FLOOR_PAISE)
                self.assertEqual(D.mandate_ceiling_paise(tier, interval),
                                 D.gross_paise(tier, interval))

    def _priced_above_floor(self):
        """A Dodo-set annual price over the floor, as the live cache would hold it."""
        return {("ultimate", "annual"): {"base": ("USD", 1), "cc": {"IN": ("INR", 2_000_000)}}}

    def test_a_plan_above_the_floor_gets_one(self):
        saved = dict(D._LIVE)
        D._LIVE.update(prices=self._priced_above_floor())
        try:
            ceiling = D.mandate_ceiling_paise("ultimate", "annual")
            self.assertGreater(ceiling, D.gross_paise("ultimate", "annual"),
                               "a mandate at or under the charge fails on the first debit")
            self.assertGreaterEqual(ceiling / D.gross_paise("ultimate", "annual"), 1.10)
        finally:
            D._LIVE.clear(); D._LIVE.update(saved)


class TestCheckoutRefusesWhatItCannotHonour(unittest.TestCase):
    """A checkout that silently bills something other than what was picked is the worst
    bug this module can have, so both ways of getting there are closed."""

    def test_an_unknown_interval_is_refused(self):
        self.assertIn("error", D.create_checkout("pro", "c1", interval="fortnightly"))

    def test_an_interval_with_no_product_is_refused_not_billed_monthly(self):
        """The whole point: falling back to PRODUCT_IDS[tier] would charge a MONTHLY
        subscription to someone who picked a yearly one and watched a yearly total on
        screen. Asserting only "some error" passes vacuously on an unconfigured
        deployment, which is every developer machine - so this pins the exact refusal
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


class TestNoDiscountLadder(unittest.TestCase):
    """BL-09 / D7: monthly and yearly only. The 5-year plans were removed on 2026-12-22."""

    def test_five_years_is_not_offered(self):
        real = {k: D.PRODUCT_IDS[k] for k in D.PRODUCT_IDS}
        try:
            for k in D.PRODUCT_IDS:
                D.PRODUCT_IDS[k] = "pdt_" + k
            self.assertEqual(D.available_intervals(), ["monthly", "annual"])
        finally:
            D.PRODUCT_IDS.update(real)

    def test_five_year_checkout_is_refused(self):
        real_key, real = D.API_KEY, {k: D.PRODUCT_IDS[k] for k in D.PRODUCT_IDS}
        try:
            D.API_KEY = "k"
            for k in D.PRODUCT_IDS:
                D.PRODUCT_IDS[k] = "pdt_" + k
            out = D.create_checkout("pro", "c1", interval="5y")
            self.assertIn("error", out)
            self.assertNotIn("checkout_url", out)
            self.assertNotIn("5y", D.INTERVALS)
        finally:
            D.API_KEY = real_key
            D.PRODUCT_IDS.update(real)

    def test_a_legacy_five_year_subscription_still_maps_to_its_tier(self):
        real = dict(D.LEGACY_PRODUCT_IDS)
        try:
            D.LEGACY_PRODUCT_IDS["ultimate_5y"] = "pdt_legacy"
            self.assertEqual(D.tier_for_product("pdt_legacy"), "ultimate")
        finally:
            D.LEGACY_PRODUCT_IDS.clear(); D.LEGACY_PRODUCT_IDS.update(real)


class TestUpiHasToBeAskedForByName(unittest.TestCase):
    def test_upi_is_in_the_india_method_list(self):
        """Measured twice: a session without this list offered cards only to an Indian
        billing address, even though the account settles upi_intent payments.

        It must be `upi_intent`: Dodo's India payment-methods doc says checkout offers
        UPI only as upi_intent, and a list naming upi_collect without it shows no UPI at
        all - every session created with the old upi_collect list stalled at
        requires_payment_method, while every settled UPI payment was upi_intent."""
        self.assertIn("upi_intent", D.INDIA_PAYMENT_METHODS)
        self.assertNotIn("upi_collect", D.INDIA_PAYMENT_METHODS)

    def test_cards_stay_offered_alongside_it(self):
        """Removing cards would strand anyone whose bank blocks e-mandates on UPI."""
        self.assertTrue({"credit", "debit"} <= set(D.INDIA_PAYMENT_METHODS))


class TestThePageSaysTaxIsIncluded(unittest.TestCase):
    def test_every_band_note_says_tax_is_included(self):
        """The products are tax inclusive, so the page must not imply tax is added later."""
        for band in ("in", "us", "de", "jp", "high"):
            with self.subTest(band=band):
                note = D.pricing_table(band)["note"]
                self.assertIn("include", note)
                self.assertNotIn("exclude", note)

    def test_the_note_no_longer_claims_usd_conversion(self):
        """It said checkout "may show the equivalent in USD". It shows ₹ natively."""
        self.assertNotIn("USD", D.pricing_table("low")["note"])


class TestMultiCurrencyBandResolution(unittest.TestCase):
    """Every country Dodo sells to has its own band: its currency and a PPP-adjusted price
    from localized_prices.json. A country with no entry, and a datacentre IP, fall back to
    the USD base price."""

    def test_eurozone_country_resolves_to_its_own_eur_band(self):
        for cc in ("DE", "FR", "ES", "IT", "NL", "IE"):
            with self.subTest(cc=cc):
                band = D.resolve_price_band(cc)
                self.assertEqual(band, cc.lower())
                self.assertEqual(D.PRICE_BANDS[band]["currency"], "EUR")

    def test_uk_canada_australia_use_their_own_currency(self):
        for cc, currency in (("GB", "GBP"), ("CA", "CAD"), ("AU", "AUD")):
            with self.subTest(cc=cc):
                self.assertEqual(D.PRICE_BANDS[D.resolve_price_band(cc)]["currency"], currency)

    def test_india_is_the_inr_199_799_anchor(self):
        """The product sells India at exactly INR 199 / 799 - the anchor the PPP figures
        for every other low-income market are measured from."""
        self.assertEqual(D.resolve_price_band("IN"), "in")
        self.assertEqual(D.PRICE_BANDS["in"]["currency"], "INR")
        self.assertEqual(D.PRICE_BANDS["in"]["pro"], 19900)
        self.assertEqual(D.PRICE_BANDS["in"]["ultimate"], 79900)

    def test_every_country_in_the_price_table_has_a_band(self):
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "localized_prices.json")
        with open(path, encoding="utf-8") as f:
            table = json.load(f)["countries"]
        # 184 since 2026-12-13: countries whose currency Dodo refuses are priced in USD.
        self.assertGreaterEqual(len(table), 180, "the table covers most countries Dodo sells to")
        for cc in table:
            with self.subTest(cc=cc):
                self.assertEqual(D.resolve_price_band(cc), cc.lower())

    def test_countries_dodo_cannot_localize_are_priced_in_usd_at_their_tier(self):
        """Dodo refuses PKR, KES, GHS, ARS, COP, ... for localized prices. Those countries
        used to fall back to the USD 19 base, about eight times India's price (2026-12-13).
        They now get a USD rule at their tier's amount."""
        inr = D.PRICE_BANDS["in"]
        for cc in ("PK", "KE", "GH", "AR", "CO", "UG", "UZ"):
            with self.subTest(cc=cc):
                band = D.PRICE_BANDS[D.resolve_price_band(cc)]
                self.assertEqual(band["currency"], "USD")
                self.assertEqual(band["tier"], "low")
                # INR 199 is about USD 2.2; anything near the USD 19 base is the old bug.
                self.assertLess(band["pro"], 400)
                self.assertLess(band["ultimate"], 1500)
                self.assertGreater(band["pro"], 0)
        self.assertEqual(inr["currency"], "INR")

    def test_high_income_countries_are_never_in_the_cheapest_tier(self):
        """Chile, Uruguay and Romania were in the INR 199 tier although the World Bank
        classes them as high income (2026-12-13)."""
        for cc in ("CL", "UY", "RO"):
            with self.subTest(cc=cc):
                self.assertEqual(D.PRICE_BANDS[D.resolve_price_band(cc)]["tier"], "high")

    def test_low_tier_list_never_outranks_high_income(self):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                        "scripts", "maintenance"))
        try:
            import importlib.util
            spec = importlib.util.find_spec("babel")
        except Exception:
            spec = None
        if spec is None:
            self.skipTest("babel is a build-time dependency")
        import build_localized_prices as B
        self.assertEqual(B.income_group("CL", {"CL": "HIC"}), "HIC")
        self.assertEqual(B.income_group("IN", {"IN": "LMC"}), "LIC")
        self.assertEqual(B.income_group("BR", {"BR": "UMC"}), "LIC")
        self.assertEqual(B.income_group("DE", {"DE": "HIC"}), "HIC")
        self.assertIsNone(B.income_group("ZZ", {}))

    def test_a_country_with_no_entry_falls_back_to_high(self):
        self.assertEqual(D.resolve_price_band("ZZ"), "high")

    def test_datacenter_ip_still_overrides_every_band(self):
        self.assertEqual(D.resolve_price_band("DE", is_datacenter=True), "high")

    def test_pricing_table_shows_the_right_currency_and_symbol_per_band(self):
        for band, currency, symbol in (("de", "EUR", "€"), ("gb", "GBP", "£"),
                                       ("ca", "CAD", "C$"), ("au", "AUD", "A$"),
                                       ("jp", "JPY", "¥"), ("kw", "KWD", "KWD ")):
            with self.subTest(band=band):
                table = D.pricing_table(band)
                self.assertEqual(table["currency"], currency)
                self.assertEqual(table["symbol"], symbol)
                pro_plan = next(p for p in table["plans"] if p["tier"] == "pro")
                self.assertTrue(pro_plan["display"].startswith(symbol))

    def test_zero_decimal_currency_shows_whole_units(self):
        """JPY has no minor unit: the stored amount is whole yen and the display must not
        divide it by 100."""
        pro = next(p for p in D.pricing_table("jp")["plans"] if p["tier"] == "pro")
        self.assertEqual(pro["amount"], D.PRICE_BANDS["jp"]["pro"])

    def test_every_localized_band_is_a_real_country_band(self):
        """Guards sync_products()'s loop: every band it writes rules for must be a country."""
        for band in D.LOCALIZED_BANDS:
            self.assertNotEqual(band, "high", "the base price needs no localized rule")
            self.assertIn(band, D.PRICE_BANDS)


class TestCheckoutDeduplication(unittest.TestCase):
    """Double-click Upgrade, or two tabs open on Pricing: both fire create_checkout()
    within the same second. Without a guard, that's two live Dodo checkout sessions,
    and if a customer completes both, two live subscriptions and two charges. Mocks
    Dodo's HTTP call - this must never hit the live test API."""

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




class TestAnnualPricesComeFromDodo(unittest.TestCase):
    """The owner re-prices annual products in Dodo; the page and the charge must follow."""

    def setUp(self):
        self.saved = dict(D._LIVE)

    def tearDown(self):
        D._LIVE.clear(); D._LIVE.update(self.saved)

    def test_the_page_shows_dodo_s_price_and_the_real_saving(self):
        D._LIVE.update(prices={("pro", "annual"): {"base": ("USD", 15000), "cc": {"IN": ("INR", 149900)}},
                               ("ultimate", "annual"): {"base": ("USD", 60000), "cc": {}}})
        self.assertEqual(D.gross_paise("pro", "annual"), 149900)              # ₹1,499
        self.assertEqual(D.interval_amount("high", "pro", "annual"), 15000)   # $150
        row = D._interval_row("in", "annual")
        self.assertEqual(row["prices"]["pro"]["total"], 1499)
        self.assertEqual(row["discount_pct"],
                         int(round(min(1 - 149900 / (D.PRICE_BANDS["in"]["pro"] * 12),
                                       1 - D.formula_amount("in", "ultimate", "annual")
                                       / (D.PRICE_BANDS["in"]["ultimate"] * 12)) * 100)))

    def test_a_rule_in_another_currency_is_not_shown(self):
        D._LIVE.update(prices={("pro", "annual"): {"base": ("USD", 15000), "cc": {"IN": ("USD", 1800)}}})
        self.assertEqual(D.gross_paise("pro", "annual"), D.formula_amount("in", "pro", "annual"))

    def test_a_currency_wide_rule_and_a_legacy_band_resolve(self):
        D._LIVE.update(prices={("pro", "annual"): {"base": ("USD", 15000), "cc": {},
                                                   "cur": {"INR": 139900}}})
        self.assertEqual(D.live_amount("in", "pro", "annual"), 139900)
        self.assertEqual(D.live_amount("low", "pro", "annual"), 139900)   # stored before per-country bands

    def test_a_country_rule_beats_a_currency_rule(self):
        D._LIVE.update(prices={("pro", "annual"): {"base": ("USD", 15000), "cc": {"IN": ("INR", 149900)},
                                                   "cur": {"INR": 139900}}})
        self.assertEqual(D.live_amount("in", "pro", "annual"), 149900)

    def test_monthly_is_never_read_from_dodo(self):
        self.assertIsNone(D.live_amount("in", "pro", "monthly"))

    def test_sync_never_writes_annual_prices(self):
        src = open(D.__file__, encoding="utf-8").read()
        self.assertIn("if interval in DODO_PRICED_INTERVALS:", src)
        self.assertIn('DODO_PRICED_INTERVALS = ("annual",)', src)


if __name__ == "__main__":
    unittest.main()

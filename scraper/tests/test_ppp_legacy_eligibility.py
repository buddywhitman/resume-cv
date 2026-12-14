import unittest
import dodo_payments


class PppEligibilityTests(unittest.TestCase):
    def test_per_country_bands_are_discounted(self):
        # Bands are per country ("in"), not the legacy "low"; the old check never matched.
        band = dodo_payments.resolve_price_band("IN")
        self.assertEqual(band, "in")
        self.assertNotEqual(dodo_payments.PRICE_BANDS[band]["tier"], "high")

    def test_unknown_country_is_base_price(self):
        band = dodo_payments.resolve_price_band("US")
        self.assertEqual(dodo_payments.PRICE_BANDS[band]["tier"], "high")

    def test_dashboard_uses_tier_not_legacy_band_name(self):
        src = open("dashboard.py", encoding="utf-8").read()
        self.assertNotIn('"eligible_for_ppp": band == "low"', src)


if __name__ == "__main__":
    unittest.main()

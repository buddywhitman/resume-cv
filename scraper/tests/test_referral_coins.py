import unittest
import referral_coins as rc
import dodo_payments


class TestCoinDiscount(unittest.TestCase):
    def test_cap_is_25_percent(self):
        p = rc.plan(10_000, 190_000, 2)
        self.assertEqual(p["bp"], 2500)
        self.assertEqual(p["coins"], 475)

    def test_small_balance_is_proportional_and_never_overspends(self):
        p = rc.plan(99, 190_000, 2)
        self.assertEqual(p["coins"], 99)
        self.assertLessEqual(p["bp"], 2500)
        self.assertLessEqual(p["bp"] * 190_000 / 10_000, 99 * 100 + 1)

    def test_nothing_to_spend(self):
        self.assertEqual(rc.plan(0, 1900), {"bp": 0, "coins": 0})
        self.assertEqual(rc.plan(5, 0), {"bp": 0, "coins": 0})

    def test_zero_decimal_currency(self):
        p = rc.plan(1000, 2000, 0)
        self.assertEqual(p["bp"], 2500)
        self.assertEqual(p["coins"], 500)

    def test_codes_are_single_use_shaped(self):
        a, b = rc.new_code(), rc.new_code()
        self.assertTrue(rc.is_code(a))
        self.assertNotEqual(a, b)
        self.assertFalse(rc.is_code("SAVE20"))

    def test_checkout_carries_the_code_and_webhook_reads_it(self):
        ident = dodo_payments.event_identity({"type": "subscription.active",
                                              "data": {"metadata": {"clerk_id": "u", "coin_redemption": "COIN-ABCDEF0123"}}})
        self.assertEqual(ident["coin_redemption"], "COIN-ABCDEF0123")


if __name__ == "__main__":
    unittest.main()

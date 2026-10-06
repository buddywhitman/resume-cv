"""Payout details: what a referrer may give us, and what the API may show back. Pure functions."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import referral_payouts as rp  # noqa: E402


class IndiaUpi(unittest.TestCase):
    def test_valid_upi_is_stored_lowercase_in_inr(self):
        rec, err = rp.validate({"country": "in", "upi_id": "Pulkit.Talks@OKHDFCBANK", "account_holder": "Pulkit"})
        self.assertIsNone(err)
        self.assertEqual((rec["method"], rec["currency"], rec["upi_id"]), ("upi", "INR", "pulkit.talks@okhdfcbank"))

    def test_bad_upi_is_refused_with_a_message(self):
        for bad in ("no-at-sign", "a@", "@bank", "x y@bank"):
            with self.subTest(upi=bad):
                rec, err = rp.validate({"country": "IN", "upi_id": bad})
                self.assertIsNone(rec)
                self.assertIn("UPI", err)


class International(unittest.TestCase):
    def test_paypal_needs_a_real_email_and_pays_in_usd(self):
        rec, err = rp.validate({"country": "DE", "method": "paypal", "paypal_email": "a@b.co"})
        self.assertIsNone(err)
        self.assertEqual((rec["method"], rec["currency"]), ("paypal", "USD"))
        self.assertIsNotNone(rp.validate({"country": "DE", "method": "paypal", "paypal_email": "nope"})[1])

    def test_bank_with_iban_is_accepted(self):
        rec, err = rp.validate({"country": "NL", "method": "bank", "account_holder": "Pulkit",
                                "bank_name": "ING", "iban": "NL91 ABNA 0417 1643 00"})
        self.assertIsNone(err)
        self.assertEqual(rec["iban"], "NL91ABNA0417164300")

    def test_bank_with_swift_and_account_is_accepted(self):
        rec, err = rp.validate({"country": "US", "method": "bank", "account_holder": "Pulkit",
                                "bank_name": "Chase", "swift_bic": "chasusny", "account_number": "12345678"})
        self.assertIsNone(err)
        self.assertEqual(rec["swift_bic"], "CHASUSNY")

    def test_bank_needs_holder_bank_and_an_identifier(self):
        base = {"country": "US", "method": "bank", "account_holder": "P", "bank_name": "B"}
        self.assertIn("IBAN", rp.validate(dict(base))[1])
        self.assertIsNotNone(rp.validate({"country": "US", "method": "bank", "bank_name": "B", "swift_bic": "CHASUSNY"})[1])
        self.assertIsNotNone(rp.validate({**base, "account_holder": ""})[1])
        self.assertIsNotNone(rp.validate({**base, "bank_name": ""})[1])

    def test_bad_swift_and_iban_are_refused(self):
        self.assertIn("SWIFT", rp.validate({"country": "US", "method": "bank", "account_holder": "P",
                                            "bank_name": "B", "swift_bic": "XYZ"})[1])
        self.assertIn("IBAN", rp.validate({"country": "NL", "method": "bank", "account_holder": "P",
                                           "bank_name": "B", "iban": "NOTANIBAN"})[1])

    def test_unknown_method_and_bad_country_are_refused(self):
        self.assertIsNotNone(rp.validate({"country": "DE", "method": "crypto"})[1])
        self.assertIsNotNone(rp.validate({"country": "Germany", "method": "paypal"})[1])


class MaskingAndReward(unittest.TestCase):
    def test_account_numbers_come_back_masked(self):
        m = rp.mask({"account_number": "12345678", "iban": "NL91ABNA0417164300", "upi_id": "a@b", "country": "US"})
        self.assertEqual(m["account_number"], "••••5678")
        self.assertTrue(m["iban"].endswith("4300"))
        self.assertNotIn("12345678", str(m))

    def test_reward_is_inr_99_in_india_and_usd_1_elsewhere(self):
        self.assertEqual(rp.reward_for("IN"), ("INR", 9900))
        self.assertEqual(rp.reward_for("us"), ("USD", 100))
        self.assertIn("INR 99", rp.REWARD_NOTE)
        self.assertIn("USD 1", rp.REWARD_NOTE)

    def test_amount_text_reads_back_the_stored_reward(self):
        self.assertEqual(rp.amount_text("INR", 9900), "INR 99")
        self.assertEqual(rp.amount_text("USD", 100), "USD 1")
        self.assertEqual(rp.amount_text(None, None), "USD 1")


if __name__ == "__main__":
    unittest.main()

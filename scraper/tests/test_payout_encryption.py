import os
import unittest

from cryptography.fernet import Fernet

import referral_payouts


class PayoutEncryptionTests(unittest.TestCase):
    def setUp(self):
        self._old = os.environ.get("SECRETS_ENC_KEY")
        os.environ["SECRETS_ENC_KEY"] = Fernet.generate_key().decode()

    def tearDown(self):
        if self._old is None:
            os.environ.pop("SECRETS_ENC_KEY", None)
        else:
            os.environ["SECRETS_ENC_KEY"] = self._old

    REC = {"country": "US", "method": "bank", "currency": "USD", "iban": "GB82WEST12345698765432",
           "account_number": "12345678", "account_holder": "A Person", "upi_id": None}

    def test_sensitive_fields_are_sealed_and_roundtrip(self):
        sealed = referral_payouts.seal_record(self.REC)
        self.assertTrue(sealed["iban"].startswith("enc1:"))
        self.assertTrue(sealed["account_number"].startswith("enc1:"))
        self.assertEqual(sealed["country"], "US")
        self.assertEqual(referral_payouts.unseal_record(sealed)["iban"], self.REC["iban"])

    def test_no_key_refuses_to_store(self):
        os.environ.pop("SECRETS_ENC_KEY")
        with self.assertRaises(RuntimeError):
            referral_payouts.seal_record(self.REC)

    def test_legacy_plaintext_passes_through(self):
        self.assertEqual(referral_payouts.unseal_record(self.REC)["iban"], self.REC["iban"])

    def test_export_masks_account_numbers(self):
        out = referral_payouts.mask(referral_payouts.unseal_record(referral_payouts.seal_record(self.REC)))
        self.assertTrue(out["account_number"].endswith("5678"))
        self.assertNotIn("1234", out["account_number"][:-4])


if __name__ == "__main__":
    unittest.main()

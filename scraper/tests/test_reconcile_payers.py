import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts", "audits"))
import reconcile_payers as rp  # noqa: E402


class ReconcilePayersTests(unittest.TestCase):
    ROWS = [("u1", "a@x.com", "pro", "sub_1"),
            ("u2", "b@x.com", "ultimate", None),            # comp
            ("u3", "me@guaqai.me", "pro", "sub_3"),         # internal domain
            ("dev_admin", "", "ultimate", None),
            ("u5", "c@x.com", "free", None)]                 # not paid

    def test_classify_and_one_payer_number(self):
        people = rp.classify(self.ROWS, internal_emails=set(), internal_domains={"guaqai.me"})
        self.assertEqual([p["clerk_id"] for p in people], ["u1", "u2", "u3", "dev_admin"])
        by = {p["clerk_id"]: p for p in people}
        self.assertEqual(by["u2"]["plan_source"], "comp")
        self.assertTrue(by["u3"]["is_internal"] and by["dev_admin"]["is_internal"])
        s = rp.summary(people)
        self.assertEqual((s["paid_accounts"], s["self_serve"], s["comp"], s["internal"]), (4, 2, 2, 2))
        self.assertEqual(s["external_self_serve"], 1)
        self.assertEqual(s["by_tier"], {"pro": 1})


if __name__ == "__main__":
    unittest.main()

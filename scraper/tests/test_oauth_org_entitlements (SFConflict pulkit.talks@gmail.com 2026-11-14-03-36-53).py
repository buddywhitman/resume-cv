import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import api_keys
import oauth_flow


class TestOAuthConnectionSeesTheOrgSeat(unittest.TestCase):
    """An org seat holder on the Claude/ChatGPT connector got personal entitlements, so
    market_signal answered 403 for the people it exists for."""

    def setUp(self):
        self._o = (oauth_flow.validate_oauth_token, api_keys.entitlements_for,
                   api_keys._charge, api_keys._seat_org_key)
        oauth_flow.validate_oauth_token = lambda k: {"clerk_id": "user_pulkit", "scope": "read:jobs account"}
        api_keys._charge = lambda conn, kh, cid, ent: (1, None)
        self.seen = []

        def ent(conn, clerk_id="", org_key=""):
            self.seen.append(org_key)
            if org_key:
                return {"tier": "team", "scope": "organization", "api_calls_per_day": None, "signals": True}
            return {"tier": "free", "scope": "user", "api_calls_per_day": 50, "signals": False}
        api_keys.entitlements_for = ent

    def tearDown(self):
        (oauth_flow.validate_oauth_token, api_keys.entitlements_for,
         api_keys._charge, api_keys._seat_org_key) = self._o

    def test_seat_holder_gets_org_entitlements_on_oauth(self):
        api_keys._seat_org_key = lambda conn, cid: "org_abc"
        out = api_keys.verify(object(), "guaq_oauth_x")
        self.assertTrue(out["entitlements"]["signals"])
        self.assertEqual(out["org_key"], "org_abc")
        self.assertEqual(self.seen, ["org_abc"])

    def test_person_without_a_seat_stays_personal(self):
        api_keys._seat_org_key = lambda conn, cid: ""
        out = api_keys.verify(object(), "guaq_oauth_x")
        self.assertFalse(out["entitlements"]["signals"])
        self.assertIsNone(out["org_key"])


if __name__ == "__main__":
    unittest.main()

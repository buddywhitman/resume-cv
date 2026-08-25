"""Tests for the composite abuse-risk scorer.

The properties worth pinning down are the ones that make the difference between this and
the binary rule it replaced: that a single signal can't ban anyone, that ordinary users
score clean, and that the device id survives a browser update.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import risk_engine as R


def ctx(**kw):
    return R.RiskContext(**kw)


CHROME_122 = {
    "platform": "Win32", "gpu_renderer": "ANGLE (NVIDIA GeForce RTX 3060)",
    "cpu_cores": 16, "device_memory": 8, "screen_width": 2560,
    "screen_height": 1440, "color_depth": 24,
    "user_agent": "Mozilla/5.0 ... Chrome/122.0.0.0", "timezone": "Asia/Kolkata",
    "language": "en-IN", "canvas_hash": "-1893821",
}


class TestFingerprint(unittest.TestCase):
    def test_browser_update_keeps_the_same_device(self):
        """The bug in the old fingerprint: a Chrome auto-update burned a device slot."""
        after = dict(CHROME_122, user_agent="Mozilla/5.0 ... Chrome/123.0.0.0")
        self.assertEqual(R.stable_device_id(CHROME_122), R.stable_device_id(after))

    def test_different_hardware_is_a_different_device(self):
        other = dict(CHROME_122, gpu_renderer="Apple M2", platform="MacIntel")
        self.assertNotEqual(R.stable_device_id(CHROME_122), R.stable_device_id(other))

    def test_empty_components_yield_no_id(self):
        self.assertEqual(R.stable_device_id({}), "")
        self.assertEqual(R.stable_device_id({"platform": "", "cpu_cores": ""}), "")

    def test_similarity_separates_update_from_stranger(self):
        a = R.volatile_signature(CHROME_122)
        updated = R.volatile_signature(dict(CHROME_122, user_agent="Chrome/123"))
        stranger = R.volatile_signature(dict(CHROME_122, user_agent="Chrome/123",
                                             timezone="America/New_York",
                                             language="pt-BR", canvas_hash="99"))
        self.assertGreater(R.device_similarity(a, updated), R.device_similarity(a, stranger))


class TestIP(unittest.TestCase):
    def test_datacenter_detected_from_asn_name(self):
        self.assertTrue(R.classify_ip("52.1.2.3", "Amazon Technologies Inc.")["datacenter"])
        self.assertTrue(R.classify_ip("52.1.2.3", "ec2-52-1-2-3.compute.amazonaws.com")["datacenter"])
        self.assertFalse(R.classify_ip("49.36.1.2", "Reliance Jio Infocomm Limited")["datacenter"])

    def test_subnet_key_groups_a_rotating_pool(self):
        self.assertEqual(R.ip_subnet_key("203.0.113.7"), R.ip_subnet_key("203.0.113.200"))
        self.assertNotEqual(R.ip_subnet_key("203.0.113.7"), R.ip_subnet_key("203.0.114.7"))
        self.assertEqual(R.ip_subnet_key("not-an-ip"), "")

    def test_timezone_conflict_only_on_clear_contradictions(self):
        self.assertTrue(R.timezone_country_conflict("US", "Asia/Kolkata"))
        self.assertFalse(R.timezone_country_conflict("IN", "Asia/Kolkata"))
        # A timezone we don't have a mapping for must not be reported as a conflict.
        self.assertFalse(R.timezone_country_conflict("KE", "Africa/Nairobi"))
        self.assertFalse(R.timezone_country_conflict("", "Asia/Kolkata"))


class TestScoring(unittest.TestCase):
    def test_ordinary_user_is_allowed(self):
        a = R.assess(ctx(ip="49.36.1.2", ip_country="IN", asn_org="Reliance Jio",
                         timezone="Asia/Kolkata", email="student@nitk.edu.in",
                         account_age_days=40, requests_last_minute=8,
                         requests_last_hour=90, ui_events_last_hour=30))
        self.assertEqual(a.tier, R.ALLOW)
        self.assertEqual(a.reasons, [])

    def test_no_single_signal_can_block(self):
        """The property that keeps a travelling user or an office NAT out of the ban list."""
        for key, weight in R.W.items():
            self.assertLess(weight, 85, f"{key} alone would reach BLOCK")

    def test_vpn_alone_only_monitors(self):
        a = R.assess(ctx(ip="45.9.1.2", ip_country="US", asn_org="M247 Europe SRL",
                         account_age_days=200))
        self.assertEqual(a.tier, R.MONITOR)
        self.assertTrue(a.limits["export"])

    def test_scraper_profile_blocks(self):
        a = R.assess(ctx(ip="52.1.2.3", ip_country="US", asn_org="Amazon Technologies",
                         accounts_on_device=4, account_age_days=0.2,
                         requests_last_minute=400, requests_last_hour=9000,
                         ui_events_last_hour=0, sequential_id_access=True,
                         email="x@mailinator.com"))
        self.assertEqual(a.tier, R.BLOCK)
        self.assertEqual(a.limits["requests_per_min"], 0)

    def test_account_sharing_restricts_but_keeps_reading(self):
        """A shared login should lose export and bulk access, not lose the product."""
        a = R.assess(ctx(ip="49.36.1.2", ip_country="IN", accounts_on_device=6,
                         distinct_ips_24h=14, accounts_on_ip_subnet=9,
                         account_age_days=60))
        self.assertIn(a.tier, (R.VERIFY, R.RESTRICT))
        self.assertGreater(a.limits["requests_per_min"], 0)
        self.assertFalse(a.limits["export"])

    def test_tiers_are_monotonic_in_score(self):
        seen = [R._tier_for(s) for s in (0, 24, 25, 49, 50, 69, 70, 84, 85, 100)]
        self.assertEqual(seen, [R.ALLOW, R.ALLOW, R.MONITOR, R.MONITOR, R.VERIFY,
                                R.VERIFY, R.RESTRICT, R.RESTRICT, R.BLOCK, R.BLOCK])

    def test_reasons_are_explainable(self):
        a = R.assess(ctx(ip="52.1.2.3", asn_org="DigitalOcean", accounts_on_device=5))
        self.assertTrue(all(isinstance(d, str) and d for _, _, d in a.reasons))
        self.assertEqual(a.score, sum(p for _, p, _ in a.reasons))


class TestSignupGate(unittest.TestCase):
    def test_clean_signup_allowed(self):
        a = R.assess_signup(ctx(ip="49.36.1.2", ip_country="IN", timezone="Asia/Kolkata",
                                email="new@gmail.com", account_age_days=0,
                                device_components=CHROME_122), {})
        self.assertNotEqual(a.tier, R.BLOCK)

    def test_denylisted_device_blocks_signup(self):
        a = R.assess_signup(ctx(ip="49.36.1.2", ip_country="IN", email="new2@gmail.com",
                                device_components=CHROME_122), {"device": True})
        self.assertEqual(a.tier, R.BLOCK)

    def test_signup_blocks_below_the_request_threshold(self):
        """Signup is stricter than a request: 60, not 85 — there's no history to weigh."""
        self.assertLess(R.SIGNUP_BLOCK_SCORE, 85)


class TestIdentifierHashes(unittest.TestCase):
    def test_raw_values_never_appear(self):
        h = R.identifier_hashes(ctx(ip="203.0.113.7", email="abuse@example.com",
                                    device_components=CHROME_122), "card_tok_42")
        blob = "".join(h.values())
        for raw in ("abuse@example.com", "203.0.113.7", "card_tok_42"):
            self.assertNotIn(raw, blob)
        self.assertEqual(len(h["email"]), 64)

    def test_missing_inputs_hash_to_empty_not_to_a_shared_bucket(self):
        """An empty email must not produce an identifier every anonymous user matches."""
        h = R.identifier_hashes(ctx(ip=""))
        self.assertEqual(h["email"], "")
        self.assertEqual(h["ip_subnet"], "")
        self.assertEqual(h["payment"], "")


class TestBehaviourCounters(unittest.TestCase):
    def setUp(self):
        R._BEHAVIOUR.clear()

    def test_counts_accumulate_per_key(self):
        for _ in range(5):
            b = R.record_request("u1")
        self.assertEqual(b["requests_last_minute"], 5)
        self.assertEqual(R.record_request("u2")["requests_last_minute"], 1)

    def test_ui_events_tracked_separately(self):
        R.record_request("u1")
        b = R.record_request("u1", ui_event=True)
        self.assertEqual(b["ui_events_last_hour"], 1)
        self.assertEqual(b["requests_last_hour"], 2)

    def test_sequential_enumeration_detected(self):
        for i in range(12):
            b = R.record_request("scraper", record_id=1000 + i)
        self.assertTrue(b["sequential_id_access"])

    def test_random_browsing_is_not_enumeration(self):
        for i in [4, 91, 12, 700, 33, 8, 250, 61, 9, 410, 77, 3]:
            b = R.record_request("human", record_id=i)
        self.assertFalse(b["sequential_id_access"])

    def test_eviction_is_bounded(self):
        R._BEHAVIOUR.clear()
        for i in range(R._BEHAVIOUR_MAX_KEYS + 10):
            R.record_request(f"k{i}")
        self.assertLessEqual(len(R._BEHAVIOUR), R._BEHAVIOUR_MAX_KEYS)


if __name__ == "__main__":
    unittest.main(verbosity=2)

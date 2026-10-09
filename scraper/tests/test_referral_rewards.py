"""Referral coin accrual: the referrer earns coins, denominated as the INR-200-equivalent
value in their own price band's currency, and ONLY on the referred person's first-ever
paying conversion - not on signup, not on a renewal, not on a later plan change.

Covers the bug this replaces: dashboard.py used to grant the referrer +500 coins
unconditionally on the referred person's SIGNUP (wrong trigger, wrong amount). The fix
moves the grant into apply_dodo_event() (the Dodo webhook handler), gated on a genuine
free/no-plan -> paid transition, and makes it idempotent via a UNIQUE constraint on
referral_rewards.referred_user_id rather than a read-then-write coins check (which races
under a redelivered webhook).

Uses the real Postgres the other DB-touching fast tests use (DATABASE_URL) - this is
money-adjacent branching logic, worth testing against real INSERT/UNIQUE behavior rather
than a mocked cursor that could quietly drift from the real schema.
"""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import dashboard as D
import dodo_payments

ROOT = Path(__file__).parent.parent
DASH_SRC = (ROOT / "dashboard.py").read_text(encoding="utf-8")
TPL_SRC = (ROOT / "dashboard_template.html").read_text(encoding="utf-8")


def _mk_user(cur, clerk_id, email, referral_code=None, referred_by_code=None, price_band=None):
    cur.execute(
        "INSERT INTO users (clerk_id, email, name, referral_code, referred_by_code, price_band) "
        "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id;",
        (clerk_id, email, "Test", referral_code, referred_by_code, price_band))
    return cur.fetchone()[0]


@unittest.skipUnless(D.db_pool, "no DATABASE_URL - skip DB-backed referral tests")
class TestReferralRewardAmount(unittest.TestCase):
    """Pure math: PRICE_BANDS' own low/high ratio for 'pro', not a hand-maintained FX
    table, is what converts the fixed ₹200 reference."""

    def test_india_is_inr_99_flat(self):
        r = D.referral_reward_amount("in")
        self.assertEqual(r["currency"], "INR")
        self.assertEqual(r["amount_minor"], 9900)

    def test_everyone_else_is_usd_1_flat(self):
        r = D.referral_reward_amount("high")
        self.assertEqual(r["currency"], "USD")
        self.assertEqual(r["amount_minor"], 100)

    def test_a_referrer_outside_india_is_paid_in_usd_not_by_ratio(self):
        self.assertEqual(D.referral_reward_amount("gb")["amount_minor"], 100)

    def test_unknown_band_defaults_to_high_not_a_crash(self):
        r = D.referral_reward_amount("nonsense")
        self.assertEqual(r["band"], "high")


@unittest.skipUnless(D.db_pool, "no DATABASE_URL - skip DB-backed referral tests")
class TestGrantReferralReward(unittest.TestCase):
    def setUp(self):
        self.conn = D.db_pool.getconn()
        self.conn.autocommit = False

    def tearDown(self):
        self.conn.rollback()  # every fixture row created in a test vanishes with it
        D.db_pool.putconn(self.conn)

    def test_signup_only_grants_nothing(self):
        """No call into grant_referral_reward == no reward. This is really documentation
        of the trigger point: onboarding/signup must never call this function."""
        with self.conn.cursor() as cur:
            referrer = _mk_user(cur, "t_ref_a", "a@x.test", referral_code="ref_a")
            referred = _mk_user(cur, "t_ref_b", "b@x.test", referred_by_code="ref_a")
            cur.execute("SELECT coins FROM users WHERE id = %s;", (referrer,))
            self.assertEqual(cur.fetchone()[0], 0)
            cur.execute("SELECT COUNT(*) FROM referral_rewards WHERE referred_user_id = %s;",
                        (referred,))
            self.assertEqual(cur.fetchone()[0], 0)

    def test_first_paying_conversion_grants_once_correctly_converted(self):
        with self.conn.cursor() as cur:
            referrer = _mk_user(cur, "t_ref_c", "c@x.test", referral_code="ref_c",
                                 price_band="in")
            referred = _mk_user(cur, "t_ref_d", "d@x.test", referred_by_code="ref_c")
            reward = D.grant_referral_reward(cur, referred)
            self.assertIsNotNone(reward)
            self.assertEqual(reward["referrer_user_id"], referrer)
            self.assertEqual(reward["currency"], "INR")
            self.assertEqual(reward["amount_minor"], 9900)  # India: flat INR 99
            self.assertEqual(reward["coins"], 99)
            cur.execute("SELECT coins FROM users WHERE id = %s;", (referrer,))
            self.assertEqual(cur.fetchone()[0], 99)

    def test_renewal_or_later_plan_change_grants_nothing_more(self):
        """grant_referral_reward called a second time for the same referred user (as the
        webhook handler would skip calling on a renewal, but this proves the ledger
        itself also refuses a second grant even if the caller's guard were bypassed)."""
        with self.conn.cursor() as cur:
            _mk_user(cur, "t_ref_e", "e@x.test", referral_code="ref_e", price_band="high")
            referred = _mk_user(cur, "t_ref_f", "f@x.test", referred_by_code="ref_e")
            first = D.grant_referral_reward(cur, referred)
            self.assertIsNotNone(first)
            second = D.grant_referral_reward(cur, referred)
            self.assertIsNone(second)
            cur.execute("SELECT coins FROM users WHERE clerk_id = 't_ref_e';")
            self.assertEqual(cur.fetchone()[0], first["coins"])  # unchanged by the 2nd call

    def test_duplicate_webhook_redelivery_still_only_one_grant(self):
        """Same as the renewal case mechanically, but this is the scenario named in the
        brief: Dodo redelivers the same conversion event."""
        with self.conn.cursor() as cur:
            _mk_user(cur, "t_ref_g", "g@x.test", referral_code="ref_g")
            referred = _mk_user(cur, "t_ref_h", "h@x.test", referred_by_code="ref_g")
            r1 = D.grant_referral_reward(cur, referred)
            r2 = D.grant_referral_reward(cur, referred)
            r3 = D.grant_referral_reward(cur, referred)
            self.assertIsNotNone(r1)
            self.assertIsNone(r2)
            self.assertIsNone(r3)
            cur.execute("SELECT COUNT(*) FROM referral_rewards WHERE referred_user_id = %s;",
                        (referred,))
            self.assertEqual(cur.fetchone()[0], 1)

    def test_self_referral_is_blocked(self):
        """A user whose own referral_code equals their own referred_by_code (or who
        otherwise resolves the code back to themselves) gets nothing."""
        with self.conn.cursor() as cur:
            uid = _mk_user(cur, "t_ref_i", "i@x.test", referral_code="ref_i",
                            referred_by_code="ref_i")
            reward = D.grant_referral_reward(cur, uid)
            self.assertIsNone(reward)
            cur.execute("SELECT coins FROM users WHERE id = %s;", (uid,))
            self.assertEqual(cur.fetchone()[0], 0)

    def test_no_referrer_on_record_grants_nothing(self):
        with self.conn.cursor() as cur:
            uid = _mk_user(cur, "t_ref_j", "j@x.test")
            reward = D.grant_referral_reward(cur, uid)
            self.assertIsNone(reward)


@unittest.skipUnless(D.db_pool, "no DATABASE_URL - skip DB-backed referral tests")
class TestAdminDeleteDecrementsBalance(unittest.TestCase):
    """The admin CRUD path: exercised at the SQL level the manage-referral route uses,
    since that route needs a live HTTP server (out of scope for the fast/no-server list).
    """

    def setUp(self):
        self.conn = D.db_pool.getconn()

    def tearDown(self):
        self.conn.rollback()
        D.db_pool.putconn(self.conn)

    def test_delete_decrements_referrer_coins_by_the_grant(self):
        with self.conn.cursor() as cur:
            referrer = _mk_user(cur, "t_ref_k", "k@x.test", referral_code="ref_k")
            referred = _mk_user(cur, "t_ref_l", "l@x.test", referred_by_code="ref_k")
            reward = D.grant_referral_reward(cur, referred)
            cur.execute("SELECT id, coins_granted FROM referral_rewards WHERE referred_user_id = %s;",
                        (referred,))
            reward_id, coins_granted = cur.fetchone()
            self.assertEqual(coins_granted, reward["coins"])

            # Mirrors the delete branch of /api/admin/manage-referral.
            cur.execute("SELECT referrer_user_id, coins_granted FROM referral_rewards WHERE id = %s;",
                        (reward_id,))
            r_id, old_coins = cur.fetchone()
            cur.execute("UPDATE users SET coins = coins - %s WHERE id = %s;", (old_coins, r_id))
            cur.execute("DELETE FROM referral_rewards WHERE id = %s;", (reward_id,))

            cur.execute("SELECT coins FROM users WHERE id = %s;", (referrer,))
            self.assertEqual(cur.fetchone()[0], 0)
            cur.execute("SELECT COUNT(*) FROM referral_rewards WHERE id = %s;", (reward_id,))
            self.assertEqual(cur.fetchone()[0], 0)


class TestWebhookHookPoint(unittest.TestCase):
    """Source assertions: the grant must be wired into apply_dodo_event's free/no-plan ->
    paid transition, not into onboarding/signup."""

    def test_signup_no_longer_grants_coins_directly(self):
        self.assertNotIn("coins + 500", DASH_SRC)

    def test_referral_grant_is_hooked_into_the_dodo_webhook_not_signup(self):
        # Lives inside apply_dodo_event's own transaction (not a second, separate
        # read-modify-write in the request handler) so a rollback on a failed plan
        # write can't leave a reward granted for a plan change that never happened.
        i = DASH_SRC.index("def apply_dodo_event")
        block = DASH_SRC[i:i + 4500]
        self.assertIn("grant_referral_reward(cur, user_id)", block)
        self.assertIn('_TIER_RANK.get(tier, 0) > _TIER_RANK.get(old_tier, 0)', block)
        self.assertIn('tier in ("pro", "ultimate")', block)

    def test_referral_rewards_table_has_the_uniqueness_guard(self):
        i = DASH_SRC.index("CREATE TABLE IF NOT EXISTS referral_rewards")
        block = DASH_SRC[i:i + 800]
        self.assertIn("referred_user_id INT NOT NULL UNIQUE", block)

    def test_price_band_column_migration_exists(self):
        self.assertIn("ALTER TABLE users ADD COLUMN IF NOT EXISTS price_band TEXT;", DASH_SRC)


class TestFrontendCopyIsNoLongerBackwards(unittest.TestCase):
    """The brief's other bug: copy claiming the referred FRIEND gets the coins."""

    def test_onboarding_referral_step_does_not_promise_the_new_user_coins(self):
        self.assertNotIn("500 Coin bonus", TPL_SRC)

    def test_referrals_screen_does_not_claim_a_percentage_cut(self):
        self.assertNotIn("50% of everything they pay", TPL_SRC)
        self.assertNotIn("Half of everything they pay lands with you", TPL_SRC)


class TestAdminReferralsRouteExists(unittest.TestCase):
    def test_get_route_exists(self):
        self.assertIn('elif path == "/api/admin/referrals":', DASH_SRC)

    def test_manage_route_supports_update_and_delete(self):
        i = DASH_SRC.index('elif path == "/api/admin/manage-referral":')
        block = DASH_SRC[i:i + 2200]
        self.assertIn('action not in ("update", "delete")', block)
        self.assertIn("coins = coins - %s", block)  # delete decrements the referrer


if __name__ == "__main__":
    unittest.main()

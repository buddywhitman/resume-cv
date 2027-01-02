"""Design brief P0 trust fixes T3 (board shown as source), T5 (card vs detail category), T8 (two "referrals")."""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TPL = (ROOT / "dashboard_template.html").read_text()
DASH = (ROOT / "dashboard.py").read_text()


class TestBoardIsNeverTheEmployer(unittest.TestCase):
    def test_card_payload_carries_the_flag_and_drops_the_board_logo(self):
        self.assertIn('"is_aggregator, last_seen_at, citizenship_req, shifts").split(", ")', DASH)
        self.assertIn('"logo_domain": ("" if is_aggregator else guess_logo_domain(', DASH)
        self.assertIn('"via_board": bool(is_aggregator)', DASH)

    def test_board_rows_get_no_verified_tick(self):
        i = TPL.index("function verifiedLine(j){")
        body = TPL[i:i + 900]
        self.assertLess(body.index("if (j.via_board)"), body.index('class="tick"'))

    def test_every_language_explains_the_board(self):
        self.assertEqual(TPL.count("via_board: "), 16)

    def test_platform_boards_are_flagged_by_host(self):
        from scraper import is_aggregator_url as f
        self.assertTrue(f("https://www.arbeitnow.com/jobs/design-intern-123"))
        self.assertTrue(f("https://remotive.com/remote-jobs/x/y-1"))
        self.assertFalse(f("https://careers.arbeitnowfoo.example.com/x"))


class TestOneCategory(unittest.TestCase):
    def test_card_and_detail_read_the_same_helper(self):
        self.assertIn("esc(primaryCategory(j))", TPL)
        self.assertIn('factRow("Category", primaryCategory(j)', TPL)
        self.assertNotIn("'<span class=\"fact\">' + esc(j.field) + '</span>'", TPL)


class TestTwoReferralProducts(unittest.TestCase):
    def test_friend_invites_are_not_called_referrals(self):
        # Invite friends is an icon in the avatar menu (not in the header row, not a Profile
        # card), labelled "Invite friends" - never "Referrals".
        self.assertIn('id="referBtn" data-go="refer" aria-label="Invite friends"', TPL)
        self.assertNotRegex(TPL, r'referrals: "Referrals"')

    def test_paid_contact_finder_says_so_before_the_click(self):
        self.assertRegex(TPL, r'Find referral contacts\' \+\s*\(state\.planTier === "ultimate" \? \'\' : \' <span class="plan-badge"')


if __name__ == "__main__":
    unittest.main()

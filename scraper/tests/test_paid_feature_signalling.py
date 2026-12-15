"""Two paid features that testers reported as broken, and neither actually was.

Both failed the same way: the server answered correctly and the client turned that answer
into a message that sent the user to debug the wrong thing.

  * Referral contacts answer 402 + `upgrade_required` below Ultimate. That response has
    no `referral_data`, so the UI fell through to "No referral contacts found for this
    role" - untrue, unactionable, and shown for the exact capability the upgrade sheet is
    selling on the same screen.
  * The Telegram test reported success when the server had no bot token, because the
    no-token path returned True. Nothing was sent, the user was told it had been, and the
    advice on failure pointed at their chat ID, which was fine.

The rule both violate: a refusal must never be presented as an absence, and a no-op must
never be presented as a success.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as fh:
        return fh.read()


class TestTelegramTestSend(unittest.TestCase):
    def test_no_token_returns_none_not_true(self):
        """The whole bug in one assertion. True here means the UI says "sent"."""
        import asyncio
        import telegram_bot
        original = telegram_bot.SYSTEM_TELEGRAM_BOT_TOKEN
        telegram_bot.SYSTEM_TELEGRAM_BOT_TOKEN = ""
        try:
            got = asyncio.run(telegram_bot.send_user_test_notification("12345"))
        finally:
            telegram_bot.SYSTEM_TELEGRAM_BOT_TOKEN = original
        self.assertIsNone(got, "no token must report 'not configured', never success")

    def test_the_mock_success_branch_is_gone(self):
        """The branch, not the word - the docstring still names MOCK_TOKEN to explain
        what was removed and why, which is worth keeping."""
        src = read("telegram_bot.py")
        self.assertNotIn('token = "MOCK_TOKEN"', src)
        self.assertNotIn('if token == "MOCK_TOKEN":', src)

    def test_endpoint_distinguishes_three_outcomes(self):
        src = read("dashboard.py")
        for state in ('"not_configured"', '"sent"', '"failed"'):
            self.assertIn(state, src)
        self.assertIn('"delivery": delivery', src)

    def test_client_does_not_blame_the_chat_id_when_unconfigured(self):
        tpl = read("dashboard_template.html")
        i = tpl.index('d.delivery === "not_configured"')
        branch = tpl[i:i + 400]
        self.assertIn("Nothing wrong with your chat ID", branch)

    def test_token_reaches_the_container(self):
        """The reason it had never worked anywhere. compose's environment block is an
        allowlist: a variable not named there never reaches the process."""
        self.assertIn("TELEGRAM_BOT_TOKEN=${TELEGRAM_BOT_TOKEN:-}",
                      read("deployment/docker-compose.yml"))
        self.assertIn("TELEGRAM_BOT_TOKEN", read("env.example"))


class TestReferralPaywall(unittest.TestCase):
    def test_upgrade_required_is_handled_before_the_empty_case(self):
        """Order matters: `upgrade_required` carries no referral_data, so if the empty
        check runs first the paywall is reported as "none found" forever."""
        tpl = read("dashboard_template.html")
        i_upgrade = tpl.index("d.upgrade_required")
        i_empty = tpl.index("No referral contacts found for this role")
        self.assertLess(i_upgrade, i_empty)

    def test_the_paywall_offers_a_way_forward(self):
        tpl = read("dashboard_template.html")
        i = tpl.index("d.upgrade_required")
        self.assertIn("referralUpsell(box2)", tpl[i:i + 200])
        j = tpl.index("function referralUpsell(box)")
        upsell = tpl[j:j + 600]
        self.assertIn("Ultimate feature", upsell)
        # Attributed to this surface, not to the generic feed gate.
        self.assertIn('data-pay="referral_contacts"', upsell)

    def test_below_ultimate_the_request_is_not_made(self):
        """BL-12: below Ultimate the answer is always 402, so the click goes straight to
        the plans; only an Ultimate (or since-upgraded) session asks the server."""
        tpl = read("dashboard_template.html")
        i = tpl.index("function renderReferralContacts(jobId)")
        body = tpl[i:tpl.index("/referral-contacts", i)]
        self.assertIn('state.planTier !== "ultimate"', body)
        self.assertIn('openPaywall("referral_contacts")', body)

    def test_endpoint_still_gates_the_feature(self):
        """The fix is to the message, not to the gate - this endpoint once checked
        nothing at all and gave the paid feature to anyone who found the URL."""
        src = read("dashboard.py")
        self.assertIn('"upgrade_required": "ultimate"', src)
        self.assertIn('"referrals")', src)


if __name__ == "__main__":
    unittest.main()

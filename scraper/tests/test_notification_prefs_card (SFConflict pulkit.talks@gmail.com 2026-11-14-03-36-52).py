"""The profile's notification-preferences card: all three channels and both categories are
wired, the matrix excludes account/security notices by design, and a save failure reverts the
checkbox rather than lying about the new state. Source-level, like test_google_one_tap.py."""
import pathlib
import unittest

TPL = (pathlib.Path(__file__).resolve().parent.parent / "dashboard_template.html").read_text(encoding="utf-8")


class NotificationPrefsCard(unittest.TestCase):
    def test_card_markup_and_loader_exist(self):
        self.assertIn('id="notifPrefsCard"', TPL)
        self.assertIn("function loadNotificationPrefs(){", TPL)
        self.assertIn("function renderNotifPrefsCard(){", TPL)

    def test_all_three_channels_and_both_categories_are_offered(self):
        self.assertIn('NOTIF_CHANNELS = [["email", "Email"], ["telegram", "Telegram"], ["in_app", "In-app"]]', TPL)
        self.assertIn('NOTIF_CATEGORIES = [["digest", "Job digest"], ["campaign", "Product updates"], ["role_alerts", "New-role alerts"], ["intel_alerts", "Hiring surge alerts"]]', TPL)

    def test_account_and_security_notices_are_explicitly_not_in_the_matrix(self):
        start = TPL.index("function renderNotifPrefsCard(){")
        end = TPL.index("function saveNotifPref(")
        self.assertIn("Account, billing, sign-in and security", TPL[start:end])

    def test_loaded_on_sign_in_alongside_the_payout_card(self):
        self.assertIn("loadPayout();\n            loadNotificationPrefs();", TPL)

    def test_a_failed_save_reverts_the_checkbox_rather_than_silently_lying(self):
        start = TPL.index("function saveNotifPref(")
        end = TPL.index("function payoutSummary(")
        block = TPL[start:end]
        self.assertIn("if (el) el.checked = !enabled;", block)

    def test_telegram_row_hints_when_telegram_is_not_connected(self):
        self.assertIn('!state.telegramConnected', TPL)
        self.assertIn("Connect Telegram below to use this", TPL)


if __name__ == "__main__":
    unittest.main()

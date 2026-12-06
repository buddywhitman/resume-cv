"""Telegram bot commands: /start, /status, /alerts, /digest, /unsubscribe."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import telegram_bot as tb  # noqa: E402


def cur_for(account):
    cur = mock.MagicMock()
    cur.fetchone.return_value = account
    return cur


class Commands(unittest.TestCase):
    def test_start_on_an_unknown_chat_gives_its_chat_id(self):
        reply = tb.handle_command(cur_for(None), 4242, "/start")
        self.assertIn("<code>4242</code>", reply)
        self.assertIn("Turn on alerts", reply)

    def test_unsubscribe_turns_the_telegram_card_off(self):
        cur = cur_for(("user_a", "pro", True))
        reply = tb.handle_command(cur, 4242, "/unsubscribe")
        self.assertIn("Turn on alerts", reply)
        sqls = [c.args[0] for c in cur.execute.call_args_list]
        self.assertTrue(any("SET telegram_enabled = FALSE" in q for q in sqls))

    def test_alerts_and_digest_switch_their_own_category(self):
        with mock.patch("notification_prefs.set_enabled") as set_en:
            tb.handle_command(cur_for(("user_a", "pro", True)), 1, "/alerts off")
            set_en.assert_called_with(mock.ANY, "user_a", "telegram", "role_alerts", False)
            tb.handle_command(cur_for(("user_a", "pro", True)), 1, "/digest@employed_guaq_ai_bot on")
            set_en.assert_called_with(mock.ANY, "user_a", "telegram", "digest", True)

    def test_status_names_the_plans_digest_cadence(self):
        with mock.patch("notification_prefs.is_enabled", return_value=True):
            self.assertIn("weekly", tb.handle_command(cur_for(("u", "ultimate", True)), 1, "/status"))
            self.assertIn("monthly", tb.handle_command(cur_for(("u", "pro", True)), 1, "/status"))
            self.assertIn("quarterly", tb.handle_command(cur_for(("u", "free", True)), 1, "/status"))

    def test_a_turned_off_chat_is_told_how_to_turn_it_back_on(self):
        self.assertIn("Turn", tb.handle_command(cur_for(("u", "pro", False)), 1, "/alerts on"))


if __name__ == "__main__":
    unittest.main()

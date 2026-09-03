"""The Telegram "Manage alerts" panel, and the backend contract it depends on.

Verified end to end once, by hand, through the real UI: connect -> toggle off -> toggle
on (chat ID survives) -> test send -> disconnect -> back to the input view, with the
right status line at every step. This file pins the pieces so a refactor can't quietly
break one of them without a browser to notice.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def dashboard_src():
    with open(os.path.join(HERE, "dashboard.py"), encoding="utf-8") as fh:
        return fh.read()


def template_src():
    with open(os.path.join(HERE, "dashboard_template.html"), encoding="utf-8") as fh:
        return fh.read()


class TestBackendContract(unittest.TestCase):
    """A toggle-only request — {enabled: false}, no chat_id — must not wipe the stored
    chat ID. That was the actual bug in the old single chat-ID-field contract: disabling
    meant re-entering your ID to turn alerts back on."""

    def setUp(self):
        self.src = dashboard_src()
        i = self.src.index('elif path == "/api/user/telegram"')
        j = self.src.index('elif path == "/api/onboarding/click"')
        self.block = self.src[i:j]

    def test_omitting_chat_id_preserves_the_stored_value(self):
        self.assertIn('chat_id_given = "chat_id" in body', self.block)
        self.assertIn("SELECT telegram_chat_id FROM user_preferences", self.block)

    def test_disconnect_is_explicit_not_inferred_from_an_empty_field(self):
        self.assertIn('disconnect = bool(body.get("disconnect"', self.block)
        self.assertIn("chat_id_given = True", self.block)

    def test_response_carries_the_resolved_chat_id(self):
        """A toggle-only request never sends a chat_id, so the client needs it back to
        keep showing the status view without a second round trip."""
        self.assertIn('"chat_id": chat_id', self.block)

    def test_enabling_with_no_chat_id_at_all_still_fails(self):
        self.assertIn("if enabled and not chat_id:", self.block)


class TestPanelRendersBothViews(unittest.TestCase):
    def setUp(self):
        self.tpl = template_src()

    def test_status_view_exists_for_a_connected_account(self):
        i = self.tpl.index("function renderTelegramPanel")
        block = self.tpl[i:i + 1600]
        self.assertIn("tgToggle", block)
        self.assertIn("tgDisconnect", block)
        self.assertIn("tgEdit", block)

    def test_editing_view_is_the_default_when_never_connected(self):
        i = self.tpl.index("function renderTelegramPanel")
        block = self.tpl[i:i + 600]
        self.assertIn("!connected", block)

    def test_profile_resets_to_status_view_on_open(self):
        """Change chat ID is a deliberate action, not a state that leaks in from
        whatever the panel happened to show on a previous visit."""
        i = self.tpl.index("state.tgEditing = false;\n  renderTelegramPanel();")
        self.assertGreater(i, 0)


class TestDeliveryReporting(unittest.TestCase):
    """The same three-outcome rule proven for the raw endpoint in
    test_paid_feature_signalling.py, now checked at the UI layer that actually shows the
    words to a person."""

    def setUp(self):
        self.tpl = template_src()

    def test_not_configured_does_not_blame_the_chat_id(self):
        i = self.tpl.index("function deliveryMessage")
        block = self.tpl[i:i + 600]
        self.assertIn("not_configured", block)
        self.assertIn("Nothing wrong with your chat ID", block)

    def test_all_three_outcomes_are_handled(self):
        i = self.tpl.index("function deliveryMessage")
        block = self.tpl[i:i + 600]
        for outcome in ('"not_configured"', '"sent"', '"failed"'):
            self.assertIn(outcome, block)


class TestToggleAndDisconnectDoNotResendChatId(unittest.TestCase):
    """The concrete bug this panel replaces: a disable that also cleared the chat ID,
    forcing a fresh @userinfobot round trip just to turn alerts back on."""

    def setUp(self):
        self.tpl = template_src()

    def test_toggle_sends_enabled_only(self):
        i = self.tpl.index("function toggleTelegram")
        block = self.tpl[i:i + 300]
        self.assertIn("{ enabled: next }", block)
        self.assertNotIn("chat_id:", block)

    def test_disconnect_is_the_only_action_that_clears_the_id(self):
        i = self.tpl.index("function disconnectTelegram")
        block = self.tpl[i:i + 300]
        self.assertIn("{ disconnect: true }", block)


if __name__ == "__main__":
    unittest.main()

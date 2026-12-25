"""PostHog sets no cookie before the visitor answers the analytics banner.

Design brief: PostHog loaded on the landing page, sign-in and the signed-out feed in a
fresh browser before any consent answer. Replays were already gated on consent; its
storage was not. Before acceptance (or after Decline) it now keeps state in
sessionStorage only: no cookie, nothing past the tab. Accepting switches it to the
default cookie persistence and starts replay, without a reload.
"""
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TPL = open(os.path.join(HERE, "..", "dashboard_template.html"), encoding="utf-8").read()


class CookielessBeforeConsent(unittest.TestCase):
    def test_initial_persistence_depends_on_consent(self):
        self.assertIn('persistence: replayConsented() ? "localStorage+cookie" : "sessionStorage",', TPL)
        self.assertNotIn('    persistence: "localStorage+cookie",', TPL)

    def test_accepting_switches_storage_and_starts_replay(self):
        # `ws` is the B2B workspace being open: replay never runs there, consent or not.
        self.assertIn('ph.set_config({ persistence: "localStorage+cookie", disable_session_recording: ws }); if (!ws) ph.startSessionRecording();', TPL)

    def test_replay_still_gated(self):
        self.assertIn("disable_session_recording: !replayConsented() || workspaceOpen(),", TPL)


if __name__ == "__main__":
    unittest.main()

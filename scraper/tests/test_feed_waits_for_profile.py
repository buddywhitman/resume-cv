"""The first signed-in /api/jobs request must wait for the saved profile (enterApp race)."""
import pathlib
import unittest

HTML = (pathlib.Path(__file__).resolve().parent.parent / "dashboard_template.html").read_text(encoding="utf-8")


class FeedWaitsForProfile(unittest.TestCase):
    def test_fetch_is_gated(self):
        body = HTML[HTML.index("function fetchBackendJobs(opts){"):]
        self.assertIn("if (state.profilePending)", body[:600])

    def test_flag_set_before_enter_app_for_clerk_users(self):
        i = HTML.index("state.profilePending = true;")
        self.assertIn("enterApp();", HTML[i:i + 200])

    def test_every_profile_outcome_clears_flag(self):
        block = HTML[HTML.index("var loadProfile = function(attempt)"):HTML.index("loadProfile(0);")]
        # profile answered, retries exhausted on 5xx, and the network-failure fallthrough
        self.assertGreaterEqual(block.count("state.profilePending = false"), 3)


if __name__ == "__main__":
    unittest.main()

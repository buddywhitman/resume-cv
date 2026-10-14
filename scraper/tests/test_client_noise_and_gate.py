import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE, "..", "dashboard_template.html"), encoding="utf-8") as f:
    TPL = f.read()


class TestThirdPartyExceptionNoise(unittest.TestCase):
    def test_posthog_drops_google_signin_and_webview_bridge_errors(self):
        self.assertIn("Object Not Found Matching Id", TPL)
        self.assertIn("gsi", TPL.split("before_send: function(ev)")[1][:900])


class TestFilterGateOverlay(unittest.TestCase):
    def test_gate_hides_the_section_behind_it(self):
        css = TPL.split(".fgate{")[1].split("/* Filter pane")[0]
        self.assertIn("overflow:hidden", css)
        self.assertIn("min-height", css)
        self.assertIn("blur(", css.split(".fgate-body{")[1].split("}")[0])


if __name__ == "__main__":
    unittest.main()

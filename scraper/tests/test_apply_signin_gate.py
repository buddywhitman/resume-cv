"""D6 (#448): a signed-out visitor signs in before a role's employer page opens.

Signed-out visitors apply only from the map (the feed needs an account), so the gate lives in
jobmap.js; the app passes it its sign-in sheet and the PostHog kill switch, and the /map hub
pages read APPLY_SIGNIN_GATE. After sign-in the app offers the remembered role again.
Checked in a real browser at the time of writing: gate on -> no tab, role remembered, sent to
sign-in; gate off or signed in -> the employer page opens as before.
"""
import importlib
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


class ApplySigninGate(unittest.TestCase):
    def test_map_gates_only_signed_out_visitors(self):
        js = read("jobmap.js")
        self.assertIn('if (ap && auth.state === "anon" && opts.applyGate !== false) {', js)
        self.assertIn('sessionStorage.setItem("guaq.pendingApply"', js)
        self.assertIn('ev("apply_gate_shown"', js)
        self.assertIn('data-co="', js)

    def test_app_passes_the_flag_and_resumes_after_sign_in(self):
        app = read("src/app.js")
        self.assertIn('var APPLY_GATE_FLAG = "apply-signin-gate";', app)
        self.assertIn("isFeatureEnabled(APPLY_GATE_FLAG) === false", app)
        self.assertIn("applyGate: applyGateOn(),", app)
        self.assertIn('track("apply_gate_passed"', app)
        self.assertIn("resumePendingCheckout();\n        resumePendingApply();", app)
        # never opens a tab without a click (pop-up blockers): the resume waits for a tap
        self.assertIn('$("toastApply").onclick', app)

    def test_hub_pages_honour_the_server_switch(self):
        import map_hubs
        self.assertTrue(map_hubs.APPLY_SIGNIN_GATE)
        with mock.patch.dict(os.environ, {"APPLY_SIGNIN_GATE": "0"}):
            m = importlib.reload(map_hubs)
            self.assertFalse(m.APPLY_SIGNIN_GATE)
        importlib.reload(map_hubs)
        self.assertIn("applyGate:{'true' if APPLY_SIGNIN_GATE else 'false'}", read("map_hubs.py"))


if __name__ == "__main__":
    unittest.main()

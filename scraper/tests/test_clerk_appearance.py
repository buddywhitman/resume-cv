"""Clerk's sign-in modal is themed in the site's system and has an accessible name.

Design brief P4: the modal used Clerk's own type and a charcoal button, and a violet
frame was drawn round the whole card. The frame was the site-wide focus ring on Clerk's
container, which Clerk focuses itself when it opens. axe also flagged the modal as a
dialog with no name.
"""
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TPL = open(os.path.join(HERE, "..", "dashboard_template.html"), encoding="utf-8").read()


class ClerkAppearance(unittest.TestCase):
    def test_load_passes_the_appearance(self):
        self.assertIn("var loadOpts = { appearance: CLERK_APPEARANCE };", TPL)

    def test_variables_follow_the_site_system(self):
        m = re.search(r"var CLERK_APPEARANCE = \{(.*?)\n\};", TPL, re.S)
        self.assertIsNotNone(m)
        body = m.group(1)
        for want in ('borderRadius: "0"', 'colorPrimary: "#6C3BF4"', "Hanken Grotesk",
                     'colorBackground: "var(--surface)"', 'colorForeground: "var(--text)"',
                     'boxShadow: "none"'):
            self.assertIn(want, body)

    def test_no_focus_frame_round_the_modal(self):
        self.assertIn(".cl-modalContent:focus,.cl-modalContent:focus-visible{outline:none}", TPL)

    def test_inputs_get_the_ink_rule_and_a_keyboard_ring(self):
        self.assertIn("border:1.5px solid var(--line)!important", TPL)
        self.assertRegex(TPL, r"\.cl-formFieldInput:focus-visible[^{]*\{outline:3px solid var\(--violet\)")

    def test_dialog_gets_a_name(self):
        self.assertIn("function labelClerkDialog(", TPL)
        i = TPL.index("window.openClerkAuth = function")
        self.assertIn("labelClerkDialog();", TPL[i:i + 3000])


if __name__ == "__main__":
    unittest.main()

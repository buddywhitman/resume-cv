"""Dark mode used to be un-persistable twice over: the markup hardcoded
`<html data-theme="light">`, which permanently defeated the CSS's own
`@media (prefers-color-scheme: dark)` fallback (every OS dark-mode visitor got light
mode until they found the toggle), and `toggleTheme()` never wrote its choice anywhere,
so even a manual pick reverted on the next reload.

Static/structural checks — the actual toggle-direction logic is pinned functionally in
the node snippet this test's docstring reproduces; see the commit for that run. What
matters here is shape: no hardcoded attribute, the early script runs before paint, and
the toggle persists and reads back the media query when nothing is saved.
"""
import os
import unittest

TPL = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "dashboard_template.html"), encoding="utf-8").read()


class TestNoHardcodedLightTheme(unittest.TestCase):
    def test_html_tag_no_longer_forces_light(self):
        self.assertIn('<html lang="en">', TPL)
        self.assertNotIn('<html lang="en" data-theme="light">', TPL)


class TestSavedThemeAppliedBeforePaint(unittest.TestCase):
    def test_early_inline_script_reads_localstorage_before_the_style_block(self):
        i = TPL.index("guaq.theme")
        style_at = TPL.index("<style>")
        self.assertLess(i, style_at,
                        "the saved-theme script must run before <style> to avoid a flash")

    def test_unset_preference_leaves_the_attribute_unset(self):
        """No saved choice must fall through to the CSS's own prefers-color-scheme
        block, not force a default — that forcing is the exact bug being fixed."""
        i = TPL.index("guaq.theme")
        block = TPL[i:i + 300]
        self.assertIn("if (!t) return;", block)


class TestToggleThemePersists(unittest.TestCase):
    def test_toggle_writes_to_localstorage(self):
        i = TPL.index("function toggleTheme")
        body = TPL[i:TPL.index("\n}", i)]
        self.assertIn('localStorage.setItem("guaq.theme", next)', body)

    def test_toggle_falls_back_to_the_media_query_when_unset(self):
        """Reading only the attribute when it's absent would think an OS-dark page is
        starting from light and flip it to a dark theme the reader is already seeing."""
        i = TPL.index("function toggleTheme")
        body = TPL[i:TPL.index("\n}", i)]
        self.assertIn('matchMedia("(prefers-color-scheme: dark)").matches', body)


if __name__ == "__main__":
    unittest.main(verbosity=2)

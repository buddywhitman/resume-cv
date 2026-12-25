"""Design brief, accessibility: the app shell had no <main>, no h1 and one title for every screen."""
import pathlib
import re
import unittest

SRC = (pathlib.Path(__file__).resolve().parent.parent / "dashboard_template.html").read_text(encoding="utf-8")


class AppShellLandmarks(unittest.TestCase):
    def test_one_main_wraps_every_screen(self):
        # One <main> per view: the landing page's and the app shell's. Only one view is
        # displayed at a time, so a page never exposes two main landmarks.
        app = SRC[SRC.index('<div id="view-app"'):]
        self.assertEqual(app.count("<main "), 1)
        self.assertEqual(SRC.count("<main "), 2)
        start = SRC.index('<main id="appMain"')
        end = SRC.index("</main>", start)
        for screen in ("feed", "saved", "refer", "feedback", "notifications", "settings", "api", "profile"):
            i = SRC.index(f'id="s-{screen}"')
            self.assertTrue(start < i < end, f"s-{screen} is outside <main>")

    def test_main_does_not_change_layout(self):
        self.assertIn(".app-main{display:contents}", SRC)

    def test_every_screen_has_a_title(self):
        m = re.search(r"var SCREEN_TITLES = \{([^}]*)\}", SRC)
        self.assertIsNotNone(m)
        for screen in ("feed", "saved", "refer", "feedback", "notifications", "profile", "settings", "api"):
            self.assertIn(f"{screen}:", m.group(1))
        go = SRC[SRC.index("function go(s, opts){"):]
        self.assertIn("setScreenTitle(s);", go[:go.index("window.scrollTo(0, 0);")])


if __name__ == "__main__":
    unittest.main()

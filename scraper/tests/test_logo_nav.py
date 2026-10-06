"""In the app shell the logo was `<a href="#">` — the one thing everybody clicks to get
back to the start, wired to nothing. It now points at /feed and swaps screens in place.

Two halves, tested in two ways. The markup is a static check here: a real served href, so
the link still works with JavaScript broken and still opens a new tab on ctrl-click. The
branch that intercepts the plain click is behaviour, so it runs under node against the
branch cut out of the live template — see tests/js/logo_nav.test.js, and tests/test_i18n.py
for the same arrangement.
"""
import os
import shutil
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TPL = open(os.path.join(ROOT, "dashboard_template.html"), encoding="utf-8").read()
JS_TEST = os.path.join(HERE, "js", "logo_nav.test.js")


class TestTheLogoIsARealLink(unittest.TestCase):
    def test_app_shell_logo_points_at_the_feed(self):
        i = TPL.index('<div id="view-app"')
        header = TPL[i:i + 1600]
        self.assertIn('<a href="/feed" class="logo" data-go="feed" aria-label="Employed by Guaq AI">', header)
        self.assertNotIn('<a href="#" class="logo">', header,
                         "the app logo must not go back to being a dead anchor")

    def test_the_href_is_a_path_the_server_actually_serves(self):
        """Otherwise ctrl-click opens a 404, which is worse than the dead anchor was."""
        dash = open(os.path.join(ROOT, "dashboard.py"), encoding="utf-8").read()
        self.assertIn('"/feed"', dash)


class TestPlainClicksAreInterceptedUnderNode(unittest.TestCase):
    def test_node_cases_pass(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed on this runner")
        r = subprocess.run([node, JS_TEST], capture_output=True, text=True,
                           cwd=os.path.join(HERE, "js"), timeout=120)
        sys.stdout.write(r.stdout[-3000:])
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-1500:])


if __name__ == "__main__":
    unittest.main(verbosity=2)

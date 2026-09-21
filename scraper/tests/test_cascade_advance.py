"""Ticking a country in onboarding used to throw you forward into the status column.

Measured in a real browser at 390px: opening a region scrolled the cascade to 344, and
ticking Brazil scrolled it on to 676 — the country column, with every other country in
that region, entirely off-screen. Picking two countries in one region meant swiping back
after each tick.

A region is navigation and nothing else, so opening one should carry you in. Ticking a
country is already a complete answer on its own (`authCountries()` reads country keys,
not statuses), so it should leave you where you are looking. The decision runs under node
against click() cut out of the live template — tests/js/cascade_advance.test.js.
"""
import os
import shutil
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
JS_TEST = os.path.join(HERE, "js", "cascade_advance.test.js")


class TestOnlyNavigationAdvancesTheCascade(unittest.TestCase):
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

"""The landing header collapses by measurement, not by breakpoint.

Translated nav labels are up to a third wider than the English ones they replace, so a
width chosen against English is wrong in most languages: measured at 1000px, the header
was three rows tall in 15 of the 16 offered languages and one row in Chinese.

fitLandingNav() measures instead, and the two ways it was wrong first are the cases in
tests/js/landing_nav_fit.test.js, which runs the function cut out of the live template.
"""
import os
import shutil
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
JS_TEST = os.path.join(HERE, "js", "landing_nav_fit.test.js")


class TestTheHeaderCollapsesWhenItStopsFitting(unittest.TestCase):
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

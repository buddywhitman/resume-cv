"""The "Posted within" slider moves between stops, not over 8,760 hours.

Linear, the rail is ~250px wide and one pixel was 35 hours: "today" and "this week" were
four pixels apart, and two thirds of the travel was spent choosing between eight and
twelve months. The handle now carries an index into FRESH_STOPS while state.f.fresh stays
in hours, and the cases in tests/js/fresh_stops.test.js guard that translation — run
against the function cut out of the live template.
"""
import os
import shutil
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
JS_TEST = os.path.join(HERE, "js", "fresh_stops.test.js")


class TestPostedWithinStops(unittest.TestCase):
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

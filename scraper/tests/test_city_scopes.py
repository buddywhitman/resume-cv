"""The Location filter's country scoping (myCityScopes() in dashboard_template.html) —
see tests/js/city_scopes.test.js for the regression this guards: an authorised country
(work-auth) must never be dropped just because the user never touched the separate
abroad/relocation cascade for it.
"""
import os
import shutil
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
JS_TEST = os.path.join(HERE, "js", "city_scopes.test.js")


class TestCityScopes(unittest.TestCase):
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

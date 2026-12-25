"""Job seekers get the app script without the hiring-intelligence workspace (dashboard.py)."""
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import dashboard as d  # noqa: E402

SRC = open(os.path.join(HERE, "src", "app.js"), encoding="utf-8").read()
TPL = open(os.path.join(HERE, "dashboard_template.html"), encoding="utf-8").read()
BLOCKS = d._INTEL_BLOCK_RE.findall(TPL)
SLIM = d._without_workspace(TPL)
_NOISE = re.compile(r"/\*.*?\*/|^\s*//.*$|(?<=[;{}),\s])//\s.*$|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'", re.S | re.M)


def declared(code):
    return set(re.findall(r"^(?:async )?function (\w+)|^var (\w+)", code, re.M))


def names(code):
    return {a or b for a, b in declared(code)}


class Split(unittest.TestCase):
    def test_the_workspace_is_marked_and_big(self):
        self.assertEqual(len(BLOCKS), 3)
        self.assertEqual(SRC.count("\n//<intel>\n"), SRC.count("\n//</intel>\n"))
        self.assertGreater(len(TPL) - len(SLIM), 500_000)
        self.assertNotIn("iaTab(\"gov_home\"", SLIM)
        self.assertIn("iaTab(\"gov_home\"", TPL)

    def test_nothing_left_behind_uses_what_was_taken_out(self):
        script = SLIM[SLIM.rindex("<script>"):]
        code = _NOISE.sub('""', script)
        missing = names("".join(BLOCKS)) - names(script)
        used = sorted(n for n in missing if re.search(r"(?<![.\w$])%s(?![\w$])(?!\s*:)" % re.escape(n), code))
        self.assertEqual(used, [], "core script refers to names that only the full script declares")

    def test_the_stub_sends_the_person_to_the_full_script_once(self):
        stub = d._INTEL_STUB
        self.assertIn('q.set("bundle", "intel")', stub)
        self.assertIn("if (/[?&](bundle|view)=intel(&|$)/.test(location.search)) return;", stub)
        self.assertTrue(d.wants_workspace("view=intel", ""))
        self.assertTrue(d.wants_workspace("e2e_bypass=1&bundle=intel", ""))
        self.assertTrue(d.wants_workspace("", "a=1; guaq_ws=1"))
        self.assertFalse(d.wants_workspace("view=feed", "guaq_ws=0; other_guaq_ws=1"))

    def test_no_name_is_declared_twice(self):
        seen = re.findall(r"^var (\w+)", SRC, re.M)
        self.assertEqual(sorted({n for n in seen if seen.count(n) > 1}), [])


if __name__ == "__main__":
    unittest.main()

"""Design brief I2: four audience pills sat above a thirteen-item sidebar and nothing said the
pills changed the sidebar. The audience is now a "Workspace: X" switcher, and the sidebar
lists only that workspace's pages, in the order of its tour, with shared tools folded away.
"""
import json
import os
import re
import shutil
import subprocess
import unittest

TPL = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "dashboard_template.html"), encoding="utf-8").read()


def _fn(name):
    i = TPL.index("function %s(" % name)
    return TPL[i:TPL.index("\n}\n", i) + 2]


class TestWorkspaceSwitcher(unittest.TestCase):
    def test_header_is_one_switcher_not_pills(self):
        self.assertIn('<div class="ia-ws" id="iaPersonas" role="group" aria-label="Workspace"></div>', TPL)
        self.assertNotIn("ia-pbtn", TPL)
        chrome = _fn("iaBuildChrome")
        self.assertIn("id='iaWsBtn' aria-expanded='false' aria-controls='iaWsMenu'", chrome)
        self.assertIn("<span class='ia-ws-k'>Workspace:</span>", chrome)
        self.assertIn("class='ia-ws-opt' data-p='", chrome)
        self.assertIn('e.key === "Escape"', chrome)

    def test_sidebar_has_no_audience_headings_and_folds_tools(self):
        chrome = _fn("iaBuildChrome")
        self.assertIn("iaAudienceTabs(IA.persona)", chrome)
        self.assertIn("<details class='ia-sgrp ia-side-more'", chrome)
        self.assertIn("More tools", chrome)
        self.assertNotIn('grp("Tools", IA_TOOLS)', chrome)

    def test_current_tool_unfolds_more_tools(self):
        self.assertIn('iaOwnTools().indexOf(tab) >= 0) document.querySelectorAll("#iaNav .ia-side-more, #iaDrawerNav .ia-side-more")', _fn("iaCurTab"))

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_tour_order(self):
        # Evaluate the real IA_PERSONAS / IA_TOURS / iaAudienceTabs in node.
        def block(start):
            i = TPL.index(start)
            j = TPL.index("\n};\n", i) + 4
            return TPL[i:j]
        js = block("var IA_PERSONAS = {") + block("var IA_TOURS = {") + _fn("iaAudienceTabs") + \
            "console.log(JSON.stringify({edu: iaAudienceTabs('edu'), gov: iaAudienceTabs('gov'), vc: iaAudienceTabs('vc'), quant: iaAudienceTabs('quant')}));"
        out = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)
        self.assertEqual(out["edu"], ["edu_home", "edu_insights", "edu_curriculum", "edu_outreach", "edu_report"], "five tabs; the other pages open from them")
        self.assertEqual(out["gov"], ["gov_home", "gov_compare", "gov_fdi", "gov_skills", "gov_clusters", "gov_forecast", "gov_evidence"])
        self.assertEqual(out["vc"][:2], ["vc_home", "vc_companies"])
        self.assertEqual(out["quant"][0], "brief")
        self.assertNotIn("data", out["quant"], "a shared tool never joins an audience's own list")
        for p, tabs in out.items():
            self.assertEqual(len(tabs), len(set(tabs)), p)

    def test_tour_copy_names_the_workspace(self):
        self.assertEqual(TPL.count('title: "Pick your audience"'), 0)
        self.assertEqual(len(re.findall(r'sel: "#iaPersonas", title: "Your workspace"', TPL)), 4)


if __name__ == "__main__":
    unittest.main(verbosity=2)

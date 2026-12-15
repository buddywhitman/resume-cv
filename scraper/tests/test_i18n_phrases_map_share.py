"""Every translated phrase carries all 15 languages; the map pane reuses the cards' share icon and the app's tl()."""
import json
import os
import re
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TPL = open(os.path.join(HERE, "dashboard_template.html"), encoding="utf-8").read()
JM = open(os.path.join(HERE, "jobmap.js"), encoding="utf-8").read()


def phrases():
    i = TPL.index("var UI_PHRASES = {")
    j = TPL.index("};", i)
    return json.loads(TPL[i + len("var UI_PHRASES = "):j + 1])


class Phrases(unittest.TestCase):
    def test_every_row_has_fifteen(self):
        rows = phrases()
        self.assertGreater(len(rows), 90)
        for k, v in rows.items():
            self.assertEqual(len(v), 15, k)
            self.assertTrue(all(isinstance(x, str) and x for x in v), k)

    def test_map_uses_app_tl_and_card_share_icon(self):
        self.assertIn("tl: tl,", TPL)
        self.assertIn("T = opts.tl", JM)
        card = re.search(r'<path d="M8\.6 10\.5l6\.8-4M8\.6 13\.5l6\.8 4"/>', TPL)
        self.assertTrue(card)
        self.assertIn('M8.6 10.5l6.8-4M8.6 13.5l6.8 4', JM)

    def test_call_sites(self):
        for k in ("Get referrals", "Report role", "Share this role", "Skip this role"):
            self.assertIn('tl("%s")' % k, TPL)


if __name__ == "__main__":
    unittest.main()

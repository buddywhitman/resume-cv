"""The analytics consent banner is a thin bar on phones.

Design brief: on twelve production pages at phone width the banner covered the lower
fifth of the screen. On narrow screens it now runs edge to edge with one short sentence
and the two buttons on the same row (54px on a 390px-wide phone). Wider screens keep the
full sentence that names each tool. Both copies of the script change together: the
template's (app and landing) and dashboard.py's _GTM_HEAD (every other page).
"""
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")


def _template_js():
    t = open(os.path.join(ROOT, "dashboard_template.html"), encoding="utf-8").read()
    return t.split("<script>", 1)[1].split("</script>", 1)[0]


def _gtm_head_js():
    src = open(os.path.join(ROOT, "dashboard.py"), encoding="utf-8").read()
    ns = {}
    exec(re.search(r"^_GTM_HEAD = .*$", src, re.M).group(0), ns)
    return ns["_GTM_HEAD"].split("<script>", 1)[1].split("</script>", 1)[0]


class CompactConsent(unittest.TestCase):
    def _check(self, js):
        self.assertIn("matchMedia('(max-width:640px)')", js)
        self.assertIn("Allow analytics and anonymised session replays? ", js)
        # The wide-screen sentence still names every tool.
        for tool in ("Google Tag Manager", "Microsoft Clarity", "PostHog"):
            self.assertIn(tool, js)
        self.assertIn("t.borderRadius='0'", js)
        self.assertIn("t.flexWrap='nowrap'", js)
        # Buttons stay at least 36px tall.
        self.assertIn("min-height:36px", js)

    def test_template_copy(self):
        self._check(_template_js())

    def test_gtm_head_copy(self):
        self._check(_gtm_head_js())


if __name__ == "__main__":
    unittest.main()

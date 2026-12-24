"""The analytics consent banner is a thin bar on phones, in every language the app offers.

Design brief: on twelve production pages at phone width the banner covered the lower
fifth of the screen. On narrow screens it now runs edge to edge with one short sentence
and the two buttons beside it; a longer translation wraps the buttons below instead of
squeezing the text into a one-word column. Wider screens keep the full sentence that names
each tool. One script, consent.js, serves the template (app and landing) and dashboard.py's
_GTM_HEAD (every other page).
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
    import dashboard
    return dashboard._GTM_HEAD.split("<script>", 1)[1].split("</script>", 1)[0]


def _strings(js):
    """{language: its five strings} as written in the script."""
    body = js[js.index("var T={") + len("var T="):js.index("function lang()")]
    return {m.group(1): re.findall(r"'([^']*)'", m.group(2))
            for m in re.finditer(r"^([a-z]{2}):\[(.*?)\][,}]", body.lstrip("{\n"), re.M)}


class CompactConsent(unittest.TestCase):
    def _check(self, js):
        self.assertIn("matchMedia('(max-width:640px)')", js)
        self.assertIn("Allow analytics and anonymised session replays?", js)
        self.assertIn("t.borderRadius='0'", js)
        self.assertNotIn("nowrap", js)                  # long sentences wrap, never squeeze
        self.assertIn("flex:1 1 '+(sm?'180px':'260px')+';min-width:0", js)
        # Buttons stay at least 36px tall.
        self.assertIn("min-height:36px", js)

    def test_template_copy(self):
        self._check(_template_js())

    def test_gtm_head_copy(self):
        self._check(_gtm_head_js())

    def test_every_app_language_is_translated(self):
        app = open(os.path.join(ROOT, "src", "app.js"), encoding="utf-8").read()
        ui = re.findall(r'"([a-z]{2})"', re.search(r"var UI_LANGS = \[(.*?)\];", app).group(1))
        strings = _strings(_template_js())
        self.assertEqual(sorted(strings), sorted(ui + ["en"]))
        for lang, five in strings.items():
            self.assertEqual(len(five), 5, lang)
            self.assertTrue(all(five), lang)
            for tool in ("Google Tag Manager", "Microsoft Clarity", "PostHog"):
                self.assertIn(tool, five[1], lang)        # the full sentence names each tool

    def test_the_app_re_reads_the_banner_when_the_language_changes(self):
        app = open(os.path.join(ROOT, "src", "app.js"), encoding="utf-8").read()
        self.assertIn('window.dispatchEvent(new Event("guaq:lang"))', app)
        self.assertIn("addEventListener('guaq:lang',relang)", _template_js())
        self.assertIn("b.setAttribute('dir',l==='ar'?'rtl':'ltr')", _template_js())


if __name__ == "__main__":
    unittest.main()

"""Localisation: a static dictionary, and a language that is suggested rather than imposed.

No machine translation and no model - every string is written as a string, which is the
only way the wording can be reviewed and corrected like the rest of the product. A
translation produced at request time is a translation nobody has read.

The interesting part is the detection rule, and it is interesting because the obvious
version is wrong in two different directions:

  * Trusting the IP is wrong because a $3 VPN defeats it - this platform already refuses
    to trust IP alone for the price band for exactly that reason - and because it answers
    the wrong question. Where a request came from is not what the reader reads.
  * Treating all signals as interchangeable votes is ALSO wrong, and that version was
    written first: summing weights let location outvote the reader, and a German speaker
    travelling in Tokyo on a Japanese network was offered Japanese while their browser
    said German the whole time.

So the browser language says what the person reads and is the only thing that can be
offered; location can only corroborate. The behavioural cases live in
tests/js/i18n_detection.test.js and run under node, because the logic is JavaScript and
reimplementing it in Python to test it would be testing a copy.
"""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TEMPLATE = io.open(os.path.join(ROOT, "dashboard_template.html"), encoding="utf-8").read()
JS_TEST = os.path.join(HERE, "js", "i18n_detection.test.js")


def _script_body() -> str:
    """The main app script, not just the first inline one. A tiny early script (the
    theme-flash-prevention snippet, run before <style> so a saved dark-mode choice
    applies before first paint) now sits ahead of it in document order - picking "first"
    silently started returning 8 lines instead of the whole app. Picking the longest is
    robust to any future small script landing before or after it, without hardcoding a
    position or a name."""
    return max(re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", TEMPLATE, re.S),
               key=len)


class TestTheDictionaryIsStatic(unittest.TestCase):
    def test_no_translation_service_is_called(self):
        """The whole point. A network round trip per string would also mean the UI reads
        differently on a slow connection, and differently again next week."""
        for host in ("translate.googleapis", "translate.google", "libretranslate",
                     "deepl.com", "api.openai", "translation.googleapis"):
            self.assertNotIn(host, TEMPLATE, f"a translation service crept in: {host}")

    def test_english_is_the_default(self):
        self.assertIn('localStorage.getItem(LANG_KEY) || "en"', TEMPLATE)

    def test_rtl_languages_flip_the_document(self):
        """Arabic in a left-to-right document reads as broken to anyone who reads Arabic.
        Translating the strings without flipping direction is half a feature."""
        self.assertIn("RTL_LANGS", TEMPLATE)
        self.assertIn('document.documentElement.dir', TEMPLATE)

    def test_a_missing_translation_degrades_to_readable_text(self):
        """The failure people actually notice is a blank element or a raw key, so the
        English already in the markup is captured once and used as the fallback."""
        self.assertIn("i18nSrc", TEMPLATE)


class TestTheSuggestionIsOnlyASuggestion(unittest.TestCase):
    def test_there_are_both_an_accept_and_a_decline(self):
        self.assertIn("langYes", TEMPLATE)
        self.assertIn("langNo", TEMPLATE)

    def test_declining_is_remembered(self):
        """Asked once. A bar that returns every visit is not a suggestion."""
        self.assertIn("LANG_ASKED_KEY", TEMPLATE)
        # Bound through the bar's own element, never $("langNo"): with two bars on the page
        # that lookup wired the wrong one and the visible bar could not be dismissed.
        i = TEMPLATE.index("no.onclick")
        self.assertIn("LANG_ASKED_KEY", TEMPLATE[i:i + 300])
        self.assertNotIn('$("langNo")', TEMPLATE)
        self.assertNotIn('$("langYes")', TEMPLATE)

    def test_the_bar_takes_focus(self):
        """A bar that appears outside the tab order cannot be dismissed by a keyboard
        user without hunting for it."""
        i = TEMPLATE.index("function maybeSuggestLang")
        body = TEMPLATE[i:TEMPLATE.index("\n}\n", i)]
        self.assertIn("yes.focus()", body)

    def test_only_one_bar_is_ever_built(self):
        """maybeSuggestLang runs twice (timer, then the pricing response); the second call
        must not stack another bar over the first."""
        i = TEMPLATE.index("function maybeSuggestLang")
        body = TEMPLATE[i:TEMPLATE.index("\n}\n", i)]
        self.assertLess(body.index('querySelector(".lang-bar")'), body.index("createElement"))

    def test_a_manual_toggle_exists_on_both_surfaces(self):
        """Someone who declined, or who was never offered anything, still needs a way in
        - on the landing page and inside the app."""
        self.assertIn('id="langPick"', TEMPLATE)
        self.assertIn('id="langPickApp"', TEMPLATE)

    def test_the_toggle_is_a_real_select(self):
        """Keyboard- and screen-reader-operable for free, and the control people already
        know how to find."""
        self.assertRegex(TEMPLATE, r'<select id="langPick"')


class TestDetectionCannotBeDrivenByIpAlone(unittest.TestCase):
    def test_the_ip_signal_is_server_supplied(self):
        """A client-settable country would make the whole rule decorative. CF-IPCountry
        is added by our own edge."""
        dash = io.open(os.path.join(ROOT, "dashboard.py"), encoding="utf-8").read()
        self.assertIn('self.headers.get("CF-IPCountry"', dash)
        self.assertIn("__CF_COUNTRY", TEMPLATE)

    def test_location_alone_needs_two_agreeing_signals(self):
        body = _script_body()
        i = body.index("function detectLang()")
        block = body[i:i + 2200]
        self.assertIn("byZone === byIp", block)

    def test_the_browser_language_is_what_gets_offered(self):
        """Location corroborates; it never overrides. This is the traveller fix."""
        body = _script_body()
        i = body.index("function detectLang()")
        block = body[i:i + 2200]
        self.assertIn("return support >= 1 ? browser", block)


class TestBehaviourUnderNode(unittest.TestCase):
    """The detection cases themselves, run against the real JavaScript."""

    def test_node_cases_pass(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed on this runner")
        # Rebuild the extract from the CURRENT template, so this can never pass against
        # a stale copy of the logic.
        body = _script_body()
        core = body[body.index("var COUNTRY_LANG"):body.index("function currentLang()")]
        for fn in ("function currentLang()", "function t(", "function fmt(",
                   "function detectLang()"):
            i = body.index(fn)
            core += "\n" + body[i:body.index("\n}\n", i) + 3]
        io.open(os.path.join(HERE, "js", "i18n_core.js"), "w", encoding="utf-8").write(core)

        r = subprocess.run([node, JS_TEST], capture_output=True, text=True,
                           cwd=os.path.join(HERE, "js"), timeout=120)
        sys.stdout.write(r.stdout[-3000:])
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-1500:])


if __name__ == "__main__":
    unittest.main(verbosity=2)

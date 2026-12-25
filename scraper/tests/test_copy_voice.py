"""House style for the English UI copy (docs/voice.md)."""
import os
import re
import unittest

TPL = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "dashboard_template.html"), encoding="utf-8").read()

BANNED = [
    (r"\bbro\b", "slang"),
    (r"\bcrawl(?:ed|er|ing|s)?\b", "say 'read from the employer's own careers site'"),
    (r"\bindexed\b", "mechanism word"),
    (r"\bATS ingest", "mechanism word"),
    (r"\bthe second (?:they|it)\b", "unmeasured absolute"),
    (r"every listing on the internet", "unmeasured absolute"),
]


def english_values():
    a = TPL.index("var I18N = {")
    e = TPL.index("\n  fr: {", a)
    return re.findall(r'\b[a-z_0-9]+:\s*"((?:[^"\\]|\\.)*)"', TPL[a:e])


class Voice(unittest.TestCase):
    def test_english_dictionary_follows_the_house_style(self):
        vals = english_values()
        self.assertGreater(len(vals), 150)
        for pat, why in BANNED:
            for v in vals:
                self.assertIsNone(re.search(pat, v, re.I), "%s: %r" % (why, v))

    def test_landing_markup_has_no_slang(self):
        self.assertIsNone(re.search(r"\bbro\b", TPL.split("var I18N = {")[0], re.I))


if __name__ == "__main__":
    unittest.main()

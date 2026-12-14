"""Design brief O4: onboarding explanations are plain muted text, one sentence, with the
rest behind a "Why we ask" toggle - not a dashed box, which means "estimate" in this app.
Also measured on phone: the long boxes pushed the options below the fold on most steps.
"""
import os
import re
import unittest

TPL = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "dashboard_template.html"), encoding="utf-8").read()


def _rule(sel):
    i = TPL.index(sel + "{")
    return TPL[i:TPL.index("}", i)]


class TestWhyIsPlainText(unittest.TestCase):
    def test_no_dashed_box(self):
        rule = _rule(".ob .why")
        self.assertNotIn("dashed", rule)
        self.assertNotIn("border", rule)
        self.assertIn("color:var(--muted)", rule)
        self.assertIn("font-size:var(--fs-15)", rule)

    def test_head_renders_through_the_splitter(self):
        i = TPL.index("function head(q, why){")
        self.assertIn("obWhyHTML(why, k)", TPL[i:i + 2500])

    def test_rest_goes_behind_a_why_we_ask_toggle(self):
        i = TPL.index("function obWhyHTML(why, k){")
        fn = TPL[i:TPL.index("\n}\n", i)]
        self.assertIn("<summary>Why we ask</summary>", fn)
        self.assertIn("<details", fn)

    def test_steps_whose_second_sentence_matters_keep_it(self):
        m = re.search(r"var OB_WHY_WHOLE = \[([^\]]*)\]", TPL)
        keep = m.group(1)
        for k in ("confirm", "resume", "referral", "routes"):
            self.assertIn('"%s"' % k, keep)

    def test_split_regex_takes_the_first_sentence(self):
        i = TPL.index("function obWhyHTML(why, k){")
        js_re = re.search(r"&& /(.+?)/\.exec\(why\)", TPL[i:i + 800]).group(1)
        py_re = js_re.replace("\\u201c", "“")
        m = re.match(py_re, "Drag both ends. Employers name levels differently - so we match on years.")
        self.assertEqual(m.group(1), "Drag both ends.")
        self.assertTrue(m.group(2).startswith("Employers"))
        self.assertIsNone(re.match(py_re, "One sentence only."))


if __name__ == "__main__":
    unittest.main(verbosity=2)

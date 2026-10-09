"""A `function foo(){` block landed inside dashboard_template.html's <style> tag once already
(the payout/notification-prefs code, added in a prior turn) - the browser's CSS parser just
silently drops anything it can't parse, so the functions never became real JavaScript. No
source-level test caught it because the existing profile-card tests only grep the template
text for strings like 'function renderPayoutCard(){', which matches whether or not that text
is live code or dead CSS. The bug surfaced as the feed never loading in a real browser: the
onboarding sign-in callback calls loadPayout()/renderProfile() right before fetchBackendJobs()
in the same .then(), so the ReferenceError from the missing function aborted that callback and
the feed fetch after it never ran.

This test only has to flag the one way that whole class of bug happens: a `function` keyword
textually between <style> and its matching </style>."""
import pathlib
import re
import unittest

TPL = (pathlib.Path(__file__).resolve().parent.parent / "dashboard_template.html").read_text(encoding="utf-8")


class NoJsInsideStyleTag(unittest.TestCase):
    def test_style_tag_contains_no_function_declarations(self):
        start = TPL.index("<style>")
        end = TPL.index("</style>")
        hits = re.findall(r"function\s+\w+\s*\(", TPL[start:end])
        self.assertEqual(hits, [], "JS function(s) found inside <style>...</style> - dead code, "
                                   "never executes in a browser: " + ", ".join(hits))


if __name__ == "__main__":
    unittest.main()

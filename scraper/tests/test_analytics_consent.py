"""Analytics tags (GTM, Microsoft Clarity) load only after the visitor accepts the banner.

/docs is a pre-built literal rather than one of the f-string pages that interpolate
_GTM_HEAD, and it used to carry its own unconditional Clarity tag: every visit to the
API docs was recorded before the visitor had been asked.
"""
import os
import re
import sys
import unittest
from pathlib import Path

os.environ.setdefault("SKIP_DB_POOL", "1")
sys.path.insert(0, str(Path(__file__).parent.parent))
import dashboard as d  # noqa: E402

# The Clarity bootstrap ends by calling itself with the project id; GTM's with its container.
CLARITY_CALL = re.compile(r'"clarity",\s*["\']script["\']')


def unconditional_tags(html):
    """Analytics bootstraps outside the consent script's load() function."""
    # Any <script> whose loader runs only on a stored 'granted' answer is the consent
    # script (_GTM_HEAD, or the app template's own copy of it).
    outside = re.sub(r"<script>(?:(?!</script>).)*?if\(v==='granted'\)\{load\(\);return\}.*?</script>",
                     "", html, flags=re.S)
    return CLARITY_CALL.findall(outside) + re.findall(r"googletagmanager\.com/gtm\.js", outside)


class AnalyticsConsent(unittest.TestCase):
    def test_docs_asks_before_loading_analytics(self):
        self.assertIn(d._GTM_HEAD, d.DOCS_HTML)
        self.assertEqual(unconditional_tags(d.DOCS_HTML), [])

    def test_consent_script_loads_only_on_granted(self):
        head = d._GTM_HEAD
        self.assertIn("if(v==='granted'){load();return}", head)
        self.assertIn("if(v==='denied')return;", head)

    def test_no_other_page_constant_loads_analytics_unasked(self):
        for name in dir(d):
            val = getattr(d, name)
            if name == "_GTM_HEAD" or not isinstance(val, str) or "<html" not in val[:400].lower():
                continue
            self.assertEqual(unconditional_tags(val), [], name)


if __name__ == "__main__":
    unittest.main()

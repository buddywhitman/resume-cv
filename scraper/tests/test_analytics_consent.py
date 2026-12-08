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


class TestConsentBannerDesign(unittest.TestCase):
    """Design brief T7: equal-weight buttons, brand colours, page padded while open, and the
    app template's copy identical to _GTM_HEAD's (they drifted once: the landing page kept the
    old black box after _GTM_HEAD was restyled)."""

    def test_template_banner_matches_gtm_head(self):
        import dashboard as d
        from pathlib import Path
        tpl = (Path(d.__file__).parent / "dashboard_template.html").read_text()
        g = d._GTM_HEAD.split("\n")
        start = next(i for i, l in enumerate(g) if l.startswith("var dk="))
        end = next(i for i, l in enumerate(g) if l.startswith("document.body.appendChild(b)"))
        for line in g[start:end]:
            self.assertIn(line, tpl)

    def test_accept_is_ink_on_lime_and_decline_has_equal_weight(self):
        import dashboard as d
        self.assertIn("background:#CCFF33;color:#14120f", d._GTM_HEAD)
        self.assertNotIn("background:#111;color:#fff", d._GTM_HEAD)
        self.assertIn("data-c=\"denied\" style=\"'+bs+'", d._GTM_HEAD)
        self.assertIn("data-c=\"granted\" style=\"'+bs+'", d._GTM_HEAD)

    def test_page_is_padded_while_open_and_restored_after(self):
        import dashboard as d
        self.assertIn("document.body.style.paddingBottom=(b.offsetHeight+24)+'px'", d._GTM_HEAD)
        self.assertIn("document.body.style.paddingBottom=pad", d._GTM_HEAD)

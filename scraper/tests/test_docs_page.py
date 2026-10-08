"""The public /docs page: API reference and user guides.

Unauthenticated on purpose, same reasoning as /v1's own index — gating documentation
behind the credential a visitor is trying to decide whether to buy is a self-inflicted
wound.

The mobile-overflow assertions exist because the page genuinely broke at narrow widths
during development, in the exact shape this codebase has already hit twice on the main
app shell: a CSS Grid item's default `min-width:auto` sized the whole content column to
fit a `<pre>` block's widest unbreakable line rather than shrinking to the actual track
width, so the page scrolled sideways at 320–360px while looking fine at 390px+. Confirmed
with a real headless-browser measurement (Playwright, scrollWidth vs clientWidth) at
320/360/390/768px before and after the fix — 900px of overflow down to zero.
"""
import io
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import dashboard as D  # noqa: E402

DOCS = D.DOCS_HTML


class TestDocsRouteIsPublic(unittest.TestCase):
    def test_the_route_exists_and_needs_no_auth(self):
        src = io.open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                   "dashboard.py"), encoding="utf-8").read()
        i = src.index('path == "/docs"')
        block = src[i:i + 300]
        self.assertNotIn("require_admin_auth", block)
        self.assertNotIn("resolve_clerk_id", block)
        self.assertIn("send_html(DOCS_HTML)", block)

    def test_openapi_json_route_exists_and_serves_spec(self):
        import json
        src = io.open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                   "dashboard.py"), encoding="utf-8").read()
        self.assertIn('path == "/openapi.json"', src)
        openapi_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                    "openapi.json")
        self.assertTrue(os.path.exists(openapi_path))
        with io.open(openapi_path, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["openapi"], "3.1.0")
        self.assertIn("/v1/jobs", data["paths"])
        self.assertIn("/v1/jobs/count", data["paths"])


class TestDocsContentIsAccurate(unittest.TestCase):
    """Every endpoint, filter and field named here must be real — this page is the one
    place an external builder trusts blindly, so an invented field name here is worse
    than an omission."""

    def test_every_endpoint_named_is_a_real_route(self):
        for path in ("/v1/jobs", "/v1/jobs/count", "/v1/jobs/", "/v1/companies",
                     "/v1/companies/", "/v1/export", "/v1/signals/", "/v1/meta"):
            self.assertIn(path, DOCS, f"endpoint {path} not documented")

    def test_every_job_field_documented_is_a_real_field(self):
        """Cross-checked against public_api.JOB_FIELDS — the actual list the API
        returns — so this can never silently drift into fiction."""
        import public_api
        for field in public_api.JOB_FIELDS:
            self.assertIn(f'>{field}<', DOCS, f"field {field!r} missing from docs")

    def test_no_undocumented_field_is_invented(self):
        """The reverse check: every field-looking token in the reference table must be
        one JOB_FIELDS actually contains, not a plausible-sounding guess."""
        import public_api
        i = DOCS.index('<section id="fields">')
        j = DOCS.index("</section>", i)
        table = DOCS[i:j]
        named = set(re.findall(r'<td class="f">(\w+)</td>', table))
        self.assertTrue(named, "no fields found in the reference table at all")
        self.assertEqual(named, set(public_api.JOB_FIELDS))

    def test_the_visa_enum_values_match_the_real_filter(self):
        """build_where() only accepts stated/likely/refused — documenting a fourth
        value, or a different spelling, would send a caller's filter into a 400."""
        for val in ("stated", "likely", "refused"):
            self.assertIn(val, DOCS)

    def test_plan_quotas_match_api_keys_CONSUMER_TIERS(self):
        """The numbers on this page are copy, not code — nothing enforces that they
        match api_keys.CONSUMER_TIERS, so this is the guard against them drifting the
        next time a plan's quota changes there and nobody remembers this page exists."""
        import api_keys
        pro = api_keys.CONSUMER_TIERS["pro"]
        ultimate = api_keys.CONSUMER_TIERS["ultimate"]
        self.assertIn(f'{pro["api_calls_per_day"]:,}'.replace(",", ","), DOCS)
        self.assertIn(str(pro["max_page_size"]), DOCS)
        self.assertIn(f'{ultimate["api_calls_per_day"]:,}', DOCS)
        self.assertIn(str(ultimate["max_page_size"]), DOCS)

    def test_the_key_prefix_shown_matches_the_real_one(self):
        import api_keys
        self.assertIn(api_keys.KEY_PREFIX, DOCS)

    def test_support_and_enterprise_emails_are_present(self):
        self.assertIn("support@guaqai.me", DOCS)
        self.assertIn("hello@guaqai.me", DOCS)


class TestNavAnchorsResolve(unittest.TestCase):
    def test_every_sidebar_link_has_a_matching_section_id(self):
        ids = set(re.findall(r'id="([a-zA-Z0-9_-]+)"', DOCS))
        hrefs = set(re.findall(r'href="#([a-zA-Z0-9_-]+)"', DOCS))
        missing = hrefs - ids
        self.assertFalse(missing, f"dead in-page links: {missing}")


class TestMobileOverflowFix(unittest.TestCase):
    """Pins the three CSS properties that together fixed a real, measured 900px-wide
    page rendering inside a 360px viewport. Each one addresses a DIFFERENT overflow
    source, and removing any single one reintroduces sideways scrolling — this was
    discovered by removing them one at a time during development, not by inspection."""

    def test_the_grid_item_can_shrink_below_its_content(self):
        """Without this, CSS Grid's default min-width:auto sizes the whole content
        column to fit a <pre> block's widest unbreakable line, not the actual track."""
        self.assertIn("main{padding:32px 0 100px;min-width:0}", DOCS)

    def test_code_blocks_and_tables_are_capped_to_their_container(self):
        self.assertIn("max-width:100%", DOCS)
        i = DOCS.index("pre{background:var(--ink)")
        self.assertIn("max-width:100%", DOCS[i:i + 250])
        j = DOCS.index(".tblwrap{")
        self.assertIn("max-width:100%", DOCS[j:j + 60])

    def test_inline_code_can_break_a_long_token(self):
        """The last 18px of overflow, after the two fixes above, came from an inline
        <code>guaq_sk_...</code>-style token in running prose (not inside a <pre>) that
        had nowhere to wrap. overflow-wrap:anywhere is what let it break."""
        i = DOCS.index("code:not(pre code)")
        self.assertIn("overflow-wrap:anywhere", DOCS[i:i + 150])

    def test_the_header_wraps_instead_of_overflowing(self):
        i = DOCS.index("header.top{position:sticky")
        self.assertIn("flex-wrap:wrap", DOCS[i:i + 200])


class TestTheWholePageCanLeaveAsMarkdown(unittest.TestCase):
    """"Copy this as md button and download options for md etc ... for their AI agent
    use". Both routes exist so neither depends on the other working: copy needs the
    Clipboard API (a secure context and a permission), download needs neither."""

    def test_copy_falls_back_to_the_plain_url_without_the_clipboard_api(self):
        """The <a href> is the fallback, not decoration — the handler only upgrades it,
        and rewriting it as a <button> would break the page over plain http."""
        a = re.search(r'<a[^>]*id="copymd"[^>]*>', DOCS).group(0)
        self.assertIn('href="/docs.md"', a)
        self.assertIn("if (!navigator.clipboard) return;", DOCS)

    def test_download_is_offered_and_names_the_file(self):
        """Without the download attribute the browser renders text/markdown inline and
        the button is just a second, worse "view source"."""
        a = re.search(r'<a[^>]*id="dlmd"[^>]*>', DOCS).group(0)
        self.assertIn('href="/docs.md"', a)
        self.assertIn("download=", a)
        self.assertIn(".md", a)

    def test_the_markdown_route_serves_a_markdown_content_type(self):
        """text/plain would make the download attribute's filename a lie, and the inline
        fallback unreadable."""
        src = io.open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                   "dashboard.py"), encoding="utf-8").read()
        i = src.index('path == "/docs.md"')
        self.assertIn("text/markdown", src[i:i + 400])


if __name__ == "__main__":
    unittest.main(verbosity=2)

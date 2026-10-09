"""/docs.md is the docs page, not a paraphrase of it.

The Markdown is converted from DOCS_HTML at request time rather than maintained beside it,
because a second copy of an API reference drifts and then someone writes code against the
stale half. That makes the converter the thing to pin: if it silently drops a section, a
table or a code block, the page still looks right and the Markdown quietly stops being the
same document.

Pure functions - imports dashboard.py's constants without starting a server.
"""
import html
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dashboard import DOCS_HTML, docs_markdown


class TestDocsMarkdown(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.md = docs_markdown()

    def test_no_html_survives(self):
        """The one failure mode that is invisible on the page: a tag rendered as text.

        `<` only ever appears legitimately in prose here (comparisons in the filter
        reference), so anything that looks like an actual tag is a converter gap.
        """
        leaked = re.findall(r"</?(?:div|span|p|h[1-4]|ul|ol|li|table|tr|td|th|a|b|code|pre)\b[^>]*>",
                            self.md)
        self.assertEqual([], leaked, "raw HTML in the Markdown")

    def test_every_section_heading_is_there(self):
        # The sidebar promises these; a reader who fetched the .md instead should get all
        # of them. Counted rather than spot-checked so a dropped <section> fails here.
        html_h2 = re.findall(r"<h2>(.*?)</h2>", DOCS_HTML, re.S)
        self.assertGreater(len(html_h2), 10)
        for h in html_h2:
            text = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", h)).strip())
            self.assertIn("## " + text, self.md, "missing section: " + text)

    def test_code_samples_are_fenced_and_intact(self):
        # The curl line is the one thing a reader will copy-paste verbatim.
        self.assertIn("```", self.md)
        self.assertIn('curl -H "Authorization: Bearer guaq_sk_..."', self.md)
        self.assertEqual(self.md.count("```") % 2, 0, "an unclosed code fence")

    def test_reference_tables_become_pipe_tables(self):
        # The filter and field references are tables; flattened to prose they are unusable,
        # which is exactly what a naive text-extraction would produce.
        self.assertGreaterEqual(len(re.findall(r"^\|[ -]+-+[ -|]*\|$", self.md, re.M)),
                                len(re.findall(r"<table", DOCS_HTML)))
        self.assertRegex(self.md, r"\|\s*Authorization header\s*\|")

    def test_endpoint_paths_are_headings(self):
        """`GET /v1/jobs` is what a reader scans this file for.

        It is a heading in every sense except the tag it happens to be written with, and
        flattened into a paragraph it is invisible to anything that reads by section.
        """
        for p in re.findall(r'endpoint-path">([^<]+)', DOCS_HTML):
            self.assertRegex(self.md, r"### [A-Z]+ " + re.escape(p.strip()))

    def test_nested_list_items_keep_their_bullets(self):
        # An <li> whose text is followed by a nested <ul> is still an item of its own list.
        # Without its marker it reads as a stray paragraph dropped between two lists.
        self.assertIn("- **What makes you allowed to take it**", self.md)
        self.assertIn("  - **Authorized**", self.md)

    def test_the_page_offers_the_file(self):
        # The converter is only reachable by a human if the page says it exists.
        self.assertIn('href="/docs.md"', DOCS_HTML)

    def test_links_are_absolute(self):
        """A relative href means nothing once the file is pasted into a chat window."""
        for href in re.findall(r"\]\(([^)]*)\)", self.md):
            self.assertRegex(href, r"^(https?://|mailto:)", href)

    def test_inline_code_keeps_its_backticks(self):
        self.assertIn("`guaq_sk_...`", self.md)

    def test_the_chrome_is_gone(self):
        # The sidebar's 20 nav links and the header buttons are navigation, not content -
        # they would read as a meaningless link dump at the top of the file.
        self.assertNotIn("For enterprise", self.md)
        self.assertNotIn("Open app", self.md)

    def test_it_is_converted_once(self):
        self.assertIs(docs_markdown(), docs_markdown())


if __name__ == "__main__":
    unittest.main(verbosity=2)

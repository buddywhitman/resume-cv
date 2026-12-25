"""Every public headline number comes from public_numbers, live or dated.

Before this, four surfaces each said something different and none said when: the blog hub
"460k+ live jobs", the MCP server and every plugin listing "about 5,000 employers", the
landing marquee "4,962+ career pages", and the landing caption shipped "42,000+" and
"4,000+" in its markup. This pins the one source and greps what a visitor or an AI host
actually reads for a count that bypasses it.
"""
import os
import pathlib
import re
import unittest

os.environ.setdefault("SKIP_DB_POOL", "1")

import public_numbers  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent.parent
ROOT = HERE.parent
TEMPLATE = (HERE / "dashboard_template.html").read_text(encoding="utf-8")

# A count of things a reader would take as our coverage: 1,000 or more of a countable noun.
COUNT = re.compile(
    r"(?<![\w.])(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?k)\+?\s+(?:live\s+|verified\s+|active\s+|open\s+|real\s+)?"
    r"(?:jobs|postings|roles|listings|positions|employers|companies|boards|employer boards|"
    r"career pages|ATS platforms|employer ATS boards|employer applicant-tracking boards)\b", re.I)
DATED = re.compile(r"\b20\d\d\b|as of", re.I)


def undated_counts(text):
    """Counts with no year or 'as of' within the same stretch of text."""
    out = []
    for m in COUNT.finditer(text):
        window = text[max(0, m.start() - 160): m.end() + 160]
        if not DATED.search(window):
            out.append(window.strip()[:200])
    return out


def visible_text(html):
    html = re.sub(r"<!--.*?-->", " ", html, flags=re.S)
    html = re.sub(r"<(script|style)\b.*?</\1>", " ", html, flags=re.S | re.I)
    return re.sub(r"<[^>]+>", " ", html)


def js_strings(html):
    code = "\n".join(re.findall(r"<script\b[^>]*>(.*?)</script>", html, flags=re.S | re.I))
    code = re.sub(r"(?m)^\s*//.*$", "", code)
    return re.findall(r"'([^'\n]{0,300})'|\"([^\"\n]{0,300})\"", code)


class FakeCursor:
    def __init__(self, rows):
        self.rows = list(rows)
        self.sql = []

    def execute(self, sql, *a):
        self.sql.append(sql)

    def fetchone(self):
        return self.rows.pop(0)


class TestTheOneSource(unittest.TestCase):
    def test_build_returns_every_published_number_with_its_time(self):
        cur = FakeCursor([(682152, 21927, 40210, 13853), (36,), (61,)])
        n = public_numbers.build(cur)
        for k in ("as_of", "live_postings", "employers", "checked_24h", "boards_live", "ats_families", "countries"):
            self.assertIn(k, n)
        self.assertEqual(n["boards_live"], 13853)
        # "Checked" means confirmed on the board, not first inserted.
        self.assertIn("COALESCE(last_seen_at, scraped_at)", cur.sql[0])
        self.assertIn("COUNT(DISTINCT target_id)", cur.sql[0])

    def test_the_dated_phrase_never_overstates(self):
        phrase = public_numbers.boards_phrase()
        self.assertIn(public_numbers.SNAPSHOT["as_of_label"], phrase)
        n = int(re.search(r"([\d,]+)", phrase).group(1).replace(",", ""))
        self.assertLessEqual(n, public_numbers.SNAPSHOT["boards"])

    def test_stats_endpoint_carries_the_full_set(self):
        src = (HERE / "dashboard.py").read_text(encoding="utf-8")
        body = src[src.index("def _build_stats_live"):src.index("def _build_taxonomy_payload")]
        self.assertIn("public_numbers.build(cur, ix)", body)
        self.assertIn('"numbers": numbers', body)


class TestStaticCopyUsesTheSnapshot(unittest.TestCase):
    def test_mcp_server_text(self):
        # guaq_mcp.py is stdlib-only and ships in the npm package, so it holds a literal;
        # this is what keeps that literal equal to the snapshot.
        import guaq_mcp
        phrase = public_numbers.boards_phrase()
        self.assertIn(phrase, guaq_mcp.INSTRUCTIONS)
        src = (HERE / "guaq_mcp.py").read_text(encoding="utf-8")
        self.assertNotIn("5,000", src)
        self.assertEqual(undated_counts(guaq_mcp.INSTRUCTIONS), [])

    def test_b2b_facts_are_the_snapshot(self):
        import b2b_pages
        for k in ("as_of", "live_postings", "boards", "employers"):
            self.assertEqual(b2b_pages.FACTS[k], public_numbers.SNAPSHOT[k])

    def test_connector_page(self):
        import connector_pages
        html = connector_pages.connectors_page("https://jobs.guaqai.me")[2]
        self.assertIn(public_numbers.boards_phrase(), html)
        self.assertEqual(undated_counts(visible_text(html)), [])

    def test_blog_hub(self):
        import dashboard
        html = dashboard.render_blog_hub()
        hero = html[html.index('class="blog-hero"'):html.index("</section>", html.index('class="blog-hero"'))]
        self.assertIn(public_numbers.boards_phrase(), hero)
        self.assertEqual(undated_counts(visible_text(hero)), [])

    def test_plugin_listings(self):
        found = []
        for p in list((ROOT / "plugins").rglob("*.json")) + list((ROOT / "plugins").rglob("*.md")):
            if "dist" in p.parts or "node_modules" in p.parts:
                continue
            text = p.read_text(encoding="utf-8", errors="ignore")
            if "5,000" in text or "约 5" in text:
                found.append(str(p.relative_to(ROOT)))
            for hit in undated_counts(text):
                found.append(f"{p.relative_to(ROOT)}: {hit}")
        self.assertEqual(found, [])


class TestLandingPage(unittest.TestCase):
    def test_no_count_in_the_markup_or_in_script_strings(self):
        self.assertEqual(undated_counts(visible_text(TEMPLATE)), [])
        hits = [a or b for a, b in js_strings(TEMPLATE) if COUNT.search(a or b)]
        self.assertEqual(hits, [])

    def test_numbers_use_the_visitors_locale(self):
        i = TEMPLATE.index("function fetchLiveLandingStats")
        j = TEMPLATE.index("function applyDailyCountText")
        body = TEMPLATE[j:i + 800]
        self.assertNotIn("en-IN", body)
        self.assertIn("fmtCount(", body)

    def test_board_count_is_boards_not_company_names(self):
        j = TEMPLATE.index("function applyDailyCountText")
        body = TEMPLATE[j:TEMPLATE.index("function fetchLiveLandingStats")]
        self.assertIn("boards_live", body)
        self.assertNotIn("total_targets", body)


if __name__ == "__main__":
    unittest.main()

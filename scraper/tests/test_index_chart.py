import json
import re
import shutil
import subprocess
import unittest

import index_chart


def series(n=40):
    return [{"d": f"2026-11-{(i % 28) + 1:02d}", "index": 100 + i * 0.3, "level": 5000 + i} for i in range(n)]


class IndexChartTests(unittest.TestCase):
    def test_static_chart_without_script(self):
        html = index_chart.render(series())
        self.assertIn('<svg class="ixh-svg"', html)
        self.assertIn('class="ixh-line"', html)
        self.assertIn('aria-label="Hiring Index', html)

    def test_series_embedded_for_the_script(self):
        html = index_chart.render(series(5))
        raw = re.search(r"data-series='([^']+)'", html).group(1).replace("&quot;", '"')
        pts = json.loads(raw)
        self.assertEqual(len(pts), 5)
        self.assertEqual(set(pts[0]), {"d", "i", "l"})

    def test_ranges_and_keyboard_help(self):
        html = index_chart.render(series())
        for lbl in ("1M", "3M", "6M", "1Y", "All"):
            self.assertIn(f">{lbl}</button>", html)
        self.assertIn('tabindex="0"', html)

    def test_empty_series_renders_nothing(self):
        self.assertEqual(index_chart.render([]), "")
        self.assertEqual(index_chart.static_svg([{"d": "2026-01-01", "index": 100}]), "")

    def test_script_parses(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        r = subprocess.run([node, "--check", "-"], input=index_chart.JS, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_index_page_uses_wide_chart_and_full_width_text(self):
        import hiring_index as hx
        from tests.test_hiring_index import snap
        body = hx.render(snap(), "https://x")["body"]
        self.assertIn('id="ixHero"', body)
        self.assertEqual(body.count('class="ixh-svg"'), 1)     # one chart, not two
        self.assertNotIn("max-width:90ch", body)
        self.assertNotIn(".mk-kpi:first-child{grid-column", body)


if __name__ == "__main__":
    unittest.main()

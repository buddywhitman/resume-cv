"""Design brief I3: empty tables looked broken (column headers above "Nothing matches", then a
Download CSV button) and two tables had blank header cells. An empty table or chart is now one
block that says why it is empty and when it fills, with no headers and no export.
"""
import json
import os
import shutil
import subprocess
import unittest

TPL = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "dashboard_template.html"), encoding="utf-8").read()


def _fn(name):
    i = TPL.index("function %s(" % name)
    return TPL[i:TPL.index("\n}\n", i) + 2]


class TestEmptyStates(unittest.TestCase):
    def test_empty_table_has_no_headers_or_export(self):
        t = _fn("iaTable")
        self.assertIn("if (!data.length) { el.innerHTML = iaEmptyState(opts); return; }", t)
        self.assertNotIn("class='intel-note'>\" + esc(opts.empty || \"Nothing matches.\")", t)
        self.assertIn("if (!rows || !rows.length) return;", _fn("iaCsvBtn"))

    def test_empty_chart_and_heatmap_use_the_same_block(self):
        self.assertIn("iaEmptyState({ empty: opts.empty || \"No data in this window yet.\", win: opts.win", _fn("iaLine"))
        h = _fn("iaHeat")
        self.assertIn("if (!rowKeys.length || !colKeys.length) { el.innerHTML = iaEmptyState(o); return; }", h)
        self.assertIn("<span class='sr-only'>Row</span>", h, "the corner header cell is never blank (axe empty-table-header)")

    def test_windowed_tables_pass_their_window(self):
        for tag in ('csv: "country_movers"', 'csv: "surges_"', 'csv: "declines_"', 'csv: "geography_"', 'csv: tag + "_emerging"'):
            i = TPL.index(tag)
            self.assertIn("win: d", TPL[i:i + 200], tag)

    def test_no_dashed_empty_box(self):
        i = TPL.index(".ia-empty{")
        self.assertNotIn("dashed", TPL[i:TPL.index("}", i)], "dashed borders mean 'estimate' in this design")

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_when_it_fills(self):
        js = ("var esc = function(s){ return String(s); };" + _fn("iaDayAfter") + _fn("iaWhen") + _fn("iaEmptyState") +
              "console.log(JSON.stringify([iaWhen({as_of:'2026-12-02'}), iaWhen({as_of:'2026-12-31', since:'2026-12-24'}), iaWhen(null),"
              " iaEmptyState({}), iaEmptyState({empty:'No dataset has been built on this server yet.'})]));")
        a, b, c, d, e = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)
        self.assertEqual(a, "Needs two daily snapshots. The first was taken 2 Dec, so this fills on 3 Dec.")
        self.assertEqual(b, "Compares 24 Dec with 31 Dec. The next snapshot is taken on 1 Jan.")
        self.assertEqual(c, "")
        self.assertIn("Widen the filters above", d)
        self.assertNotIn("Widen", e, "a caller's own reason is not followed by an unrelated hint")


if __name__ == "__main__":
    unittest.main(verbosity=2)

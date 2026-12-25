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


class TestCsvCarriesItsSource(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_every_row_has_date_window_basis_and_reason(self):
        flags = TPL[TPL.index("var IA_GFLAGS = {"):]
        js = ("var IA = {histDays: 30}; function iaNice(s){ return s; } var IA_NORANK = {below_min_roles: 'below the minimum'};" + flags[:flags.index("\n") + 1] +
              TPL[TPL.index("function iaGrowthWhy("):].split("\n")[0] + "\n" + TPL[TPL.index("function iaToday("):].split("\n")[0] + "\n" + _fn("iaCsvCell") + _fn("iaCsvText") + """
            var cols = [{key: 'company', label: 'Company'}, {key: 'g', label: '30-day'}];
            var meta = {as_of: '2026-12-25T01:00:00Z', growth_basis: {scope: 'slice', label: 'India', since: '2026-11-25'}};
            console.log(JSON.stringify(iaCsvText(cols, [{company: '=HYPERLINK("x")', g: -0.25}, {company: '@cmd, "a"', g: null, growth_flag: 'thin_base'},
              {company: '-5% Ltd', g: null, growth_flag: 'plan_window'}], meta).split('\\n')));""")
        rows = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)
        self.assertEqual(rows[0], '"Company","30-day",as_of,window_start,basis,blank_reason')
        tail = '"2026-12-25","2026-11-25","counts: live roles; change: same-store, India",'
        self.assertEqual(rows[1], '"\'=HYPERLINK(""x"")",-0.25,' + tail)                       # number plain, formula inert
        self.assertEqual(rows[2], '"\'@cmd, ""a""",,' + tail + '"base too small"')
        self.assertEqual(rows[3], '"\'-5% Ltd",,' + tail + '"your plan shows 30 days of history"')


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

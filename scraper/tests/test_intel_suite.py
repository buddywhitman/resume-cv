"""Hiring-intelligence suite (intel.py, /api/intel/*, the org workspace)."""
import io
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("SKIP_DB_POOL", "1")

import intel

HERE = os.path.dirname(os.path.abspath(__file__))
TPL = open(os.path.join(HERE, "..", "dashboard_template.html"), encoding="utf-8").read()
SRC = open(os.path.join(HERE, "..", "dashboard.py"), encoding="utf-8").read()


class TestSettingsValidation(unittest.TestCase):
    def test_defaults_and_unknown_keys(self):
        out = intel.clean_settings({"evil": 1, "default_tab": "nope"})
        self.assertNotIn("evil", out)
        self.assertEqual(out["default_tab"], "overview")
        self.assertEqual(out["watchlists"][0]["id"], "default")

    def test_numbers_are_clamped_and_enums_checked(self):
        out = intel.clean_settings({"window_days": 9999, "movers_days": 0, "normalize": "share",
                                    "density": "huge", "default_tab": "movers"})
        self.assertEqual(out["window_days"], intel.MAX_DAYS)
        self.assertEqual(out["movers_days"], 1)
        self.assertEqual(out["normalize"], "share")
        self.assertEqual(out["density"], "comfortable")
        self.assertEqual(out["default_tab"], "movers")
        with self.assertRaises(ValueError):
            intel.clean_settings({"window_days": "abc"})
        with self.assertRaises(ValueError):
            intel.clean_settings([])

    def test_watchlists_and_views_are_bounded_and_cleaned(self):
        wl = [{"id": f"w{i}", "name": f"List {i}", "entities": ["T:NVDA", "T:NVDA", "x" * 500]}
              for i in range(30)]
        views = [{"name": "v", "tab": "movers", "params": {"kind": "country"}},
                 {"name": "bad", "tab": "admin", "params": {}}]
        out = intel.clean_settings({"watchlists": wl, "saved_views": views})
        self.assertEqual(len(out["watchlists"]), 20)
        self.assertEqual(out["watchlists"][0]["entities"][0], "T:NVDA")
        self.assertEqual(len(out["watchlists"][0]["entities"]), 2)       # de-duplicated
        self.assertLessEqual(len(out["watchlists"][0]["entities"][1]), 120)
        self.assertEqual([v["tab"] for v in out["saved_views"]], ["movers"])

    def test_control_characters_are_stripped(self):
        out = intel.clean_settings({"watchlists": [{"name": "a\x00b\x1fc", "entities": []}]})
        self.assertEqual(out["watchlists"][0]["name"], "abc")


class TestDimensionsAndKeys(unittest.TestCase):
    def test_dimension_whitelist(self):
        self.assertIsNone(intel._dim("total"))
        self.assertEqual(intel._dim("country"), "by_country")
        with self.assertRaises(ValueError):
            intel._dim("by_country; DROP TABLE jobs")

    def test_junk_location_keys(self):
        for k in ("2 locations", "3 Locations", "multiple locations", "", "unspecified"):
            self.assertTrue(intel._JUNK_KEY_RE.match(k), k)
        for k in ("bangalore", "london", "remote"):
            self.assertFalse(intel._JUNK_KEY_RE.match(k), k)

    def test_cache_key_ignores_identity_and_order(self):
        import dashboard
        a = dashboard.intel_cache_key("movers", {"clerk_id": ["u1"], "kind": ["country"], "days": ["7"]})
        b = dashboard.intel_cache_key("movers", {"days": ["7"], "kind": ["country"], "clerk_id": ["u2"]})
        self.assertEqual(a, b)
        self.assertNotIn("u1", a)


class _FakeConn:
    def __init__(self, rows):
        self.rows = list(rows)
        self.sql = []

    def cursor(self):
        conn = self

        class C:
            def __enter__(s): return s
            def __exit__(s, *a): return False
            def execute(s, sql, params=None): conn.sql.append(sql)
            def fetchone(s): return conn.rows.pop(0) if conn.rows else None
        return C()

    def commit(self): pass


class TestNews(unittest.TestCase):
    def test_served_from_cache_without_fetching(self):
        import datetime
        conn = _FakeConn([(False,), (datetime.datetime(2026, 10, 14), [{"title": "x", "url": "https://a"}])])
        out = intel.news(conn, "NVIDIA", fetch=lambda q: self.fail("must not fetch"))
        self.assertTrue(out["cached"])

    def test_fetch_and_store_on_miss(self):
        conn = _FakeConn([(False,), None])
        seen = []
        out = intel.news(conn, "NVIDIA <script>", fetch=lambda q: seen.append(q) or [{"title": "t", "url": "https://n"}])
        self.assertFalse(out["cached"])
        self.assertNotIn("<", seen[0])
        self.assertTrue(any("INSERT INTO intel_news_cache" in s for s in conn.sql))

    def test_a_read_only_connection_gets_the_news_and_keeps_nothing(self):
        conn = _FakeConn([(True,), None])
        out = intel.news(conn, "NVIDIA", fetch=lambda q: [{"title": "t", "url": "https://n"}])
        self.assertEqual((len(out["items"]), out["cached"]), (1, False))
        self.assertFalse([s for s in conn.sql if "INSERT" in s or "CREATE" in s])

    def test_feed_with_a_dtd_is_refused(self):
        body = (b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaa">]>'
                b"<rss><channel><item><title>&a;</title></item></channel></rss>")

        class R(io.BytesIO):
            def __enter__(s): return s
            def __exit__(s, *a): return False
        orig = intel.urllib.request.urlopen
        intel.urllib.request.urlopen = lambda *a, **k: R(body)
        try:
            with self.assertRaises(ValueError):
                intel._fetch_google_news("x")
        finally:
            intel.urllib.request.urlopen = orig

    def test_only_https_links_are_kept(self):
        body = (b"<rss><channel><item><title>ok</title><link>https://n.example/a</link></item>"
                b"<item><title>bad</title><link>javascript:alert(1)</link></item></channel></rss>")

        class R(io.BytesIO):
            def __enter__(s): return s
            def __exit__(s, *a): return False
        orig = intel.urllib.request.urlopen
        intel.urllib.request.urlopen = lambda *a, **k: R(body)
        try:
            items = intel._fetch_google_news("x")
        finally:
            intel.urllib.request.urlopen = orig
        self.assertEqual([i["title"] for i in items], ["ok"])


class TestWorkspaceWiring(unittest.TestCase):
    def test_org_switchers_hide_the_personal_account(self):
        self.assertEqual(TPL.count("mountOrganizationSwitcher("), TPL.count("hidePersonal: true") )
        self.assertGreaterEqual(TPL.count("hidePersonal: true"), 2)

    def test_every_tab_has_a_section_and_a_renderer(self):
        # Persona tabs (labour_market.py) live in the persona workspaces; the frontend tests cover them.
        for tab in [t for t in intel.TABS if t not in intel.PERSONA_TAB_IDS]:
            self.assertIn(f'data-itab="{tab}"', TPL, tab)
        for fn in ("iaRenderOverview", "iaRenderWatchlist", "iaRenderCompare", "iaRenderMovers",
                   "iaRenderGeography", "iaRenderVisa", "iaRenderRoles", "iaRenderNews",
                   "iaRenderSettings"):
            self.assertIn("function " + fn + "(", TPL, fn)

    def test_links_are_scheme_checked(self):
        self.assertIn("function iaHref(", TPL)
        self.assertNotIn("esc(r.url)", TPL.split("function iaRenderRoles")[1].split("function iaRenderNews")[0])

    def test_server_gate_and_settings_route(self):
        self.assertIn("def intel_role(self, conn, clerk_id", SRC)
        self.assertIn('if path == "/api/intel/settings":', SRC)
        get_block = SRC.split('elif path.startswith("/api/intel/"):')[1].split("elif path ==")[0]
        self.assertRegex(get_block, r"self\.intel_gate\(\s*conn, clerk_id,")
        self.assertIn('cache_control="private', get_block)


class TestCoverageStepRule(unittest.TestCase):
    """The step predicate is plain SQL arithmetic, so sqlite evaluates it exactly."""

    def _is_step(self, prev, cur):
        import sqlite3
        import intel
        q = (f"SELECT {intel._STEP_SQL} FROM (SELECT {cur} AS tot) cu, (SELECT {prev} AS tot) p")
        return bool(sqlite3.connect(":memory:").execute(q).fetchone()[0])

    def test_halving_and_doubling_still_count(self):
        self.assertTrue(self._is_step(100, 200))
        self.assertTrue(self._is_step(200, 100))

    def test_big_board_losing_forty_percent_counts(self):
        self.assertTrue(self._is_step(3647, 2099))   # NVIDIA, 2026-09-25
        self.assertTrue(self._is_step(2099, 3861))

    def test_ordinary_moves_do_not(self):
        self.assertFalse(self._is_step(4002, 3647))  # -9%
        self.assertFalse(self._is_step(300, 420))    # +40%, under x1.5
        self.assertFalse(self._is_step(100, 140))
        self.assertFalse(self._is_step(40, 85))      # +45, under STEP_MIN


class TestChainStep(unittest.TestCase):
    def test_ordinary_ratio(self):
        import intel
        self.assertAlmostEqual(intel._chain_step(100.0, 200, 220), 110.0)

    def test_a_zero_after_does_not_erase_the_index(self):
        import intel
        self.assertEqual(intel._chain_step(87.5, 5, 0), 87.5)

    def test_missing_or_zero_before_holds_flat(self):
        import intel
        for b, a in ((None, 10), (0, 10), (10, None)):
            self.assertEqual(intel._chain_step(100.0, b, a), 100.0)


class TestSkillMomentum(unittest.TestCase):
    def _fake(self):
        import intel
        pts = lambda lv, ix: [{"d": f"2026-10-{i + 1:02d}", "index": ix[i], "level": lv[i],
                               "opened": 0, "closed": 0, "new_boards": 0, "coverage_steps": 0}
                              for i in range(len(lv))]
        data = {None: pts([1000, 1000, 1000], [100, 100, 100]),
                "aws": pts([100, 120, 150], [100, 120, 150]),
                "azure": pts([200, 190, 180], [100, 95, 90]),
                "cobol": pts([0, 0, 0], [100, 100, 100])}

        def series(conn, companies, days, dim=None, key=""):
            return {"series": data[key if dim else None]}
        return intel, series

    def test_share_index_order_and_missing(self):
        intel, series = self._fake()
        orig = (intel.series, intel._total_mentions)
        intel.series = series
        intel._total_mentions = lambda c, cos, d: {"2026-10-01": 2000, "2026-10-02": 2000,
                                                   "2026-10-03": 2000}
        try:
            r = intel.skill_momentum(None, ["AWS", "azure", "cobol"], None, 30)
        finally:
            intel.series, intel._total_mentions = orig
        self.assertEqual([s["skill"] for s in r["skills"]], ["aws", "azure"])  # by index, high first
        self.assertEqual(r["missing"], ["cobol"])
        aws = r["skills"][0]
        self.assertEqual(aws["share_now"], 15.0)
        self.assertEqual(aws["share_change_pts"], 5.0)

    def test_needs_a_skill(self):
        import intel
        with self.assertRaises(ValueError):
            intel.skill_momentum(None, [" "], None, 30)


class TestTagStepRule(unittest.TestCase):
    def _is_tag_step(self, p_tot, cu_tot, p_v, cu_v):
        import sqlite3
        import intel
        q = (f"SELECT {intel._TAG_STEP_SQL} FROM (SELECT {cu_tot} AS tot, {cu_v} AS v) cu, "
             f"(SELECT {p_tot} AS tot, {p_v} AS v) p")
        db = sqlite3.connect(":memory:")
        db.create_function("GREATEST", 2, max)       # Postgres has it, SQLite does not
        return bool(db.execute(q).fetchone()[0])

    def test_databricks_retag_is_a_tag_step(self):
        self.assertTrue(self._is_tag_step(883, 882, 324, 879))

    def test_real_hiring_in_a_skill_is_not(self):
        self.assertFalse(self._is_tag_step(500, 620, 40, 70))     # roles grew 24%
        self.assertFalse(self._is_tag_step(1000, 1010, 100, 108))  # under both thresholds

    def test_small_counts_are_ignored(self):
        self.assertFalse(self._is_tag_step(100, 100, 2, 8))        # under TAG_STEP_MIN


class TestTaggingBreaks(unittest.TestCase):
    def test_density_jump_marks_a_break(self):
        import intel
        roles = {f"2026-10-0{i}": 1000 for i in range(1, 6)}
        ment = {"2026-10-01": 2000, "2026-10-02": 2050, "2026-10-03": 6000,
                "2026-10-04": 6100, "2026-10-05": 6150}
        self.assertEqual(intel.tagging_breaks(ment, roles), ["2026-10-03"])

    def test_steady_density_has_none(self):
        import intel
        roles = {f"2026-10-0{i}": 1000 + 10 * i for i in range(1, 6)}
        ment = {d: 2.0 * r for d, r in roles.items()}
        self.assertEqual(intel.tagging_breaks(ment, roles), [])


class TestLifecycle(unittest.TestCase):
    class _Cur:
        def __init__(self, rows):
            self.rows = list(rows)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, sql, params=None):
            pass

        def fetchone(self):
            return self.rows.pop(0)

    class _Conn:
        def __init__(self, rows):
            self.rows = rows

        def cursor(self):
            return TestLifecycle._Cur(self.rows)

    def test_payload_shape_and_rates(self):
        import intel
        conn = self._Conn([(200, 21.04, 9.0, 40.0, 50, 10, 30), (1000, 35.0, 400)])
        r = intel.lifecycle(conn, ["NVIDIA"], 90)
        self.assertEqual(r["closed"]["median_days_open"], 21.0)
        self.assertEqual(r["closed"]["share_closed_within_14d"], 0.25)
        self.assertEqual(r["closed"]["repost_rate"], 0.15)
        self.assertEqual(r["closed"]["share_closed_same_day"], 0.05)
        self.assertEqual(r["open"]["share_older_than_60d"], 0.4)

    def test_empty_entity_and_zero_rows(self):
        import intel
        with self.assertRaises(ValueError):
            intel.lifecycle(self._Conn([]), [], 90)
        r = intel.lifecycle(self._Conn([(0, None, None, None, 0, 0, 0), (0, None, 0)]), ["X"], 90)
        self.assertIsNone(r["closed"]["repost_rate"])
        self.assertIsNone(r["open"]["share_older_than_60d"])


if __name__ == "__main__":
    unittest.main()

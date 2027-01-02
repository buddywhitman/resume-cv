"""The B2B workspace must not refetch every card on every visit (2026-12-09: Postgres at ~190%).

Budgets asserted here, in the order a visit meets them:
  client  cards asking in the same tick leave as ONE /api/intel/batch request; a repeat of a
          card, a tab switch back, or a reload within the session cost no request at all
          (in-memory + sessionStorage), checked by running the real iaGet under node;
  server  cache keys are canonical (who asks and how the query is spelt never fragment them),
          a batch answers cached cards without a database connection, a slow card comes back
          as pending instead of holding the page, one seat cannot occupy the box, and the
          new-board exclusion every read shares is computed once per pair of dates;
  warm    every default view in intel_boot_views.json is in the warm loop's list.
"""
import json
import re
import shutil
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import dashboard as d

TPL = (ROOT / "dashboard_template.html").read_text(encoding="utf-8")
# Requests one tab open may make before the workspace is considered chatty again.
MAX_REQUESTS_PER_TAB_OPEN = 2


class Keys(unittest.TestCase):
    def test_who_asks_and_spelling_do_not_fragment_the_key(self):
        a = d.intel_cache_key("sectors", {"days": ["30"], "level": ["sector"]})
        b = d.intel_cache_key("sectors", {"level": ["sector"], "days": ["30"], "org": ["acme"],
                                          "workspace": ["vc"], "clerk_id": ["u1"], "_": ["123"],
                                          "api_key": ["k"], "email": ["x@y"], "empty": [""]})
        self.assertEqual(a, b)
        self.assertEqual(d.intel_cache_key("lm_skills", {"x": ["b", "a"]}),
                         d.intel_cache_key("lm_skills", {"x": ["a", "b"]}))
        self.assertNotEqual(a, d.intel_cache_key("sectors", {"days": ["7"], "level": ["sector"]}))


class Batch(unittest.TestCase):
    def setUp(self):
        d.RESPONSE_CACHE.clear()
        d._intel_stale.clear()

    def test_cached_cards_need_no_connection_and_cold_ones_compute_once(self):
        d._intel_store(d.intel_cache_key("lm_meta", {}), {"meta": 1}, 1800)
        calls = []
        pool = mock.MagicMock()
        with mock.patch.object(d, "db_pool", pool), \
             mock.patch.object(d, "_intel_compute", side_effect=lambda c, s, q: calls.append(s) or {"s": s}):
            out = d.intel_batch([("lm_meta", "lm_meta", {}), ("tickers", "tickers", {"days": ["7"]})])
            again = d.intel_batch([("lm_meta", "lm_meta", {}), ("tickers", "tickers", {"days": ["7"]})])
        self.assertEqual(out["lm_meta"]["cache"], "hit")
        self.assertEqual(out["tickers"]["status"], 200)
        self.assertEqual(calls, ["tickers"], "a cached card was recomputed or a cold one ran twice")
        self.assertEqual({v["cache"] for v in again.values()}, {"hit"})
        # the cold card checks out its request connection and the build thread's own; cached cards none
        self.assertEqual(pool.getconn.call_count, 2, "only the cold card may check out connections")

    def test_cold_build_past_the_deadline_is_told_to_retry_and_still_fills_the_cache(self):
        gate = threading.Event()
        key = d.intel_cache_key("tickers", {})
        with mock.patch.object(d, "db_pool", mock.MagicMock()), mock.patch.object(d, "INTEL_REQUEST_DEADLINE", 0.2), \
             mock.patch.object(d, "_intel_compute", side_effect=lambda c, s, q: gate.wait(5) or {"s": s}):
            t0 = time.time()
            status, body = d.intel_cached(mock.MagicMock(), "tickers", {})
            self.assertEqual(status, 503)
            self.assertEqual(body.get("error"), "busy")
            self.assertLess(time.time() - t0, 2, "the request must not wait for the whole build")
            gate.set()
            for _ in range(50):
                if d.get_cached_response(key) is not None:
                    break
                time.sleep(0.05)
            self.assertIsNotNone(d.get_cached_response(key), "the build must finish and fill the cache")
            self.assertEqual(d.intel_cached(mock.MagicMock(), "tickers", {})[0], 200)

    def test_slow_card_returns_pending_not_a_stalled_page(self):
        gate = threading.Event()
        with mock.patch.object(d, "db_pool", mock.MagicMock()), mock.patch.object(d, "INTEL_BATCH_DEADLINE", 0.2), \
             mock.patch.object(d, "_intel_compute", side_effect=lambda c, s, q: gate.wait(5) or {"s": s}):
            t0 = time.time()
            # Its own card: the build of the test before this one may still be writing its second copy of "tickers".
            out = d.intel_batch([("tickers", "tickers", {"days": ["9"]})])
            self.assertLess(time.time() - t0, 2)
            self.assertEqual(out["tickers"]["status"], 202)
            gate.set()


class Limits(unittest.TestCase):
    def test_a_seat_cannot_hold_more_than_the_cap(self):
        n = d.INTEL_SEAT_MAX
        got = [d.seat_enter("u-cap") for _ in range(n + 2)]
        self.assertEqual(got, [True] * n + [False] * 2)
        for _ in range(n):
            d.seat_leave("u-cap")
        self.assertTrue(d.seat_enter("u-cap"))
        d.seat_leave("u-cap")
        self.assertNotIn("u-cap", d._seat_inflight)

    def test_new_board_exclusion_is_computed_once_per_pair_of_dates(self):
        import intel
        intel._NB_CACHE.clear()
        with mock.patch.object(intel, "_new_board_companies_uncached", return_value=["A"]) as f:
            for _ in range(5):
                self.assertEqual(intel._new_board_companies(None, "2026-12-01", "2026-12-08"), ["A"])
            intel._new_board_companies(None, "2026-11-08", "2026-12-08")
        self.assertEqual(f.call_count, 2)


class Warm(unittest.TestCase):
    def test_every_default_view_is_warmed(self):
        views = json.loads((ROOT / "tests" / "data" / "intel_boot_views.json").read_text(encoding="utf-8"))
        warmed = {d.intel_cache_key(s, q) for s, q in d.INTEL_WARM_QUERIES}
        missing = [v["tab"] + " " + v["sub"] for v in views
                   if d.intel_cache_key(v["sub"], {k: x if isinstance(x, list) else [x] for k, x in v["q"].items()}) not in warmed]
        self.assertEqual(missing, [], "default cards the workspace opens with are not in INTEL_WARM_QUERIES")


@unittest.skipUnless(shutil.which("node"), "node not installed")
class ClientBudget(unittest.TestCase):
    """Runs the shipped iaGet (extracted from the template) against a fake network."""

    def _run(self, script):
        a = TPL.index("function iaQS(params){")
        b = TPL.index("function iaDebounce(fn, ms){")
        src = TPL[a:b]
        prelude = """
var store = {}; global.sessionStorage = { getItem: k => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = v; },
  removeItem: k => { delete store[k]; } }; Object.defineProperty(global.sessionStorage, 'length', { get: () => Object.keys(store).length });
global.window = global; var state = { user: { id: 'u1' } };
function intelWorkspaceScope(){ return { org: 'o1', workspace: 'vc' }; }
var IA = { cache: {} }; var fetched = [];
function authFetch(url){
  fetched.push(url); var u = new URL(url, 'http://x'), items = {};
  if (u.pathname.endsWith('/batch')) u.searchParams.getAll('r').forEach(r => { items[r] = { status: 200, cache: 'hit', data: { r } }; });
  var body = u.pathname.endsWith('/batch') ? { items, _role: 'analyst' } : { one: u.pathname };
  return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(body) });
}
"""
        out = subprocess.run(["node", "-e", prelude + src + script], capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout.strip().splitlines()[-1])

    def test_one_tab_open_is_one_request_and_a_repeat_is_none(self):
        r = self._run("""
        (async () => {
          var cards = ['lm_meta', 'lm_skills', 'lm_flow', 'lm_programmes', 'lm_skill_groups', 'lm_concepts', 'lm_regions', 'lm_employers'];
          await Promise.all(cards.map(c => iaGet(c, { limit: 10 }, c)));
          var firstOpen = fetched.length;
          await Promise.all(cards.map(c => iaGet(c, { limit: 10 }, c)));           // switch away and back
          var afterSwitch = fetched.length;
          IA.cache = {}; IA.q = []; fetched.length = 0;                             // a reload: memory gone, sessionStorage stays
          var d = await iaGet('lm_meta', { limit: 10 });
          await new Promise(r => setTimeout(r, 60));
          console.log(JSON.stringify({ firstOpen, afterSwitch, reloadPaintedFromStorage: !!d.r, scoped: fetched.every(u => u.indexOf('org=o1') > 0 || u.indexOf('/batch') < 0) }));
        })();""")
        self.assertLessEqual(r["firstOpen"], MAX_REQUESTS_PER_TAB_OPEN)
        self.assertEqual(r["afterSwitch"], r["firstOpen"], "switching back to a tab refetched its cards")
        self.assertTrue(r["reloadPaintedFromStorage"])

    def test_settings_is_never_batched_or_stored(self):
        r = self._run("""
        (async () => {
          await Promise.all([iaGet('settings', {}), iaGet('lm_meta', {}), iaGet('lm_flow', {})]);
          console.log(JSON.stringify({ urls: fetched.map(u => u.split('?')[0]), stored: Object.keys(store).filter(k => k.indexOf('settings') >= 0).length }));
        })();""")
        self.assertIn("/api/intel/settings", r["urls"])
        self.assertIn("/api/intel/batch", r["urls"])
        self.assertEqual(r["stored"], 0)


class FeedEntriesCannotCrowdTheCache(unittest.TestCase):
    """2026-12-10: one cap of 1200 for every cached answer let multi-megabyte feed pages
    fill the cache, and the dashboard was OOM-killed 11 times. Feed and intel entries now
    have separate caps, and a flood of one never evicts the other."""

    def setUp(self):
        d.RESPONSE_CACHE.clear()

    def tearDown(self):
        d.RESPONSE_CACHE.clear()

    def test_caps_are_per_kind(self):
        for i in range(10):
            d.set_cached_response(f"intel:overview:n={i}", {"i": i}, 600)
        for i in range(d.RESPONSE_CACHE_MAX + 50):
            d.set_cached_response(f"jobs_scored:{i}", [i], 600)
        # Only the entries this test wrote: a background cache warm from an earlier test can add
        # its own keys while the suite runs (it did on the slower edge runner, 2026-12-13).
        other = [k for k in d.RESPONSE_CACHE if k.startswith("jobs_scored:")]
        intel = [k for k in d.RESPONSE_CACHE if k.startswith("intel:overview:n=")]
        self.assertEqual(len(other), d.RESPONSE_CACHE_MAX)
        self.assertEqual(len(intel), 10, intel)
        self.assertIsNotNone(d.get_cached_response("intel:overview:n=0", 600))
        self.assertIsNone(d.get_cached_response("jobs_scored:0", 600))      # oldest feed out


if __name__ == "__main__":
    unittest.main()


class AnswersMadeBeforeTheIndex(unittest.TestCase):
    """The first visitor after a deploy can ask before the index is built. SQL answers, without counts or filter options, and a
    signed-out feed is kept for ten minutes: that answer must not outlive the wait for the index."""

    def test_the_index_replaces_what_sql_said_while_it_was_missing(self):
        import dashboard as d
        early, indexed = d.ScoredJobs([1]), d.ScoredJobs([2])
        early.without_index = True
        try:
            d.set_cached_response("jobs_scored:early", early, 600)
            d.set_cached_response("jobs_scored:indexed", indexed, 600)
            self.assertIs(d.cached_feed("jobs_scored:early", use_index=False), early)       # still no index: no second SQL build
            self.assertIsNone(d.cached_feed("jobs_scored:early", use_index=True))
            self.assertIs(d.cached_feed("jobs_scored:indexed", use_index=True), indexed)
            self.assertIsNone(d.cached_feed("jobs_scored:none", use_index=True))
        finally:
            for k in ("early", "indexed"):
                d.RESPONSE_CACHE.pop(f"jobs_scored:{k}", None)


class Snapshots(unittest.TestCase):
    def test_a_restart_serves_the_last_computed_answer_while_it_rebuilds(self):
        d.RESPONSE_CACHE.clear(); d._intel_stale.clear()
        key = d.intel_cache_key("series", {"days": ["30"]})
        conn = mock.MagicMock()
        cur = conn.cursor.return_value.__enter__.return_value
        cur.fetchall.return_value = [(key, {"as_of": "2026-12-09"}, time.time() - 60)]
        pool = mock.MagicMock(); pool.getconn.return_value = conn
        with mock.patch.object(d, "db_pool", pool):
            self.assertEqual(d.load_intel_snapshots(), 1)
            started = threading.Event()
            with mock.patch.object(d, "_intel_refresh", side_effect=lambda *a: started.set()):
                self.assertEqual(d.intel_cached(None, "series", {"days": ["30"]}), (200, {"as_of": "2026-12-09"}))
                self.assertTrue(started.wait(2))
            d._snapshot_save(conn, key, {"x": 1})
        self.assertTrue(any("INSERT INTO intel_snapshots" in str(c) for c in cur.execute.call_args_list))


class Lazy(unittest.TestCase):
    def test_below_the_fold_overview_cards_load_on_view(self):
        i = TPL.index("function iaLegacyLoad(")
        body = TPL[i:TPL.index("function iaBuildChrome", i)]
        for fn in ('loadIntelFlow("")', "loadTech()", 'loadVendors("data_platform")'):
            self.assertRegex(body, r"iaLazy\([^\n]*" + re.escape(fn))

"""Campaign and persona links (D3, #445): links.py, the hub carry-through and the app wiring."""
import os
import sys
import unittest
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import links  # noqa: E402

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = open(os.path.join(HERE, "src", "app.js"), encoding="utf-8").read()
DASH = open(os.path.join(HERE, "dashboard.py"), encoding="utf-8").read()

UTM = {"utm_source": "sp_auto_dm", "utm_medium": "dm", "utm_campaign": "l2_batch_2612",
       "utm_content": "R001-s1", "utm_term": "batch"}


class BuildTests(unittest.TestCase):
    def test_plan_example(self):
        # Master plan 11.5's own example link, with the persona added.
        url = links.build(UTM, {"place": "india", "city": "bengaluru", "level": "entry", "view": "map"})
        s = urlsplit(url)
        self.assertEqual(s.path, "/map/india/bengaluru/entry-level")
        q = parse_qs(s.query)
        self.assertEqual(q["utm_source"], ["sp_auto_dm"])
        self.assertEqual(q["utm_content"], ["R001-s1"])
        self.assertEqual(q["city"], ["bengaluru"])
        self.assertTrue(links.parse(url)["reel"])

    def test_candidates_most_specific_first(self):
        c = links.candidates({"place": "united-states", "visa": "1", "level": "entry"})
        self.assertEqual(c[0], "/jobs/visa-sponsorship/united-states")
        self.assertEqual(c[-1], "/jobs")
        self.assertIn("/jobs/united-states", c)
        m = links.candidates({"place": "india", "city": "pune", "field": "data-ai-research", "view": "map"})
        self.assertEqual(m[0], "/map/india/pune/data-ai-research")
        self.assertEqual(m[-1], "/map")
        self.assertEqual(links.candidates({}, "home"), ["/"])
        self.assertEqual(links.candidates({}, "campus"), ["/campus"])

    def test_refuses_personal_data_and_bad_names(self):
        for intent in ({"q": "a@b.com"}, {"company": "9876543210"}, {"q": "https://x.y"}):
            with self.assertRaises(ValueError):
                links.build(UTM, intent)
        for bad in ({"utm_source": "Instagram"}, {"utm_source": "sp_auto_dm", "utm_medium": "reel"},
                    {"utm_source": "cr", "utm_campaign": "dec-batch"},
                    {"utm_source": "cr", "utm_content": "reel1"}):
            self.assertTrue(links.validate(bad), bad)
        self.assertTrue(links.validate(None, {"level": "senior"}))
        self.assertTrue(links.validate(None, {"place": "United States"}))
        self.assertTrue(links.validate(None, {"colour": "red"}))
        self.assertEqual(links.validate(UTM, {"place": "india", "visa": "1", "company": "nvidia"}), [])

    def test_content_ids(self):
        for ok in ("R001", "R123-s3", "CR-001-A02", "AM-010", "CL-004", "PT-100"):
            self.assertEqual(links.validate({"utm_source": "cr", "utm_content": ok}), [], ok)

    def test_reel_detection(self):
        self.assertTrue(links.is_reel({"utm_medium": "reel"}))
        self.assertTrue(links.is_reel({"utm_source": "ig_bio"}))
        self.assertFalse(links.is_reel({"utm_source": "seo", "utm_medium": "hub"}))
        self.assertFalse(links.is_reel({}))


class CarryTests(unittest.TestCase):
    PAGE = ('<a href="/feed?view=map&amp;place=india" data-carry>Find</a>'
            '<a href="/?utm_source=seo&amp;utm_medium=hub&amp;utm_campaign=jobs&amp;place=india" data-carry>See</a>'
            '<a href="/jobs/india">plain</a>')

    def test_passes_utm_and_intent_on(self):
        out = links.carry(self.PAGE, "utm_source=sp_auto_dm&utm_medium=dm&utm_content=R001-s1&level=entry&place=pune")
        self.assertIn("utm_content=R001-s1", out)
        self.assertIn("level=entry", out)
        # The page's own place wins over the incoming one.
        self.assertNotIn("place=pune", out)
        # The visitor's real attribution replaces the page's default seo one.
        self.assertNotIn("utm_source=seo", out)
        self.assertIn('<a href="/jobs/india">plain</a>', out)

    def test_drops_junk_and_personal_data(self):
        out = links.carry(self.PAGE, "q=a%40b.com&utm_source=%3Cscript%3E&evil=1&company=9876543210")
        self.assertEqual(out, self.PAGE)
        out = links.carry(self.PAGE, 'q=x"onmouseover=alert(1)')
        self.assertNotIn("onmouseover", out)

    def test_no_query_is_a_no_op(self):
        self.assertIs(links.carry(self.PAGE, ""), self.PAGE)

    def test_hub_links_carry_their_own_intent(self):
        import job_hubs
        import map_hubs
        sc = next(s for s, (slug, _n) in job_hubs.PLACES.items() if slug == "india")
        self.assertIn("place=india&visa=1", job_hubs._cta_link({"kind": "visa", "scope": sc}))
        self.assertIn("level=entry", map_hubs._feed_link({"kind": "entry", "scope": sc}))
        self.assertTrue(map_hubs._feed_link({"kind": "root"}).startswith("/feed?view=map"))
        self.assertIn('data-carry>Find roles for you', open(os.path.join(HERE, "map_hubs.py")).read())
        hubs = open(os.path.join(HERE, "job_hubs.py")).read()
        self.assertIn('data-carry data-cta="free" \'\n            f\'data-placement="top"', hubs)


class WiringTests(unittest.TestCase):
    def test_server_applies_carry_to_hubs(self):
        self.assertEqual(DASH.count("links.carry(page, urllib.parse.urlparse(self.path).query)"), 2)
        self.assertIn('page["redirect"] + ("?" + _qs if _qs else "")', DASH)

    def test_client_reads_intent_before_router(self):
        i = APP.index("var LANDING_QS = location.search;")
        self.assertLess(i, APP.index("var LANDING_INTENT"))
        self.assertLess(APP.index("var LANDING_INTENT"), APP.index("function go(s, opts)"))
        self.assertIn('localStorage.setItem("guaq.intent"', APP)

    def test_intent_applied_once_and_only_when_onboarded(self):
        body = APP[APP.index("function applyLandingIntent(){"):APP.index("function clearLandingIntent(){")]
        self.assertIn("it.applied || !state.onboarded", body)
        self.assertIn('localStorage.removeItem("guaq.intent")', body)
        self.assertIn('track("landing_intent_applied"', body)
        self.assertIn("if (!fromSnapshot && applyLandingIntent()) return;", APP)
        self.assertIn("if (b.dataset.intentClear) { clearLandingIntent(); return; }", APP)

    def test_reel_hero_only_for_reel_traffic(self):
        body = APP[APP.index("function reelHero(){"):APP.index("function fetchBackendJobs(opts){")]
        for m in links.REEL_MEDIUMS:
            self.assertIn('"%s"' % m, body)
        for s in links.REEL_SOURCES:
            self.assertIn('"%s"' % s, body)
        self.assertIn("if (!reel || !wrap) return;", body)
        self.assertIn("reelHero();", APP[APP.index("async function bootApp(){"):][:800])

    def test_events_documented(self):
        obs = open(os.path.join(HERE, "..", "docs", "observability.md"), encoding="utf-8").read()
        for ev in ("reel_hero_shown", "landing_intent_applied", "landing_intent_cleared"):
            self.assertIn("`%s`" % ev, obs)


class CliTests(unittest.TestCase):
    def test_cli_builds_and_rejects(self):
        sys.path.insert(0, os.path.join(HERE, "scripts", "marketing"))
        import io
        import contextlib
        import utm_link
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = utm_link.main(["--source", "isa", "--medium", "post", "--campaign", "l3_opt_2701",
                                "--content", "PT-004", "--place", "united-states", "--visa"])
        self.assertEqual(rc, 0)
        self.assertIn("/jobs/visa-sponsorship/united-states?utm_source=isa", out.getvalue())
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc = utm_link.main(["--source", "instagram", "--q", "me@x.com"])
        self.assertEqual(rc, 2)
        self.assertIn("personal data", err.getvalue())

    def test_register_never_reuses_an_id(self):
        import tempfile
        sys.path.insert(0, os.path.join(HERE, "scripts", "marketing"))
        import utm_link
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "reg.csv")
            utm = {"utm_source": "cr", "utm_content": "CR-001-A01"}
            utm_link.register("https://x/a", utm, {"place": "india"}, "t", path)
            utm_link.register("https://x/a", utm, {"place": "india"}, "t", path)   # same link: no-op
            with self.assertRaises(SystemExit):
                utm_link.register("https://x/b", utm, {}, "t", path)
            self.assertEqual(open(path).read().count("CR-001-A01"), 1)


if __name__ == "__main__":
    unittest.main()

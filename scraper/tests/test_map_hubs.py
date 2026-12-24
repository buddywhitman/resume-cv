"""Public job maps (/map): index, routing, aliases, honest counts, render, share image. No DB."""
import datetime
import json
import os
import re
import struct
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import map_hubs as M  # noqa: E402

NOW = datetime.datetime(2026, 12, 8, tzinfo=datetime.timezone.utc)
ENG = M.ROOTS["engineering"][0]


def rows():
    return [
        ("Bangalore, India", "india", "engineering", "Acme", 30, 2, 5, NOW),
        ("Bengaluru, Karnataka, India", "india", "engineering", "Globex", 12, 0, 1, NOW),
        ("Hyderabad, India", "india", "engineering", "Acme", 16, 0, 0, NOW),
        ("Hyderabad, India", "india", "finance", "Acme", 4, 0, 0, NOW),
        ("Remote", "remote", "engineering", "Initech", 90, 0, 0, NOW),
        ("3 Locations", "india", "engineering", "Acme", 7, 0, 0, NOW),
        ("Austin, TX", "us", "engineering", "Hooli", 20, 9, 0, NOW),
        ("Paris, TX", "france", "engineering", "Hooli", 50, 0, 0, NOW),   # homonym: off the map
    ]


class Index(unittest.TestCase):
    def setUp(self):
        self.ix = M.build_index(rows())

    def test_spellings_of_one_city_merge_under_the_commonest_name(self):
        self.assertIn(("india", "bangalore"), self.ix["cities"])
        self.assertNotIn(("india", "bengaluru"), self.ix["cities"])
        self.assertEqual(self.ix["cities"][("india", "bangalore")]["n"], 42)
        self.assertEqual(self.ix["aliases"][("india", "bengaluru")], "bangalore")

    def test_only_placed_roles_count_and_the_rest_are_reported(self):
        self.assertEqual(self.ix["countries"]["india"]["n"], 62)
        self.assertEqual(self.ix["countries"]["india"]["unplaced"], 7)
        self.assertEqual(self.ix["total"], sum(r[4] for r in rows()))
        self.assertNotIn("france", self.ix["countries"])   # Paris, TX is not France
        self.assertNotIn("us", self.ix["countries"])       # 20 roles: under the country threshold

    def test_thresholds(self):
        self.assertIn(("india", "engineering"), self.ix["cell"])
        self.assertNotIn(("india", "finance"), self.ix["cell"])           # 4 roles
        self.assertIn(("india", "hyderabad", "engineering"), self.ix["ccell"])
        self.assertNotIn("india", self.ix["visa"])                        # 2 stated
        self.assertEqual(self.ix["countries"]["india"]["companies"], 2)
        self.assertEqual(self.ix["countries"]["india"]["top"][0], ("Acme", 50))


class Routing(unittest.TestCase):
    def setUp(self):
        self.ix = M.build_index(rows())

    def test_every_page_url_resolves_to_its_own_spec(self):
        urls = [M.url_for(s) for s in M.all_specs(self.ix)]
        self.assertIn("/map", urls)
        self.assertIn("/map/india/bangalore", urls)
        self.assertIn(f"/map/india/{ENG}", urls)
        self.assertIn(f"/map/india/hyderabad/{ENG}", urls)
        self.assertEqual(len(urls), len(set(urls)))
        for u in urls:
            spec = M.resolve(u, self.ix)
            self.assertIsNotNone(spec, u)
            self.assertEqual(M.url_for(spec), u)

    def test_field_slices_are_served_but_kept_out_of_the_sitemap(self):
        with mock.patch.object(M, "MAP_INDEX_MIN_CITY", 1):
            urls = [u for u, _m in M.all_urls(self.ix)]
        self.assertIn("/map/india", urls)
        self.assertIn("/map/india/bangalore", urls)
        self.assertNotIn(f"/map/india/{ENG}", urls)
        self.assertNotIn(f"/map/india/hyderabad/{ENG}", urls)

    def test_a_small_city_map_is_served_but_not_offered_to_search(self):
        # 2026-12-20: Google dropped the site; thin templated pages stay up but unindexed.
        self.assertNotIn("/map/india/bangalore", [u for u, _m in M.all_urls(self.ix)])
        page = M.render(M.resolve("/map/india/bangalore", self.ix), self.ix, "https://jobs.example")
        self.assertIn("noindex, follow", page["head_extra"])

    def test_thin_or_unknown_paths_are_404(self):
        for u in ("/map/france", "/map/united-states", "/map/india/atlantis", "/map/visa-sponsorship/india",
                  "/map/india/hyderabad/finance", "/map/india/bangalore/x/y"):
            self.assertIsNone(M.resolve(u, self.ix), u)

    def test_other_spellings_redirect(self):
        self.assertEqual(M.resolve("/map/india/bengaluru", self.ix),
                         {"kind": "redirect", "to": "/map/india/bangalore"})
        self.assertEqual(M.resolve(f"/map/india/bengaluru/{ENG}", self.ix)["to"], f"/map/india/bangalore/{ENG}")


class Render(unittest.TestCase):
    def setUp(self):
        self.ix = M.build_index(rows())

    def test_pages_render_with_map_canonical_and_valid_jsonld(self):
        for u in [M.url_for(s) for s in M.all_specs(self.ix)]:
            page = M.render(M.resolve(u, self.ix), self.ix, "https://jobs.example")
            self.assertEqual(page["canonical"], "https://jobs.example" + u)
            self.assertIn('<svg class="mh-svg"', page["body"])
            self.assertLessEqual(len(page["title"]), 60, page["title"])
            self.assertLessEqual(len(page["description"]), 160)
            self.assertTrue(page["og_image"].endswith(".png"))
            for block in page["jsonld"]:
                json.loads(json.dumps(block))
            indexed = u in [x for x, _m in M.all_urls(self.ix)]
            self.assertEqual("noindex, follow" in page.get("head_extra", ""), not indexed, u)

    def test_the_dotted_sketch_is_only_for_visitors_without_javascript(self):
        # With the street map coming, the box holds a loading placeholder; the dotted SVG would
        # otherwise be what people try to zoom on a slow connection.
        page = M.render(M.resolve("/map/india", self.ix), self.ix, "https://jobs.example", script_url="/jobmap.js")
        body = page["body"]
        self.assertIn('class="mh-skel"', body)
        self.assertIn('<noscript><svg class="mh-svg"', body)

    def test_the_filters_panel_starts_folded(self):
        js = open(os.path.join(os.path.dirname(__file__), "..", "jobmap.js"), encoding="utf-8").read()
        self.assertIn('sideSet(sidePref === "1" && host.clientWidth >= 760);', js)
        self.assertNotIn("sideSet(host.clientWidth >= 760)", js)

    def test_a_signed_out_visitor_can_sign_up_or_share_from_the_map(self):
        # Owner, 2026-12-24: full-screen like the signed-in map, with sign-ups placed on it.
        page = M.render(M.resolve("/map/india", self.ix), self.ix, "https://jobs.example", script_url="/jobmap.js")
        body = page["body"]
        self.assertIn('data-carry>See jobs for you', body)
        self.assertIn('data-mapshare="https://jobs.example/map/india?utm_source=share', body)
        self.assertIn('signinHref:"/feed?view=map&place=india"', body)
        self.assertIn(".mh-stage{display:flex;flex-direction:column;height:calc(100dvh - 66px)", M.MAP_CSS)
        js = open(os.path.join(os.path.dirname(__file__), "..", "jobmap.js"), encoding="utf-8").read()
        self.assertIn('auth.state === "anon" ? \'<div class="jm-lock">', js)

    def test_country_page_says_what_it_could_not_place(self):
        page = M.render(M.resolve("/map/india", self.ix), self.ix, "https://jobs.example")
        self.assertIn("(7 in India)", page["body"])
        self.assertIn('href="/map/india/bangalore"', page["body"])   # crawlable city links
        self.assertIn('href="/jobs/india"', page["body"])            # the listing twin

    def test_names_are_escaped(self):
        r = rows() + [("Bangalore, India", "india", "engineering", "<script>x</script>", 3, 0, 0, NOW)]
        ix = M.build_index(r)
        page = M.render(M.resolve("/map/india", ix), ix, "https://jobs.example")
        self.assertNotIn("<script>x", page["body"])

    def test_labels_do_not_overlap(self):
        dots = [(28.6, 77.2, 100, "New Delhi", None), (28.46, 77.03, 90, "Gurugram", None),
                (28.54, 77.39, 80, "Noida", None)]
        svg = M.map_svg(dots, "t")
        self.assertEqual(len(re.findall(r"<text", svg)), 1)


class ShareImage(unittest.TestCase):
    def setUp(self):
        self.ix = M.build_index(rows())

    def test_png_is_a_valid_1200x630_image_and_cached(self):
        png = M.render_png("/og/map/india.png", self.ix)
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
        w, h = struct.unpack(">II", png[16:24])
        self.assertEqual((w, h), (1200, 630))
        self.assertIs(M.render_png("/og/map/india.png", self.ix), png)
        self.assertIsNotNone(M.render_png("/og/map/india/bangalore.png", self.ix))

    def test_png_404s_with_the_page(self):
        self.assertIsNone(M.render_png("/og/map/france.png", self.ix))
        self.assertIsNone(M.render_png("/og/map/india.jpg", self.ix))


class IndexNow(unittest.TestCase):
    def test_submits_every_map_url_once_a_day(self):
        ix = M.build_index(rows())
        sent = []
        M._indexnow["at"] = 0.0
        patch = mock.patch.object(M, "MAP_INDEX_MIN_CITY", 1)
        patch.start()
        self.addCleanup(patch.stop)
        n = M.submit_indexnow(ix, "https://jobs.example", "k", post=lambda req, timeout: sent.append(req))
        self.assertEqual(n, len(M.all_urls(ix)))
        body = json.loads(sent[0].data)
        self.assertIn("https://jobs.example/map/india/bangalore", body["urlList"])
        self.assertEqual(M.submit_indexnow(ix, "https://jobs.example", "k", post=lambda *a, **k: None), 0)



class PhoneLayout(unittest.TestCase):
    """Both maps float their controls on a phone; signing in only adds filters."""

    def test_the_public_pages_and_the_app_ask_for_the_floating_layout(self):
        here = os.path.join(os.path.dirname(__file__), "..")
        self.assertIn("float:true", open(os.path.join(here, "map_hubs.py"), encoding="utf-8").read())
        self.assertIn("float: true", open(os.path.join(here, "src", "app.js"), encoding="utf-8").read())
        js = open(os.path.join(here, "jobmap.js"), encoding="utf-8").read()
        for part in ("gm-bar", "gm-chips", "gm-fabs", "max-width:900px"):
            self.assertIn(part, js)


if __name__ == "__main__":
    unittest.main()


class CityEntryLevel(unittest.TestCase):
    def setUp(self):
        self.ix = M.build_index(rows() + [("Bangalore, India", "india", "engineering", "Acme", 20, 0, 12, NOW)])

    def test_a_city_with_enough_entry_level_roles_gets_its_own_map(self):
        spec = M.resolve("/map/india/bangalore/entry-level", self.ix)
        self.assertEqual(spec["kind"], "centry")
        self.assertEqual(M.url_for(spec), "/map/india/bangalore/entry-level")
        self.assertNotIn("/map/india/bangalore/entry-level", [u for u, _m in M.all_urls(self.ix)])
        page = M.render(spec, self.ix, "https://jobs.example")
        self.assertIn("noindex", page["head_extra"])
        self.assertIn("Entry-level jobs and internships", page["title"])
        self.assertIn("18 live entry-level", page["body"])

    def test_a_city_below_the_threshold_has_no_such_page(self):
        self.assertIsNone(M.resolve("/map/india/hyderabad/entry-level", self.ix))

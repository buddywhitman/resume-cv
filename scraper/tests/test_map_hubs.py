"""Public job maps (/map): index, routing, aliases, honest counts, render, share image. No DB."""
import datetime
import json
import os
import re
import struct
import sys
import unittest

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
        self.assertEqual(self.ix["countries"]["us"]["n"], 20)

    def test_thresholds(self):
        self.assertIn(("india", "engineering"), self.ix["cell"])
        self.assertEqual(self.ix["cell"][("india", "finance")]["n"], 4)
        self.assertIn(("india", "hyderabad", "engineering"), self.ix["ccell"])
        self.assertEqual(self.ix["visa"]["india"], 2)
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

    def test_the_sitemap_lists_pages_from_five_roles(self):
        # Owner, 29 Dec 2026: every page back in search. From 24 to 29 December field pages and small cities
        # carried noindex, which kept Google from taking back what it had dropped on the 20th.
        urls = [u for u, _m in M.all_urls(self.ix)]
        for u in ("/map/india", "/map/india/bangalore", f"/map/india/{ENG}", f"/map/india/hyderabad/{ENG}"):
            self.assertIn(u, urls)
        self.assertNotIn(f"/map/india/{M.ROOTS['finance'][0]}", urls)          # 4 roles: served, not put forward

    def test_a_place_with_no_role_today_goes_to_its_parent_and_nonsense_is_a_404(self):
        health = M.ROOTS["healthcare"][0]
        for u, to in (("/map/france", "/map"), ("/map/india/pune", "/map/india"), (f"/map/india/pune/{ENG}", "/map/india"),
                      (f"/map/india/hyderabad/{health}", "/map/india/hyderabad"), (f"/map/india/{health}", "/map/india"),
                      ("/map/united-states/tamarac-fl", "/map/united-states"), (f"/map/france/{ENG}", "/map"),
                      ("/map/visa-sponsorship/france", "/map"), ("/map/france/lyon", "/map")):
            self.assertEqual(M.resolve(u, self.ix), {"kind": "redirect", "to": to, "for_now": True}, u)
        for u in ("/map/atlantis", "/map/india/atlantis", "/map/india/bangalore/x", "/map/india/bangalore/x/y",
                  f"/map/india/{ENG}/bangalore", "/map/visa-sponsorship", "/map/visa-sponsorship/india/pune"):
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
            self.assertNotIn("head_extra", page, u)            # every page may be indexed
            self.assertEqual(page["jsonld"][0]["@type"], "BreadcrumbList")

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
        self.assertLess(body.index('id="jmhost"'), body.index("<h1>"))        # the map alone first, the words after it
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


class BigMapStaysLight(unittest.TestCase):
    """The world map carried a link per place: 2.1 MB of the page nobody with JavaScript sees."""

    def test_small_places_are_one_path_and_the_big_ones_keep_their_link(self):
        dots = [(i % 60, (i * 7) % 170, i + 1, f"City {i}", f"/map/c{i}") for i in range(M.DOTS_MAX + 1)]
        svg = M.map_svg(dots, "t")
        self.assertEqual(svg.count("<a href="), M.LINKED_DOTS)
        self.assertIn(f'href="/map/c{M.DOTS_MAX}"', svg)
        self.assertEqual(svg.count('class="mh-rest"'), 1)
        self.assertLess(len(svg), 200_000)

    def test_a_country_map_links_every_place(self):
        dots = [(i % 60, (i * 7) % 170, i + 1, f"City {i}", f"/map/c{i}") for i in range(300)]
        svg = M.map_svg(dots, "t")
        self.assertEqual(svg.count("<a href="), 300)
        self.assertNotIn("mh-rest", svg)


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
        self.assertIn("/map/india/bangalore/entry-level", [u for u, _m in M.all_urls(self.ix)])
        page = M.render(spec, self.ix, "https://jobs.example")
        self.assertIn("Entry-level jobs and internships", page["title"])
        self.assertIn("18 live entry-level", page["body"])

    def test_a_city_with_no_entry_level_role_sends_you_to_the_city(self):
        self.assertEqual(M.resolve("/map/india/hyderabad/entry-level", self.ix)["to"], "/map/india/hyderabad")

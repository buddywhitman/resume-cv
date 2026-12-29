"""Public job-market hubs: routing, thresholds, honest numbers, valid JSON-LD. No DB."""
import datetime
import json
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import job_hubs as H  # noqa: E402

NOW = datetime.datetime(2026, 10, 9, tzinfo=datetime.timezone.utc)
INDEX = {
    "place": {"india": 500, "uk": 120},
    "cell": {("india", "engineering"): 300, ("india", "engineering/software"): 200,
             ("uk", "healthcare"): 40},
    "visa": {"uk": 12}, "entry": {"india": 30},
    "fresh": {"india": NOW, "uk": NOW}, "built_at": NOW,
}
DATA = {"n": 200, "companies": 80, "visa_yes": 0, "visa_no": 3, "remote": 5, "hybrid": 9,
        "entry": 21, "paid": 4, "seen": NOW, "top": [("Acme", 12), ("Globex", 7)],
        "rows": [("Backend Engineer", "Acme", "Pune, India", "https://acme.example/jobs/1", NOW,
                  "hybrid", None, None, None, None, None, "mid")]}


class Routing(unittest.TestCase):
    def test_every_known_address_leads_somewhere(self):
        sw = H.FIELDS["engineering/software"][0]
        self.assertEqual(H.resolve("/jobs", INDEX), {"kind": "root"})
        self.assertEqual(H.resolve("/jobs/india", INDEX)["kind"], "place")
        self.assertEqual(H.resolve(f"/jobs/india/{sw}", INDEX)["field"], "engineering/software")
        self.assertEqual(H.resolve("/jobs/visa-sponsorship/united-kingdom", INDEX)["kind"], "visa")
        # A place or field with no live role today goes to its nearest page that has one; 444 of them were 404s.
        for path, to in (("/jobs/visa-sponsorship/india", "/jobs/india"), ("/jobs/germany", "/jobs"),
                         (f"/jobs/united-kingdom/{sw}", "/jobs/united-kingdom"), (f"/jobs/germany/{sw}", "/jobs"),
                         ("/jobs/new-grad/india", "/jobs/india")):
            self.assertEqual(H.resolve(path, INDEX), {"kind": "redirect", "to": to}, path)
        for path in ("/jobs/india/not-a-field", "/jobs/atlantis", "/jobs/at/nobody", "/jobs/india/x/y", "/jobs/a/b/c/d"):
            self.assertIsNone(H.resolve(path, INDEX), path)

    def test_an_emptied_page_never_redirects_to_itself(self):
        for spec in ({"kind": "place", "scope": "india"}, {"kind": "cell", "scope": "india", "field": "engineering/software"},
                     {"kind": "topic", "field": GEO}, {"kind": "entry", "scope": "india"}):
            url = H.url_for(spec)
            self.assertNotEqual(H.parent(url, TOPIC_INDEX), url)

    def test_url_for_round_trips(self):
        for spec in ({"kind": "place", "scope": "india"},
                     {"kind": "cell", "scope": "india", "field": "engineering/software"},
                     {"kind": "entry", "scope": "india"}):
            self.assertEqual(H.resolve(H.url_for(spec), INDEX), spec)

    def test_field_and_place_slugs_never_collide(self):
        self.assertFalse(set(H.FIELD_BY_SLUG) & set(H.PLACE_BY_SLUG))
        self.assertFalse(set(H.SPECIAL) & set(H.PLACE_BY_SLUG))

    def test_sitemap_lists_hubs(self):
        urls = [u for u, _m in H.all_urls(INDEX)]
        self.assertIn("/jobs/india", urls)
        self.assertIn("/jobs/visa-sponsorship/united-kingdom", urls)
        self.assertEqual(len(urls), len(set(urls)))


GEO = "engineering/core_eng/geospatial"
TOPIC_INDEX = {**INDEX, "topic": {GEO: 528},
               "cell": {**INDEX["cell"], ("india", GEO): 22}}


class Topics(unittest.TestCase):
    """A specialty hub is the stable, shareable URL for one depth-3 category."""

    def test_worldwide_hub_resolves_and_round_trips(self):
        spec = {"kind": "topic", "field": GEO}
        self.assertEqual(H.url_for(spec), "/jobs/geospatial-gis-surveying")
        self.assertEqual(H.resolve("/jobs/geospatial-gis-surveying", TOPIC_INDEX), spec)
        self.assertEqual(H.resolve("/jobs/geospatial-gis-surveying", INDEX)["to"], "/jobs")      # none today

    def test_country_cell_for_a_topic(self):
        spec = {"kind": "cell", "scope": "india", "field": GEO}
        self.assertEqual(H.resolve(H.url_for(spec), TOPIC_INDEX), spec)

    def test_sitemap_and_page(self):
        urls = [u for u, _m in H.all_urls(TOPIC_INDEX)]
        self.assertIn("/jobs/geospatial-gis-surveying", urls)
        page = H.render({"kind": "topic", "field": GEO}, {**DATA, "n": 528}, TOPIC_INDEX, "https://x.test")
        self.assertIn("worldwide", page["body"])
        self.assertIn("528", page["body"])
        self.assertEqual(page["canonical"], "https://x.test/jobs/geospatial-gis-surveying")
        self.assertIn("/jobs/india/geospatial-gis-surveying", page["body"])    # related country hub


class Indexing(unittest.TestCase):
    def test_every_page_may_be_indexed_and_only_the_smallest_are_left_out_of_the_sitemap(self):
        # Owner, 29 Dec 2026: every page back in search, however small. (24 to 29 Dec they carried noindex.)
        index = {**INDEX, "cell": {**INDEX["cell"], ("uk", "finance"): 4}}
        listed = [u for u, _m in H.all_urls(index)]
        for field, there in (("healthcare", True), ("finance", False)):
            spec = {"kind": "cell", "scope": "uk", "field": field}
            page = H.render(spec, DATA, index, "https://x.test")
            self.assertNotIn("noindex", json.dumps(page, default=str))
            self.assertEqual(page["jsonld"][0]["@type"], "BreadcrumbList")
            self.assertEqual(H.url_for(spec) in listed, there)


class Words(unittest.TestCase):
    def test_sentences(self):
        self.assertEqual(H.low("Communications & PR jobs"), "communications & PR jobs")
        self.assertEqual(H.count(1, "Nursing jobs"), "1 live nursing job")
        one = {"n": 1, "companies": 1, "top": [("Acme", 1)], "entry": 0, "remote": 0, "hybrid": 0, "visa_yes": 1, "visa_no": 0, "paid": 0}
        self.assertEqual(H.facts("Nursing jobs", "in Malta", one),
                         "1 live nursing job in Malta from 1 employer. 1 states visa sponsorship in the posting.")

    def test_a_role_listed_twice_by_one_employer_is_shown_once(self):
        rows = [("Media Manager", "ABB", "Zurich", 1), ("Media Manager", "Abb", "Zurich", 2), ("Media Manager", "ABB", "Baden", 3)]
        self.assertEqual([r[3] for r in H.distinct(rows)], [1, 3])


class Rendering(unittest.TestCase):
    def test_numbers_on_the_page_are_the_data(self):
        page = H.render({"kind": "cell", "scope": "india", "field": "engineering/software"}, DATA, INDEX,
                        "https://jobs.guaqai.me")
        self.assertIn("200 open roles", page["title"])
        self.assertIn("80 employers", page["description"])
        self.assertIn("Acme (12) and Globex (7) have the most open", page["body"])
        self.assertNotRegex(page["body"], r"\b0 (state|are|fully)")         # a zero is left out, not announced
        self.assertIn('rel="nofollow noopener"', page["body"])
        self.assertIn("never presents an estimate as a stated fact", page["body"])

    def test_jsonld_is_valid_json_with_the_faq_and_list(self):
        page = H.render({"kind": "place", "scope": "india"}, DATA, INDEX, "https://jobs.guaqai.me")
        blocks = [json.loads(b) for b in re.findall(r">(.*?)</script>", H.jsonld_tags(page["jsonld"]))]
        self.assertEqual({b["@type"] for b in blocks}, {"BreadcrumbList", "FAQPage", "ItemList"})

    def test_untrusted_text_is_escaped(self):
        data = dict(DATA, rows=[("<script>x</script>", "A&B", "x", "https://e.example/?a=1&b=2", NOW,
                                 None, None, None, None, None, None, "mid")])
        body = H.render({"kind": "place", "scope": "india"}, data, INDEX, "https://jobs.guaqai.me")["body"]
        self.assertNotIn("<script>x", body)
        self.assertIn("A&amp;B", body)


class IndexNow(unittest.TestCase):
    def test_submits_every_hub_once_a_day_and_only_in_production(self):
        sent = []
        H._indexnow["at"] = 0.0
        n = H.submit_indexnow(INDEX, "https://jobs.guaqai.me", "k", post=lambda req, timeout: sent.append(req))
        self.assertEqual(n, len(H.all_urls(INDEX)))
        body = json.loads(sent[0].data)
        self.assertEqual(body["host"], "jobs.guaqai.me")
        self.assertIn("https://jobs.guaqai.me/jobs/india", body["urlList"])
        self.assertEqual(H.submit_indexnow(INDEX, "https://jobs.guaqai.me", "k", post=lambda r, timeout: None), 0)
        self.assertFalse(H._indexnow_enabled())   # tests never run against the prod DB in a container


class IndexSql(unittest.TestCase):
    def test_every_selected_column_is_grouped(self):
        # A missing GROUP BY column raised GroupingError in get_index, which swallows it:
        # every /jobs hub answered 404 in production with no log line.
        self.assertIn("GROUP BY 1, 2, 3, 4", H.INDEX_SQL)


class EmployerSets(unittest.TestCase):
    def test_set_regexes_use_postgres_word_boundary(self):
        # In Postgres regexes the word boundary is y-escape; the b-escape is a backspace:
        # the set matched nothing. The boundary must be \y.
        for c in H.SETS.values():
            for key in ("firms", "scoped"):
                self.assertNotIn(chr(8), c[key])
                self.assertNotIn("\b", c[key])

    def test_sets_resolve_to_topic_hubs(self):
        for path, c in H.SETS.items():
            self.assertEqual(H.TOPIC_BY_SLUG[c["slug"]], path)
            cond, params = H.set_where(path)
            self.assertEqual(cond.count("%s"), len(params))
            idx = {**INDEX, "topic": {path: 99}}
            self.assertEqual(H.resolve("/jobs/" + c["slug"], idx), {"kind": "topic", "field": path})


class NewGradHub(unittest.TestCase):
    IDX = {**INDEX, "topic": {"set:new-grad": 50}, "gfield": {"finance": 20},
           "cell": {("india", "set:new-grad"): 30}}

    def test_routes(self):
        self.assertEqual(H.resolve("/jobs/new-grad", self.IDX), {"kind": "topic", "field": "set:new-grad"})
        self.assertEqual(H.resolve("/jobs/new-grad/india", self.IDX),
                         {"kind": "cell", "scope": "india", "field": "set:new-grad"})
        self.assertEqual(H.resolve("/jobs/new-grad/" + H.FIELDS["finance"][0], self.IDX),
                         {"kind": "gfield", "field": "finance"})
        self.assertEqual(H.resolve("/jobs/india/new-grad", self.IDX)["to"], "/jobs/new-grad/india")   # one canonical URL

    def test_gfield_filters_new_grad_only(self):
        where, params = H._where({"kind": "gfield", "field": "finance"})
        self.assertIn("role_type = 'new_grad'", where)
        self.assertEqual(params, ["finance", "finance/%"])


if __name__ == "__main__":
    unittest.main()


class TestStatTilesArePhrases(unittest.TestCase):
    """Design brief P3: three tiles written as phrases, and 32px link rows on touch."""

    def test_three_phrase_tiles(self):
        page = H.render({"kind": "cell", "scope": "india", "field": "engineering/software"}, DATA, INDEX,
                        "https://jobs.guaqai.me")["body"]
        tiles = __import__("re").findall(r'<p class="hub-stat"><b>([^<]+)</b> ([^<]+)</p>', page)
        self.assertEqual([t[1] for t in tiles], ["open roles", "employers", "show pay"])
        self.assertEqual(tiles[2][0], f"{DATA['paid']:,}")
        self.assertNotIn(">Show pay<", page)

    def test_dense_links_are_32px_on_touch(self):
        css = H.HUB_CSS
        i = css.index("@media (pointer:coarse){")
        block = css[i:css.index("\n}\n", i)]
        self.assertIn(".hub-links a,.hub-place p a,.hub-crumbs a{display:inline-flex;align-items:center;min-height:32px}", block)

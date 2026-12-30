"""The signed-in map's filters: what is accepted, how counts and SQL apply them."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import map_pins as P

ROWS = [("Acme", "Bengaluru", "india", 3, "data", "remote", "junior", "full_time", True, 1),
        ("Acme", "Bengaluru", "india", 5, "tech", "onsite", "senior", "contract", False, 30),
        ("Beta", "Pune", "india", 2, "tech", "hybrid", "internship", "internship", False, 7)]


class Filters(unittest.TestCase):
    def test_only_listed_values_are_accepted(self):
        got = P.parse_filters({"w": ["2"], "l": ["9"], "field": ["data,x'; drop"], "visa": ["1"], "age": ["3"],
                               "role": ["senior"], "type": [""]})
        self.assertEqual(got, {"w": 2, "field": ("data",), "visa": True, "role": ("senior",)})

    def test_counts_follow_every_filter(self):
        ix = P.build(ROWS)
        by = lambda **f: sum(P.counts(ix, f).values())
        self.assertEqual(by(), 10)
        self.assertEqual(by(field=("data",)), 3)
        self.assertEqual(by(age=7), 5)
        self.assertEqual(by(visa=True, w=2), 3)
        self.assertEqual(by(type=("contract",), role=("senior",)), 5)
        self.assertEqual(by(l=0), 2)

    def test_the_sql_takes_values_as_parameters(self):
        sql, args = P.where({"l": 2, "field": ("data",), "age": 7, "visa": True})
        self.assertEqual(sql.count("%s"), len(args))
        self.assertNotIn("data", sql)
        for query in (P.CITY_JOBS_SQL, P.JOBS_SQL, P.OFFICE_JOBS_SQL):
            self.assertIn(sql, query.format(extra=sql))

    def test_a_city_shows_the_employers_that_match_with_their_own_counts(self):
        ix = P.build(ROWS + [("Gamma", "Bengaluru", "india", 4, "data", "remote", "senior", "full_time", False, 1)])
        key = next(c["k"] for c in ix["cities"] if c["n"] == 12)
        pins = lambda **f: {x["co"]: x["n"] for x in P.place(ix, key, f)["pins"]}
        self.assertEqual(pins(), {"Acme": 8, "Gamma": 4})
        self.assertEqual(pins(field=("data",)), {"Acme": 3, "Gamma": 4})
        self.assertEqual(pins(type=("contract",)), {"Acme": 5})
        self.assertEqual(pins(w=1), {})
        self.assertEqual(P.place(ix, key, {"field": ("data",)})["n"], 7)
        self.assertNotIn("f", P.place(ix, key)["pins"][0])      # the breakdown stays on the server

    def test_a_posting_for_the_whole_country_counts_at_the_office_under_a_filter_too(self):
        ix = P.build(ROWS + [("Acme", "Anywhere at all", "india", 2, "data", "remote", "junior", "full_time", True, 1)],
                     [("Acme", "Acme Tower", 12.95, 77.6)])
        for city in ix["cities"]:
            for f in ({"field": ("data",)}, {"visa": True}, {"w": 0}):
                got = P.place(ix, city["k"], f)
                if len(got["pins"]) == 1:
                    self.assertEqual(got["pins"][0]["n"], got["n"], (city["name"], f))


class Skills(unittest.TestCase):
    """The skill filter reads the feed's index; its cities and pins are the ones build() makes."""

    def setUp(self):
        import numpy as np
        import feed_index
        rows = [("Acme", "bengaluru", "india", ["python", "sql"], "remote", "junior", "full_time", "data", True, False),
                ("Acme", "bengaluru", "india", ["java"], "onsite", "senior", "contract", "tech", False, False),
                ("Beta", "pune | bengaluru", "india", ["sql"], "hybrid", "internship", "internship", "tech", False, False),
                ("Copy", "pune", "india", ["sql"], "hybrid", "senior", "full-time", "tech", False, True)]
        ix = feed_index.FeedIndex()
        for name in ("company", "loc", "scope", "skill", "arr", "rt", "emp", "dom"):
            setattr(ix, "v_" + name, feed_index._Vocab([feed_index.NULL]))
        col = lambda vocab, i: np.array([getattr(ix, "v_" + vocab).code(r[i]) for r in rows])
        ix.company, ix.loc, ix.scope = col("company", 0), col("loc", 1), col("scope", 2)
        ix.arr, ix.rt, ix.emp, ix.dom = col("arr", 4), col("rt", 5), col("emp", 6), col("dom", 7)
        ix.skills_codes = np.array([ix.v_skill.code(s) for r in rows for s in r[3]])
        ix.skills_ptr = np.cumsum([0] + [len(r[3]) for r in rows])
        ix.visa, ix.agg = np.array([int(r[8]) for r in rows]), np.array([int(r[9]) for r in rows])
        ix.scraped, ix.alive, ix.loaded_at = np.full(len(rows), P.time.time()), np.ones(len(rows), bool), P.time.time()
        self.ix = ix
        self.map = P.build([(r[0], r[1], r[2], 1, r[7], r[4], r[5], r[6].replace("-", "_"), r[8], 1) for r in rows if not r[9]])
        self.names = {c["k"]: c["name"] for c in self.map["cities"]}

    def by(self, **f):
        return {self.names[k]: n for k, n in P.counts(self.map, f, self.ix).items()}

    def test_any_picked_skill_matches_and_the_other_filters_still_apply(self):
        self.assertEqual(self.by(skill=("sql",)), {"Bengaluru": 2, "Pune": 1})        # an aggregator's copy is not counted
        self.assertEqual(self.by(skill=("java", "python")), {"Bengaluru": 2})
        self.assertEqual(self.by(skill=("java", "python"), visa=True), {"Bengaluru": 1})
        self.assertEqual(self.by(skill=("sql",), type=("internship",), w=1), {"Bengaluru": 1, "Pune": 1})
        self.assertEqual(self.by(skill=("cobol",)), {})

    def test_the_pins_agree_with_the_city(self):
        key = next(k for k, n in self.names.items() if n == "Bengaluru")
        got = P.place(self.map, key, {"skill": ("sql",)}, self.ix)
        self.assertEqual(({x["co"]: x["n"] for x in got["pins"]}, got["n"]), ({"Acme": 1, "Beta": 1}, 2))

    def test_no_index_yet_matches_nothing_and_odd_text_is_dropped(self):
        self.assertEqual(P.counts(self.map, {"skill": ("sql",)}), {})
        self.assertEqual(P.parse_filters({"skill": ["C++,SQL, sql ,x'; drop table"]}), {"skill": ("c++", "sql")})


class Words(unittest.TestCase):
    def test_every_word_on_the_map_has_its_translations(self):
        """The list of filters is data, so its labels are read from it as well as from the T("...") calls."""
        import json
        import re
        here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
        js = open(os.path.join(here, "jobmap.js"), encoding="utf-8").read()
        app = open(os.path.join(here, "src", "app.js"), encoding="utf-8").read()
        text = r'"((?:[^"\\]|\\.)*)"'
        words = {json.loads(f'"{w}"') for w in re.findall(r"\bT\(" + text, js)}
        more = js[js.index("var MORE = ["):js.index("// The person's own skills")]
        words |= {w for w in re.findall(r'\["[^"]*", ' + text, more)}
        self.assertGreater(len(words), 80)
        self.assertEqual([w for w in sorted(words) if json.dumps(w, ensure_ascii=False) + ":[" not in app], [])


if __name__ == "__main__":
    unittest.main()

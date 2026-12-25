"""States as regions: location text -> state, and the lm_* endpoints over states and unions (no database)."""
import datetime as dt
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import labour_market as lm  # noqa: E402
import state_regions as S  # noqa: E402
from test_labour_market import build, job, q  # noqa: E402

INDIA = {
    "Bengaluru": "ka", "Mumbai": "mh", "Delhi": "dl", "Hyderabad": "ts", "Chennai": "tn", "Pune": "mh", "Gurugram": "hr",
    "Noida": "up", "Kolkata": "wb", "Ahmedabad": "gj", "Kochi": "kl", "Jaipur": "rj", "Indore": "mp", "Coimbatore": "tn",
    "Chandigarh": "ch", "Thiruvananthapuram": "kl", "Mysuru": "ka", "Mangaluru": "ka", "Nagpur": "mh", "Lucknow": "up",
    "Bhubaneswar": "od", "Visakhapatnam": "ap", "Vadodara": "gj", "Surat": "gj", "Nashik": "mh", "Bhopal": "mp",
    "Kanpur": "up", "Patna": "br", "Ranchi": "jh", "Guwahati": "as", "Dehradun": "uk", "Goa": "ga", "Vijayawada": "ap",
    "Madurai": "tn", "Tiruchirappalli": "tn", "Hubballi": "ka", "Aurangabad": "mh", "Raipur": "cg", "Ludhiana": "pb",
    "Mohali": "pb", "Faridabad": "hr", "Ghaziabad": "up", "Navi Mumbai": "mh", "Thane": "mh", "Greater Noida": "up",
    "Gandhinagar": "gj", "Rajkot": "gj", "Jamshedpur": "jh", "Vellore": "tn", "Kozhikode": "kl", "Thrissur": "kl",
    "Udaipur": "rj", "Jodhpur": "rj", "Amritsar": "pb", "Agra": "up", "Varanasi": "up", "Hosur": "tn", "Manesar": "hr",
    "Sriperumbudur": "tn", "Belagavi": "ka", "Puducherry": "py"}


class LocationText(unittest.TestCase):
    def test_india(self):
        for text, want in {
                "Karnataka, India": "in-ka", "Bengaluru, Karnataka": "in-ka", "Mysuru": "in-ka", "Hubli": "in-ka",
                "Bangalore, KA, IN": "in-ka", "in-ka-bengaluru-northgate": "in-ka", "whitefield, bengaluru": "in-ka",
                "Pune; Bengaluru": "in-mh", "Noida / Gurugram": "in-up", "Trivandrum office": "in-kl", "Salem": "in-tn",
                "Orissa": "in-od", "New Delhi": "in-dl",
                # one name, two states: the larger at ten times the people
                "Aurangabad": "in-mh", "Raipur": "in-cg", "Udaipur": "in-rj", "Jodhpur": "in-rj"}.items():
            self.assertEqual(S.state_of(text, "india"), want, text)

    def test_united_states(self):
        for text, want in {
                "Austin, TX": "us-tx", "Austin TX": "us-tx", "Springfield, IL 62701": "us-il", "Portland, OR": "us-or",
                "Delaware, Ohio": "us-oh", "usa - va - roanoke": "us-va", "us-missouri-liberty-3160 west": "us-mo",
                "New York": "us-ny", "Washington, DC": "us-dc", "Remote, CA": "us-ca", "St. Louis": "us-mo"}.items():
            self.assertEqual(S.state_of(text, "us"), want, text)

    def test_what_cannot_be_placed_stays_unplaced(self):
        for text, scope in (("Remote - India", "india"), ("India", "india"), ("Delhi NCR", "india"), ("", "india"),
                            ("Portland", "us"), ("Columbus", "us"), ("Washington", "us"), ("United States", "us"),
                            ("Work from home or office", "us"), ("Bengaluru", "uk")):
            self.assertIsNone(S.state_of(text, scope), text)
        # an ambiguous small name: two towns of a similar size in different states
        small = [n for n, v in S._data()["cities"]["india"].items() if "," in v]
        self.assertGreater(len(small), 20)
        self.assertIsNone(S.state_of(small[0], "india"))

    def test_every_indian_city_card_has_one_reviewed_state(self):
        import taxonomy
        self.assertEqual(set(INDIA), set(taxonomy.CITIES_BY_COUNTRY["india"]))
        self.assertEqual({c: S.state_of(c, "india") for c in INDIA}, {c: "in-" + v for c, v in INDIA.items()})

    def test_names_typed_by_a_person(self):
        self.assertEqual((S.find("in-ka"), S.find("Karnataka"), S.find("Texas"), S.find("nowhere")), ("in-ka", "in-ka", "us-tx", None))
        self.assertEqual((S.label("in-ka"), S.country_of("us-tx")), ("Karnataka", "us"))

    def test_panel_keys_carry_no_country(self):
        self.assertEqual(S.place_of("hubli"), ("india", "in-ka"))
        self.assertEqual(S.place_of("punjab"), (None, None))        # Pakistan has one too
        self.assertEqual(S.place_of("salem"), (None, None))
        self.assertEqual(S.place_of("london"), ("uk", None))


LOCS = ["karnataka, india", "bengaluru, karnataka", "mysuru", "hubli", "hosur", "chennai", "pune", "remote - india"]


class Endpoints(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rows = [job(i, f"E{i % 5}", loc=loc) for i, loc in enumerate(LOCS * 3, 1)]
        rows += [job(100 + i, "U", scope="us", loc="austin, tx") for i in range(4)] + [job(110, "U", scope="us", loc="portland")]
        cls.ctx = build(rows)

    def call(self, name, **kw):
        return lm.ENDPOINTS[name](self.ctx, None, q(**kw))

    def test_state_filter_and_totals(self):
        self.assertEqual(self.call("lm_region", state="in-ka")["total"], 12)
        self.assertEqual(self.call("lm_region", region="state:karnataka")["total"], 12)
        r = self.call("lm_breakdown", by="state", country="india")
        by = {x["key"]: x["roles"] for x in r["rows"]}
        self.assertEqual(by, {"in-ka": 12, "in-tn": 6, "in-mh": 3})
        self.assertEqual(sum(by.values()) + r["unclassified"]["roles"], self.call("lm_region", country="india")["total"])

    def test_a_union_counts_each_role_once(self):
        r = self.call("lm_region", region="state:in-ka,city:hosur")
        self.assertEqual((r["total"], r["region"]["label"]), (15, "Karnataka + Hosur"))
        self.assertEqual(self.call("lm_region", region="state:in-ka,city:mysuru")["total"], 12)      # inside it already
        self.assertEqual(self.call("lm_region", region="country:india,state:in-ka")["total"], 24)
        r = self.call("lm_region", region="state:in-ka,city:atlantis,nonsense")
        self.assertEqual((r["total"], r["filters"]["region"]), (12, ["state:in-ka", "city:atlantis"]))

    def test_country_and_city_still_combine_as_before(self):
        self.assertEqual(self.call("lm_region", country="india", city="pune")["total"], 3)
        self.assertEqual(self.call("lm_region", country="us", city="pune")["total"], 0)

    def test_every_region_endpoint_takes_a_state(self):
        r = self.call("lm_regions", regions="state:in-ka,state:in-tn", peers="auto")
        self.assertEqual([(c["region"]["label"], c["total"]) for c in r["regions"]],
                         [("Karnataka", 12), ("Tamil Nadu", 6), ("Maharashtra", 3)])
        r = self.call("lm_fdi", region="state:in-mh", min_peer_roles="1")
        self.assertEqual([p["id"] for p in r["peers"]], ["state:in-ka", "state:in-tn"])
        rows = self.call("lm_clusters", candidates="state", within="india", min_roles="1")["rows"]
        self.assertEqual([x["label"] for x in rows][0], "Karnataka")
        self.assertEqual({x["country"] for x in rows}, {"india"})

    def test_default_peers_are_the_same_kind_in_the_same_country(self):
        peers = lambda **kw: [p["id"] for p in self.call("lm_fdi", min_peer_roles="1", **kw)["peers"]]
        self.assertTrue(all(p.startswith("city:") for p in peers(city="pune")))
        self.assertNotIn("city:austin", peers(city="pune"))
        self.assertEqual(peers(country="india"), ["country:us"])
        self.assertNotIn("state:in-tn", peers(region="city:hosur,state:in-ka"))

    def test_weekly_flow_by_state_and_union(self):
        weeks = lm.flow_weeks(dt.date(2026, 12, 2))
        main = [(w, "india", "engineering", "mid", "", "mid", n, city, "", st) for w in weeks
                for n, city, st in ((10, "bengaluru", "in-ka"), (5, "", "in-ka"), (7, "hosur", "in-tn"), (3, "chennai", "in-tn"))]
        f = lm.Flow(weeks, main, [])
        with mock.patch.object(lm, "get_flow", return_value=f):
            first = lambda **kw: lm.lm_flow(None, None, q(forecast="0", **kw))["series"][0]["values"][0]
            self.assertEqual(first(state="in-ka"), 15)
            self.assertEqual(first(region="state:in-ka,city:hosur"), 22)
            self.assertEqual(first(region="state:in-ka,city:bengaluru"), 15)
            r = lm.lm_flow(None, None, q(forecast="0", by="state", keys="in-tn"))
            self.assertEqual((r["series"][0]["label"], r["series"][0]["values"][0]), ("Tamil Nadu", 10))

    def test_meta_lists_states(self):
        st = {s["key"]: s for s in self.call("lm_meta")["dims"]["state"]}
        self.assertEqual((st["in-ka"]["label"], st["in-ka"]["country"], st["in-ka"]["roles"]), ("Karnataka", "india", 12))


if __name__ == "__main__":
    unittest.main()

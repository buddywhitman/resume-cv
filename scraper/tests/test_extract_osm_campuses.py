"""extract_osm_campuses: employer campuses and tech parks from an OSM extract (no PBF, no network)."""
import gzip
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.maintenance import extract_osm_campuses as x  # noqa: E402

OSM = """<?xml version='1.0' encoding='UTF-8'?>
<osm version="0.6">
  <node id="1" lat="12.8450" lon="77.6600"><tag k="office" v="company"/><tag k="name" v="Infosys Electronic City Campus"/></node>
  <node id="2" lat="12.8451" lon="77.6601"><tag k="office" v="company"/><tag k="name" v="Infosys Limited"/></node>
  <node id="3" lat="12.9700" lon="77.7500"><tag k="office" v="company"/><tag k="name" v="Global Village Cafe"/></node>
  <node id="4" lat="12.9300" lon="77.6900"><tag k="amenity" v="restaurant"/><tag k="name" v="Bosch Canteen"/></node>
  <node id="5" lat="13.0000" lon="77.7000"><tag k="office" v="company"/><tag k="operator" v="Bosch Global Software Technologies"/></node>
  <node id="6" lat="12.9200" lon="77.6800"><tag k="office" v="company"/><tag k="name" v="Tataland Sweets"/></node>
  <node id="10" lat="12.9900" lon="77.7200"/>
  <node id="11" lat="12.9910" lon="77.7200"/>
  <node id="12" lat="12.9910" lon="77.7210"/>
  <node id="13" lat="12.9900" lon="77.7210"/>
  <way id="100"><nd ref="10"/><nd ref="11"/><nd ref="12"/><nd ref="13"/><nd ref="10"/>
    <tag k="landuse" v="commercial"/><tag k="name" v="International Tech Park Bangalore"/></way>
  <way id="101"><nd ref="10"/><nd ref="11"/><nd ref="12"/>
    <tag k="building" v="office"/><tag k="name" v="Tata Consultancy Services Whitefield"/></way>
  <node id="7" lat="17.4400" lon="78.3800"><tag k="landuse" v="industrial"/><tag k="name" v="Mindspace SEZ"/></node>
  <node id="8" lat="12.9000" lon="77.6000"><tag k="name" v="Industrial Area"/><tag k="place" v="locality"/></node>
</osm>
"""
NAMES = ["Infosys", "Global", "Bosch", "Robert Bosch Engineering and Business Solutions Pvt Ltd",
         "Tata Consultancy Services", "Tata", "IBM"]
CITIES = x.Cities([("Bengaluru", 12.97, 77.59), ("Hyderabad", 17.385, 78.4867)])


def run():
    with tempfile.NamedTemporaryFile("w", suffix=".osm", delete=False) as f:
        f.write(OSM)
    try:
        return x.collect(x.read_osm_xml(f.name), x.build_stems(NAMES), CITIES)
    finally:
        os.unlink(f.name)


class Matching(unittest.TestCase):
    def setUp(self):
        self.offices, self.parks = run()
        self.by = {}
        for o in self.offices:
            self.by.setdefault(o["company"], []).append(o)

    def test_office_whose_name_starts_with_the_employer_is_kept_and_twins_merge(self):
        self.assertEqual(len(self.by["Infosys"]), 1)            # nodes 1 and 2 sit 15 m apart
        self.assertEqual(self.by["Infosys"][0]["city"], "Bengaluru")

    def test_generic_stem_never_matches(self):
        self.assertNotIn("Global", self.by)

    def test_only_office_like_objects_count(self):
        self.assertNotIn("Bosch", [o["company"] for o in self.offices if o["osm"] == "n4"])

    def test_operator_matches_and_the_longest_stem_wins(self):
        self.assertIn("Bosch", self.by)                         # operator, not name
        self.assertNotIn("Robert Bosch Engineering and Business Solutions Pvt Ltd", self.by)
        self.assertEqual(self.by["Tata Consultancy Services"][0]["osm"], "w101")

    def test_a_word_break_is_required(self):
        self.assertNotIn("Tata", self.by)                       # "Tataland Sweets"

    def test_a_way_is_placed_at_the_mean_of_its_nodes(self):
        o = self.by["Tata Consultancy Services"][0]
        self.assertAlmostEqual(o["lat"], (12.99 + 12.991 + 12.991) / 3, places=4)

    def test_parks_and_sezs_are_listed_whoever_occupies_them(self):
        names = {p["name"]: p for p in self.parks}
        self.assertIn("International Tech Park Bangalore", names)
        self.assertEqual(names["Mindspace SEZ"]["kind"], "sez")
        self.assertEqual(names["Mindspace SEZ"]["city"], "Hyderabad")
        self.assertNotIn("Industrial Area", names)              # no qualifying word: not a name
        self.assertNotIn("Infosys Electronic City Campus", names)   # an employer's own campus


class PbfReader(unittest.TestCase):
    @unittest.skipUnless(__import__("importlib").util.find_spec("osmium"), "pyosmium not installed")
    def test_pyosmium_reader_agrees_with_the_xml_reader_and_drops_untagged_objects(self):
        with tempfile.NamedTemporaryFile("w", suffix=".osm", delete=False) as f:
            f.write(OSM)
        try:
            xml = {k: pt for k, _t, pt in x.read_osm_xml(f.name)}
            pbf = {k: pt for k, _t, pt in x.read_pbf(f.name)}
        finally:
            os.unlink(f.name)
        self.assertNotIn("n4", pbf)                             # a restaurant: neither office nor park
        for k, pt in pbf.items():
            self.assertAlmostEqual(pt[0], xml[k][0], places=6)
        self.assertAlmostEqual(pbf["w100"][0], 12.9905, places=6)   # closed ring: first node once


class CityNames(unittest.TestCase):
    def test_a_point_is_named_by_its_known_spelling_not_a_transliteration(self):
        d = tempfile.mkdtemp()
        json.dump({"places": {"india|baeng-geollo": [12.97, 77.59], "india|bengaluru": [12.97, 77.59],
                              "india|bangalore": [12.97, 77.59], "india|gu er gang": [28.46, 77.03]}},
                  open(os.path.join(d, "city_coords.json"), "w"))
        json.dump({"cities": {"bengaluru": ["india", "Bengaluru", 8443675], "bangalore": ["india", "Bangalore", 100]}},
                  open(os.path.join(d, "world_cities.json"), "w"))
        rows = dict(((la, lo), n) for n, la, lo, _pop in x.load_cities("india", os.path.join(d, "city_coords.json")))
        self.assertEqual(rows[(12.97, 77.59)], "Bengaluru")
        self.assertEqual(rows[(28.46, 77.03)], "Gu Er Gang")        # no known spelling: kept, not dropped


class Output(unittest.TestCase):
    def test_main_writes_gzip_json_in_the_map_shape(self):
        d = tempfile.mkdtemp()
        osm, tg = os.path.join(d, "a.osm"), os.path.join(d, "t.json")
        open(osm, "w").write(OSM)
        json.dump([{"name": n} for n in NAMES], open(tg, "w"))
        cities = os.path.join(d, "c.json")
        json.dump({"places": {"india|bengaluru": [12.97, 77.59]}}, open(cities, "w"))
        off, prk = os.path.join(d, "o.json.gz"), os.path.join(d, "p.json.gz")
        x.main(["--pbf", osm, "--targets", tg, "--cities", cities, "--offices", off, "--parks", prk])
        doc = json.load(gzip.open(off, "rt"))
        self.assertIn("OpenStreetMap", doc["source"])
        self.assertTrue({"company", "label", "lat", "lng"} <= set(doc["offices"][0]))
        self.assertTrue(json.load(gzip.open(prk, "rt"))["parks"])


if __name__ == "__main__":
    unittest.main()


class Districts(unittest.TestCase):
    def objs(self, *rows):
        return [(f"n{i}", {"place": place, "name": name}, pt) for i, (name, place, pt) in enumerate(rows)]

    def test_named_suburbs_are_kept_and_generic_or_region_names_are_not(self):
        rows = x.districts(self.objs(("Koramangala", "suburb", (12.935, 77.62)),
                                     ("Sector 62", "suburb", (28.62, 77.36)),
                                     ("Main Road", "neighbourhood", (12.9, 77.6)),
                                     ("Karnataka", "neighbourhood", (12.9, 77.6)),
                                     ("Bengaluru", "suburb", (12.97, 77.59)),
                                     ("BTM", "quarter", (12.91, 77.61)),
                                     ("Old Town", "village", (12.9, 77.6))),
                           CITIES, "india", city_names=["Bengaluru"])
        self.assertEqual([r["name"] for r in rows], ["Koramangala", "Sector 62"])
        self.assertEqual(rows[0]["city"], "Bengaluru")

    def test_one_row_per_name_and_place_the_bigger_kind_first(self):
        rows = x.districts(self.objs(("Jayanagar", "neighbourhood", (12.9251, 77.5831)),
                                     ("Jayanagar", "suburb", (12.9252, 77.5832)),
                                     ("Jayanagar", "suburb", (17.4, 78.4))), CITIES, "india")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["lat"], 12.9252)

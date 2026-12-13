import unittest
from scripts.maintenance import fetch_osm_techparks as f


class TechParks(unittest.TestCase):
    def test_query_is_scoped_to_one_country_and_names(self):
        q = f.query_for("in")
        self.assertIn('"ISO3166-1"="IN"', q)
        self.assertIn("technopark", q)
        self.assertIn("out center", q)

    def test_parse_dedupes_close_duplicates_and_classifies(self):
        data = {"elements": [
            {"type": "way", "id": 1, "center": {"lat": 13.0489, "lon": 77.6211}, "tags": {"name": "Manyata Embassy Business Park", "landuse": "commercial"}},
            {"type": "node", "id": 2, "lat": 13.0490, "lon": 77.6212, "tags": {"name": "Manyata Embassy Business Park"}},
            {"type": "way", "id": 3, "center": {"lat": 12.9, "lon": 77.7}, "tags": {"name": "Bagmane Tech Park SEZ", "operator": "Bagmane"}},
            {"type": "way", "id": 4, "tags": {"name": "No Point Park"}}]}
        rows = f.parse_elements("in", data)
        self.assertEqual([r["name"] for r in rows], ["Manyata Embassy Business Park", "Bagmane Tech Park SEZ"])
        self.assertEqual(rows[1]["kind"], "sez")
        self.assertEqual(rows[0]["country"], "IN")


if __name__ == "__main__":
    unittest.main()


class Tiling(unittest.TestCase):
    def test_a_country_is_covered_by_tiles_that_stay_inside_its_box(self):
        t = f.tiles_for("IN")
        self.assertGreater(len(t), 20)
        self.assertTrue(all(6.5 <= s < n <= 35.7 and 68.0 <= w < e <= 97.5 for s, w, n, e in t))
        self.assertEqual(min(x[0] for x in t), 6.5)
        self.assertEqual(max(x[2] for x in t), 35.7)
        self.assertEqual(max(x[3] for x in t), 97.5)

    def test_an_unlisted_country_is_fetched_whole(self):
        self.assertEqual(f.tiles_for("ZZ"), [None])

    def test_the_tile_goes_into_every_clause_but_keeps_the_country_area(self):
        q = f.query_for("IN", (12.0, 77.0, 15.0, 80.0))
        self.assertEqual(q.count("(12.0,77.0,15.0,80.0)"), 3)
        self.assertIn('area["ISO3166-1"="IN"]', q)
        self.assertNotIn("(None", f.query_for("IN"))

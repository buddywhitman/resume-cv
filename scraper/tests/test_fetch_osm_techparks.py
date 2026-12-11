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

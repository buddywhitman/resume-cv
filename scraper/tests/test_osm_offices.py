import unittest
from scripts.maintenance import fetch_osm_offices as f


class TestOsmOffices(unittest.TestCase):
    def test_parse_labels_and_dedupes(self):
        data = {"elements": [
            {"type": "node", "lat": 12.97, "lon": 77.6, "tags": {"name": "Microsoft Research", "addr:street": "Lavelle Road", "addr:city": "Bengaluru"}},
            {"type": "way", "center": {"lat": 12.93, "lon": 77.69}, "tags": {"name": "Microsoft India", "addr:housenumber": "7", "addr:street": "ORR"}},
            {"type": "node", "lat": 12.97, "lon": 77.6, "tags": {"name": "Microsoft Research", "addr:street": "Lavelle Road"}},
            {"type": "node", "tags": {"name": "no point"}}, {"type": "node", "lat": 1, "lon": 2, "tags": {}}]}
        rows = f.parse_elements("Microsoft", data)
        self.assertEqual([r["label"] for r in rows], ["Microsoft Research, Lavelle Road", "Microsoft India, 7 ORR"])
        self.assertTrue(all(r["source"] == "osm" for r in rows))

    def test_query_escapes_quotes(self):
        self.assertIn('Foo \\"Bar\\"', f.query_for('Foo "Bar"'))


if __name__ == "__main__":
    unittest.main()

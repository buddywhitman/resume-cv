"""extract_overture_places: tying Overture places to employers (no network)."""
import importlib.util
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.maintenance import extract_osm_campuses as osm  # noqa: E402
from scripts.maintenance import extract_overture_places as ov  # noqa: E402

TARGETS = [{"name": "Infosys", "careers_url": "https://career.infosys.com/joblist"},
           {"name": "Tata Consultancy Services", "careers_url": "https://ibegin.tcs.com/iBegin/"},
           {"name": "Apple", "careers_url": "https://jobs.apple.com"},
           {"name": "Zeta", "careers_url": "https://boards.greenhouse.io/zeta"}]
STEMS = osm.build_stems([t["name"] for t in TARGETS])
LABELS = ov.employer_labels(TARGETS)
CITIES = osm.Cities([("Bengaluru", 12.97, 77.59)])


def place(**kw):
    p = {"id": "x", "name": "", "brand": None, "websites": [], "hierarchy": [], "confidence": 0.9,
         "country": "IN", "lat": 12.95, "lng": 77.7}
    p.update(kw)
    return p


class Rules(unittest.TestCase):
    def test_site_labels(self):
        self.assertEqual(ov.site_label("https://careers.infosys.com/x"), "infosys")
        self.assertEqual(ov.site_label("www.tcs.co.in"), "tcs")
        self.assertIn("tcs", LABELS["Tata Consultancy Services"])
        self.assertNotIn("greenhouse", LABELS["Zeta"])          # an ATS host is not the employer's site

    def test_website_ties_a_place_to_its_employer(self):
        self.assertEqual(ov.match(place(name="Tata Consultancy Services Sahyadri Park",
                                        websites=["https://www.tcs.com"]), STEMS, LABELS),
                         ("Tata Consultancy Services", "site"))

    def test_a_name_alone_is_never_enough(self):
        self.assertIsNone(ov.match(place(name="Apple Medical Store", hierarchy=["retail", "pharmacy"]), STEMS, LABELS))
        self.assertIsNone(ov.match(place(name="Apple Fresh Juice"), STEMS, LABELS))

    def test_office_category_counts_but_consumer_category_does_not(self):
        self.assertEqual(ov.match(place(name="Infosys DC", hierarchy=["business", "corporate_office"]), STEMS, LABELS),
                         ("Infosys", "office"))
        self.assertIsNone(ov.match(place(name="Infosys Canteen", hierarchy=["food_and_drink", "restaurant"]),
                                   STEMS, LABELS))

    def test_a_warehouse_is_not_a_store(self):
        self.assertEqual(ov.match(place(name="Infosys", hierarchy=["industrial", "storage_facility"]), STEMS, LABELS),
                         ("Infosys", "office"))

    def test_brand_and_confidence(self):
        self.assertEqual(ov.match(place(name="Apple", brand="Apple"), STEMS, LABELS), ("Apple", "brand"))
        self.assertIsNone(ov.match(place(name="Apple", brand="Apple", confidence=0.3), STEMS, LABELS))

    def test_collect_keeps_the_strongest_evidence_and_the_country(self):
        rows = ov.collect([place(id="a", name="Infosys", hierarchy=["corporate_office"]),
                           place(id="b", name="Infosys Ltd", websites=["infosys.com"]),
                           place(id="c", name="Infosys", websites=["infosys.com"], country="US")],
                          STEMS, LABELS, CITIES, "IN")
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["ev"], rows[0]["ov"], rows[0]["city"]), ("site", "b", "Bengaluru"))


@unittest.skipUnless(importlib.util.find_spec("duckdb"), "duckdb not installed")
class Parquet(unittest.TestCase):
    def test_reads_the_overture_columns_from_parquet(self):
        import duckdb
        path = os.path.join(tempfile.mkdtemp(), "p.parquet")
        duckdb.sql(f"""COPY (SELECT 'id1' AS id, {{'primary': 'Infosys Mysore Campus'}} AS names,
            {{'names': {{'primary': NULL::VARCHAR}}}} AS brand, ['https://infosys.com'] AS websites,
            {{'hierarchy': ['business', 'corporate_office'], 'primary': 'corporate_office'}} AS taxonomy,
            0.95 AS confidence, [{{'country': 'IN'}}] AS addresses,
            {{'xmin': 76.6, 'xmax': 76.6, 'ymin': 12.3, 'ymax': 12.3}} AS bbox
            UNION ALL SELECT 'id2', {{'primary': 'Elsewhere'}}, {{'names': {{'primary': NULL::VARCHAR}}}}, [],
            {{'hierarchy': [], 'primary': ''}}, 0.9, [], {{'xmin': 2.3, 'xmax': 2.3, 'ymin': 48.8, 'ymax': 48.8}})
            TO '{path}' (FORMAT PARQUET)""")
        rows = list(ov.read_places(path, ov.COUNTRY_BBOX["IN"]))
        self.assertEqual([r["id"] for r in rows], ["id1"])
        self.assertEqual(ov.collect(rows, STEMS, LABELS, CITIES, "IN")[0]["ev"], "site")


if __name__ == "__main__":
    unittest.main()

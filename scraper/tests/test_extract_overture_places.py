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


OFFICE = ["services_and_business", "corporate_or_business_office", "information_technology_company"]


def place(**kw):
    p = {"id": "x", "name": "", "brand": None, "websites": [], "hierarchy": OFFICE, "confidence": 0.9,
         "country": "IN", "lat": 12.95, "lng": 77.7}
    p.update(kw)
    return p


class Rules(unittest.TestCase):
    """Cases measured on the 2026-11-18 release around Bengaluru."""

    def test_site_labels(self):
        self.assertEqual(ov.site_label("https://careers.infosys.com/x"), "infosys")
        self.assertEqual(ov.site_label("www.tcs.co.in"), "tcs")
        self.assertEqual(ov.site_label("https://bolt.earth/"), "")          # not Bolt
        self.assertEqual(ov.site_label("https://school.cambridge.edu.in/"), "")
        self.assertIn("tcs", LABELS["Tata Consultancy Services"])
        self.assertNotIn("greenhouse", LABELS["Zeta"])          # an ATS host is not the employer's site

    def test_website_ties_a_place_to_its_employer(self):
        self.assertEqual(ov.match(place(name="Tata Consultancy Services Sahyadri Park",
                                        websites=["https://www.tcs.com"]), STEMS, LABELS),
                         ("Tata Consultancy Services", "site"))

    def test_a_one_word_employer_needs_more_than_its_name(self):
        self.assertIsNone(ov.match(place(name="Apple Fresh Juice"), STEMS, LABELS))
        self.assertEqual(ov.match(place(name="Apple Hebbal", websites=["https://www.apple.com/in/"]), STEMS, LABELS),
                         ("Apple", "site"))

    def test_a_two_word_employer_by_name_and_office_category(self):
        self.assertEqual(ov.match(place(name="Tata Consultancy Services"), STEMS, LABELS),
                         ("Tata Consultancy Services", "office"))

    def test_the_office_rule_needs_the_whole_name(self):
        self.assertTrue(ov.names_the_employer("Refresh Of Cleveland Llc", "Refresh of Cleveland LLC"))
        self.assertTrue(ov.names_the_employer("T-Mobile Corporate Office", "T Mobile"))
        self.assertFalse(ov.names_the_employer("Red Hawk Midstream", "Red Hawk Technologies"))
        self.assertFalse(ov.names_the_employer("Royal Oaks Energy Services", "Royal Oaks"))
        self.assertIsNone(ov.match(place(name="Tata Consultancy Services Canteen"), STEMS, LABELS))

    def test_outlets_branches_atms_and_agents_are_not_offices(self):
        bank = ["services_and_business", "financial_service", "atm"]
        self.assertIsNone(ov.match(place(name="Infosys ATM", hierarchy=bank, websites=["infosys.com"]), STEMS, LABELS))
        self.assertIsNone(ov.match(place(name="Apple Store", hierarchy=["shopping", "specialty_store"],
                                         websites=["apple.com"]), STEMS, LABELS))
        self.assertIsNone(ov.match(place(name="Infosys Ltd. - Some Person", websites=["infosys.com"]), STEMS, LABELS))
        self.assertIsNone(ov.match(place(name="Infosys Insurance Agent: Some Person", websites=["infosys.com"]),
                                   STEMS, LABELS))

    def test_a_warehouse_is_not_a_store(self):
        self.assertTrue(ov.is_workplace(place(name="Infosys", hierarchy=[
            "services_and_business", "b2b_service", "b2b_transportation_and_storage_service"])))

    def test_brand_and_confidence(self):
        tcs = "Tata Consultancy Services"
        self.assertEqual(ov.match(place(name=tcs, brand=tcs, websites=["https://example.org"]), STEMS, LABELS),
                         (tcs, "brand"))
        self.assertIsNone(ov.match(place(name=tcs, brand=tcs, confidence=0.3), STEMS, LABELS))

    def test_a_one_word_brand_alone_is_not_enough(self):
        self.assertIsNone(ov.match(place(name="Apple", brand="Apple"), STEMS, LABELS))     # a dealer as often

    def test_dealer_showrooms_are_not_offices(self):
        self.assertIsNone(ov.match(place(name="Tata Consultancy Services Arena", websites=["tcs.com"]), STEMS, LABELS))

    def test_collect_keeps_the_strongest_evidence_and_the_country(self):
        rows = ov.collect([place(id="a", name="Tata Consultancy Services"),
                           place(id="b", name="Tata Consultancy Services Ltd", websites=["tcs.com"]),
                           place(id="c", name="Infosys", websites=["infosys.com"], country="US")],
                          STEMS, LABELS, CITIES, "IN")
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["ev"], rows[0]["ov"], rows[0]["city"]), ("site", "b", "Bengaluru"))

    def test_a_label_that_does_not_name_the_employer_is_replaced(self):
        rows = ov.collect([place(name="Bangalore", brand="Tata Consultancy Services", websites=["tcs.com"])],
                          STEMS, LABELS, CITIES, "IN")
        self.assertEqual(rows[0]["label"], "Tata Consultancy Services")

    def test_a_dealer_named_after_the_employer_is_not_its_office(self):
        self.assertTrue(ov.is_dealer("Tata Motors VST Motors", "Tata Motors"))
        self.assertTrue(ov.is_dealer("Panasonic India Karwa Enterprises", "Panasonic"))
        self.assertTrue(ov.is_dealer("Bajaj Finserv- Kun Motorcycles Private Limited", "Bajaj Finserv"))
        self.assertFalse(ov.is_dealer("Tata Motors Limited", "Tata Motors"))
        self.assertFalse(ov.is_dealer("Ericsson India Pvt. Ltd.", "Ericsson"))

    def test_a_branch_network_keeps_only_its_named_offices(self):
        towns = osm.Cities([("Metro", 20.0, 78.0, 5_000_000)] + [(f"T{i}", 10.0 + i, 75.0, 50_000) for i in range(9)])
        rows = [{"company": "Hero", "label": "Hero", "city": f"T{i}", "lat": 10.0 + i, "lng": 75.0} for i in range(9)]
        rows.append({"company": "Hero", "label": "Hero Regional Office", "city": "T0", "lat": 10.01, "lng": 75.0})
        kept = osm.drop_outlet_networks(rows, towns)
        self.assertEqual([r["label"] for r in kept], ["Hero Regional Office"])
        offices = [{"company": "Acme", "label": "Acme", "city": "Metro", "lat": 20.0 + i / 100, "lng": 78.0}
                   for i in range(9)]
        self.assertEqual(len(osm.drop_outlet_networks(offices, towns)), 9)      # a metro employer stays
        plant = [{"company": "Hero", "label": "Hero", "city": "T0", "lat": 10.0 + i / 1000, "lng": 75.0}
                 for i in range(12)]
        self.assertEqual(len(osm.drop_outlet_networks(plant, towns)), 12)       # one town campus stays

    def test_a_same_named_chain_across_the_country_is_dropped(self):
        def row(i, lng):
            return {"company": "Indian Oil", "label": "Indian Oil Corporation Ltd", "city": f"c{i}",
                    "lat": 8.0 + i, "lng": lng}
        pumps = [row(i, 72.0 + (i % 5) * 2) for i in range(osm.CHAIN_REGIONS + 3)]
        self.assertEqual(osm.drop_outlet_networks(pumps), [])
        offices = [row(i, 75.0) for i in range(8)]                # a handful of cities: real offices
        self.assertEqual(len(osm.drop_outlet_networks(offices)), 8)

    def test_a_same_named_chain_across_the_city_is_dropped(self):
        chain = [place(id=str(i), name="Infosys Point", websites=["infosys.com"],
                       lat=12.8 + i * 0.05, lng=77.5 + i * 0.05) for i in range(osm.OUTLET_CELLS + 2)]
        self.assertEqual(ov.collect(chain, STEMS, LABELS, CITIES, "IN"), [])
        campus = [place(id=str(i), name="Infosys Point", websites=["infosys.com"],
                        lat=12.845 + i * 0.002, lng=77.66) for i in range(10)]
        self.assertTrue(ov.collect(campus, STEMS, LABELS, CITIES, "IN"))


@unittest.skipUnless(importlib.util.find_spec("duckdb"), "duckdb not installed")
class Parquet(unittest.TestCase):
    def test_reads_the_overture_columns_from_parquet(self):
        import duckdb
        path = os.path.join(tempfile.mkdtemp(), "p.parquet")
        duckdb.sql(f"""COPY (SELECT 'id1' AS id, {{'primary': 'Infosys Mysore Campus'}} AS names,
            {{'names': {{'primary': NULL::VARCHAR}}}} AS brand, ['https://infosys.com'] AS websites,
            {{'hierarchy': ['services_and_business', 'corporate_or_business_office'], 'primary': 'x'}} AS taxonomy,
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

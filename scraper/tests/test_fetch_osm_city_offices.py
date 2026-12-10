"""The OpenStreetMap office matcher: which buildings count as an employer's workplace."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts", "maintenance"))
import fetch_osm_city_offices as f  # noqa: E402


class OfficeMatcher(unittest.TestCase):
    def test_stem_drops_legal_suffixes(self):
        self.assertEqual(f.stem("Infosys Limited"), "Infosys")
        self.assertEqual(f.stem("Bosch Global Software Technologies Pvt Ltd"), "Bosch")
        self.assertEqual(f.stem("Bosch India (RBEI)"), "Bosch")

    def test_owner_needs_a_word_break(self):
        self.assertEqual(f.owner({"name": "Arm Embedded Technologies"}, ["Arm"]), "Arm")
        self.assertEqual(f.owner({"name": "Armstrong Tower"}, ["Arm"]), "")

    def test_owner_reads_the_english_name_where_the_local_one_is_another_script(self):
        tags = {"name": "ソニー本社", "name:en": "Sony Headquarters", "office": "company"}
        self.assertEqual(f.owner(tags, ["Sony"]), "Sony")
        rows = f.parse({"elements": [dict(type="way", id=1, center={"lat": 35.6, "lon": 139.7}, tags=tags)]}, ["Sony"], "Tokyo")
        self.assertEqual(rows[0]["label"].split(",")[0], "Sony Headquarters")

    def test_owner_prefers_the_longest_name(self):
        self.assertEqual(f.owner({"name": "Amazon Web Services Campus"}, ["Amazon", "Amazon Web Services"]),
                         "Amazon Web Services")

    def test_retail_and_couriers_are_not_workplaces(self):
        self.assertFalse(f.is_workplace({"name": "DHL Bluedart courier", "office": "company"}))
        self.assertFalse(f.is_workplace({"name": "Samsung Smart Plaza", "shop": "electronics"}))
        self.assertTrue(f.is_workplace({"name": "Samsung R&D Institute", "office": "company"}))

    def test_parse_keeps_one_row_per_building(self):
        data = {"elements": [
            {"type": "way", "id": 1, "center": {"lat": 12.9, "lon": 77.6}, "tags": {"name": "Infosys", "office": "it"}},
            {"type": "node", "id": 2, "lat": 12.9001, "lon": 77.6001, "tags": {"name": "Infosys", "office": "it"}},
            {"type": "node", "id": 3, "lat": 12.8, "lon": 77.7, "tags": {"name": "Unrelated Ltd", "office": "it"}}]}
        rows = f.parse(data, ["Infosys"], "Bengaluru")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["company"], "Infosys")


if __name__ == "__main__":
    unittest.main()

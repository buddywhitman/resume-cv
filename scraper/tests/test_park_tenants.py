"""Tech-park tenant lists: the weakest evidence for a map pin, used only when there is nothing better."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import map_pins

MANYATA = (13.04812, 77.6199)


class ParkTenantData(unittest.TestCase):
    def test_every_park_names_its_source_and_tenants(self):
        parks = map_pins.park_tenants()
        self.assertTrue(parks)
        self.assertEqual(len({p["park"] for p in parks}), len(parks))
        for p in parks:
            self.assertTrue(p["source"].startswith("https://"), p["park"])
            self.assertTrue(p["source_published"], p["park"])
            self.assertTrue(p["tenants"], p["park"])
            self.assertEqual(len(set(p["tenants"])), len(p["tenants"]), p["park"])
            self.assertTrue(6 < p["lat"] < 36 and 68 < p["lng"] < 98, p["park"])   # in India


class ParkTenantPrecedence(unittest.TestCase):
    def _parks_for(self, company, offices):
        key = map_pins.employer_key(company)
        return {label for c, label, _lat, _lng in map_pins.tenant_offices(offices) if map_pins.employer_key(c) == key}

    def test_an_employer_with_no_office_gets_the_park(self):
        self.assertEqual(self._parks_for("Kyndryl", []), {"Manyata Tech Park", "DLF Cyber City"})

    def test_a_stated_or_mapped_office_nearby_wins(self):
        office = [("Kyndryl India", "Kyndryl Koramangala", 12.935, 77.624)]
        self.assertEqual(self._parks_for("Kyndryl", office), {"DLF Cyber City"})   # other city still listed

    def test_another_employer_s_office_changes_nothing(self):
        office = [("Infosys", "Infosys", MANYATA[0], MANYATA[1])]
        self.assertIn("Manyata Tech Park", self._parks_for("Target", office))

    def test_a_posting_naming_the_city_reaches_the_campus(self):
        offices = map_pins.tenant_offices([])
        ix = map_pins.build([("Target", "Bengaluru, India", "in", 3, None)], offices)
        self.assertIn("Manyata Tech Park", str(ix))


if __name__ == "__main__":
    unittest.main()

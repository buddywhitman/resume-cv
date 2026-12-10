"""map_pins: cities, employer pins, multi-location roles and named offices (no database)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import map_pins  # noqa: E402


def idx(rows, offices=()):
    return map_pins.build(rows, offices, lambda c: c.lower() + ".com")


class TestBuild(unittest.TestCase):
    def test_city_and_employer_pins(self):
        d = idx([("Acme", "London, UK", "uk", 3, "tech"), ("Beta", "London, UK", "uk", 1, "tech")])
        self.assertEqual(len(d["by_city"]), 1)
        city = next(iter(d["by_city"].values()))
        self.assertEqual(city["n"], 4)
        self.assertEqual([p["co"] for p in city["pins"]], ["Acme", "Beta"])
        self.assertEqual(city["pins"][0]["logo"], "acme.com")

    def test_multi_location_role_is_pinned_in_every_city(self):
        d = idx([("Acme", "London, UK; Paris, France", "all", 2, "tech")])
        self.assertEqual(len(d["by_city"]), 2)
        self.assertTrue(all(c["n"] == 2 for c in d["by_city"].values()))

    def test_named_office_gets_its_own_pin(self):
        rows = [("Microsoft", "Bengaluru, Lavelle Road, India", "india", 2, "tech"),
                ("Microsoft", "Bengaluru, India", "india", 5, "tech")]
        d = idx(rows, [("Microsoft", "Lavelle Road", 12.97, 77.60)])
        pins = next(iter(d["by_city"].values()))["pins"]
        self.assertEqual({(p.get("office"), p["n"]) for p in pins}, {("Lavelle Road", 2), (None, 5)})

    def test_pins_payload_is_compact_and_has_no_job_text(self):
        d = idx([("Acme", "London, UK", "uk", 3, "tech")])
        self.assertNotIn(b"locs", d["pins"])
        self.assertLess(len(d["pins_gz"]), len(d["pins"]) + 40)

    def test_unplaceable_locations_are_skipped(self):
        self.assertEqual(idx([("Acme", "Remote", "remote", 9, "tech")])["by_city"], {})


if __name__ == "__main__":
    unittest.main()


class LocalityPlacementTests(unittest.TestCase):
    def test_named_district_gets_its_own_point(self):
        import map_pins
        r = map_pins.build([("Bosch", "Electronic City, Bengaluru, Karnataka", "india", 5, ""),
                            ("Infosys", "Bengaluru, Karnataka", "india", 3, ""),
                            ("Wipro", "Jigani, Bengaluru", "india", 2, "")])
        pins = {p["co"]: p for c in r["by_city"].values() for p in c["pins"]}
        self.assertEqual(pins["Bosch"]["area"], "electronic city")
        self.assertEqual(pins["Wipro"]["area"], "jigani")
        self.assertNotIn("area", pins["Infosys"])
        self.assertNotEqual((pins["Bosch"]["lat"], pins["Bosch"]["lng"]), (pins["Infosys"]["lat"], pins["Infosys"]["lng"]))

    def test_far_homonym_is_ignored(self):
        import map_pins
        self.assertIsNone(map_pins.locality_for("Whitefield, Manchester", (53.48, -2.24)))


class HomeViewTests(unittest.TestCase):
    """Where the map opens for a visitor who has not shared a location."""

    def _idx(self):
        cities = [
            {"k": "a", "lat": 51.51, "lng": -0.13, "name": "London", "cc": "uk", "n": 900},
            {"k": "b", "lat": 53.48, "lng": -2.24, "name": "Manchester", "cc": "uk", "n": 200},
            {"k": "c", "lat": 12.97, "lng": 77.59, "name": "Bangalore", "cc": "india", "n": 500},
        ]
        top = {}
        for c in cities:
            top.setdefault(c["cc"], c)
        return {"cities": cities, "top_cc": top}

    def test_country_header_maps_to_scope_codes(self):
        self.assertEqual(map_pins.home(self._idx(), "GB")["name"], "London")
        self.assertEqual(map_pins.home(self._idx(), "IN")["name"], "Bangalore")

    def test_ip_position_picks_densest_city_nearby(self):
        h = map_pins.home(self._idx(), "GB", 53.0, -2.0)      # nearer Manchester, but London is not within 200 km
        self.assertEqual(h["name"], "Manchester")
        self.assertEqual(h["src"], "ip")

    def test_unknown_country_returns_none(self):
        self.assertIsNone(map_pins.home(self._idx(), "ZZ"))

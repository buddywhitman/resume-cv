"""map_pins: cities, employer pins, multi-location roles and named offices (no database)."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import map_pins  # noqa: E402


def idx(rows, offices=()):
    return opened(map_pins.build(rows, offices, lambda c: c.lower() + ".com"))


def opened(d):
    """The index with every city unpacked, as a visitor gets one."""
    return {**d, "by_city": {k: map_pins.place(d, k) for k in d["by_city"]}}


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
        # The posting naming Lavelle Road goes there; the ones that name only the city go to every
        # Microsoft office in the city (here the one), not to a pin at the city centre.
        self.assertEqual({(p.get("office"), p["n"]) for p in pins}, {("Lavelle Road", 7)})

    def test_a_board_name_variant_finds_the_employers_offices(self):
        # The board says "Qualcomm India (QNN/ADAS)", the office source "Qualcomm": entities.resolve()
        # gives both the one canonical name, so the role sits on the building.
        r = map_pins.build([("Qualcomm India (QNN/ADAS)", "Bengaluru, Karnataka", "india", 4, "")],
                           [("Qualcomm", "Qualcomm Bengaluru", 12.93, 77.69)])
        pins = map_pins.place(r, next(iter(r["by_city"])))["pins"]
        self.assertEqual([p.get("office") for p in pins], ["Qualcomm Bengaluru"])
        self.assertEqual(map_pins.employer_key("Jpmc"), map_pins.employer_key("JPMorgan Chase"))
        self.assertNotEqual(map_pins.employer_key("Tata Motors"), map_pins.employer_key("Tata Consultancy Services"))

    def test_pins_payload_is_compact_and_has_no_job_text(self):
        d = idx([("Acme", "London, UK", "uk", 3, "tech")])
        self.assertNotIn(b"locs", d["pins"])
        self.assertLess(len(d["pins_gz"]), len(d["pins"]) + 40)

    def test_unplaceable_locations_are_skipped(self):
        self.assertEqual(idx([("Acme", "Remote", "remote", 9, "tech")])["by_city"], {})


class SegmentCounts(unittest.TestCase):
    def test_segments_split_every_city_by_work_and_level_and_sum_to_its_total(self):
        rows = [("A", "Bengaluru", "india", 4, "", "remote", "new_grad"),
                ("B", "Bengaluru", "india", 3, "", "onsite", "senior"),
                ("C", "Bengaluru", "india", 2, "", None, None),
                ("D", "Bengaluru", "india", 1, "", "hybrid", "junior")]
        c = idx(rows)["cities"][0]
        self.assertEqual(sum(v for _, _, v in c["s"]), c["n"])
        got = {(w, l): v for w, l, v in c["s"]}
        self.assertEqual(got, {(2, 0): 4, (0, 2): 3, (3, 3): 2, (1, 1): 1})

    def test_unstated_is_counted_as_unknown_never_guessed(self):
        self.assertEqual(map_pins.segment(None, None), (3, 3))
        self.assertEqual(map_pins.segment("Remote", "internship"), (2, 0))
        self.assertEqual(map_pins.segment("", "staff"), (3, 2))

    def test_five_column_rows_still_build(self):
        c = idx([("A", "Bengaluru", "india", 5, "")])["cities"][0]
        self.assertEqual(c["s"], [[3, 3, 5]])

    def test_country_wide_roles_carry_their_segment_to_each_office(self):
        off = [("Acme", "Pune", 18.52, 73.85), ("Acme", "Delhi", 28.6, 77.2)]
        r = idx([("Acme", "Pune", "india", 1, "", "remote", "new_grad"),
                 ("Acme", "India", "india", 6, "", "hybrid", "junior")], off)
        for c in r["cities"]:
            self.assertEqual(sum(v for _, _, v in c.get("s", [])), c["n"], c["name"])


class ClickedPoint(unittest.TestCase):
    def test_a_click_beside_the_point_still_finds_the_pin(self):
        r = map_pins.build([("Beta", "Pune", "india", 4, ""), ("Acme", "Bengaluru", "india", 6, "")],
                           [("Acme", "North Tower", 13.04, 77.6), ("Acme", "South Tower", 12.9, 77.6)])
        by = {c["name"]: map_pins.place(r, c["k"]) for c in r["cities"]}
        true = by["Pune"]["pins"][0]
        got = map_pins.nearest_pin(by["Pune"], "Beta", (true["lat"] + 0.0035, true["lng"] - 0.004))
        self.assertEqual(got, true)
        self.assertEqual(map_pins.nearest_pin(by["Bengaluru"], "Acme", (13.0399, 77.6002))["office"], "North Tower")
        self.assertEqual(map_pins.nearest_pin(by["Bengaluru"], "Acme", (12.9001, 77.5999))["office"], "South Tower")
        self.assertIsNone(map_pins.nearest_pin(by["Pune"], "Nobody", (18.5, 73.8)))


if __name__ == "__main__":
    unittest.main()


class LocalityPlacementTests(unittest.TestCase):
    def test_named_district_gets_its_own_point(self):
        import map_pins
        r = map_pins.build([("Bosch", "Electronic City, Bengaluru, Karnataka", "india", 5, ""),
                            ("Infosys", "Bengaluru, Karnataka", "india", 3, ""),
                            ("Wipro", "Jigani, Bengaluru", "india", 2, "")])
        pins = {p["co"]: p for c in opened(r)["by_city"].values() for p in c["pins"]}
        self.assertEqual(pins["Bosch"]["area"], "electronic city")
        self.assertEqual(pins["Wipro"]["area"], "jigani")
        self.assertNotIn("area", pins["Infosys"])
        self.assertNotEqual((pins["Bosch"]["lat"], pins["Bosch"]["lng"]), (pins["Infosys"]["lat"], pins["Infosys"]["lng"]))

    def test_far_homonym_is_ignored(self):
        import map_pins
        self.assertIsNone(map_pins.locality_for("Whitefield, Manchester", (53.48, -2.24)))


class MultiOfficeTests(unittest.TestCase):
    """An employer with several buildings in a city: where its roles appear."""
    OFF = [("Acme", "Acme Whitefield Campus", 12.97, 77.75), ("Acme", "Acme Electronic City", 12.845, 77.66),
           ("Acme", "Acme Hyderabad", 17.44, 78.38)]

    def _pins(self, rows):
        r = opened(map_pins.build(rows, self.OFF))
        return [p for c in r["by_city"].values() for p in c["pins"] if p["co"] == "Acme"], r

    def test_unplaced_roles_show_at_every_office_in_the_city(self):
        pins, r = self._pins([("Acme", "Bengaluru, Karnataka", "india", 6, "")])
        self.assertEqual(sorted(p["office"] for p in pins), ["Acme Electronic City", "Acme Whitefield Campus"])
        self.assertTrue(all(p["n"] == 6 and p["w"] == 3 and p["of"] == 2 for p in pins))
        city = json.loads(r["pins"])["cities"][0]
        self.assertEqual(city["n"], 6)            # the city counts each role once

    def test_buildings_with_the_same_name_stay_separate_and_are_not_counted_twice(self):
        # OSM often labels several of a company's buildings with just its name; production showed
        # Accenture at 13,200 roles in Bengaluru (10 x 1,320) before offices were keyed by point too.
        off = [("Beta", "Beta", 12.92, 77.68), ("Beta", "Beta", 12.93, 77.69), ("Beta", "Beta Tower", 12.95, 77.70)]
        r = opened(map_pins.build([("Beta", "Bengaluru", "india", 9, "")], off))
        pins = [p for c in r["by_city"].values() for p in c["pins"] if p["co"] == "Beta"]
        self.assertEqual(len(pins), 3)
        self.assertTrue(all(p["n"] == 9 for p in pins))
        self.assertAlmostEqual(sum(p["w"] for p in pins), 9)

    def test_a_named_district_picks_the_office_there(self):
        pins, _ = self._pins([("Acme", "Whitefield, Bengaluru", "india", 4, "")])
        self.assertEqual([p["office"] for p in pins], ["Acme Whitefield Campus"])
        self.assertNotIn("of", pins[0])

    def test_an_office_in_another_city_is_never_used(self):
        pins, _ = self._pins([("Acme", "Bengaluru", "india", 2, "")])
        self.assertNotIn("Acme Hyderabad", [p.get("office") for p in pins])


class ScopeTests(unittest.TestCase):
    """Specific first, general last: a role shows at the building it is tied to, general roles at all."""
    OFF = [("Acme", "Acme Whitefield Campus", 12.97, 77.75), ("Acme", "Acme Electronic City", 12.845, 77.66),
           ("Acme", "Acme Hyderabad", 17.44, 78.38), ("Acme", "Acme London", 51.51, -0.12)]

    def _idx(self, rows):
        # an office needs a city on the map to belong to, so the other offices' cities have a role each
        return opened(map_pins.build(rows + [("Other", "Hyderabad", "india", 1, ""), ("Other", "Bengaluru", "india", 1, ""), ("Other", "London", "uk", 1, "")], self.OFF))

    def _pins(self, idx):
        return {p["office"]: p for c in idx["by_city"].values() for p in c["pins"] if p["co"] == "Acme"}

    def test_a_country_only_posting_shows_at_every_office_in_that_country(self):
        pins = self._pins(self._idx([("Acme", "India", "india", 4, "")]))
        self.assertEqual(sorted(pins), ["Acme Electronic City", "Acme Hyderabad", "Acme Whitefield Campus"])
        self.assertTrue(all(p["n"] == 4 and p["of"] == 3 for p in pins.values()))
        self.assertAlmostEqual(sum(p["w"] for p in pins.values()), 4, delta=0.05)

    def test_a_town_we_cannot_place_is_on_no_pin(self):
        """It counted as country-wide once: 3,400 roles in other towns stood on each of a chain's shops."""
        idx = self._idx([("Acme", "Foix, Somewhere Unrecognised, India", "india", 2, ""), ("Acme", "India - Remote", "india", 1, "")])
        self.assertEqual({p["n"] for p in self._pins(idx).values()}, {1})
        self.assertEqual(map_pins.row_targets(idx, "Acme", "Foix, Somewhere Unrecognised, India", "india"), set())
        self.assertEqual(idx["wide_locs"], {"india": ["India - Remote"]})

    def test_an_unknown_scope_is_not_guessed(self):
        self.assertEqual(self._pins(self._idx([("Acme", "Remote", "remote", 5, "")])), {})

    def test_specific_roles_stay_off_the_other_offices(self):
        idx = self._idx([("Acme", "Whitefield, Bengaluru", "india", 3, ""), ("Acme", "India", "india", 4, ""),
                         ("Acme", "Bengaluru", "india", 5, "")])
        wf = map_pins.row_targets(idx, "Acme", "Whitefield, Bengaluru", "india")
        ec = (12.845, 77.66)
        self.assertEqual(wf, {(12.97, 77.75)})
        self.assertNotIn(ec, wf)
        # general ones reach every office they could belong to
        self.assertIn(ec, map_pins.row_targets(idx, "Acme", "Bengaluru", "india"))
        self.assertEqual(len(map_pins.row_targets(idx, "Acme", "India", "india")), 3)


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


class CampusMergeTests(unittest.TestCase):
    def test_nearby_buildings_of_one_employer_become_one_campus_at_the_dense_core(self):
        from map_pins import campuses
        rows = [("Infosys", "Infosys Phase 2 annex", 12.8440, 77.6700)]
        # main campus: four buildings within ~300 m, 700 m from the annex
        rows += [("Infosys", f"Infosys Phase 1 B{i}", 12.8500 + i * 0.001, 77.6770) for i in range(4)]
        out = campuses(rows)
        self.assertEqual(len(out), 1)
        self.assertTrue(out[0][1].startswith("Infosys Phase 1"))

    def test_same_labelled_adjacent_pins_collapse(self):
        from map_pins import campuses
        rows = [("Bosch", "RBEI", 12.9000, 77.6000), ("Bosch", "RBEI", 12.9004, 77.6003)]
        self.assertEqual(len(campuses(rows)), 1)

    def test_far_apart_offices_and_other_employers_stay_separate(self):
        from map_pins import campuses
        rows = [("Acme", "A", 12.90, 77.60), ("Acme", "B", 12.99, 77.70), ("Other", "A", 12.90, 77.60)]
        self.assertEqual(len(campuses(rows)), 3)


class RoleCardsSayWhatIsNotStated(unittest.TestCase):
    def test_cards_label_unknown_instead_of_hiding_it(self):
        js = open(os.path.join(os.path.dirname(__file__), "..", "jobmap.js"), encoding="utf-8").read()
        self.assertIn("Work type not stated", js)
        self.assertIn("Level not stated", js)

    def test_queries_return_the_work_arrangement(self):
        import map_pins
        self.assertIn("work_arrangement", map_pins.JOBS_SQL)
        self.assertIn("work_arrangement", map_pins.OFFICE_JOBS_SQL)


class ParkGazetteerTests(unittest.TestCase):
    """Tech parks and SEZs from the country extract: a posting that names one lands on it."""

    def setUp(self):
        self._saved = map_pins._LOCALITIES
        names, max_km, longest = map_pins._localities()
        names = dict(names)
        names[("embassy", "tech", "village")] = [(12.93, 77.69)]
        names[("mindspace",)] = [(17.44, 78.38), (19.17, 72.99)]   # Hyderabad and Navi Mumbai
        map_pins._LOCALITIES = (names, max_km, max(longest, 3))

    def tearDown(self):
        map_pins._LOCALITIES = self._saved

    def test_a_named_park_is_the_point(self):
        hit = map_pins.locality_for("Embassy Tech Village, Outer Ring Road, Bengaluru", (12.97, 77.59))
        self.assertEqual(hit, ("embassy tech village", [12.93, 77.69]))

    def test_a_park_in_several_cities_resolves_to_the_nearest_copy(self):
        self.assertEqual(map_pins.locality_for("Mindspace, Airoli", (19.07, 72.88))[1], [19.17, 72.99])
        self.assertEqual(map_pins.locality_for("Mindspace", (17.385, 78.49))[1], [17.44, 78.38])

    def test_a_park_far_from_the_city_is_ignored(self):
        self.assertIsNone(map_pins.locality_for("Mindspace", (28.61, 77.21)))

    def test_the_longest_name_wins(self):
        hit = map_pins.locality_for("Electronic City Phase 2, Bengaluru", (12.97, 77.59))
        self.assertTrue(hit[0].startswith("electronic city"))


class DistrictGazetteerTests(unittest.TestCase):
    """OSM suburbs and neighbourhoods: the last place a posting's text can name before the city point."""

    def setUp(self):
        self._saved = map_pins._DISTRICTS
        map_pins._DISTRICTS = ({
            ("jayanagar",): [(12.925, 77.583)],
            ("gandhi", "nagar"): [(12.98, 77.57), (13.05, 77.62), (17.40, 78.48)],   # two in Bengaluru
            ("sector", "62"): [(28.621, 77.364), (28.621, 77.3645)],                 # one place, two nodes
            ("embassy", "tech", "village"): [(10.0, 70.0)],                          # a park's name too
        }, 3)

    def tearDown(self):
        map_pins._DISTRICTS = self._saved

    def test_a_suburb_in_the_city_is_the_point(self):
        self.assertEqual(map_pins.locality_for("Jayanagar, Bengaluru", (12.97, 77.59)),
                         ("jayanagar", [12.925, 77.583]))

    def test_two_copies_at_one_place_are_one_point(self):
        name, pt = map_pins.locality_for("Noida Sector 62", (28.5355, 77.391))
        self.assertEqual(name, "sector 62")
        self.assertAlmostEqual(pt[1], 77.36425, places=4)

    def test_a_name_twice_in_one_city_is_ambiguous(self):
        self.assertIsNone(map_pins.locality_for("Gandhi Nagar, Bengaluru", (12.97, 77.59)))
        self.assertEqual(map_pins.locality_for("Gandhi Nagar, Hyderabad", (17.385, 78.49))[1], [17.4, 78.48])

    def test_a_suburb_of_another_city_is_ignored(self):
        self.assertIsNone(map_pins.locality_for("Jayanagar", (28.61, 77.21)))

    def test_a_curated_district_or_park_comes_first(self):
        hit = map_pins.locality_for("Whitefield, Jayanagar", (12.97, 77.59))
        self.assertEqual(hit[0], "whitefield")


class SpreadCapTests(unittest.TestCase):
    def test_an_employer_with_many_campuses_is_not_pinned_on_every_one_without_evidence(self):
        off = [("Mega", f"Mega Block {i}", 12.80 + i * 0.03, 77.50 + i * 0.03) for i in range(map_pins.SPREAD_MAX + 2)]
        r = opened(map_pins.build([("Mega", "Bengaluru", "india", 5, "")], off))
        pins = [p for c in r["by_city"].values() for p in c["pins"] if p["co"] == "Mega"]
        self.assertEqual(len(pins), 1)
        self.assertNotIn("office", pins[0])

    def test_a_named_campus_is_still_used(self):
        off = [("Mega", f"Mega Block {i}", 12.80 + i * 0.03, 77.50 + i * 0.03) for i in range(map_pins.SPREAD_MAX + 2)]
        r = opened(map_pins.build([("Mega", "Mega Block 3, Bengaluru", "india", 5, "")], off))
        pins = [p for c in r["by_city"].values() for p in c["pins"] if p["co"] == "Mega"]
        self.assertEqual([p["office"] for p in pins], ["Mega Block 3"])


class CountryExtractFiles(unittest.TestCase):
    def test_offices_and_parks_gz_are_read(self):
        import gzip
        import tempfile
        from unittest import mock
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "data"))
        with gzip.open(os.path.join(d, "data", "offices_in.json.gz"), "wt") as f:
            json.dump({"offices": [{"company": "Acme", "label": "Acme Pune", "lat": 18.5, "lng": 73.8}]}, f)
        with gzip.open(os.path.join(d, "data", "parks_in.json.gz"), "wt") as f:
            json.dump({"parks": [{"name": "Rajiv Gandhi Infotech Park", "lat": 18.59, "lng": 73.71},
                                 {"name": "IT Park", "lat": 18.5, "lng": 73.8}]}, f)
        saved = map_pins._LOCALITIES
        try:
            with mock.patch.object(map_pins, "__file__", os.path.join(d, "map_pins.py")):
                map_pins._LOCALITIES = None
                self.assertEqual(map_pins.osm_offices(), [("Acme", "Acme Pune", 18.5, 73.8)])
                names = map_pins._localities()[0]
                self.assertIn(("rajiv", "gandhi", "infotech", "park"), names)
                self.assertNotIn(("it", "park"), names)            # generic words only
        finally:
            map_pins._LOCALITIES = saved

"""Raw location text -> city: golden cases from the Geography tab's 'new in this window'."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

import city_resolver as C  # noqa: E402

CITIES = {
    "mexico city - paseo": "Mexico City",
    "london - tower place west": "London",
    "london - the river building hq (remote)": "London",
    "new york - 1166": "New York",
    "san luis potosí city": "San Luis Potosí",
    "cluj-napoca - decembrie": "Cluj-Napoca",
    "warsaw - prosta": "Warsaw",
    "paris - pyramides": "Paris",
    "sydney - barangaroo": "Sydney",
    "tokyo - akasaka": "Tokyo",
    "dallas (usdalfri) frisco ai hub": "Dallas",
    "tel aviv/ hybrid (israel)": "Tel Aviv",
    "embassy park - bengaluru": "Bengaluru",
    "cochin": "Kochi",
    "vietnam > da nang : lo so 4": "Da Nang",
    "singapore - marina view": "Singapore",
    "usa - va - roanoke": "Roanoke",
    "us-missouri-liberty-3160 west heartland drive": "Liberty",
    "office - israel - petach tikva": "Petah Tikva",
    "fort gordon": "Augusta",
    "sysco allentown – main office": "Allentown",
    "greater seattle area; denver": "Seattle",
    "shanghai; beijing": "Shanghai",
}


class TestResolve(unittest.TestCase):
    def test_golden_cities(self):
        for raw, want in CITIES.items():
            with self.subTest(raw=raw):
                r = C.resolve(raw)
                self.assertEqual((r["kind"], r["city"].replace("í", "í")), ("city", want))

    def test_multi_location_is_first_and_flagged(self):
        r = C.resolve("shanghai; beijing")
        self.assertEqual((r["city"], r["multi"]), ("Shanghai", True))
        self.assertFalse(C.resolve("tel aviv/ hybrid (israel)")["multi"])

    def test_country_wide_is_not_a_city(self):
        for raw, c in (("uk wide", "uk"), ("usa wide", "us")):
            r = C.resolve(raw)
            self.assertEqual((r["kind"], r["country"], r["city"]), ("country", c, None))

    def test_one_office_many_spellings_share_a_label(self):
        labels = {C.label(x) for x in ("manchester - main office", "manchester - main office (remote)")}
        self.assertEqual(labels, {"manchester"})

    def test_not_guessed(self):
        for raw in ("queenstown", "villa park", "54a nguyen chi thanh", "ofc2 - avenida chile",
                    "2 locations | business channel", "viessmann workforce gmbh", ""):
            with self.subTest(raw=raw):
                self.assertEqual(C.resolve(raw)["kind"], "unresolved")
                self.assertEqual(C.label(raw), raw.strip().lower())

    def test_properties_are_not_places(self):
        self.assertEqual(C.resolve("royal island resort & spa")["kind"], "property")

    def test_regions_keep_their_name(self):
        r = C.resolve("imo state")
        self.assertEqual((r["kind"], r["city"], r["country"]), ("region", "Imo State", "nigeria"))


if __name__ == "__main__":
    unittest.main()

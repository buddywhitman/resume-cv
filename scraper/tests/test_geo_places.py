"""geo.py: a state-first US address is read, and only a bare country counts as the whole country."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import geo


class StateFirst(unittest.TestCase):
    def test_the_state_may_come_before_the_city(self):
        for text, city, state in (("FL - Jacksonville", "jacksonville", "fl"), ("US-TX-Austin", "austin", "tx"),
                                  ("NC-Winston-Salem", "winston-salem", "nc"), ("NY - New York - 5th Ave, United States", "new york", "ny")):
            self.assertEqual(geo.job_place(text, "us")[:3], ("us", city, state), text)
            self.assertEqual(geo.job_place(text, "us")[3], geo.job_place(f"{city}, {state.upper()}", "us")[3])

    def test_state_and_city_have_to_agree(self):
        for text, scope in (("FL - Boston Heights", "us"), ("DE - Berlin", "de"), ("IN - Bengaluru", "us"), ("XX - Austin", "us")):
            self.assertIsNone(geo.job_place(text, scope), text)


class Towns(unittest.TestCase):
    def test_a_small_town_is_found_in_its_own_country_or_state(self):
        for text, scope, at in (("Foix, Occitanie, France", "fr", [42.97, 1.61]), ("Selah, WA, United States", "us", [46.65, -120.53]),
                                ("FL - Mount Dora", "us", [28.8, -81.64]), ("Tewkesbury, UK", "uk", [51.99, -2.16])):
            self.assertEqual((geo.job_place(text, scope) or [None])[-1], at, text)

    def test_what_could_be_two_places_or_a_region_is_left_off(self):
        for text, scope in (("Selah, United States", "us"), ("Newport, UK", "uk"), ("Bretagne, France", "fr"), ("Kent, UK", "uk"),
                            ("Poitou, Vienne, France", "fr"), ("Field, UK", "uk"), ("Remote, OR", "us"), ("Foix", "remote"), ("Foix", "")):
            self.assertIsNone(geo.job_place(text, scope), text)

    def test_every_line_can_be_found(self):
        import gzip
        with gzip.open(os.path.join(os.path.dirname(geo.__file__), "data", "town_coords.txt.gz"), "rt", encoding="utf-8") as f:
            lines = f.read().splitlines()
        self.assertGreater(len(lines), 100_000)
        for line in lines[:50] + lines[::500] + lines[-50:]:
            group, name, lat, lng = line.split("|")
            self.assertEqual(geo.town(group, name), [float(lat), float(lng)], line)
        self.assertIsNone(geo.town("fr", "aaaa"))
        self.assertIsNone(geo.town("nowhere", "foix"))


class WholeCountry(unittest.TestCase):
    def test_a_country_and_nothing_else(self):
        for text in ("France", "India - Remote", "Remote (US)", "Pan India", "United States of America", "U.S.", "Republic of India",
                     "Anywhere in India", "United Kingdom, United Kingdom", "Field Based - UK", "Bosnia and Herzegovina", "India, IND"):
            self.assertTrue(geo.names_only_a_country(text), text)

    def test_a_place_in_it_is_not_the_country(self):
        for text in ("Foix, Occitanie, France", "CONDOM, , France", "Selah, WA, United States", "FL - Smalltown",
                     "Building 7, India", "Remote", "Multiple Locations", "", None):
            self.assertFalse(geo.names_only_a_country(text), text)


if __name__ == "__main__":
    unittest.main()

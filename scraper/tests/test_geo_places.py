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

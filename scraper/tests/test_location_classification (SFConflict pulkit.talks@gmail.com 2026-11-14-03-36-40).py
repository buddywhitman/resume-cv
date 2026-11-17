"""Location classification - false positives and false negatives both matter.

`classify_market_location_scope` decides the market a job belongs to, which is what a
seeker filters on. The previous version matched a hardcoded city list anywhere in the
string and fell back to "remote". Measured against 46,795 live rows it was wrong in both
directions at scale:

  * 32.8% of all jobs landed in "remote" - mostly on-site US roles whose city wasn't on
    the list ('Hawthorne, CA' 800 rows, 'Bastrop, TX' 622, 'Redmond, WA' 468). There were
    no US state codes at all.
  * Bare city names are ambiguous and the first dict entry won: 'Cambridge, MA' -> uk,
    'Birmingham, AL' -> uk, 'Manchester, NH' -> uk, 'Dublin, OH' -> ie,
    'Sydney, Nova Scotia' -> au, and 'La Defense, France' -> us (the US pattern contained
    the bare token "la").

After: us 38.6%, remote 5.4%, and only 1.8% of rows are non-empty but unparsed.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from sector_adapters import classify_market_location_scope as classify  # noqa: E402


class TestNoFalsePositives(unittest.TestCase):
    """A city name alone must not be allowed to pick a country."""

    def test_us_cities_sharing_a_name_with_a_uk_city(self):
        for loc in ["Cambridge, MA", "Birmingham, AL", "Manchester, NH"]:
            with self.subTest(loc=loc):
                self.assertEqual(classify(loc), "us")

    def test_the_uk_originals_still_resolve_to_uk(self):
        for loc in ["Cambridge, UK", "Birmingham, England", "Manchester, United Kingdom"]:
            with self.subTest(loc=loc):
                self.assertEqual(classify(loc), "uk")

    def test_dublin_ohio_is_not_ireland(self):
        self.assertEqual(classify("Dublin, OH"), "us")
        self.assertEqual(classify("Dublin, Ireland"), "ie")

    def test_sydney_nova_scotia_is_not_australia(self):
        self.assertEqual(classify("Sydney, Nova Scotia"), "ca")
        self.assertEqual(classify("Sydney, Australia"), "au")

    def test_substring_tokens_do_not_match(self):
        """'La Defense, France' used to be us because "la" was a bare token in the US
        pattern; 'Malaysia' must not match the "asia" region hint."""
        self.assertEqual(classify("La Defense, France"), "fr")
        self.assertEqual(classify("Malaysia"), "my")
        self.assertEqual(classify("Eurasia Group"), "unspecified")


class TestNoFalseNegatives(unittest.TestCase):
    """On-site jobs must not disappear into the remote bucket."""

    def test_us_state_codes(self):
        for loc in ["Hawthorne, CA", "Bastrop, TX", "Redmond, WA", "Starbase, TX",
                    "Las Vegas, NV", "Cape Canaveral, FL", "Woodinville, WA"]:
            with self.subTest(loc=loc):
                self.assertEqual(classify(loc), "us")

    def test_countries_the_old_list_lacked(self):
        self.assertEqual(classify("Hong Kong"), "hk")
        self.assertEqual(classify("CN,Shanghai"), "cn")
        self.assertEqual(classify("RO,Iasi"), "ro")
        self.assertEqual(classify("Lagos, Nigeria"), "ng")
        self.assertEqual(classify("Armenia, Armenia"), "am")

    def test_iso_prefixed_feed_format(self):
        """Several ATS feeds put the ISO country first."""
        self.assertEqual(classify("MY,Penang"), "my")
        self.assertEqual(classify("TW,Hsinchu-Rant Plaza"), "tw")
        self.assertEqual(classify("US,CA,San Jose"), "us")

    def test_hyphen_separated_and_missing_comma_formats(self):
        self.assertEqual(classify("USA-Colorado-Fort Collins-4380 Ziegler Road"), "us")
        self.assertEqual(classify("Singapore-Yishun"), "sg")
        self.assertEqual(classify("San Mateo, CA United States"), "us")


class TestAmbiguousTwoLetterCodes(unittest.TestCase):
    """CA/IN/DE/GA are both US states and country codes. Position disambiguates: feeds
    that emit an ISO country put it first, a US address puts the state after the city."""

    def test_state_after_city_is_the_us_state(self):
        self.assertEqual(classify("Hawthorne, CA"), "us")
        self.assertEqual(classify("Indianapolis, IN"), "us")
        self.assertEqual(classify("Wilmington, DE"), "us")
        self.assertEqual(classify("Atlanta, GA"), "us")

    def test_leading_code_is_the_country(self):
        self.assertEqual(classify("CA,Toronto"), "ca")
        self.assertEqual(classify("IN,Bengaluru"), "india")
        self.assertEqual(classify("DE,Berlin"), "de")

    def test_spelled_out_country_always_wins(self):
        self.assertEqual(classify("Toronto, Canada"), "ca")
        self.assertEqual(classify("Berlin, Germany"), "de")
        self.assertEqual(classify("Bengaluru, India"), "india")

    def test_canadian_provinces(self):
        self.assertEqual(classify("Toronto, ON"), "ca")
        self.assertEqual(classify("Vancouver, British Columbia"), "ca")


class TestUnknownIsNotRemote(unittest.TestCase):
    """The single most consequential change: "we couldn't parse this" used to be reported
    as "remote", which told every remote-seeking user that a third of the index was
    remote when most of it was on-site work."""

    def test_missing_location_is_unspecified(self):
        for loc in ["", "   ", None]:
            with self.subTest(loc=loc):
                self.assertEqual(classify(loc), "unspecified")

    def test_unparseable_is_unspecified_not_remote(self):
        for loc in ["N/A", "Hybrid", "In-Office"]:
            with self.subTest(loc=loc):
                self.assertNotEqual(classify(loc), "remote")

    def test_genuinely_remote_is_remote(self):
        for loc in ["Remote", "Home based - Worldwide", "Work from home",
                    "Anywhere", "Fully Remote"]:
            with self.subTest(loc=loc):
                self.assertEqual(classify(loc), "remote")

    def test_multi_market_is_neither_remote_nor_unknown(self):
        for loc in ["EMEA", "APAC", "Asia"]:
            with self.subTest(loc=loc):
                self.assertEqual(classify(loc), "multiple")

    def test_a_placeholder_naming_no_place_is_unknown_not_abroad(self):
        """Workday's "5 Locations" names no place. As 'multiple' it matched no one's work
        authorisation and hid 29,354 roles; unknown is shown, ranked low."""
        for loc in ["2 Locations", "17 Locations", "Multiple Locations",
                    "4 Locations   |   Regional Wealth Management"]:
            with self.subTest(loc=loc):
                self.assertEqual(classify(loc), "unspecified")


class TestLocationScopes(unittest.TestCase):
    """Every country a role can be worked from."""

    def setUp(self):
        from sector_adapters import location_scopes, is_location_placeholder
        self.scopes, self.placeholder = location_scopes, is_location_placeholder

    def test_several_places_list_each_country(self):
        self.assertEqual(self.scopes("Bengaluru; Hyderabad; Singapore"), ["india", "sg"])
        self.assertEqual(self.scopes("London | Paris"), ["fr", "uk"])
        self.assertEqual(self.scopes("Remote-Canada; Remote-US"), ["ca", "us"])

    def test_a_region_lists_its_countries(self):
        apac = self.scopes("Remote - APAC")
        self.assertIn("india", apac)
        self.assertIn("au", apac)
        self.assertNotIn("us", apac)
        self.assertIn("de", self.scopes("Remote - EMEA"))
        self.assertNotIn("india", self.scopes("Remote - EMEA"))

    def test_nothing_known_is_empty(self):
        for loc in ("", "5 Locations", "Remote", "Multiple Locations"):
            self.assertEqual(self.scopes(loc), [], loc)

    def test_placeholders(self):
        self.assertTrue(self.placeholder("3 Locations"))
        self.assertFalse(self.placeholder("Remote - EMEA"))
        self.assertFalse(self.placeholder("Pune"))

    def test_us_towns_named_after_countries_are_us(self):
        """Addresses run city -> state -> country, so a country name sitting *before* a
        US state qualifier is a city. Found in production: 'Holland, MI, US, 49424' was
        classified as the Netherlands and shown to users under the EU location filter."""
        for loc in ["Holland, MI, US, 49424", "Holland, MI", "Jordan, MN",
                    "Mexico, MO, US", "Chile, NY", "Lebanon, NH", "Peru, IN"]:
            with self.subTest(loc=loc):
                self.assertEqual(classify(loc), "us")

    def test_the_real_country_still_wins_without_a_us_state(self):
        """The guard above must not swallow genuine foreign locations."""
        for loc, want in [("Amsterdam, Netherlands", "nl"), ("Paris, France", "fr"),
                          ("Beijing, China", "cn"), ("Toronto, Ontario, Canada", "ca"),
                          ("Germany - Remote", "de"), ("Bangalore, India", "india")]:
            with self.subTest(loc=loc):
                self.assertEqual(classify(loc), want)

    def test_iso_prefixed_feeds_still_resolve(self):
        """'US,CA,San Jose' and 'CN,Shanghai' put the country first - the positional rule
        must not break the feeds it was originally written for."""
        self.assertEqual(classify("US,CA,San Jose"), "us")
        self.assertEqual(classify("CN,Shanghai"), "cn")
        self.assertEqual(classify("Hawthorne, CA"), "us")


if __name__ == "__main__":
    unittest.main(verbosity=2)


class TestWordsAreNotCodes(unittest.TestCase):
    """Two-letter pieces of names, accents, and countries that are also US towns."""

    def test_cases(self):
        cases = {
            "Stoke-on-Trent": "uk", "Port-au-Prince, Haiti": "ht", "1983 - COUNTRYSIDE IL": "us",
            "US-CA-San Jose": "us", "IN-Bangalore": "india", "Jamaica, NY": "us",
            "West Lebanon, NH": "us", "Kingston, Jamaica": "jm", "Athens, Georgia": "us",
            "Tbilisi, Georgia": "ge", "Kitwe, Zambia": "zm", "Bissau, Guinea-Bissau": "gw",
            "Pyongyang, Korea, Democratic People's Republic of": "kp",
            "Seoul, Korea, Republic of": "kr", "Cần Thơ": "vn", "Hawthorne, CA": "us",
        }
        for loc, want in cases.items():
            with self.subTest(loc=loc):
                self.assertEqual(classify(loc), want)

    def test_never_a_wrong_country_from_a_word(self):
        for loc in ("Rostov-on-Don", "Al-Kut", "Port-de-Paix", "Nam Định"):
            with self.subTest(loc=loc):
                self.assertNotIn(classify(loc), ("ca", "au", "us", "th"))


class TestCodesThatAreAlsoCountries(unittest.TestCase):
    """A two-letter code that is a state/province and a country, and names before codes."""

    def test_cases(self):
        cases = {
            "München, DE, 80809": "de", "Dover, DE": "us", "Nagpur, MH, IN": "india",
            "Indianapolis, IN": "us", "Bratislava, SK": "sk", "Regina, SK": "ca",
            "Magdeburg, SA, Germany": "de", "Sanand - 303A - AT/SSD/MOD, India": "india",
            "US, New Mexico, Albuquerque": "us", "Baja California, Tijuana, MEX": "mx",
            "Toronto, ON, CA, K1G6R7": "ca", "Berlin, BE, Germany": "de", "London, ON": "ca",
        }
        for loc, want in cases.items():
            with self.subTest(loc=loc):
                self.assertEqual(classify(loc), want)

"""Our city vocabulary and location classifier, checked against reference data for the whole
world: GeoNames (via geonamescache: ~34,000 cities with country codes, population and
alternate names) and ISO 3166 (via pycountry). Test-only dependencies, in
requirements-dev.txt; the suite skips without them.
"""
import collections
import os
import sys
import unicodedata
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import geonamescache
    import pycountry
except ImportError:  # pragma: no cover
    geonamescache = pycountry = None

import taxonomy as t  # noqa: E402
from sector_adapters import classify_market_location_scope as classify  # noqa: E402


def fold(x):
    return "".join(c for c in unicodedata.normalize("NFKD", x) if not unicodedata.combining(c)).lower()


SCOPE_TO_ISO = {v: k for k, v in t.COUNTRY_TO_SCOPE.items()}


def iso(scope):
    return {"uk": "GB", "india": "IN"}.get(scope, SCOPE_TO_ISO.get(scope, scope).upper())


@unittest.skipUnless(geonamescache and pycountry, "pip install -r requirements-dev.txt")
class WorldPlaces(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cities = list(geonamescache.GeonamesCache().get_cities().values())
        cls.by_cc = collections.defaultdict(list)
        for c in cls.cities:
            cls.by_cc[c["countrycode"]].append(c)

    def test_every_vocabulary_city_is_in_the_country_we_file_it_under(self):
        # Business districts and metros GeoNames does not list as cities.
        districts = {"bay area", "walldorf", "veldhoven", "sophia antipolis", "st. julian's", "neom",
                     "pangyo", "clark", "koror", "sandton", "ebene"}
        names = {cc: {fold(n) for c in cs for n in [c["name"]] + list(c["alternatenames"])}
                 for cc, cs in self.by_cc.items()}
        missing = [(scope, city) for scope, cs in t.CITIES_BY_COUNTRY.items() for city in cs
                   if city.lower() not in districts and fold(city) not in names.get(iso(scope), set())]
        self.assertEqual(missing, [])

    def test_every_supported_country_is_recognised_by_its_name(self):
        """"<city>, <country>" for each supported country's three biggest cities, under its ISO
        name and its common name, lands on that country."""
        wrong, unknown = [], []
        for scope in set(t.COUNTRY_TO_SCOPE.values()):
            country = pycountry.countries.get(alpha_2=iso(scope))
            if not country:
                continue
            for name in {country.name, getattr(country, "common_name", country.name)}:
                for c in sorted(self.by_cc.get(iso(scope), []), key=lambda c: -c["population"])[:3]:
                    got = classify(f"{c['name']}, {name}")
                    if got != scope:
                        (unknown if got in ("unspecified", "multiple") else wrong).append((scope, c["name"], got))
        # "Sé, Macao": a one-word district that is also Sweden's code.
        self.assertEqual([w for w in wrong if w[1] != "Sé"], [])
        self.assertEqual(unknown, [])

    def test_a_bare_city_is_rarely_read_as_another_country(self):
        """The 5,000 biggest cities by bare name. Some names have a dominant meaning (Hyderabad
        is India, Barcelona is Spain, London is the UK); the count guards against the classifier
        regressing into reading words as codes ("Stoke-on-Trent" as Ontario)."""
        wrong = [(c["name"], c["countrycode"], got) for c in
                 sorted(self.cities, key=lambda c: -c["population"])[:5000]
                 if (got := classify(c["name"])) not in ("unspecified", "multiple", "remote")
                 and iso(got) != c["countrycode"]]
        # ~40 genuinely shared names (San Sebastián: Spain and Guatemala; Saint-Denis: Réunion).
        self.assertLessEqual(len(wrong), 40, wrong)
        for name in ("Stoke-on-Trent", "Port-au-Prince", "Rostov-on-Don", "Cần Thơ"):
            self.assertNotIn(name, [w[0] for w in wrong])


if __name__ == "__main__":
    unittest.main()

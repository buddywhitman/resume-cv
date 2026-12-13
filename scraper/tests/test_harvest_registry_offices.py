"""Registry head offices (harvest_registry_offices.py): the pure rules that keep a homonym, a fund or a
person's home from becoming an employer's office."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.maintenance import harvest_registry_offices as h  # noqa: E402


def hit(cik, entity):
    return {"_id": str(cik), "_source": {"entity": entity}}


def sub(entity_type="operating", forms=("10-K",), **addr):
    a = {"street1": "354 Oyster Point Blvd", "street2": None, "city": "South San Francisco",
         "stateOrCountry": "CA", "zipCode": "94080", "isForeignLocation": 0}
    a.update(addr)
    return {"entityType": entity_type, "addresses": {"business": a},
            "filings": {"recent": {"form": list(forms)}}}


SF = [["San Francisco", 37.77, -122.42, 40]]


class Names(unittest.TestCase):
    def test_legal_words_only_are_dropped(self):
        self.assertEqual(h.name_key("Stripe, Inc."), "stripe")
        self.assertEqual(h.name_key("Anthropic, PBC"), "anthropic")
        self.assertEqual(h.name_key("Stripes V, LP"), "stripes v")

    def test_the_same_named_filer_is_found_and_funds_named_after_it_are_not(self):
        hits = [hit(1691342, "Stripe, Inc."), hit(1797303, "Stripes V, LP"), hit(2051803, "Stripes VII, LP")]
        self.assertEqual(h.candidates("Stripe", hits), ["0001691342"])
        funds = [hit(2065512, "Hiive Anthropic Series VII a Series of Hiive Anthropic LLC"),
                 hit(1931731, "Anthropic Capital Fund, LP")]
        self.assertEqual(h.candidates("Anthropic", funds), [])

    def test_a_board_name_variant_meets_the_legal_name_by_stem(self):
        hits = [hit(858877, "CISCO SYSTEMS, INC. (CSCO)"), hit(5, "Cisco Kid Holdings LP")]
        self.assertEqual(h.candidates("Cisco (Silicon One)", hits), ["0000858877"])     # by ticker
        hits = [hit(1, "Beta Technologies Holdings, Inc."), hit(2, "Beta Bionics, Inc.")]
        self.assertEqual(h.candidates("Beta Technologies", hits), ["0000000001"])       # two-word stem

    def test_a_one_word_stem_alone_finds_nothing(self):
        self.assertEqual(h.candidates("Temporal Technologies", [hit(1, "Temporal Systems Inc")]), [])

    def test_dot_com_and_canonical_names(self):
        self.assertEqual(h.candidates("Amazon", [hit(1018724, "AMAZON COM INC (AMZN)"), hit(1, "Amazon Fund, LLC")]),
                         ["0001018724"])

    def test_a_listed_employer_meets_its_filer_by_ticker(self):
        self.assertEqual(h.filer_tickers("Meta Platforms, Inc. (META, METAM)"), {"META", "METAM"})
        self.assertEqual(h.filer_tickers("ORACLE CORP"), set())
        hits = [hit(1326801, "Meta Platforms, Inc. (META, METAM)"), hit(1638287, "MetaVia Inc. (MTVA)")]
        self.assertEqual(h.candidates("Meta", hits), ["0001326801"])
        # The old registrant without a ticker no longer competes with the listed one.
        hits = [hit(1341439, "ORACLE CORP (ORCL, ORCL-PD)"), hit(727632, "ORACLE CORP")]
        self.assertEqual(h.candidates("Oracle", hits), ["0001341439"])

    def test_an_exact_match_wins_over_a_stem_match(self):
        hits = [hit(1, "Beta Technologies, Inc."), hit(2, "Beta, Inc.")]
        self.assertEqual(h.candidates("Beta Technologies", hits), ["0000000001"])


class Addresses(unittest.TestCase):
    def test_an_operating_company_us_address(self):
        self.assertEqual(h.business_address(sub()),
                         ("354 Oyster Point Blvd", "South San Francisco", "CA", "94080"))

    def test_funds_foreign_filers_and_apartments_are_refused(self):
        self.assertIsNone(h.business_address(sub(entity_type="other")))
        self.assertIsNone(h.business_address(sub(isForeignLocation=1)))
        self.assertIsNone(h.business_address(sub(stateOrCountry="X0")))
        self.assertIsNone(h.business_address(sub(street2="Apt 4B")))
        self.assertIsNone(h.business_address(sub(street1="548 Market St PMB 12345")))

    def test_a_form_d_only_filer_needs_premises_never_a_house(self):
        self.assertIsNone(h.business_address(sub(forms=("D",), street1="12 Elm Street")))
        self.assertEqual(h.business_address(sub(forms=("D", "D/A"), street1="500 Howard St", street2="Suite 300"))[0],
                         "500 Howard St Suite 300")
        self.assertIsNotNone(h.business_address(sub(forms=("10-K",), street1="12 Elm Street")))


class Decide(unittest.TestCase):
    def test_kept_only_near_a_city_where_the_employer_posts(self):
        row = h.decide("Acme", [("0000000001", (37.65, -122.40))], SF)
        self.assertEqual((row["city"], row["label"], row["ev"], row["cik"]),
                         ("San Francisco", "Acme head office", "sec", "0000000001"))
        self.assertIsNone(h.decide("Acme", [("0000000001", (40.71, -74.00))], SF))      # New York: no roles there

    def test_a_city_with_too_few_roles_does_not_corroborate(self):
        self.assertIsNone(h.decide("Acme", [("1", (37.77, -122.42))], [["San Francisco", 37.77, -122.42, 1]]))

    def test_two_passing_filers_are_ambiguous(self):
        self.assertIsNone(h.decide("Acme", [("1", (37.77, -122.42)), ("2", (37.78, -122.41))], SF))
        self.assertIsNotNone(h.decide("Acme", [("1", (37.77, -122.42)), ("2", None)], SF))
        same = h.decide("Acme", [("1", (37.77, -122.42)), ("2", (37.7701, -122.4201))], SF)   # one address
        self.assertEqual(same["cik"], "1")

    def test_census_reply_parsing_keeps_matches_only(self):
        text = ('"0000000001","354 Oyster Point Blvd, South San Francisco, CA, 94080","Match","Exact",'
                '"354 OYSTER POINT BLVD, SOUTH SAN FRANCISCO, CA, 94080","-122.38,37.66","1","L"\n'
                '"0000000002","1 Nowhere, X, CA, 00000","No_Match"\n')
        self.assertEqual(h.parse_census(text), {"0000000001": (37.66, -122.38)})


if __name__ == "__main__":
    unittest.main()


def ch(**kw):
    r = {"name": "ACME ROBOTICS LTD", "number": "01", "careof": "", "pobox": "", "line1": "2 Pancras Square",
         "line2": "", "postcode": "N1C 4AG", "status": "Active", "accounts": "FULL"}
    r.update(kw)
    return r


class CompaniesHouse(unittest.TestCase):
    def test_own_premises_only(self):
        self.assertTrue(h.ch_ok(ch()))
        self.assertFalse(h.ch_ok(ch(status="Dissolved")))
        self.assertFalse(h.ch_ok(ch(accounts="DORMANT")))
        self.assertFalse(h.ch_ok(ch(careof="SMITH & CO ACCOUNTANTS")))
        self.assertFalse(h.ch_ok(ch(pobox="123")))
        self.assertFalse(h.ch_ok(ch(line1="Flat 3, 12 Elm Road")))

    def test_a_micro_small_or_dormant_company_is_left_out(self):
        self.assertFalse(h.ch_ok(ch(line1="Unit 4 Elm Business Park", accounts="MICRO ENTITY")))
        self.assertFalse(h.ch_ok(ch(accounts="SMALL")))
        self.assertFalse(h.ch_ok(ch(accounts="TOTAL EXEMPTION FULL")))
        self.assertFalse(h.ch_ok(ch(sic="99999 - Dormant Company")))
        self.assertTrue(h.ch_ok(ch(line1="12 Elm Road", accounts="FULL")))

    def test_scan_drops_mass_addresses_and_prefers_the_exact_name(self):
        import csv as _csv, io as _io, tempfile, zipfile
        cols = ["CompanyName", " CompanyNumber", "RegAddress.CareOf", "RegAddress.POBox", "RegAddress.AddressLine1",
                "RegAddress.AddressLine2", "RegAddress.PostCode", "CompanyStatus", "Accounts.AccountCategory"]
        rows = [["ACME ROBOTICS LTD", "01", "", "", "Acme House", "", "N1C 4AG", "Active", "FULL"],
                ["ACME ROBOTICS SYSTEMS LTD", "02", "", "", "Acme House 2", "", "EC1A 1AA", "Active", "FULL"],
                ["GLOBEX LTD", "03", "", "", "1 Formation House", "", "W1W 7LT", "Active", "FULL"]]
        rows += [[f"FILLER {i} LTD", f"9{i}", "", "", "1 Formation House", "", "W1W 7LT", "Active", "FULL"]
                 for i in range(h.CH_MASS + 1)]
        buf = _io.StringIO()
        w = _csv.writer(buf)
        w.writerow(cols)
        w.writerows(rows)
        path = os.path.join(tempfile.mkdtemp(), "ch.zip")
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("ch.csv", buf.getvalue())
        wanted = {"acme robotics": ["Acme Robotics"], "globex": ["Globex"]}
        self.assertEqual(h.ch_scan(path, wanted), {"Acme Robotics": [("01", "N1C 4AG")]})

    def test_a_one_word_brand_needs_the_exact_name(self):
        import csv as _csv, io as _io, tempfile, zipfile
        cols = ["CompanyName", " CompanyNumber", "RegAddress.CareOf", "RegAddress.POBox", "RegAddress.AddressLine1",
                "RegAddress.AddressLine2", "RegAddress.PostCode", "CompanyStatus", "Accounts.AccountCategory"]
        rows = [["BLOCK SOLUTIONS HOLDINGS LIMITED", "01", "", "", "1 High St", "", "N1C 4AG", "Active", "GROUP"],
                ["CULTURE AMP LIMITED", "02", "", "", "2 High St", "", "EC1A 1AA", "Active", "FULL"]]
        buf = _io.StringIO()
        w = _csv.writer(buf)
        w.writerow(cols)
        w.writerows(rows)
        path = os.path.join(tempfile.mkdtemp(), "ch.zip")
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("ch.csv", buf.getvalue())
        self.assertEqual(h.ch_scan(path, {"block": ["Block"], "culture amp": ["Culture Amp"]}),
                         {"Culture Amp": [("02", "EC1A 1AA")]})


class PlaceByLocality(unittest.TestCase):
    def test_a_park_places_the_office_and_a_district_does_not(self):
        import map_pins
        from unittest import mock
        names = {("bagmane", "tech", "park"): [(12.9787, 77.66244)], ("whitefield",): [(12.9698, 77.75)]}
        with mock.patch.object(map_pins, "_LOCALITIES", (names, 45.0, 3)), \
                mock.patch.object(map_pins, "_PARK_KEYS", {("bagmane", "tech", "park")}):
            pres = [["Bengaluru", 12.97, 77.59, 40]]
            self.assertEqual(h.place_by_locality("Bagmane Tech Park, CV Raman Nagar, Bangalore", pres),
                             ((12.9787, 77.66244), "Bagmane Tech Park"))
            self.assertIsNone(h.place_by_locality("ITPL Main Road, Whitefield, Bangalore", pres))


class Reviewed(unittest.TestCase):
    def test_a_reviewed_homonym_is_dropped(self):
        rows = [{"company": "Axon", "ev": "ch", "ch": "03419641"}, {"company": "AbbVie", "ev": "ch", "ch": "08004972"}]
        self.assertEqual([r["company"] for r in h.reviewed_out(rows)], ["AbbVie"])


class GleifScan(unittest.TestCase):
    def test_the_exact_name_wins_within_each_country_not_across_them(self):
        import csv as _csv, io as _io, tempfile, zipfile
        cols = list(h._GLEIF_COLS.values())

        def row(lei, name, country):
            r = dict.fromkeys(cols, "")
            r.update({"LEI": lei, "Entity.LegalName": name, "Entity.EntityStatus": "ACTIVE",
                      "Entity.EntityCategory": "GENERAL", "Entity.HeadquartersAddress.Country": country})
            return [r[c] for c in cols]
        buf = _io.StringIO()
        w = _csv.writer(buf)
        w.writerow(cols)
        w.writerows([row("US1", "Marvell, Inc.", "US"), row("IN1", "Marvell Technology India Private Limited", "IN"),
                     row("US2", "Marvell Technology Services LLC", "US"),
                     row("IN2", "Marvell Employees Gratuity Trust", "IN"),
                     row("GB1", "Axon Solutions Limited", "GB"), row("GB2", "Temporal Systems Limited", "GB")])
        path = os.path.join(tempfile.mkdtemp(), "lei.zip")
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("lei.csv", buf.getvalue())
        found = h.gleif_scan(path, {"marvell": ["Marvell"], "axon": ["Axon"], "temporal": ["Temporal Technologies"]},
                             {"US", "IN", "GB"})
        self.assertNotIn("Temporal Technologies", found)
        self.assertEqual(sorted(lei for lei, _r, _x in found["Marvell"]), ["IN1", "US1"])
        self.assertNotIn("Axon", found)       # a one-word brand and a longer name with no country word

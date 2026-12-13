"""harvest_ats_offices: employer-published posting coordinates become offices (no network)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.maintenance import harvest_ats_offices as h  # noqa: E402


def post(**loc):
    base = {"city": "Roseville", "country": "us", "address": "7501 Foothills Boulevard",
            "latitude": "38.7772054", "longitude": "-121.3105418", "remote": False}
    base.update(loc)
    return {"company": {"identifier": "BoschGroup"}, "location": base}


class Harvest(unittest.TestCase):
    def test_a_street_address_with_coordinates_is_an_office(self):
        rows = h.offices_from_postings("Bosch", "BoschGroup", [post(), post()])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["label"], "Bosch 7501 Foothills Boulevard")
        self.assertEqual((rows[0]["n"], rows[0]["ev"]), (2, "smartrecruiters"))

    def test_a_city_geocode_without_a_street_is_not(self):
        self.assertEqual(h.offices_from_postings("Bosch", "BoschGroup", [post(address="")]), [])

    def test_remote_foreign_zero_and_out_of_country_points_are_dropped(self):
        foreign = post()
        foreign["company"] = {"identifier": "Other"}
        bad = [post(remote=True), foreign, post(latitude="0", longitude="0"),
               post(latitude="19.07", longitude="72.88")]          # Mumbai, but the posting says US
        self.assertEqual(h.offices_from_postings("Bosch", "BoschGroup", bad), [])

    def test_ids(self):
        self.assertEqual(h._sr_id({"scrape_url": "https://api.smartrecruiters.com/v1/companies/accor/postings"}), "accor")
        self.assertEqual(h._sr_id({"smartrecruiters_id": "Visa"}), "Visa")


if __name__ == "__main__":
    unittest.main()

"""SmartRecruiters country discovery keeps only employers seen on a posting in that country,
takes the board slug from SmartRecruiters' own company identifier, and never re-adds a board
that is already configured."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts" / "coverage"))

import smartrecruiters_country as src  # noqa: E402

PAGE = {"content": [
    {"company": {"identifier": "DrReddysLaboratoriesLimited", "name": "Dr Reddy's Laboratories Limited"},
     "location": {"country": "in", "city": "Hyderabad"}},
    {"company": {"identifier": "PublicStorage", "name": "Public Storage"},
     "location": {"country": "us", "city": "Gladstone"}},
    {"company": {"identifier": "", "name": "No Slug"}, "location": {"country": "in"}},
]}


class TestHarvest(unittest.TestCase):
    def test_only_employers_posting_in_the_country(self):
        with mock.patch.object(src, "get", return_value=PAGE), \
                mock.patch.dict(src.CITIES, {"in": ["Hyderabad"]}), \
                mock.patch.object(src, "ROLES", [""]):
            found = src.harvest("in")
        self.assertEqual(found, {"DrReddysLaboratoriesLimited": "Dr Reddy's Laboratories Limited"})

    def test_board_url_is_the_identifier(self):
        with mock.patch.object(src, "get", return_value={"totalFound": 42}) as g:
            self.assertEqual(src.live_roles("DrReddysLaboratoriesLimited"), 42)
        self.assertIn("/v1/companies/DrReddysLaboratoriesLimited/postings", g.call_args[0][0])


if __name__ == "__main__":
    unittest.main()

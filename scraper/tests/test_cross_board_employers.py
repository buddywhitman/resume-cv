"""Roles filed under an employer that did not post them.

SmartRecruiters served other companies' postings under optimus-prime, visteon, prodrive,
segger and wandelbots. The scraper labelled them with the target's name; discovery read
those rows, added each foreign board under the same wrong name (102 boards called
"Optimus Prime", "Visteon", ...), and the 2026-10-11 scrape filed ~40,000 roles from
Intermarche, Greene King, JYSK and Inetum under five names. A wrong employer is worse
than a missing row: it would also have put Inetum's hiring on Visteon's ticker.
"""
import importlib.util
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "maintenance"))
_spec = importlib.util.spec_from_file_location("_scraper_module_xb", ROOT / "scraper.py")
S = importlib.util.module_from_spec(_spec)
sys.modules["_scraper_module_xb"] = S
_spec.loader.exec_module(S)

import discover_targets as D  # noqa: E402
import fix_cross_board_employers as F  # noqa: E402


def _posting(pid, ident, name="Software Engineer"):
    return {"id": pid, "name": name, "releasedDate": "2026-10-01",
            "company": {"identifier": ident, "name": ident},
            "location": {"city": "Berlin", "fullLocation": "Berlin, Germany"}}


class _Resp:
    def __init__(self, payload):
        self._p = payload
        self.status_code = 200

    def raise_for_status(self):
        return None

    def json(self):
        return self._p


class _Client:
    def __init__(self, payload):
        self.payload = payload

    async def get(self, *a, **k):
        return _Resp(self.payload)


class TestScraperDropsForeignPostings(unittest.TestCase):
    TARGET = {"id": "visteon", "name": "Visteon", "smartrecruiters_id": "visteon",
              "scrape_method": "smartrecruiters_api"}

    def _scrape(self, content):
        import asyncio
        payload = {"content": content, "totalFound": len(content)}
        with mock.patch.object(S, "is_eligible", lambda *a, **k: True):
            return asyncio.run(S.SmartRecruitersScraper(_Client(payload)).scrape(self.TARGET))

    def test_another_companys_postings_are_not_this_employers_roles(self):
        jobs = self._scrape([_posting("1", "Visteon"), _posting("2", "Inetum2"),
                             _posting("3", "GroupementMousquetaires")])
        self.assertEqual([j.url for j in jobs], ["https://jobs.smartrecruiters.com/Visteon/1"])
        self.assertTrue(all(j.company == "Visteon" for j in jobs))

    def test_identifier_case_is_not_a_different_company(self):
        """The API reports 'Dominos' for the board read as 'dominos'."""
        jobs = self._scrape([_posting("1", "VISTEON"), _posting("2", "visteon")])
        self.assertEqual(len(jobs), 2)

    def test_posting_without_a_company_block_belongs_to_the_board(self):
        p = _posting("9", "x")
        del p["company"]
        self.assertEqual(len(self._scrape([p])), 1)


class TestDiscoveryNaming(unittest.TestCase):
    def test_same_ats_row_from_another_board_lends_no_name(self):
        """The bug itself: a visteon-target row pointing at Inetum2's board."""
        self.assertIsNone(D.name_from_row("smartrecruiters_api", "inetum2", "Visteon",
                                          "smartrecruiters_api", "visteon"))

    def test_aggregator_row_still_names_the_board(self):
        """LinkedIn and careers-page rows name the employer they link to; that is what
        discovery reads them for."""
        self.assertEqual(D.name_from_row("smartrecruiters_api", "inetum2", "Inetum",
                                         "linkedin_jobs_api", None), "Inetum")
        self.assertEqual(D.name_from_row("greenhouse_api", "acme", "Acme",
                                         "playwright_html", None), "Acme")

    def test_workday_row_from_another_site_of_the_same_tenant_keeps_its_name(self):
        self.assertEqual(D.name_from_row("workday_api", "hpe", "HPE", "workday_api", "hpe"),
                         "HPE")
        self.assertIsNone(D.name_from_row("workday_api", "dover", "HPE", "workday_api", "hpe"))

    def test_smartrecruiters_board_name_comes_from_the_api(self):
        payload = {"content": [{"company": {"identifier": "Inetum2", "name": "Inetum"}}]}
        with mock.patch.object(D, "fetch_json", return_value=payload):
            self.assertEqual(D.board_check("smartrecruiters_api", "inetum2"), (True, "Inetum"))

    def test_a_feed_of_someone_elses_postings_is_not_a_board(self):
        payload = {"content": [{"company": {"identifier": "AccorHotel", "name": "Accor"}}]}
        with mock.patch.object(D, "fetch_json", return_value=payload):
            self.assertEqual(D.board_check("smartrecruiters_api", "optimus-prime"),
                             (False, None))

    def test_greenhouse_board_name_comes_from_the_board_endpoint(self):
        def fake(url, timeout=20):
            return {"jobs": [{"id": 1}]} if url.endswith("/jobs") else {"name": "Canonical"}
        with mock.patch.object(D, "fetch_json", side_effect=fake):
            self.assertEqual(D.board_check("greenhouse_api", "canonical"), (True, "Canonical"))

    def test_slug_fallback_is_readable(self):
        self.assertEqual(D._slug_title("greene-king2"), "Greene King")
        self.assertEqual(D._slug_title("jysk"), "Jysk")


class _Cur:
    def __init__(self, rows):
        self.rows = rows

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, *a, **k):
        return None

    def fetchall(self):
        return self.rows


class _Conn:
    def __init__(self, rows):
        self.rows = rows

    def cursor(self):
        return _Cur(self.rows)


TARGETS = [
    {"id": "visteon", "name": "Visteon", "scrape_method": "smartrecruiters_api",
     "smartrecruiters_id": "visteon"},
    {"id": "accorhotel", "name": "AccorHotel", "scrape_method": "smartrecruiters_api",
     "scrape_url": "https://api.smartrecruiters.com/v1/companies/AccorHotel/postings"},
    {"id": "bosch_india", "name": "Bosch India (RBEI)", "scrape_method": "smartrecruiters_api",
     "scrape_url": "https://api.smartrecruiters.com/v1/companies/BoschGroup/postings"},
    {"id": "linkedin-x", "name": "LinkedIn", "scrape_method": "linkedin_jobs_api"},
]


class TestRowRepairPlan(unittest.TestCase):
    def _plan(self, rows, api=None):
        api = api or {}
        with mock.patch.object(F, "sr_name", side_effect=lambda i: api.get(i)):
            return F.plan(_Conn(rows), TARGETS)

    def test_rows_of_a_lost_board_get_the_name_smartrecruiters_reports(self):
        rows = [(1, "inetum2", "Visteon", "https://jobs.smartrecruiters.com/Inetum2/1")]
        relabel, retire, _, _ = self._plan(rows, {"inetum2": "Inetum"})
        self.assertEqual(relabel, [(1, "inetum2", "Visteon", "Inetum", "inetum2")])
        self.assertEqual(retire, [])

    def test_a_cross_board_row_moves_to_the_target_that_owns_the_board(self):
        rows = [(2, "visteon", "Visteon", "https://jobs.smartrecruiters.com/AccorHotel/2")]
        relabel, _, _, _ = self._plan(rows)
        self.assertEqual(relabel, [(2, "visteon", "Visteon", "AccorHotel", "accorhotel")])

    def test_the_boards_own_rows_and_name_variants_are_left_alone(self):
        rows = [(3, "visteon", "Visteon", "https://jobs.smartrecruiters.com/Visteon/3"),
                (4, "bosch_india", "Bosch Global Software",
                 "https://jobs.smartrecruiters.com/BoschGroup/4"),
                (5, "linkedin-x", "Visteon Corporation",
                 "https://jobs.smartrecruiters.com/Visteon/5")]
        relabel, retire, _, _ = self._plan(rows)
        self.assertEqual((relabel, retire), ([], []))

    def test_an_aggregator_row_keeps_its_own_target(self):
        rows = [(6, "linkedin-x", "Optimus Prime", "https://jobs.smartrecruiters.com/Inetum2/6")]
        relabel, _, _, _ = self._plan(rows, {"inetum2": "Inetum"})
        self.assertEqual(relabel, [(6, "linkedin-x", "Optimus Prime", "Inetum", "linkedin-x")])

    def test_boards_that_name_no_employer_are_retired_not_relabelled(self):
        rows = [(7, "hrdpt", "Optimus Prime", "https://jobs.smartrecruiters.com/HRDpt/7"),
                (8, "linkedin-x", "Acme", "https://jobs.smartrecruiters.com/JobsForHumanity/8")]
        relabel, retire, _, _ = self._plan(rows)
        self.assertEqual([r[0] for r in retire], [7])
        self.assertEqual(relabel, [])

    def test_no_name_means_no_change(self):
        rows = [(9, "visteon", "Visteon", "https://jobs.smartrecruiters.com/Gone1/9")]
        relabel, _, unresolved, _ = self._plan(rows, {})
        self.assertEqual(relabel, [])
        self.assertEqual(unresolved, {"gone1": 1})

    def test_names_agree_never_reads_two_employers_as_one(self):
        self.assertFalse(F.names_agree("Optimus Prime", "Groupement Mousquetaires"))
        self.assertFalse(F.names_agree("Visteon", "Inetum"))
        self.assertTrue(F.names_agree("Domino's", "Dominos"))
        self.assertFalse(F.names_agree("", "Inetum"))


class TestCatalogueHasNoBorrowedNames(unittest.TestCase):
    """No two SmartRecruiters boards discovered from ingested URLs share a seed's name."""

    def test_seed_names_are_not_reused_by_discovered_boards(self):
        import json
        targets = json.loads((ROOT / "targets.json").read_text(encoding="utf-8"))
        seeds = {"Optimus Prime", "Visteon", "Prodrive", "Segger", "Wandelbots", "Appcast"}
        bad = [t["id"] for t in targets
               if t.get("discovered_from") == "ingested_job_urls" and t.get("name") in seeds]
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()

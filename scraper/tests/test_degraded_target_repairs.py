"""A batch of `degraded` targets, repaired — and the identity trap that nearly caught one.

Production's admin observability listed 30 targets whose `jobs_kept` had collapsed to
under 40% of their historical peak (`classify_health_status`, ADR 024). Inspecting the
worst of them showed the actual cause: each was still pointed at a company homepage or a
marketing brochure — `https://nykaa.com`, `https://www.bayer.com/careers` — so the
Playwright path was finding thousands of navigation links and the data-quality gate was
correctly discarding nearly all of them. That is the gate working as designed on a target
aimed at the wrong page, not a scraper bug.

`probe_employer_boards.py` proposed 15 replacement boards. One of them was rejected after
an identity check: the Greenhouse slug `tcs` answers with real jobs, but they are all for
**Thornbury Community Services**, a UK nursing agency — not Tata Consultancy Services.
That is the fifth instance of the exact trap CLAUDE.md already documents (us-bancorp,
galaxy_eye, fi-money, knight-swift): a shared ATS slug proves nothing about identity on
its own, however many real jobs sit behind it. TCS keeps its verified iBegin config
instead.

Every other repair below was run through the real scraper class (not just fetched) and
returned a nonzero, plausible role count before being written.
"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

ROOT = Path(__file__).parent.parent
TARGETS = {t["id"]: t for t in json.loads((ROOT / "targets.json").read_text(encoding="utf-8"))}

# id -> (scrape_method, a substring scrape_url must contain, roles measured live)
REPAIRS = {
    "cadence":            ("workday_api", "cadence.wd1.myworkdayjobs.com", 588),
    "veeva-systems":      ("lever_api", "api.lever.co/v0/postings/veeva", 900),
    "pwc":                ("successfactors_api", "careers.pwc.com", 37),
    "bayer":              ("successfactors_api", "jobs.bayer.com", 608),
    "rwe":                ("successfactors_api", "jobs.rwe.com", 215),
    "ey":                 ("successfactors_api", "careers.ey.com", 5000),
    "skyworks-solutions": ("successfactors_api", "careers.skyworksinc.com", 216),
    "skyworks":           ("successfactors_api", "careers.skyworksinc.com", 216),
    "alteryx":            ("workday_api", "alteryx.wd108.myworkdayjobs.com", 74),
    "fortinet":           ("oracle_api", "oraclecloud.com", 925),
    "cd-projekt":         ("smartrecruiters_api", "CDPROJEKTRED", 44),
    "merck-kgaa":         ("phenom_api", "careers.merckgroup.com/widgets", 871),
}

# Company homepages / brochure pages these targets used to carry, i.e. the bug.
OLD_MARKETING_URLS = {
    "cadence": "https://cadence.com",
    "veeva-systems": "https://www.veevasystems.com/careers",
    "pwc": "https://pwc.com/careers",
    "bayer": "https://www.bayer.com/careers",
    "rwe": "https://www.rwe.com/careers",
    "ey": "https://ey.com/careers",
    "skyworks-solutions": "https://www.skyworkssolutions.com/careers",
    "alteryx": "https://alteryx.com",
    "fortinet": "https://www.fortinet.com/careers",
    "cd-projekt": "https://www.cdprojekt.com/en/careers",
    "merck-kgaa": "https://www.merck-kgaa.com/careers",
}


class TestDegradedTargetsWereRepairedNotJustReconfigured(unittest.TestCase):
    def test_every_repair_landed_in_targets_json(self):
        for tid in REPAIRS:
            self.assertIn(tid, TARGETS, f"{tid} missing from targets.json")

    def test_none_of_them_still_points_at_the_old_marketing_page(self):
        for tid, old_url in OLD_MARKETING_URLS.items():
            self.assertNotEqual(TARGETS[tid]["scrape_url"], old_url,
                                f"{tid} still points at the homepage that caused the "
                                f"degraded status")

    def test_each_uses_the_method_and_host_verified_live(self):
        for tid, (method, host_fragment, _roles) in REPAIRS.items():
            t = TARGETS[tid]
            self.assertEqual(t["scrape_method"], method, tid)
            self.assertIn(host_fragment, t["scrape_url"], tid)

    def test_merck_carries_the_phenom_ref_num(self):
        """CLAUDE.md: a phenom target with no ref_num bails to Playwright and silently
        yields nothing — 8 of 11 Phenom targets were in that state at the time it was
        written. The value came from the POST the careers page itself makes, not a guess."""
        self.assertEqual(TARGETS["merck-kgaa"].get("ref_num"), "MQAMKDGLOBAL")

    def test_the_oracle_target_carries_a_site_number(self):
        t = TARGETS["fortinet"]
        self.assertIn("siteNumber=", t["scrape_url"])
        self.assertIn("recruitingCEJobRequisitions", t["scrape_url"])


class TestTheRejectedGreenhouseSlugStaysRejected(unittest.TestCase):
    """A future repair pass re-probing `tcs` will find the exact same board and, if this
    test did not exist, might reapply it — the mis-resolution is a property of the slug,
    not of when it was checked."""

    def test_tcs_is_not_configured_on_greenhouse(self):
        self.assertNotEqual(TARGETS["tcs"]["scrape_method"], "greenhouse_api")
        self.assertNotIn("greenhouse", TARGETS["tcs"]["scrape_url"])

    def test_tcs_keeps_its_verified_ibegin_configuration(self):
        self.assertEqual(TARGETS["tcs"]["scrape_method"], "tcs_ibegin_api")


if __name__ == "__main__":
    unittest.main()

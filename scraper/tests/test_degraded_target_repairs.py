"""A batch of `degraded` targets, repaired - and the identity trap that nearly caught one.

Production's admin observability listed 30 targets whose `jobs_kept` had collapsed to
under 40% of their historical peak (`classify_health_status`, ADR 024). Inspecting the
worst of them showed the actual cause: each was still pointed at a company homepage or a
marketing brochure - `https://nykaa.com`, `https://www.bayer.com/careers` - so the
Playwright path was finding thousands of navigation links and the data-quality gate was
correctly discarding nearly all of them. That is the gate working as designed on a target
aimed at the wrong page, not a scraper bug.

`probe_employer_boards.py` proposed 15 replacement boards. One of them was rejected after
an identity check: the Greenhouse slug `tcs` answers with real jobs, but they are all for
**Thornbury Community Services**, a UK nursing agency - not Tata Consultancy Services.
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
    "blizzard":           ("phenom_api", "careers.blizzard.com/widgets", 43),
    "msci":               ("custom_site", "careers.msci.com/sitemap.xml", 74),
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
    "blizzard": "https://blizzard.com/careers",
    "msci": "https://www.msci.com/careers",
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
        yields nothing - 8 of 11 Phenom targets were in that state at the time it was
        written. The value came from the POST the careers page itself makes, not a guess."""
        self.assertEqual(TARGETS["merck-kgaa"].get("ref_num"), "MQAMKDGLOBAL")

    def test_the_oracle_target_carries_a_site_number(self):
        t = TARGETS["fortinet"]
        self.assertIn("siteNumber=", t["scrape_url"])
        self.assertIn("recruitingCEJobRequisitions", t["scrape_url"])


# Fabricated ADR-015 hostnames confirmed NXDOMAIN in production, repaired by
# de-hyphenating/correcting to the real domain (never a shared-ATS-slug guess).
# id -> (scrape_method, host fragment that must appear, roles measured live or None
#        when the target stays on Playwright and role count isn't separately verifiable
#        by this test suite).
DNS_REPAIRS = {
    "dollar-general":          ("oracle_api", "ibxwjb.fa.ocs.oraclecloud.com", 5000),
    "fresenius-medical-care":  ("workday_api", "freseniusmedicalcare.wd3.myworkdayjobs.com", 2000),
    "arm-uk":                  ("playwright_html", "careers.arm.com", None),
    # checkoutcom moved to its Ashby board (136 roles read in a browser, 2027-01-02); the host stays checkout.com.
    "checkoutcom":             ("ashby_api", "job-board/checkout.com", 136),
    "siemens-ag":              ("playwright_html", "www.siemens.com", None),
    "ideaforge":               ("playwright_html", "ideaforgetech.com", None),
    "vedantu":                 ("playwright_html", "courses.vedantu.com", None),
    # 2026-10-09: its job list lives at careers.urbancompany.com (6 roles; the www page lists none).
    "urban-company":           ("playwright_html", "careers.urbancompany.com", None),
}

OLD_FABRICATED_URLS = {
    "dollar-general": "https://www.dollar-general.com/careers",
    "fresenius-medical-care": "https://www.fresenius-medical-care.com/careers",
    "arm-uk": "https://www.armuk.com/careers",
    "checkoutcom": "https://www.checkoutcom.com/careers",
    "siemens-ag": "https://www.siemensag.com/careers",
    "ideaforge": "https://ideaforge.com",
    "vedantu": "https://www.vedantu.com/careers",
    "urban-company": "https://www.urban-company.com/careers",
}


class TestNxdomainTargetsWereDehyphenatedNotGuessed(unittest.TestCase):
    """Each of these was a `https://www.<id>.com/careers`-shaped guess - exactly ADR
    015's fabrication pattern - confirmed NXDOMAIN in production and repaired only after
    the real hostname was confirmed to resolve AND serve a real page."""

    def test_every_repair_landed(self):
        for tid in DNS_REPAIRS:
            self.assertIn(tid, TARGETS, tid)

    def test_none_still_carries_its_fabricated_hostname(self):
        for tid, old_url in OLD_FABRICATED_URLS.items():
            self.assertNotEqual(TARGETS[tid]["scrape_url"], old_url,
                                f"{tid} still points at its fabricated URL")

    def test_two_of_them_turned_out_to_sit_on_a_real_ats(self):
        """dollar-general and fresenius-medical-care were about to be repaired onto the
        generic Playwright path; a fingerprint check first found each already sits on a
        real ATS, which is worth more than a rendered-page scrape."""
        self.assertEqual(TARGETS["dollar-general"]["scrape_method"], "oracle_api")  # moved 2026-12
        self.assertEqual(TARGETS["fresenius-medical-care"]["scrape_method"], "workday_api")

    def test_each_uses_the_method_and_host_verified_live(self):
        for tid, (method, host_fragment, _roles) in DNS_REPAIRS.items():
            t = TARGETS[tid]
            self.assertEqual(t["scrape_method"], method, tid)
            self.assertIn(host_fragment, t["scrape_url"], tid)

    def test_cypress_was_left_alone_rather_than_pointed_at_a_competitor_it_was_bought_by(self):
        """cypress.com (the real domain) redirects straight to Infineon, which already
        acquired Cypress Semiconductor and is already a separately configured target.
        Repointing this one there would duplicate coverage, not add any."""
        t = TARGETS.get("cypress")
        if t:
            self.assertNotIn("infineon", (t.get("scrape_url") or "").lower())

    def test_iisc_was_left_alone_because_it_already_resolves(self):
        """A resolver hiccup must not be treated the same as a genuinely dead hostname -
        ADR 016. iisc.ac.in resolves fine; production's NXDOMAIN was almost certainly
        transient, and this target should self-heal rather than be rewritten on a guess."""
        t = TARGETS.get("iisc")
        if t:
            self.assertIn("iisc.ac.in", t["scrape_url"])


class TestTheRejectedGreenhouseSlugStaysRejected(unittest.TestCase):
    """A future repair pass re-probing `tcs` will find the exact same board and, if this
    test did not exist, might reapply it - the mis-resolution is a property of the slug,
    not of when it was checked."""

    def test_tcs_is_not_configured_on_greenhouse(self):
        self.assertNotEqual(TARGETS["tcs"]["scrape_method"], "greenhouse_api")
        self.assertNotIn("greenhouse", TARGETS["tcs"]["scrape_url"])

    def test_tcs_keeps_its_verified_ibegin_configuration(self):
        self.assertEqual(TARGETS["tcs"]["scrape_method"], "tcs_ibegin_api")


class TestOliverWymanWasAMisResolvedSlug(unittest.TestCase):
    """Surfaced by the `reverted` outcome flag doing exactly its job: a repair scored
    52 -> 2 roles, and the board turned out not to be Oliver Wyman at all.

    The Lever slug `oliverwyman` serves two San Francisco postings - "Account Executive"
    and "Software Engineer" - whose descriptions are generic startup boilerplate ("help
    us build out our core product"). That is not the shape of a 6,000-person management
    consultancy. Same shared-ATS-slug mis-resolution as greenhouse `tcs` = Thornbury
    Community Services, and the sixth recorded instance of it.

    Three separate target ids all pointed at that same wrong slug.
    """

    def test_all_three_duplicate_ids_are_retired(self):
        for tid in ("oliver-wyman", "oliverwyman", "oliverwyman-lever"):
            self.assertIn(tid, TARGETS, tid)
            self.assertTrue(TARGETS[tid].get("unresolvable"), tid)
            self.assertIn("Thornbury", TARGETS[tid].get("unresolvable_reason", ""),
                          f"{tid} should name the trap it belongs to")

    def test_the_parent_group_covers_them_instead(self):
        """Oliver Wyman's real roles come through Marsh McLennan's Phenom board, which
        is why retiring the three ids costs no coverage. Verified live: 1,927 eligible
        roles through the real scraper, against nothing before."""
        m = TARGETS["marsh-mclennan"]
        self.assertEqual(m["scrape_method"], "phenom_api")
        self.assertEqual(m.get("ref_num"), "MAMCGLOBAL")
        self.assertIn("/widgets", m["scrape_url"])

    def test_marsh_mclennan_is_not_left_on_a_marketing_page(self):
        self.assertNotEqual(TARGETS["marsh-mclennan"]["scrape_url"],
                            "https://www.marshmclennan.com/careers")


if __name__ == "__main__":
    unittest.main()

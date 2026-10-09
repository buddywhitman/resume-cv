"""India's largest IT employers, and the scrapers that finally reach them.

CLAUDE.md carried this as a measured, named gap: "India's largest graduate employers are
not on any ATS we can read". Cognizant, Hexaware and Zensar were absent from targets.json
entirely; TCS, Infosys, HCLTech and LTIMindtree were configured but pointed at marketing
pages, so all four reported clean runs forever and produced nothing. Together these firms
hire graduates in the tens of thousands, which is most of the "there are only N new-grad
roles in Hyderabad" complaint this platform exists to answer.

Every configuration asserted below was probed live before it was written, and the
role counts in the comments are what each one actually returned. These tests exist
because the *previous* state also looked fine in the config file.
"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

ROOT = Path(__file__).parent.parent
TARGETS = {t["id"]: t for t in json.loads((ROOT / "targets.json").read_text(encoding="utf-8"))}
SCRAPER_SRC = (ROOT / "scraper.py").read_text(encoding="utf-8")

# A careers page that is a brochure, not a board. Pointing a target at one of these is
# the exact failure this file is about - it looks configured and yields nothing.
MARKETING_PAGES = (
    "https://www.tcs.com/careers",
    "https://www.infosys.com/careers",
    "https://www.hcltech.com/careers",
    "https://www.ltimindtree.com/careers",
    "https://www.capgemini.com/careers",
)


class TestTheBigFourAreReachable(unittest.TestCase):
    def test_every_one_of_them_is_configured(self):
        for tid in ("tcs", "infosys", "hcltech", "wipro", "ltimindtree",
                    "cognizant", "hexaware", "zensar"):
            self.assertIn(tid, TARGETS, f"{tid} is missing from targets.json")

    def test_none_of_them_points_at_a_marketing_page(self):
        """`scrape_url` has to be the board. `careers_url` may stay the brochure - it is
        only ever used as a human-facing link and as the Playwright fallback."""
        for tid in ("tcs", "infosys", "hcltech", "wipro", "ltimindtree"):
            url = TARGETS[tid].get("scrape_url", "")
            self.assertNotIn(url, MARKETING_PAGES,
                             f"{tid} is pointed at a marketing page again")

    def test_tcs_uses_the_domain_that_actually_exists(self):
        """ibegin.tcs.com and nextstep.tcs.com are NXDOMAIN - confirmed from a real
        browser, not a container resolver. TCS moved iBegin to tcsapps.com."""
        url = TARGETS["tcs"]["scrape_url"]
        self.assertIn("tcsapps.com", url)
        self.assertNotIn("ibegin.tcs.com", url)
        self.assertNotIn("nextstep.tcs.com", url)
        self.assertEqual(TARGETS["tcs"]["scrape_method"], "tcs_ibegin_api")

    def test_infosys_uses_its_own_api_not_the_angular_shell(self):
        self.assertEqual(TARGETS["infosys"]["scrape_method"], "infosys_api")

    def test_ltimindtree_follows_the_rebrand_to_ltm(self):
        self.assertIn("ltm.com", TARGETS["ltimindtree"]["scrape_url"])

    def test_the_successfactors_targets_point_at_a_search_path(self):
        """`_search_url` derives the origin from this, and the JSON probe hangs off the
        origin - a marketing host would probe the wrong server entirely."""
        for tid in ("hcltech", "wipro", "ltimindtree"):
            self.assertIn("/search", TARGETS[tid]["scrape_url"], tid)

    def test_the_oracle_targets_carry_a_tenant_and_a_site_number(self):
        """A tenant without the right siteNumber returns an empty list, which reads as
        'this employer has no openings' rather than 'this config is wrong'."""
        for tid in ("hexaware", "zensar"):
            url = TARGETS[tid]["scrape_url"]
            self.assertIn("oraclecloud.com", url, tid)
            self.assertIn("siteNumber=", url, tid)
            self.assertIn("recruitingCEJobRequisitions", url, tid)

    def test_track_is_a_list_everywhere_it_was_touched(self):
        """target_resolver does set(target["track"]) on every sync - a bare string there
        becomes a set of single characters."""
        for tid in ("cognizant", "hexaware", "zensar"):
            self.assertIsInstance(TARGETS[tid].get("track"), list, tid)


class TestScrapersExistForTheMethodsConfigured(unittest.TestCase):
    def test_no_target_names_a_method_with_no_scraper(self):
        """An unregistered method silently falls back to Playwright, which is how
        successfactors_api produced nothing for nine large employers for months."""
        i = SCRAPER_SRC.index("    dispatch = {")
        block = SCRAPER_SRC[i:SCRAPER_SRC.index("}", i)]
        for tid in ("tcs", "infosys", "hcltech", "wipro", "ltimindtree",
                    "hexaware", "zensar", "cognizant"):
            method = TARGETS[tid]["scrape_method"]
            self.assertIn(f'"{method}"', block,
                          f"{tid} uses {method}, which nothing dispatches")

    def test_both_new_scrapers_are_constructed_and_passed_through(self):
        """A scraper class that is never instantiated, or instantiated and never passed
        to scrape_target, is dead code that reads as a working integration."""
        for cls, param in (("TcsIbeginScraper", "tcs_ibegin_scraper"),
                           ("InfosysScraper", "infosys_scraper")):
            self.assertIn(f"class {cls}", SCRAPER_SRC)
            self.assertIn(f"{param}=", SCRAPER_SRC, f"{cls} is never passed in")

    def test_tcs_sends_every_field_its_api_demands(self):
        """searchJ answers 500 to any subset of its payload - including obvious ones -
        because it reads userText before validating anything. The shape came out of the
        site's own controller; a field dropped here is a total, silent failure."""
        i = SCRAPER_SRC.index("class TcsIbeginScraper")
        block = SCRAPER_SRC[i:i + 6000]
        for field in ("jobTitle", "jobCity", "jobFunction", "jobExperience", "jobSkill",
                      "pageNumber", "userText", "jobTitleOrder", "jobCityOrder",
                      "jobFunctionOrder", "jobExperienceOrder", "applyByOrder",
                      "regular", "walkin"):
            self.assertIn(f'"{field}"', block, f"payload is missing {field}")

    def test_tcs_sends_pagenumber_as_a_string(self):
        i = SCRAPER_SRC.index("class TcsIbeginScraper")
        self.assertIn('"pageNumber": str(page)', SCRAPER_SRC[i:i + 6000])

    def test_infosys_keeps_the_descriptions_it_is_given(self):
        """Almost every other source here arrives title-only and needs
        backfill_descriptions.py to learn anything about degree, YOE or sponsorship.
        These records already carry it - throwing that away would be the expensive
        mistake."""
        i = SCRAPER_SRC.index("class InfosysScraper")
        block = SCRAPER_SRC[i:i + 6000]
        for field in ("postingDescription", "rolesResponsibilities",
                      "educationalRequirement"):
            self.assertIn(field, block)
        self.assertIn("description=description", block)


class TestSuccessFactorsPrefersJson(unittest.TestCase):
    def test_the_json_path_is_tried_before_the_html_one(self):
        """Measured: 12,520 roles at HCLTech and 5,011 at Wipro through the JSON
        endpoint, against the few hundred the rendered list reaches."""
        i = SCRAPER_SRC.index("class SuccessFactorsScraper")
        block = SCRAPER_SRC[i:i + 14000]
        self.assertIn("_scrape_json", block)
        json_call = block.index("structured = await self._scrape_json")
        html_loop = block.index("startrow = 0")
        self.assertLess(json_call, html_loop)

    def test_a_tenant_without_it_falls_back_instead_of_failing(self):
        """careers.ltm.com, asianpaints and halliburton all answer 401 to the same
        request. They are not broken; they have it switched off."""
        i = SCRAPER_SRC.index("async def _scrape_json")
        block = SCRAPER_SRC[i:i + 4000]
        self.assertIn("return None", block)
        self.assertIn("falling back to HTML", block)

    def test_the_json_path_stops_when_a_page_repeats(self):
        """A tenant that ignores pageNumber would otherwise serve page one for ever."""
        i = SCRAPER_SRC.index("async def _scrape_json")
        self.assertIn("if unseen == 0:", SCRAPER_SRC[i:i + 4000])

    def test_it_respects_the_per_target_cap(self):
        i = SCRAPER_SRC.index("async def _scrape_json")
        self.assertIn("MAX_JOBS_PER_TARGET", SCRAPER_SRC[i:i + 4000])


if __name__ == "__main__":
    unittest.main()

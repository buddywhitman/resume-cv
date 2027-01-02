"""Boards added on 2027-01-02 by browsing employers' careers pages by hand (discovered_from
manual_browse_2027_01_02). Each one was opened in a browser, tied to a link on the employer's own site and
had live roles (discovered_roles). Pins the shape every reader needs, so a later edit cannot leave one unreadable."""
import json
import re
import unittest
from pathlib import Path

TARGETS = json.loads((Path(__file__).resolve().parent.parent / "targets.json").read_text(encoding="utf-8"))
SRC = "manual_browse_2027_01_02"
ADDED = [t for t in TARGETS if str(t.get("discovered_from", "")).startswith("manual_browse_2027_01_0")]

SHAPES = {
    "greenhouse_api": r"^https://boards-api\.greenhouse\.io/v1/boards/[^/?]+/jobs\?content=true$",
    "ashby_api": r"^https://api\.ashbyhq\.com/posting-api/job-board/[^/?]+$",
    "lever_api": r"^https://api\.lever\.co/v0/postings/[^/?]+\?mode=json$",
    "workday_api": r"^https://([^.]+)\.wd\d+\.myworkdayjobs\.com/wday/cxs/\1/[^/]+/jobs$",
    "oracle_api": r"^https://[^/]+/hcmRestApi/resources/latest/recruitingCEJobRequisitions\?.*finder=findReqs;siteNumber=CX(_\d+)?,",
    "successfactors_api": r"^https://[^/]+(/[a-z]+)?/search/$",
    "phenom_api": r"^https://[^/]+/widgets$",
    "talentbrew_api": r"^https://[^/]+/search-jobs/results\?SearchResultsModuleName=Search\+Results$",
    "eightfold_api": r"^https://[^/]+/api/pcsx/search$",
    "ripplehire_api": r"^https://[a-z0-9]+\.ripplehire\.com/candidate/\?token=[A-Za-z0-9]+&source=CAREERSITE$",
    "zwayam_api": r"^https://[^/]+/.*jobslist$",
    "kula_api": r"^https://careers\.kula\.ai/[^/?#]+$",
    "keka_api": r"^https://[a-z0-9-]+\.keka\.com/careers/api/embedjobs/default/active/[0-9a-f-]{36}$",
    "brassring_api": r"partnerid=\d+&siteid=\d+",
    "jobsyn_api": r"^https://[a-z0-9-]+\.jobs/$",
    "niche_ats": r"^https://",
    "smartrecruiters_api": r"^https://api\.smartrecruiters\.com/v1/companies/[^/]+/postings$",
    "recruitee_api": r"^https://[a-z0-9-]+\.recruitee\.com/api/offers/$",
    "avature_api": r"^https://[^/]+/[a-z]{2}_[A-Z]{2}/[^/]+/[A-Za-z-]+(\?[^/]*)?$",
    "darwinbox_api": r"^https://[a-z0-9-]+\.darwinbox\.in/$",
    "workable_api": r"^https://apply\.workable\.com/api/v3/accounts/[^/]+/jobs$",
}


class ManualBrowseTargets(unittest.TestCase):
    def test_batch_present(self):
        self.assertGreaterEqual(len(ADDED), 190)

    def test_every_entry_has_proof_and_a_readable_shape(self):
        for t in ADDED:
            with self.subTest(t["id"]):
                self.assertIn(t["scrape_method"], SHAPES)
                self.assertRegex(t["scrape_url"], SHAPES[t["scrape_method"]])
                self.assertGreater(int(t.get("discovered_roles") or 0), 0)
                self.assertTrue(t.get("careers_url", "").startswith("https://"))

    def test_reader_specific_fields(self):
        for t in ADDED:
            m = t["scrape_method"]
            with self.subTest(t["id"]):
                if m == "phenom_api":
                    self.assertRegex(t.get("ref_num", ""), r"^[A-Z0-9]+$")
                if m == "eightfold_api":
                    self.assertRegex(t.get("eightfold_domain", ""), r"^[a-z0-9.-]+\.[a-z]+$")
                if m == "zwayam_api":
                    z = t["zwayam"]
                    self.assertTrue(z["base"].startswith("https://" + z["domain"] + "/"))
                    self.assertRegex(z["company_id"], r"^[A-Za-z0-9+/]+=*$")
                if m == "avature_api":
                    a = t["avature"]
                    self.assertGreater(a["page_size"], 0)
                    self.assertIn(a["offset_param"], ("jobOffset", "folderOffset"))
                if m == "niche_ats":
                    self.assertIn(t["board"]["vendor"], {"gem", "personio", "bamboohr", "rippling", "pinpoint", "breezy", "sensehq", "deel", "gupy", "talentio", "hibob"})
                    self.assertIn(t["board"]["slug"].split(":")[0], t["scrape_url"])

    def test_no_board_read_twice(self):
        """A board already read under another id would double-count its roles."""
        def key(u):
            return re.sub(r"\?.*$", "", u.lower()).rstrip("/")
        seen = {}
        for t in TARGETS:
            if t.get("scrape_method") in ("greenhouse_api", "ashby_api", "lever_api", "workday_api", "niche_ats"):
                seen.setdefault(key(t["scrape_url"]), []).append(t["id"])
        for t in ADDED:
            with self.subTest(t["id"]):
                if t["scrape_method"] in ("greenhouse_api", "ashby_api", "lever_api", "workday_api", "niche_ats"):
                    self.assertEqual(seen[key(t["scrape_url"])], [t["id"]])


if __name__ == "__main__":
    unittest.main()

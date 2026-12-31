"""14 non-tech fields x 5 places x 3 levels: 210 feeds, as the browser asks for them (#83).

For each it checks the first 15 roles: none is a software or data job (by title as well as by our own tag, so a
wrong tag cannot hide one), and the field is the one asked for. It prints how many exact matches each cell has, so a
thin market shows up as thin instead of as a pass. Read-only, about a minute. Needs a populated index, so it is not
in CI: .github/workflows/persona-matrix.yml runs it weekly against production.

    TEST_BASE_URL=https://jobs.guaqai.me python -m unittest tests.test_persona_coverage_matrix_e2e
"""
import re
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.test_persona_feeds_e2e import BASE_URL, feed  # noqa: E402

FIELDS = ["business/sales/sdr", "business/sales/ae", "design/motion_video", "design/photography", "media/film_tv",
          "design/graphic", "business/marketing/social", "healthcare/physician", "healthcare/nursing",
          "healthcare/pharma", "healthcare/allied_health", "healthcare/pharma/clinical_research",
          "hospitality/hotel_ops", "hospitality/fnb"]
PLACES = {
    "us": ({"us": ["citizen"]}, ["us"], None),
    "in": ({"in": ["citizen"]}, ["in"], None),
    "uk": ({"uk": ["citizen"]}, ["uk"], None),
    "de": ({"de": ["eu_national"]}, ["de"], None),
    "remote": ({"in": ["citizen"]}, [], ["borderless"]),
}
LEVELS = {"entry": [0, 1], "mid": [2, 5], "senior": [6, 12]}
FLOOR = 15
CORE = ("us", "in")
THIN = {"media/film_tv": 5}         # studios hire crew off-board: 11-12 entry roles a country on 31 Dec 2026

# Titles nobody outside tech should be shown. Sales Engineer, Clinical Data Manager and the like are not here.
TECH_TITLE = re.compile(r"\b(software|backend|back-end|front[- ]?end|full[- ]?stack|devops|machine learning|data|ml|ai|"
                        r"cloud|platform|site reliability)\s+(engineer|developer|scientist|architect)\b|\bsde\b|\bsre\b", re.I)


def ask(cell):
    field, place, level = cell
    auth, countries, routes = PLACES[place]
    profile = {"stage": "professional", "categories": [field], "work_auth": auth, "location_countries": countries,
               "exp": LEVELS[level]}
    if routes:
        profile["routes"] = routes
    d = feed(profile)
    jobs = d.get("jobs") or []
    top = jobs[:FLOOR]
    root = field.split("/")[0]
    tech = [j for j in top if (j.get("category") or "").startswith(("engineering/software", "data_ai/")) or TECH_TITLE.search(j.get("role") or "")]
    # A role with no field of its own may fill the end of a short feed; one from another field may not.
    other = [j for j in top if j.get("category") and j["category"].split("/")[0] != root]
    return cell, d.get("exact_total"), d.get("match_total"), top, tech, other


def audit(workers=4):
    with ThreadPoolExecutor(workers) as ex:
        return list(ex.map(ask, [(f, p, lv) for f in FIELDS for p in PLACES for lv in LEVELS]))


class TestPersonaCoverageMatrix(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = audit()

    def test_no_tech_jobs_for_people_outside_tech(self):
        bad = [f"{'/'.join(c)}: {j.get('role')} [{j.get('category')}]" for c, _, _, _, tech, _ in self.rows for j in tech]
        self.assertEqual(bad, [], f"{len(bad)} tech roles in the first {FLOOR} at {BASE_URL}")

    def test_first_roles_are_in_the_field_asked_for(self):
        bad = [f"{'/'.join(c)}: {j.get('role')} [{j.get('category')}]" for c, _, _, _, _, other in self.rows for j in other]
        self.assertEqual(bad, [], f"{len(bad)} roles from another field")

    def test_core_markets_have_enough(self):
        print("Under %d exact matches: %s" % (FLOOR, ", ".join(f"{'/'.join(c)} {n}" for c, n, *_ in self.rows if (n or 0) < FLOOR) or "none"))
        thin = [f"{'/'.join(c)}: {n}" for c, n, *_ in self.rows if c[1] in CORE and (n or 0) < THIN.get(c[0], FLOOR)]
        self.assertEqual(thin, [], "core markets short of roles")


if __name__ == "__main__":
    unittest.main()

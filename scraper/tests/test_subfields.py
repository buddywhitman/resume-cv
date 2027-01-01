"""The third level of the field tree (subfields.py): every niche has a home, a speciality never
moves a role out of its field, and a word for the setting never outvotes the job."""
import re
import unittest
from collections import defaultdict

import subfields
import taxonomy as t

NICHES = {
    # Agriculture, environment and natural resources
    "Agronomist": "environment/farming/agronomy", "Dairy Farm Worker": "environment/farming/livestock",
    "Park Ranger": "environment/conservation/rangers", "Wildlife Biologist": "environment/conservation/wildlife",
    "Forester": "environment/forestry_fishing/forestry", "Fish Farm Technician": "environment/forestry_fishing/fisheries",
    "Quarry Operative": "environment/mining/mine_ops", "Reservoir Engineer": "environment/oil_gas/upstream",
    "Wastewater Operator IV": "environment/water_waste/water_treatment",
    "Recycling Operative": "environment/water_waste/recycling", "ESG Analyst": "environment/sustainability/esg",
    "Carbon Analyst": "environment/sustainability/carbon",
    # Care, education, community
    "Registered Nurse - ICU": "healthcare/nursing/icu", "Certified Caregiver": "healthcare/nursing/care_assistant",
    "Scrub Nurse": "healthcare/nursing/theatre_nurse", "Dental Hygienist": "healthcare/allied_health/dental_team",
    "Prosthetist": "healthcare/allied_health/podiatry_po", "Dog Trainer": "healthcare/veterinary/pet_care",
    "Nanny": "education/childcare/nanny", "Librarian": "education/library/librarians",
    "Museum Curator": "education/library/museums", "NEET Faculty": "education/coaching/exam_prep",
    "Driving Instructor": "education/coaching/vocational", "Youth Worker": "public/community/youth_work",
    "Priest": "public/faith/clergy", "Firefighter": "public/emergency_services/fire",
    "Probation Officer": "public/emergency_services/corrections", "Patwari": "public/local_gov",
    # Arts, languages, crafts, personal services
    "Ballet Dancer": "media/performing/dance", "Voice Actor": "media/performing/actors",
    "Sign Language Interpreter": "media/language/sign_language", "Translator": "media/language/translators",
    "Tailor": "trades/crafts/tailoring", "Watchmaker": "trades/crafts/jewellery",
    "Yoga Instructor": "hospitality/beauty_wellness/fitness", "Croupier": "hospitality/casino",
    "Funeral Director": "hospitality/funeral", "Sommelier": "hospitality/fnb/bar",
    # Trades and transport
    "Elevator Mechanic": "trades/mech_trade/lifts", "HVAC Technician": "trades/mech_trade/hvac",
    "Solar Installer": "trades/electrical_trade/solar_wind", "Bricklayer": "trades/construction/masonry",
    "Crane Operator": "trades/construction/equipment_ops", "Tree Surgeon": "trades/landscaping/arborist",
    "Bus Driver": "trades/driving/bus", "Flight Attendant": "operations/maritime_aviation/aviation_crew",
    # Other languages
    "Infirmier anesthésiste": "healthcare/nursing/theatre_nurse", "Boulanger": "hospitality/fnb/bakery",
    "Kellner": "hospitality/fnb/servers", "Albañil": "trades/construction/masonry",
    "Erzieher": "education/childcare/nursery", "Delivery Boy": "operations/supply_chain/lastmile",
}


class Niches(unittest.TestCase):
    def test_each_niche_has_its_own_speciality(self):
        for title, want in NICHES.items():
            with self.subTest(title=title):
                self.assertEqual(t.classify_category(title), want)

    def test_management_audit_and_office_titles_are_not_untagged(self):
        for title, want in {"General Manager": "business/leadership/general_mgmt", "Branch Manager": "business/leadership/branch_mgmt",
                            "Audit Associate": "finance/accounting/audit", "Administrator": "operations/admin/secretarial",
                            "Content Moderator": "operations/trust_safety/moderation",
                            "Salesperson": "business/sales", "Safety Manager": "operations/manufacturing/ehs"}.items():
            self.assertEqual(t.classify_category(title), want, title)

    def test_an_it_architect_does_not_design_buildings(self):
        for title in ("Enterprise Architect", "Cloud Native Architect, EMEA", "SAP Architect", "Systems Architect"):
            self.assertTrue(t.classify_category(title).startswith("engineering/software"), title)
        for title in ("Architect", "Project Architect", "Landscape Architect"):
            self.assertTrue(t.classify_category(title).startswith("design/industrial_design"), title)


class TheFieldStays(unittest.TestCase):
    def test_a_setting_never_outvotes_the_job(self):
        for title, root in {"Software Engineer, Retail": "engineering", "Data Scientist - Agriculture": "data_ai",
                            "Product Manager, Automotive": "product", "Accountant - Hotel Group": "finance",
                            "Director of Product, Safety": "product", "HR Business Partner, Mining": "people",
                            "General Manager, Restaurant": "hospitality",
                            "Nurse Case Manager": "healthcare"}.items():
            self.assertEqual(t.classify_category(title).split("/")[0], root, title)

    def test_refining_only_goes_deeper_or_to_a_named_sibling(self):
        for path in t.CATEGORY_INDEX:
            base = next((to for frm, to in subfields._FROM.items() if path == frm), path)
            for title in ("senior icu nurse", "farm manager", "gastroenterologist", "welder night shift"):
                self.assertTrue(t.refine_category(path, title).startswith(base.rstrip("/")), (path, title))

    def test_words_that_look_like_a_field_but_are_not(self):
        for title, root in {"Immediate joiner - SAP QA": "trades", "Test Analyst (Playwright)": "media",
                            "Fracture Mechanics Consultant": "trades"}.items():
            self.assertNotEqual(t.classify_category(title).split("/")[0], root, title)


class FindAField(unittest.TestCase):
    """Type a job, get its field (/api/taxonomy/find)."""

    def test_a_job_title_leads_to_its_field(self):
        for q, want in {"phleb": "healthcare/allied_health/lab", "gram sevak": "public/local_gov", "ICU": "healthcare/nursing/icu",
                        "dairy": "environment/farming/livestock", "cabin crew": "operations/maritime_aviation/aviation_crew",
                        "boulanger": "hospitality/fnb/bakery", "Data": "data_ai/data"}.items():
            self.assertEqual(t.find_fields(q)[0]["path"], want, q)

    def test_answers_are_short_and_carry_their_parents(self):
        hit = t.find_fields("phleb")[0]
        self.assertEqual(hit["trail"], ["Healthcare & Life Sciences", "Allied Health & Therapy"])
        self.assertLessEqual(len(t.find_fields("a manager of engineering")), 6)
        for nothing in ("", " ", "x", "xyzzy", "%%%"):
            self.assertEqual(t.find_fields(nothing), [], nothing)


class FieldsOfStudy(unittest.TestCase):
    def test_a_resume_names_the_new_degrees(self):
        from resume_parser import _guess_field_of_study as g
        for line, want in {"B.Sc Agriculture, 2024": "agronomy", "B.Sc (Hons) Horticulture": "horticulture",
                           "M.Sc Forestry": "forestry", "B.F.Sc Fisheries Science": "fisheries",
                           "B.Tech Agricultural Engineering": "agri_eng", "B.Tech Food Technology": "food_sci",
                           "M.Sc Geology": "geology", "B.Lib Library and Information Science": "library_sci",
                           "B.P.Ed Physical Education": "sports_ed", "BA Theology": "theology",
                           "M.Sc Environmental Science": "earth", "MA Criminology": "criminology",
                           "B.Tech Information Science": "cs"}.items():
            self.assertEqual(g(line), want, line)


class TheTree(unittest.TestCase):
    def test_every_path_exists(self):
        for table in (subfields.SUBFIELDS, subfields.KEYWORDS, t.SKILL_AREA_FOR_CATEGORY):
            self.assertEqual([p for p in table if p not in t.CATEGORY_INDEX], [])
        self.assertEqual({p for v in t.FIELD_LABEL_CATEGORIES.values() for p in v} - set(t.CATEGORY_INDEX), set())

    def test_a_phrase_belongs_to_one_field(self):
        owners = defaultdict(set)
        for path, words in subfields.KEYWORDS.items():
            for w in words.split("|"):
                owners[" ".join(w.split())].add(path)
        self.assertEqual({w: p for w, p in owners.items() if len(p) > 1}, {})

    def test_names_are_plain_and_unique_among_siblings(self):
        by_parent = defaultdict(list)
        for path, node in t.CATEGORY_INDEX.items():
            by_parent[path.rpartition("/")[0]].append(node["name"])
            self.assertTrue(re.fullmatch(r"[a-z0-9_]+(/[a-z0-9_]+){0,2}", path), path)
            self.assertLessEqual(len(node["name"]), 60, path)
        self.assertEqual({p: n for p, n in by_parent.items() if len(n) != len(set(n))}, {})


if __name__ == "__main__":
    unittest.main()

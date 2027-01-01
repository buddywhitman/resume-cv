"""The job-category tree, the cross-employer seniority map, and the traps both exist for.

Every disambiguation case here was found by running the classifier over the live index and
looking at what it got wrong, not by imagining what might go wrong. They are pinned so the
next keyword someone adds can't quietly re-break them.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import taxonomy as tx


class TestCategoryDisambiguation(unittest.TestCase):
    """Longest-phrase-wins is the whole strategy. These are the phrases it has to win."""

    def test_naming_collisions_resolve_to_the_right_tree(self):
        cases = {
            # "IT & Support" is a completely different job from "Customer Support".
            "IT Support Engineer": "engineering/it_support",
            "Customer Support Associate": "business/customer/support",
            "Technical Support Engineer": "engineering/it_support",
            # No "software" anywhere in the name, unambiguously a software role.
            "Solution Architect": "engineering/software",
            "Solutions Engineer, EMEA": "engineering/software/solutions",
            # "Security" without qualification is cyber; a guard is a trade.
            "Security Engineer": "engineering/security/secarch",
            "Security Guard": "trades/security_services/guards",
            # An architect who designs buildings vs one who designs systems.
            "Interior Designer": "design/industrial_design/interior",
        }
        for title, expected in cases.items():
            self.assertEqual(tx.classify_category(title), expected, title)

    def test_mobile_and_coding_need_a_software_phrase(self):
        """Measured: 1,253 live software/mobile rows named no development work ("Mobile
        Catering Assistant", "Mobile Crisis Intervention") and 77 "coding" rows were clinical
        coders, because bare "mobile" and "coding" were software keywords. A store reviewer's
        "UK software roles" search returned them."""
        cases = {
            "Mobile Catering Manager, GORSE Kitchen": "hospitality/fnb/restaurant_mgmt",
            "Band 5 Qualified Clinical Coding Officer": "healthcare/health_admin/coding_billing",
            "Mobile PET-CT Radiographer/Technologist": "healthcare/allied_health/imaging",
            "Senior Mobile Engineer": "engineering/software/mobile",
            "Staff Software Engineer, Mobile": "engineering/software/mobile",
            "Android Developer": "engineering/software/mobile",
            "Mobile App Developer": "engineering/software/mobile",
        }
        for title, expected in cases.items():
            self.assertEqual(tx.classify_category(title), expected, title)
        for title in ("Mobile Associate, Store in Store", "Mobile Expert", "Engineer, Mobile Crane"):
            self.assertFalse(tx.classify_category(title).startswith("engineering/software"), title)

    def test_design_engineer_is_hardware_not_ux(self):
        """Measured: 279 live rows landed in UX on a bare "design engineer".

        Essentially all of them were silicon or mechanical - "Silicon Design Engineer",
        "Principal Design Engineer (Layout Design)", "Mechanical Control Systems Design
        Engineer". In a job title "design engineer" means a physical-product engineer far
        more often than a UX one.
        """
        self.assertTrue(tx.classify_category("Principal Design Engineer")
                        .startswith("engineering/"))
        self.assertEqual(tx.classify_category("Silicon Design Engineer"),
                         "engineering/hardware/silicon")
        self.assertEqual(tx.classify_category("Analog Layout Designer"),
                         "engineering/hardware/silicon")
        # ...but a genuine design-systems title still lands in design.
        self.assertEqual(tx.classify_category("Lead Design Technologist"),
                         "design/product_design/design_systems")

    def test_every_top_level_category_is_reachable_from_a_realistic_title(self):
        """A parent card nobody's job can ever land in is a dead end in the UI."""
        probes = {
            "engineering": "Senior Backend Engineer",
            "data_ai": "Machine Learning Engineer",
            "design": "Senior UX Researcher",
            "product": "Group Product Manager",
            "finance": "Investment Banking Analyst",
            "business": "Enterprise Account Executive",
            "operations": "Warehouse Supervisor",
            "healthcare": "Staff Nurse - ICU",
            "legal": "Patent Attorney",
            "people": "Technical Recruiter",
            "education": "PGT Physics Teacher",
            "public": "Public Policy Manager",
            "trades": "Site Electrician",
            "hospitality": "Front Office Executive",
            "media": "Gameplay Programmer",
            "environment": "Agronomist",
        }
        self.assertEqual(sorted(probes), sorted(tx.ROOT_CATEGORIES),
                         "a root category gained/lost without a probe title")
        for root, title in probes.items():
            self.assertEqual(tx.classify_category(title).split("/")[0], root, title)

    def test_unclassifiable_returns_empty_not_a_guess(self):
        """A bare "Internship" names no field. Guessing one files it under the wrong card.

        This is the same rule the location and work-mode classifiers already follow: an
        absent signal must read as absent, never as a default that looks like a finding.
        """
        for title in ("Internship", "Intern and Grads", "Opportunity", ""):
            self.assertEqual(tx.classify_category(title), "", title)

    def test_description_can_place_a_title_that_cannot(self):
        self.assertEqual(tx.classify_category("Internship"), "")
        placed = tx.classify_category(
            "Internship",
            "Join our nursing team on the ICU ward. Registered nurse supervision provided.")
        self.assertTrue(placed.startswith("healthcare"), placed)

    def test_title_outranks_description(self):
        """A description mentions everything the role touches; the title names the role."""
        got = tx.classify_category(
            "Senior Backend Engineer",
            "You will partner with our marketing and sales teams. " * 30)
        self.assertEqual(got, "engineering/software/backend")


class TestCategoryAffinity(unittest.TestCase):
    """Parent roles must stay visible, ranked below exact matches - never hidden."""

    def test_picking_a_parent_includes_every_child(self):
        self.assertEqual(
            tx.category_affinity("engineering/software/backend", ["engineering"]), 1.0)

    def test_generic_parent_role_is_shown_but_ranked_lower(self):
        exact = tx.category_affinity("engineering/software/backend",
                                     ["engineering/software/backend"])
        parent = tx.category_affinity("engineering/software",
                                      ["engineering/software/backend"])
        sibling = tx.category_affinity("engineering/software/frontend",
                                       ["engineering/software/backend"])
        self.assertEqual(exact, 1.0)
        self.assertGreater(parent, 0.0)
        self.assertGreater(exact, parent)
        self.assertGreater(parent, sibling)
        self.assertGreater(sibling, 0.0)

    def test_unrelated_scores_zero(self):
        self.assertEqual(tx.category_affinity("healthcare/nursing", ["finance"]), 0.0)

    def test_no_preference_never_filters(self):
        """An empty pick has to mean "show everything", not "match nothing"."""
        self.assertEqual(tx.category_affinity("engineering/software", []), 0.0)


class TestSeniorityAcrossEmployerLadders(unittest.TestCase):
    """Banks, consultancies and tech firms use three incompatible ladders for one thing."""

    def test_banking_ladder(self):
        self.assertEqual(tx.classify_seniority("Summer Analyst")[1], "internship")
        self.assertEqual(tx.classify_seniority("Investment Banking Analyst")[1], "junior")
        self.assertEqual(tx.classify_seniority("Associate, Leveraged Finance")[1], "junior")
        # A bank VP is roughly six years in and emphatically not a CXO, but it is the top
        # of the ladder this index models, so lead_exec is where it belongs.
        self.assertEqual(tx.classify_seniority("Vice President, Credit Risk")[1], "lead_exec")
        self.assertEqual(tx.classify_seniority("Managing Director, M&A")[1], "lead_exec")

    def test_tech_ladder(self):
        self.assertEqual(tx.classify_seniority("Software Engineer Intern")[1], "internship")
        self.assertEqual(tx.classify_seniority("New Grad Software Engineer")[1], "new_grad")
        self.assertEqual(tx.classify_seniority("Staff Software Engineer")[1], "senior")
        self.assertEqual(tx.classify_seniority("Senior Software Engineer")[1], "senior")

    def test_india_early_career_forms_are_new_grad_not_internship(self):
        """"Graduate Engineer Trainee" and "Management Trainee" are full-time roles."""
        for title in ("Graduate Engineer Trainee", "Management Trainee",
                      "Fresher - Associate Engineer"):
            self.assertEqual(tx.classify_seniority(title)[1], "new_grad", title)

    def test_internship_beats_graduate_when_both_appear(self):
        """Precedence is rule order; internship has to come first or a "Graduate Intern"
        is filed as a full-time new-grad role a student cannot actually take."""
        self.assertEqual(tx.classify_seniority("Graduate Engineering Internship")[1],
                         "internship")

    def test_ic_and_manager_are_separate_from_the_rung(self):
        """A Staff Engineer and an Engineering Manager sit at the same rung and are
        completely different jobs. Collapsing them is the whole reason this field exists."""
        self.assertEqual(tx.classify_seniority("Staff Software Engineer")[2], "ic")
        self.assertEqual(tx.classify_seniority("Engineering Manager")[2], "manager")
        self.assertEqual(tx.classify_seniority("Director of Engineering")[2], "manager")

    def test_seniority_false_positives_found_on_the_live_index(self):
        """Every case here promoted an ordinary role to executive on real rows.

        They are all the same shape: a rank word appearing as a *modifier* rather than as
        the rank. Pinned individually because each needed a different fix and a future
        keyword tweak can re-break any one of them on its own.
        """
        not_exec = {
            # "partner" as the thing you sell to, not the rank you hold
            "Partner Account Manager, DACH": "mid",
            "Senior Partner Account Manager - Global Systems Integrator": "senior",
            "Cloud Partner Enablement Lead": "senior",
            # HR/EA "partner" titles, which \bpartner$ used to promote wholesale
            "HR Business Partner": "",
            "Global Compensation Partner": "",
            # assistants named after the executive they support
            "Executive Assistant, Chief People Officer": "junior",
            "AO/Executive Assistant to CEO": "junior",
            # a bank AVP is a senior IC, not a vice president
            "AVP/Quantitative Researcher": "senior",
            # "staff" as a noun for the workforce, not a rank
            "Staff Nurse - ICU": "",
            "Kitchen Staff": "",
        }
        for title, expected_role in not_exec.items():
            self.assertEqual(tx.classify_seniority(title)[1], expected_role, title)

        # ...while the genuine executive forms still resolve.
        for title in ("Partner", "Partner, Corporate Law", "Managing Partner",
                      "Chief Technology Officer", "Head of Engineering",
                      "Vice President, Sales"):
            self.assertEqual(tx.classify_seniority(title)[1], "lead_exec", title)

    def test_product_manager_is_not_asserted_to_be_a_people_manager(self):
        """A PM is normally an IC. Claiming otherwise hides every PM from an IC filter."""
        self.assertEqual(tx.classify_seniority("Senior Product Manager")[2], "")
        self.assertEqual(tx.classify_seniority("Technical Program Manager")[2], "")
        self.assertEqual(tx.classify_seniority("Engineering Manager")[2], "manager")

    def test_leadership_falls_back_to_the_description(self):
        self.assertEqual(tx.classify_leadership("Software Engineer"), "")
        self.assertEqual(
            tx.classify_leadership("Software Engineer",
                                   "You will manage a team of 6 engineers."), "manager")
        self.assertEqual(
            tx.classify_leadership("Software Engineer",
                                   "This is an individual contributor role."), "ic")


class TestCampusBoards(unittest.TestCase):
    """Some employers run a separate student board their main search never surfaces.

    Goldman's is higher.gs.com/campus; JPMorgan's is /careers/students-and-graduates.
    Scraping only the main board loses exactly the roles this platform's core audience
    wants, and no amount of title parsing recovers a posting that was never fetched.
    """

    def test_known_campus_boards_are_detected(self):
        for url in ("https://higher.gs.com/campus/roles/12345",
                    "https://www.jpmorgan.com/careers/students-and-graduates",
                    "https://careers.example.com/early-careers/apply",
                    "https://jobs.example.com/university/2026-analyst",
                    "https://campus.example.com/roles/1",
                    "https://example.com/campus_hiring/sde-intern"):
            self.assertTrue(tx.is_campus_url(url), url)

    def test_ordinary_boards_are_not(self):
        for url in ("https://boards.greenhouse.io/acme/jobs/9",
                    "https://example.com/careers/senior-engineer",
                    "https://jobs.lever.co/acme/abc-123"):
            self.assertFalse(tx.is_campus_url(url), url)


class TestGradBatch(unittest.TestCase):
    def test_every_phrasing_employers_actually_use(self):
        self.assertEqual(tx.extract_grad_batches("Class of 2026"), [2026])
        self.assertEqual(tx.extract_grad_batches("2027 batch only"), [2027])
        self.assertEqual(tx.extract_grad_batches("graduating in 2025"), [2025])
        self.assertEqual(tx.extract_grad_batches("Summer 2026 Internship"), [2026])
        self.assertEqual(tx.extract_grad_batches("passing out 2028"), [2028])
        self.assertEqual(tx.extract_grad_batches("no year here"), [])

    def test_implausible_years_are_rejected(self):
        self.assertEqual(tx.extract_grad_batches("batch of 1899"), [])


class TestOrgType(unittest.TestCase):
    def test_explicit_text_beats_the_size_proxy(self):
        """A Series A company posting on a big shared board is still a startup."""
        self.assertEqual(
            tx.classify_org_type("Founding Engineer", target_role_count=900), "startup")

    def test_senior_title_at_zero_experience_reads_as_early_stage(self):
        """"Head of Engineering, 2+ years" is not a job a large company posts."""
        self.assertEqual(
            tx.classify_org_type("Head of Engineering", role_type="lead_exec", yoe_min=2),
            "startup")

    def test_board_size_is_the_fallback_signal(self):
        self.assertEqual(tx.classify_org_type("Software Engineer", target_role_count=400),
                         "mnc")
        self.assertEqual(tx.classify_org_type("Software Engineer", target_role_count=8),
                         "startup")
        self.assertEqual(tx.classify_org_type("Software Engineer", target_role_count=60),
                         "midsize")

    def test_unknown_stays_unknown(self):
        self.assertEqual(tx.classify_org_type("Software Engineer"), "unspecified")


class TestVocabularyIntegrity(unittest.TestCase):
    """Guards against the failure mode that has bitten this codebase repeatedly: a
    vocabulary the UI offers that the classifier can never produce, or vice versa."""

    def test_ui_tree_covers_every_stored_path(self):
        seen = set()

        def walk(nodes):
            for n in nodes:
                seen.add(n["path"])
                walk(n["children"])
        walk(tx.ui_tree())
        self.assertEqual(seen, set(tx.CATEGORY_INDEX))

    def test_ui_tree_ships_no_keywords(self):
        """~60KB of matcher vocabulary the browser has no use for."""
        self.assertNotIn("kw", tx.ui_tree()[0])

    def test_every_country_maps_to_a_scope(self):
        for region in tx.REGIONS:
            for c in region["countries"]:
                self.assertIn(c["code"], tx.COUNTRY_TO_SCOPE, c["name"])
                for v in c["visas"]:
                    self.assertIn(v, tx.VISA_LABEL, f"{c['name']}:{v}")

    def test_india_maps_to_the_scope_the_index_actually_stores(self):
        """`location_scope` spells India "india", not "in" - every other country is its
        ISO code. A country card that pushes down the wrong value returns zero rows."""
        self.assertEqual(tx.COUNTRY_TO_SCOPE["in"], "india")
        self.assertEqual(tx.COUNTRY_TO_SCOPE["us"], "us")

    def test_city_aliases_reach_every_spelling(self):
        pats = tx.city_patterns("bengaluru")
        self.assertIn("%bangalore%", pats)
        self.assertIn("%bengaluru%", pats)
        # A city with no other spelling, or one we have never heard of, still produces a
        # usable pattern rather than nothing.
        self.assertEqual(tx.city_patterns("jaipur"), ["%jaipur%"])
        self.assertEqual(tx.city_patterns("smalltown"), ["%smalltown%"])
        self.assertIn("%cochin%", tx.city_patterns("kochi"))

    def test_a_spelling_reaches_its_city_but_a_neighbour_does_not(self):
        """CITY_ALIASES is keyed on the canonical name. 'bangalore' used to miss every
        'Bengaluru' row in the /v1 API; and the dashboard's fully symmetric fix widened
        'noida' to every Delhi NCR role. A spelling behaves like the canonical name, a
        neighbouring area stays itself."""
        for spelling, city in (("bangalore", "bengaluru"), ("bombay", "mumbai"),
                               ("calcutta", "kolkata"), ("gurgaon", "gurugram"),
                               ("münchen", "munich"), ("madras", "chennai")):
            self.assertEqual(set(tx.city_spellings(spelling)), set(tx.city_spellings(city)),
                             spelling)
        for area in ("thane", "noida", "palo alto", "secunderabad", "navi mumbai"):
            self.assertEqual(tx.city_spellings(area)[0], area)
            self.assertNotIn("mumbai" if area != "noida" else "delhi",
                             tx.city_spellings(area)[1:], area)
        self.assertNotIn("delhi", tx.city_spellings("gurgaon"))
        self.assertIn("%thane%", tx.city_patterns("mumbai"))  # forward stays wide on purpose


class TestPerformanceBudget(unittest.TestCase):
    def test_classification_is_cheap_enough_for_the_ingest_path(self):
        """This runs on every posting at ingest, alongside the existing ~43ms tagger.

        Budget is deliberately generous (10x the measured value) so it fails on a
        structural regression - someone replacing the n-gram lookup with a 1,700-branch
        alternation regex - not on a slow CI runner.
        """
        import time
        desc = "We are looking for an experienced engineer. " * 400
        start = time.perf_counter()
        for _ in range(20):
            tx.classify_category("Senior Machine Learning Engineer, Perception", desc)
        per_call_ms = (time.perf_counter() - start) / 20 * 1000
        self.assertLess(per_call_ms, 15.0, f"{per_call_ms:.1f}ms per classification")


if __name__ == "__main__":
    unittest.main(verbosity=2)

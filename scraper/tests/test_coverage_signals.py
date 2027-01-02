"""Pins the October 2026 coverage pass: work arrangement, education, clearance, explicit
visa phrasing and skills for every field (hierarchical_tagger), plus the retag backfill's
row-level inference (retag_jobs.infer_row). Pure functions, no DB."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from hierarchical_tagger import classify_work_arrangement, tag_job_hierarchical  # noqa: E402


def tag(title, desc="", location=""):
    return tag_job_hierarchical(title, location, desc)


class WorkArrangement(unittest.TestCase):
    def test_stated_arrangements(self):
        cases = [
            (("SWE", "Bengaluru (WFO)", ""), "on_site"),
            (("Sales Rep", "Field based - UK", ""), "on_site"),
            (("SWE", "NYC", "We work 3 days a week in the office."), "hybrid"),
            (("SWE", "NYC", "Five days a week in the office."), "on_site"),
            (("SWE", "NYC", "This is an on-site role in Austin."), "on_site"),
            (("Dev", "Berlin", "Mobiles Arbeiten möglich"), "hybrid"),
            (("Dev", "", "This position can be performed remotely."), "remote"),
        ]
        for args, want in cases:
            self.assertEqual(classify_work_arrangement(*args), want, args)

    def test_perks_and_tech_words_are_not_arrangements(self):
        for desc in ("Enjoy our onsite gym and cafe.", "Experience with hybrid cloud."):
            self.assertEqual(classify_work_arrangement("SWE", "NYC", desc), "unspecified", desc)


class Education(unittest.TestCase):
    def test_the_lowest_stated_level_wins(self):
        self.assertEqual(tag("SWE", "Bachelor's degree required; Master's preferred.")["education_req"], "bachelors")
        self.assertEqual(tag("SWE", "BS, MS or PhD in Computer Science.")["education_req"], "bachelors")
        self.assertEqual(tag("Picker", "High school diploma or GED; degree a plus.")["education_req"], "high_school")

    def test_new_phrasings(self):
        cases = {"Any graduate can apply.": "bachelors",
                 "Degree in a related field.": "bachelors",
                 "ITI pass in Fitter trade.": "diploma",
                 "NVQ Level 3 in Electrical Installation.": "diploma",
                 "LLB from a recognised university.": "bachelors"}
        for desc, want in cases.items():
            self.assertEqual(tag("Role", desc)["education_req"], want, desc)

    def test_job_words_are_not_degrees(self):
        self.assertEqual(tag("Master Electrician", "Valid license.")["education_req"], "unspecified")
        self.assertEqual(tag("High School Math Teacher", "Teach high school students.")["education_req"],
                         "unspecified")


class Clearance(unittest.TestCase):
    def test_levels_and_silence(self):
        self.assertEqual(tag("Engineer", "Active TS/SCI with polygraph.")["clearance_req"], "ts_sci")
        self.assertEqual(tag("Engineer", "SC clearance required.")["clearance_req"], "secret")
        self.assertEqual(tag("Engineer", "Build web apps.")["clearance_req"], "none")

    def test_negations_and_lookalikes_are_none(self):
        self.assertEqual(tag("Engineer", "No security clearance required.")["clearance_req"], "none")
        self.assertEqual(tag("Nurse", "Experience with SCI patients.")["clearance_req"], "none")

    def test_who_may_hold_the_job(self):
        for text, want in (
                ("Must be a U.S. citizen.", "citizen"),
                ("This role will support FedRAMP customers, which requires U.S. citizenship.", "citizen"),
                ("Minimum requirements\nUS Citizen\nBS in engineering", "citizen"),
                ("Only Singaporeans need apply.", "citizen"),
                ("Must be a U.S. person (citizen or lawful permanent resident).", "resident"),
                ("US Citizen or Permanent Resident", "resident"),
                ("U.S. person status is required to access controlled data.", "resident"),
                ("Additional requirements: There is no citizenship requirement.", "none"),
                ("U.S. citizenship may be required for certain government engagements.", "none"),
                ("US citizenship (if required for program access).", "none"),
                ("Work with citizen developers across teams.", "none"),
                ("We hire without regard to race, citizenship or national origin.", "none"),
                ("You must be a US citizen or hold a valid work visa.", "none"),
                ("Are you a U.S. citizen?", "none"),
                ("Build web apps.", "none")):
            self.assertEqual(tag("Engineer", text)["citizenship_req"], want, text)


class ExplicitVisa(unittest.TestCase):
    def test_refusals(self):
        for desc in ("Visa sponsorship: No", "Applicants must not require sponsorship now or in the future.",
                     "Must be a U.S. person as defined by ITAR.", "We do not offer visa support."):
            self.assertIs(tag("SWE", desc)["visa_supported"], False, desc)

    def test_offers(self):
        for desc in ("Employment Pass will be provided.", "We offer visa support and relocation.",
                     "Open to sponsoring the right candidate."):
            self.assertIs(tag("SWE", desc)["visa_supported"], True, desc)


class Skills(unittest.TestCase):
    def test_every_field_gets_skills(self):
        cases = {
            ("Registered Nurse", "Patient care, BLS, medication administration."):
                {"patient care", "first aid / cpr certification", "medication administration"},
            ("Sales Development Rep", "Cold calling, lead generation, Salesforce, B2B SaaS sales."):
                {"cold outreach", "lead generation", "crm", "b2b sales"},
            ("Line Cook", "Food safety, HACCP, culinary experience."): {"food safety", "culinary skills"},
            ("Welder", "MIG welding and blueprint reading."): {"welding", "blueprint reading"},
            ("Accountant", "Tally ERP, GAAP, advanced Excel."): {"accounting", "accounting software", "advanced excel"},
        }
        for (title, desc), want in cases.items():
            self.assertTrue(want <= set(tag(title, desc)["tech_stack"]), (title, tag(title, desc)["tech_stack"]))

    def test_ordinary_words_are_not_skills(self):
        got = tag("Assembly Line Worker", "Spring hiring event. You will excel in a team.")["tech_stack"]
        self.assertEqual([s for s in got if s in ("assembly", "spring", "advanced excel")], [])


class RetagInferRow(unittest.TestCase):
    def row(self, **kw):
        base = dict(title="Backend Engineer", location="Austin, TX", company="Acme",
                    category_path="engineering/software/backend", role_type="mid",
                    org_type="unspecified", employment_type="full_time", location_scope="us",
                    work_arrangement="unspecified", education_req="unspecified",
                    visa_supported=None, hires_globally=None, visa_likelihood=0.2,
                    visa_basis="country_prior", inferred_signals=["visa"], tech_stack=[])
        base.update(kw)
        return base

    def test_defaults_fill_silence(self):
        from retag_jobs import infer_row
        wa, edu, p, basis, inf, _skills = infer_row(self.row())
        self.assertEqual((edu, basis), ("bachelors", "us_default"))
        self.assertIn("education_field", inf)
        self.assertLess(p, 0.45)

    def test_stated_values_are_never_touched(self):
        from retag_jobs import infer_row
        wa, edu, p, basis, inf, _ = infer_row(self.row(
            work_arrangement="remote", education_req="masters", visa_supported=True,
            visa_likelihood=1.0, visa_basis="explicit_yes", inferred_signals=[]))
        self.assertEqual((wa, edu, p, basis, inf), ("remote", "masters", 1.0, "explicit_yes", []))

    def test_physical_work_is_on_site(self):
        from retag_jobs import infer_row
        wa, *_rest, inf, _ = infer_row(self.row(title="ICU Nurse", category_path="healthcare/nursing"))
        self.assertEqual(wa, "on_site")
        self.assertIn("work_arrangement", inf)


class TestTitleYearsBackfill(unittest.TestCase):
    """retag_jobs --title-years (issue #158): rows stored with a description minimum lower
    than the years the title states."""

    def test_new_grad_with_a_ranged_title_is_lifted(self):
        from retag_jobs import title_change
        rt, yoe = title_change("new_grad", 0, "Software Engineer | Java | 2 to 4 years | Bangalore")
        self.assertEqual(yoe, 2)
        self.assertNotIn(rt, ("new_grad", "internship"))

    def test_only_raises_and_ignores_titles_without_years(self):
        from retag_jobs import title_change
        self.assertIsNone(title_change("mid", 5, "Engineer 3-5 Years Exp"))
        self.assertIsNone(title_change("new_grad", 0, "Software Engineer"))
        self.assertIsNone(title_change("new_grad", 0, "2 Year Fixed Term Contract - Analyst"))
        self.assertEqual(title_change("mid", 2, "Data Analyst (5+ yrs)"), ("mid", 5))
        self.assertEqual(title_change("junior", None, "Backend Engineer | 0-1 years"), ("junior", 0))

    def test_a_junior_row_asking_seven_years_is_lifted_but_never_lowered(self):
        from retag_jobs import title_change
        rt, yoe = title_change("junior", 1, "Software Engineer: Python, Automation | 7+ Yrs | BLR")
        self.assertEqual(yoe, 7)
        self.assertIn(rt, ("mid", "senior"))
        # a senior row stays senior even if the title's years alone would read lower
        self.assertEqual(title_change("senior", 1, "Senior Engineer | 3+ years")[0], "senior")


class TestRejoinLevels(unittest.TestCase):
    """retag_jobs --rejoin-levels: entry-level rows whose 0 years a title-only retag replaced."""

    def _conn(self, rows):
        from unittest import mock
        conn = mock.MagicMock()
        cur = conn.cursor.return_value.__enter__.return_value
        cur.fetchall.return_value = rows
        return conn, cur

    def test_dry_run_writes_nothing(self):
        from retag_jobs import rejoin_levels
        conn, cur = self._conn([(1, 2), (2, 1)])
        rejoin_levels(conn, False)
        self.assertEqual(cur.execute.call_count, 1)   # the SELECT only
        conn.commit.assert_not_called()

    def test_apply_sets_zero_on_exactly_those_rows(self):
        import retag_jobs
        from unittest import mock
        conn, cur = self._conn([(7, 2), (9, 1)])
        with mock.patch.object(retag_jobs.Path, "write_text") as undo:
            retag_jobs.rejoin_levels(conn, True)
        self.assertIn("[[7, 2], [9, 1]]", undo.call_args[0][0])
        sql, params = cur.execute.call_args_list[-1][0]
        self.assertEqual(sql, retag_jobs.REJOIN_SQL)
        self.assertEqual(params, ([7, 9],))
        conn.commit.assert_called_once()


if __name__ == "__main__":
    unittest.main()


class TestTitleLevelYears(unittest.TestCase):
    """retag_jobs --title-levels (issue #181): a title that moves a row onto an entry rung
    must not carry the previous level's placeholder floor along."""

    def test_entry_rungs_always_zero(self):
        from retag_jobs import title_level_yoe
        for yoe in (None, 0, 1, 2):
            self.assertEqual(title_level_yoe("internship", yoe), 0)
            self.assertEqual(title_level_yoe("new_grad", yoe), 0)

    def test_junior_keeps_at_most_one_and_mid_senior_untouched(self):
        from retag_jobs import title_level_yoe
        self.assertEqual(title_level_yoe("junior", 2), 1)
        self.assertEqual(title_level_yoe("junior", None), 0)
        self.assertEqual(title_level_yoe("mid", 2), 2)
        self.assertEqual(title_level_yoe("senior", 5), 5)

    def test_apprenticeship_titles_read_as_entry_with_no_years(self):
        from hierarchical_tagger import tag_job_hierarchical
        for title in ("Ausbildung Kaufmann/-frau für Büromanagement (m/w/d) 2027",
                      "Duales Studium BWL (m/w/d)", "Alternant tuyauteur F/H",
                      "Apprenti mécanicien de production CFC",
                      "Contrat d'apprentissage Gestionnaire paie"):
            t = tag_job_hierarchical(title, description="Die Ausbildung dauert 3 Jahre.")
            self.assertIn(t["exp_level"], ("internship", "new_grad"), title)
            self.assertEqual(t["yoe_min"], 0, title)


class TestDomainAndEngagementClaims(unittest.TestCase):
    """Issue #183: claims only a description's footer makes (a Chef under law_policy, a
    Boeing technician as a volunteer) must not outvote a title that says otherwise."""

    def test_title_level_moves_name_entry_rungs_exactly(self):
        from retag_jobs import title_level_moves
        self.assertTrue(title_level_moves("junior", "internship"))
        self.assertTrue(title_level_moves("mid", "new_grad"))
        self.assertTrue(title_level_moves("senior", "mid"))
        self.assertFalse(title_level_moves("internship", "new_grad"))
        self.assertFalse(title_level_moves("junior", "junior"))
        self.assertFalse(title_level_moves("mid", "mid"))

    def test_footer_domain_is_replaced_in_a_contradicting_category(self):
        from hierarchical_tagger import reconcile_domain as rd
        self.assertEqual(rd("law_policy", "Chef", "hospitality/fnb/chefs"), "operations")
        self.assertEqual(rd("law_policy", "Seasonal Restaurant Server", "hospitality/fnb/servers"), "operations")
        self.assertEqual(rd("life_sciences", "Dishwasher", "hospitality/fnb/kitchen_porter"), "operations")
        self.assertEqual(rd("data", "Postbote für Pakete (m/w/d)", "operations/supply_chain"), "operations")

    def test_title_backed_or_plausible_claims_stay(self):
        from hierarchical_tagger import reconcile_domain as rd
        self.assertEqual(rd("law_policy", "Corporate Counsel", "legal/counsel"), "law_policy")
        self.assertEqual(rd("law_policy", "Compliance Officer", "finance/risk"), "law_policy")
        self.assertEqual(rd("law_policy", "Legal Assistant", "operations/admin"), "law_policy")
        self.assertEqual(rd("life_sciences", "Medical Device Quality Manager", "operations/manufacturing/quality"),
                         "life_sciences")
        self.assertEqual(rd("business", "Chef", "hospitality/fnb/chefs"), "business")  # broad domains untouched
        self.assertEqual(rd("law_policy", "Chef", ""), "law_policy")            # no category, no evidence

    def test_title_domain_wins_over_the_category_home(self):
        from hierarchical_tagger import reconcile_domain as rd
        self.assertEqual(rd("law_policy", "Enterprise Account Executive", "business/sales/ae"), "business")

    def test_description_cannot_make_a_role_a_fellowship_postdoc_or_volunteer(self):
        import taxonomy
        for word in ("residency requirements apply", "postdoc experience preferred",
                     "paid volunteer time off", "tuition fellowship available"):
            self.assertEqual(taxonomy.classify_employment_type(word, title="Propulsion Technician"),
                             "full_time", word)
        self.assertEqual(taxonomy.classify_employment_type("", title="Postdoctoral Research Associate"), "postdoc")
        self.assertEqual(taxonomy.classify_employment_type("", title="Clinical Fellowship, Cardiology"), "fellowship")

    def test_stored_title_only_claims_are_repaired_by_the_title(self):
        from retag_jobs import student_type_change as change
        self.assertEqual(change("mid", "volunteer", "Senior Cost Engineer"), "full_time")
        self.assertEqual(change("senior", "fellowship", "Staff Platform Database Engineer"), "full_time")
        self.assertEqual(change("new_grad", "internship", "Embedded Software Engineer - New Grad"), "full_time")
        self.assertIsNone(change("mid", "postdoc", "Postdoctoral Scholar"))
        self.assertIsNone(change("internship", "internship", "Data Analyst"))


class TestIngestDomainFooter(unittest.TestCase):
    """First-layer fix for #183: a legal/benefits footer must not decide the domain."""
    FOOTER = ("We are an equal opportunity employer. Our privacy policy and compliance policy apply. "
              "Subject to applicable law and background check. " * 6)

    def test_footer_cannot_make_a_chef_a_lawyer(self):
        from hierarchical_tagger import tag_job_hierarchical as t
        r = t("Chef", description="Prepare dishes for our restaurant kitchen. " + self.FOOTER)
        self.assertNotEqual(r["primary_domain"], "law_policy")

    def test_role_paragraph_still_counts(self):
        from hierarchical_tagger import tag_job_hierarchical as t
        r = t("Associate", description="You will draft contracts, advise on litigation and "
              "regulatory compliance as part of our legal team. Legal counsel experience a plus.")
        self.assertEqual(r["primary_domain"], "law_policy")

    def test_description_alone_cannot_outvote_a_title_hit(self):
        from hierarchical_tagger import tag_job_hierarchical as t
        r = t("Software Engineer", description="legal compliance privacy ethics contracts law " * 40)
        self.assertEqual(r["primary_domain"], "tech")


class TestCategoryWordSenses(unittest.TestCase):
    """Rules found by the 2026-10-13 tag-conflict audit (#183): foreign words that read as
    the English one they resemble, and sector terms the matcher had no phrase for."""

    def test_french_chef_is_head_of_not_a_cook(self):
        from taxonomy import classify_category as c
        self.assertEqual(c("Chef de projet digital H/F"), "product/program/it_delivery")
        self.assertEqual(c("Chef de produit junior"), "product/pm")
        self.assertEqual(c("Chef de chantier (H/F)"), "trades/construction/site_mgmt")
        self.assertEqual(c("Chef de partie"), "hospitality/fnb/chefs")
        self.assertEqual(c("Chef"), "hospitality/fnb/chefs")

    def test_waiting_kitchen_and_butcher_titles_are_food_and_beverage(self):
        from taxonomy import classify_category as c
        for t, kind in (("Bar & Waiting Staff", "bar"), ("Kitchen Team Leader", ""), ("Boucher H/F", ""), ("Koch (m/w/d)", ""),
                        ("Dishwasher", "kitchen_porter"), ("Serveur / Serveuse", "servers")):
            self.assertTrue(c(t).startswith(f"hospitality/fnb/{kind}".rstrip("/")), (t, c(t)))

    def test_loss_control_surveyor_is_insurance_not_civil(self):
        from taxonomy import classify_category as c
        self.assertEqual(c("Insurance Loss Control Surveyor"), "finance/insurance/loss_control")
        self.assertEqual(c("Quantity Surveyor"), "engineering/core_eng/civil")


class TestStrictEngagementEvidence(unittest.TestCase):
    """The description may claim contract / part_time / permanent / freelance only through a
    phrase about THIS job (#183). Cases are real footers and widgets from live postings."""

    def emp(self, text, title="Analyst"):
        import taxonomy
        return taxonomy.classify_employment_type(text, title=title, entry_level=False)

    def test_boilerplate_is_not_an_engagement(self):
        for text in (
                "As a government contractor subject to the Vietnam Era Veterans Readjustment Act we",
                "We are a federal contractor or subcontractor. The law requires equal opportunity",
                "support Value-Based Care (VBC) contracts, including ACO initiatives",
                "Country All Location All Type of contract All Entry level All",
                "Full-time and part-time employees are eligible for benefits",
                "Permanent residents of the United States may apply",
                "Release of Annual maintenance contract to maintain the equipment"):
            self.assertEqual(self.emp(text), "full_time", text)

    def test_labelled_and_phrased_engagement_is_read(self):
        self.assertEqual(self.emp("Contract Permanent Working pattern Full-time Reference number 050"), "permanent")
        self.assertEqual(self.emp("Global Contract type: Permanent Region: APAC"), "permanent")
        self.assertEqual(self.emp("Type of contract ASSYSTEM: Fixed-Term Contract Sector"), "contract")
        self.assertEqual(self.emp("Employment: Part time"), "part_time")
        self.assertEqual(self.emp("This is a part-time position, 20 hours a week."), "part_time")
        self.assertEqual(self.emp("A 12 month fixed-term contract covering maternity leave"), "contract")
        self.assertEqual(self.emp("Contract, 6 months. We also hire interns."), "contract")
        self.assertEqual(self.emp("Independent contractor position, 1099, paid per project"), "freelance")

    def test_title_still_wins(self):
        self.assertEqual(self.emp("Employment Type: Full-time", title="Contract Data Analyst"), "contract")


class TestForeignEngagementTitles(unittest.TestCase):
    """A title in another language names its engagement; the classifier used to read nothing, so
    a title-only repair would have demoted these (#183)."""

    def emp(self, title):
        import taxonomy
        return taxonomy.classify_employment_type("", title=title, entry_level=True)

    def test_internships(self):
        for t in ("Praktikum Human Resources / Personalmanagement (m/w/d)",
                  "Werkstudent (m/w/d) Finance", "Stage - Assistant(e) Revenue Manager",
                  "Stage Ing\u00e9nieur Qualit\u00e9 H/F", "Est\u00e1gio em Projetos", "Becario Calidad"):
            self.assertEqual(self.emp(t), "internship", t)

    def test_apprenticeships(self):
        for t in ("Duales Studium | Getr\u00e4nketechnologie ab 01.08.2027", "Alternant tuyauteur F/H",
                  "Ausbildung zum Mechatroniker (m/w/d)", "Contrat d'apprentissage Gestionnaire paie"):
            self.assertEqual(self.emp(t), "apprenticeship", t)

    def test_contract_part_time_permanent(self):
        self.assertEqual(self.emp("CDD Technicien de maintenance"), "contract")
        self.assertEqual(self.emp("Mitarbeiter befristet auf 3 Jahre"), "contract")
        self.assertEqual(self.emp("Vendeur temps partiel"), "part_time")
        self.assertEqual(self.emp("Techniker (m/w/d) unbefristet"), "permanent")

    def test_english_stage_is_not_an_internship(self):
        for t in ("Stage Manager", "Stage 3 Cancer Nurse", "Stage II Rehab Aide", "Stage Lighting Technician"):
            self.assertEqual(self.emp(t), "full_time", t)


class TestEducationWordSenses(unittest.TestCase):
    """Stored `masters` rows were mostly the word "master" in another sense, or a preference
    (#183). Real fragments from live postings."""

    def edu(self, text):
        from hierarchical_tagger import tag_job_hierarchical
        return tag_job_hierarchical("Analyst", description=text)["education_req"]

    def test_master_as_a_job_or_a_boast_is_not_a_degree(self):
        for text in ("Master of Ceremonies for client events", "You will be master of your craft",
                     "Unique mastery and recognized authority on the subject", "Master in charge of the shift",
                     "Maintain master data and the master schedule"):
            self.assertEqual(self.edu(text), "unspecified", text)

    def test_stated_degrees_still_count(self):
        self.assertEqual(self.edu("Master of Science in Engineering or related field"), "masters")
        self.assertEqual(self.edu("Requires a Master's degree"), "masters")
        self.assertEqual(self.edu("MBA required"), "masters")
        self.assertEqual(self.edu("Bachelor's degree or equivalent experience, master's preferred"), "bachelors")

    def test_a_preference_is_not_a_requirement(self):
        for text in ("Master's degree preferred", "Preferably a Master's degree in finance",
                     "A PhD is a plus", "Bachelor's degree is preferred"):
            self.assertEqual(self.edu(text), "unspecified", text)
        self.assertEqual(self.edu("PhD in physics is a plus. Bachelor's degree required"), "bachelors")


class TestAssistantToIsNotTheBossRank(unittest.TestCase):
    def level(self, title):
        from hierarchical_tagger import tag_job_hierarchical
        return tag_job_hierarchical(title)["exp_level"]

    def test_assistant_to_a_senior_post_is_not_senior(self):
        for t in ("Executive Assistant to General Manager", "Assistant to the Engineering Manager",
                  "Secretary to the General Manager", "Personal Assistant to Director"):
            self.assertNotIn(self.level(t), ("senior", "lead_exec"), t)

    def test_real_senior_titles_stay(self):
        self.assertEqual(self.level("General Manager | Novotel Melbourne"), "senior")
        self.assertEqual(self.level("Senior Executive Assistant"), "senior")


class TestDomainClaimsFinanceMarketingHardware(unittest.TestCase):
    def test_description_only_claims_in_a_contradicting_category_move(self):
        from hierarchical_tagger import reconcile_domain as rd
        self.assertEqual(rd("finance", "Cook", "hospitality/fnb/cooks"), "operations")
        self.assertEqual(rd("marketing", "Global Engineering Specialist", "engineering"), "business")

    def test_title_backed_or_home_category_claims_stay(self):
        from hierarchical_tagger import reconcile_domain as rd
        self.assertEqual(rd("finance", "Senior Accountant", "finance/accounting/accountants"), "finance")
        self.assertEqual(rd("finance", "Plant Controller", "operations/manufacturing/production_planning"), "finance")
        self.assertEqual(rd("marketing", "Brand Manager", "business/marketing/brand_mktg"), "marketing")
        self.assertEqual(rd("hardware_engineering", "Mechanical Design Engineer", "engineering/core_eng/mechanical"),
                         "hardware_engineering")

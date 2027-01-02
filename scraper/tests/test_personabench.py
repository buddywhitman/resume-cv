"""PersonaBench: grid, oracle and metrics (no database)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from personabench import grid as G, metrics as M, oracle as O  # noqa: E402

STUDENT = {"stage": "in_college", "education_status": "pursuing", "exp": [0, 1], "education": "bachelors",
           "categories": ["engineering/software"], "cities": ["bengaluru"], "location_countries": ["in"],
           "work_auth": {"in": ["citizen"]}, "field_of_study": "cs"}
MID = {"stage": "professional", "education_status": "completed", "exp": [4, 8], "education": "masters",
       "categories": ["data_ai/data"], "location_countries": ["us"], "work_auth": {"us": ["citizen"]},
       "field_of_study": "statistics"}


def row(**kw):
    base = dict(id=1, title="Software Engineer Intern", role_type="internship", yoe_min=0,
                education_req="bachelors", inferred_signals=[], category_path="engineering/software",
                location_scopes=["india"], location_scope="india", location="Bengaluru, India",
                visa_supported=None, visa_likelihood=None, hires_globally=None, work_arrangement="on_site")
    base.update(kw)
    return base


class TestGrid(unittest.TestCase):
    def test_size_and_shape(self):
        g = G.build()
        self.assertEqual(len(g), 16 * 6 * 3)
        for spec in g.values():
            p = spec["profile"]
            for k in ("categories", "exp", "education", "work_auth", "location_countries", "field_of_study"):
                self.assertIn(k, p)

    def test_abroad_variant_needs_sponsorship(self):
        p = G.build()["engineering:mid:abroad"]["profile"]
        self.assertTrue(any("need_sponsorship" in v for v in p["work_auth"].values()))


class TestOracle(unittest.TestCase):
    def test_student_and_intern(self):
        self.assertEqual(O.judge(row(), STUDENT)[0], "eligible")
        self.assertEqual(O.judge(row(title="Senior Software Engineer", role_type="senior", yoe_min=5),
                                 STUDENT)[0], "ineligible")

    def test_guessed_level_never_excludes(self):
        r = row(title="Software Engineer", role_type="mid", yoe_min=2, inferred_signals=["seniority", "experience"])
        self.assertEqual(O.judge(r, STUDENT)[0], "eligible")

    def test_stated_years_above_range(self):
        r = row(title="Data Analyst", role_type="mid", yoe_min=10, category_path="data_ai/data",
                location_scopes=["us"], location_scope="us")
        self.assertEqual(O.judge(r, MID)[0], "ineligible")
        self.assertEqual(O.judge(dict(r, yoe_min=9), MID)[0], "eligible")  # one year of stretch

    def test_internship_for_professional(self):
        self.assertEqual(O.judge(row(location_scopes=["us"], location_scope="us"), MID)[0], "ineligible")

    def test_education_and_inferred_education(self):
        r = row(education_req="phd", title="Research Intern")
        self.assertEqual(O.judge(r, STUDENT)[0], "ineligible")
        self.assertEqual(O.judge(dict(r, inferred_signals=["education"]), STUDENT)[0], "eligible")

    def test_work_authorisation(self):
        r = row(location_scopes=["us"], location_scope="us", location="New York")
        self.assertEqual(O.judge(r, STUDENT)[0], "ineligible")
        self.assertEqual(O.judge(dict(r, hires_globally=True), STUDENT)[0], "eligible")
        abroad = dict(STUDENT, work_auth={"in": ["citizen"], "us": ["need_sponsorship"]})
        self.assertEqual(O.judge(dict(r, visa_likelihood=0.6), abroad)[0], "eligible")
        self.assertEqual(O.judge(dict(r, visa_supported=False, visa_likelihood=0.6), abroad)[0], "ineligible")

    def test_strict_field_gate(self):
        r = row(title="Staff Nurse", role_type="junior", category_path="healthcare/nursing", education_req="bachelors")
        self.assertEqual(O.judge(r, dict(STUDENT, categories=["healthcare"]))[0], "eligible")  # their own pick
        self.assertEqual(O.judge(r, STUDENT)[0], "ineligible")

    def test_grade(self):
        self.assertEqual(O.grade(row(), STUDENT), 2)
        self.assertEqual(O.grade(row(location_scopes=["us"], location="NYC"), STUDENT), 1)
        self.assertEqual(O.grade(row(category_path="hospitality/fnb"), STUDENT), 0)


class TestMetrics(unittest.TestCase):
    def test_leak_recall(self):
        self.assertAlmostEqual(M.leak_at_k([1, 2, 3, 4], {2}, 4), 0.25)
        self.assertAlmostEqual(M.eligible_recall([1, 2], {1, 2, 3, 4}), 0.5)
        self.assertEqual(M.eligible_recall([], set()), 1.0)

    def test_ndcg_and_inversions(self):
        g = {1: 2, 2: 1, 3: 0}
        self.assertAlmostEqual(M.ndcg_at_k([1, 2, 3], g, 3), 1.0)
        self.assertLess(M.ndcg_at_k([3, 2, 1], g, 3), 1.0)
        self.assertEqual(M.inversions_per_100([1, 2, 3], g), 0.0)
        self.assertEqual(M.inversions_per_100([3, 2, 1], g), 100.0)
        # A feed that omits the best row is penalised against the pool.
        self.assertLess(M.ndcg_at_k([2, 3], g, 2, pool=[1, 2, 3]), 1.0)

    def test_ece(self):
        self.assertAlmostEqual(M.ece([0.9, 0.9], [True, True]), 0.1, places=6)
        self.assertEqual(M.ece([], []), 0.0)

    def test_passes(self):
        good = {"leak@50": 0.0, "recall": 0.99, "ndcg@20": 0.9, "inversions": 1.0}
        self.assertTrue(all(M.passes(good).values()))



class TestGradeG2(unittest.TestCase):
    """RUBRIC.md r1: 2 = picked field, named place, their level; 1 = one of the three a step off."""
    def test_picked_field_place_level(self):
        self.assertEqual(O.grade(row(), STUDENT), 2)

    def test_one_step_off_each_way(self):
        self.assertEqual(O.grade(row(location_scopes=["us"], location_scope="us", location="Austin, US"), STUDENT), 1)
        self.assertEqual(O.grade(row(category_path="data_ai/data"), STUDENT), 1)          # neighbouring root
        self.assertEqual(O.grade(row(role_type="junior"), dict(STUDENT, employment_types=["internship"],
                                                               grad_year=2099)), 1)    # one rung up

    def test_new_grad_and_junior_are_one_rung(self):
        early = dict(MID, exp=[1, 3], categories=["data_ai/data"])
        r = row(category_path="data_ai/data", location_scopes=["us"], location_scope="us", location="Austin, US")
        self.assertEqual(O.level_distance(dict(r, role_type="new_grad"), early), 0)
        self.assertEqual(O.level_distance(dict(r, role_type="senior"), early), 1)
        self.assertEqual(O.level_distance(dict(r, role_type="lead_exec"), early), 2)

    def test_two_steps_off_is_zero(self):
        self.assertEqual(O.grade(row(category_path="data_ai/data", location_scopes=["us"], location_scope="us",
                                     location="Austin, US"), STUDENT), 0)
        self.assertEqual(O.grade(row(category_path="healthcare/nursing"), STUDENT), 0)    # unrelated field
        self.assertEqual(O.grade(row(role_type="senior"), STUDENT), 0)                   # far level

    def test_guessed_level_reads_the_title(self):
        guess = dict(role_type="mid", inferred_signals=["seniority"], title="Product Analyst")
        self.assertEqual(O.grade(row(**guess), STUDENT), 1)                        # no entry word
        self.assertEqual(O.grade(row(**dict(guess, title="Graduate Product Analyst")), STUDENT), 2)
        mid = row(category_path="data_ai/data", location_scopes=["us"], location_scope="us", **guess)
        self.assertEqual(O.grade(mid, MID), 2)                                     # any title suits 4-8 years

    def test_g1_kept_for_old_reports(self):
        self.assertEqual(O.grade(row(role_type="senior"), STUDENT, "g1"), 2)
        self.assertEqual(O.grade(row(category_path="data_ai/data"), STUDENT, "g1"), 0)


class TestRecallCountsCopies(unittest.TestCase):
    def test_a_copy_of_a_shown_row_is_not_missed(self):
        from personabench import run as R
        rows = {1: row(id=1), 2: row(id=2), 3: row(id=3)}
        m = R.evaluate("p", STUDENT, [1], rows, [1, 2, 3], {}, "g2", copies={1: 7, 2: 7})
        self.assertAlmostEqual(m["recall"], 2 / 3)
        self.assertEqual([x["job_id"] for x in m["missed"]], [3])


class TestNoAuthorisedHome(unittest.TestCase):
    def test_sponsorship_everywhere_is_still_judged(self):
        p = dict(MID, work_auth={"us": ["need_sponsorship"]})
        r = row(title="Data Analyst", role_type="mid", yoe_min=5, category_path="data_ai/data", location_scopes=["us"],
                location_scope="us", location="Austin, US")
        self.assertEqual(O.judge(dict(r, visa_likelihood=0.2), p)[0], "ineligible")
        self.assertEqual(O.judge(dict(r, visa_likelihood=0.8), p)[0], "eligible")
        self.assertEqual(O.judge(dict(r, visa_supported=True), p)[0], "eligible")


class TestDiagnostics(unittest.TestCase):
    def test_first_screen(self):
        from personabench import run as R
        import datetime
        d = (datetime.date.today() - datetime.timedelta(days=4)).isoformat()
        rows = {1: row(id=1, company="A", posted_at=d, tech_stack=["python"]), 2: row(id=2, company="A", posted_at=d),
                3: row(id=3, company="B", posted_at=None)}
        m = R.diagnostics(dict(STUDENT, skills=["python"]), [1, 2, 3], rows)
        self.assertEqual(m["age_days_median"], 4)
        self.assertAlmostEqual(m["skill_share@20"], 1 / 3)
        self.assertEqual(m["max_employer@20"], 2)


class TestRemoteRefusal(unittest.TestCase):
    """A remote role that refuses sponsorship is open where its employer hires, when known."""
    def test_employer_home_decides(self):
        base = row(location_scopes=["remote"], location_scope="remote", location="Remote", visa_supported=False,
                   title="Data Analyst", role_type="mid", yoe_min=5, category_path="data_ai/data", education_req="bachelors")
        us = dict(MID, work_auth={"us": ["citizen"]})
        self.assertEqual(O.judge(dict(base, employer_scopes=["us"]), us)[0], "eligible")
        self.assertEqual(O.judge(dict(base, employer_scopes=["uk"]), us)[0], "ineligible")
        self.assertEqual(O.judge(base, us)[0], "eligible")                       # not known: unchanged
        self.assertEqual(O.judge(dict(base, visa_supported=None, employer_scopes=["uk"]), us)[0], "eligible")

if __name__ == "__main__":
    unittest.main()


class TestSplitAndRotation(unittest.TestCase):
    def test_split_is_stable_and_about_a_fifth(self):
        ids = list(G.build())
        a = {i: G.split_of(i) for i in ids}
        self.assertEqual(a, {i: G.split_of(i) for i in ids})
        share = sum(1 for v in a.values() if v == "test") / len(a)
        self.assertTrue(0.10 < share < 0.30, share)

    def test_weekly_slice_is_600_packets_and_cycles_through_everyone(self):
        dev = sorted(i for i in G.build() if G.split_of(i) == "dev")
        weeks = -(-len(dev) // 15)
        seen = set()
        for w in range(weeks):
            sl = G.week_slice(dev, w, 15)
            self.assertEqual(len(sl), 15)
            seen.update(sl)
        self.assertEqual(seen, set(dev))
        self.assertNotEqual(G.week_slice(dev, 0), G.week_slice(dev, 1))


class TestLabelValidation(unittest.TestCase):
    def test_validate(self):
        from personabench import labels
        ok = {"persona": "p", "job_id": 1, "eligible": True, "grade": 2, "by": "llm:m@r1"}
        self.assertEqual(labels.validate(ok), [])
        self.assertTrue(labels.validate({**ok, "grade": 3}))
        self.assertTrue(labels.validate({**ok, "eligible": False, "grade": 1}))
        self.assertTrue(labels.validate({**ok, "by": "robot"}))
        self.assertTrue(labels.validate({"persona": "p"}))

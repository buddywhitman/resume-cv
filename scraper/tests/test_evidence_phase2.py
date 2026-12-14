import random
import unittest
from types import SimpleNamespace as NS

from evidence import calibration as C, epistemic as E
from personabench import active


class Epistemic(unittest.TestCase):
    def posting(self, **kw):
        base = dict(inferred_signals=[], work_arrangement="onsite", visa_supported=None, education_req="bachelors",
                    role_type="junior", location_scope="country", category_path="engineering/software", salary_min=None)
        base.update(kw)
        return NS(**base)

    def test_stated_everything(self):
        t = E.epistemic_types(self.posting(visa_supported=True, salary_min=10), {"basis": "title"})
        self.assertEqual(t["visa"], "stated")
        self.assertEqual(t["category"], "stated")
        self.assertEqual(t["salary"], "stated")
        self.assertEqual(t["work_arrangement"], "stated")

    def test_inferred_signals_are_deductions(self):
        t = E.epistemic_types(self.posting(inferred_signals=["work_arrangement", "visa", "education", "seniority"]),
                              {"basis": "description"})
        for k in ("work_arrangement", "visa", "education", "seniority", "category"):
            self.assertEqual(t[k], "deduced", k)

    def test_placeholders_are_unknown_never_stated(self):
        t = E.epistemic_types(self.posting(work_arrangement="unspecified", education_req="unspecified",
                                           location_scope="unspecified", category_path="",
                                           inferred_signals=["experience"]))
        for k in ("work_arrangement", "education", "location_scope", "category", "experience", "visa", "salary"):
            self.assertEqual(t[k], "unknown", k)


class Calibration(unittest.TestCase):
    def test_isotonic_is_monotone_and_fits_a_step(self):
        pairs = [(1, False)] * 8 + [(1, True)] * 2 + [(10, True)] * 9 + [(10, False)]
        cal = C.fit(pairs)
        self.assertEqual(cal.ys, sorted(cal.ys))
        self.assertAlmostEqual(cal.predict(1), 0.2, places=2)
        self.assertAlmostEqual(cal.predict(10), 0.9, places=2)

    def test_pav_pools_a_violation(self):
        cal = C.fit([(1, True), (2, False), (3, True), (4, False), (5, True)])
        self.assertEqual(cal.ys, sorted(cal.ys))

    def test_roundtrip_json(self):
        cal = C.fit([(1, False), (5, True)])
        again = C.Isotonic.from_json(cal.to_json())
        self.assertEqual(again.predict(5), cal.predict(5))

    def test_ece_zero_when_calibrated_and_large_when_not(self):
        calibrated = [(0.8, True)] * 8 + [(0.8, False)] * 2
        overconfident = [(0.95, True)] * 5 + [(0.95, False)] * 5
        self.assertAlmostEqual(C.ece(calibrated), 0.0, places=6)
        self.assertGreater(C.ece(overconfident), 0.4)
        self.assertEqual(C.ece([]), 0.0)


class ActiveSampling(unittest.TestCase):
    def rows(self, n=200):
        rng = random.Random(1)
        return [{"job_id": i, "evidence": {"category": {"margin": rng.random() * 30,
                 "top": [["%s/x" % rng.choice("abcd"), 5.0]]}}} for i in range(n)]

    def test_picks_the_uncertain_ones_plus_an_audit_slice(self):
        picked = active.choose(self.rows(), n=40, audit_share=0.1, seed=3)
        self.assertEqual(len(picked), 40)
        self.assertEqual(sum(1 for r in picked if r["reason"] == "audit"), 4)
        unc = [r for r in picked if r["reason"] == "uncertain"]
        import statistics
        self.assertLess(statistics.mean(r["evidence"]["category"]["margin"] for r in unc), 12)

    def test_spread_across_categories(self):
        unc = [r for r in active.choose(self.rows(), n=40, seed=3) if r["reason"] == "uncertain"]
        cats = {r["evidence"]["category"]["top"][0][0].split("/")[0] for r in unc}
        self.assertEqual(len(cats), 4)

    def test_no_duplicates_and_small_pools(self):
        picked = active.choose(self.rows(10), n=40, seed=1)
        ids = [r["job_id"] for r in picked]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(ids), 10)


if __name__ == "__main__":
    unittest.main()

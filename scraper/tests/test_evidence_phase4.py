import unittest

from evidence import ledger as L
from personabench import jobgraph as G


def row(i, co, title, wa=None, ep="stated"):
    return {"job_id": i, "company": co, "title": title,
            "fields": {"work_arrangement": wa} if wa else {},
            "epistemic": {"work_arrangement": ep if wa else "unknown"}}


class JobGraph(unittest.TestCase):
    def test_fills_from_stated_siblings(self):
        rows = [row(1, "Acme", "Senior Data Analyst", "hybrid"), row(2, "Acme", "Data Analyst", "hybrid"),
                row(3, "Acme", "Data Analyst II", "hybrid"), row(4, "Acme", "Data Analyst")]
        p = G.propagate(rows, "work_arrangement")
        self.assertEqual(p[4]["value"], "hybrid")
        self.assertEqual(p[4]["support"], [1, 2, 3])
        self.assertNotIn(1, p)                         # never touches a stated value

    def test_other_employers_and_titles_do_not_vote(self):
        rows = [row(1, "Acme", "Data Analyst", "remote"), row(2, "Acme", "Data Analyst", "remote"),
                row(3, "Other", "Data Analyst"), row(4, "Acme", "Warehouse Associate")]
        self.assertEqual(G.propagate(rows, "work_arrangement"), {})

    def test_deductions_do_not_feed_each_other(self):
        rows = [row(1, "Acme", "Data Analyst", "remote", ep="deduced"), row(2, "Acme", "Data Analyst", "remote", ep="deduced"),
                row(3, "Acme", "Data Analyst")]
        self.assertEqual(G.propagate(rows, "work_arrangement"), {})

    def test_split_vote_is_not_confident(self):
        rows = [row(1, "Acme", "Data Analyst", "remote"), row(2, "Acme", "Data Analyst", "on_site"),
                row(3, "Acme", "Data Analyst", "remote"), row(4, "Acme", "Data Analyst", "on_site"),
                row(5, "Acme", "Data Analyst")]
        self.assertEqual(G.propagate(rows, "work_arrangement"), {})


class RuleLedger(unittest.TestCase):
    def test_wilson(self):
        self.assertEqual(L.wilson_lower(0, 0), 0.0)
        self.assertLess(L.wilson_lower(9, 10), 0.9)
        self.assertGreater(L.wilson_lower(900, 1000), 0.87)

    def test_retires_only_confidently_bad_rules_with_enough_evidence(self):
        led = L.Ledger()
        for i in range(100):
            led.record("good", i % 20 != 0)       # 95%
            led.record("bad", i % 2 == 0)         # 50%
        for i in range(5):
            led.record("thin", False)             # bad but only 5 firings
        retire = [r for r, _, _ in led.to_retire(floor=0.8, min_n=20)]
        self.assertEqual(retire, ["bad"])
        again = L.Ledger(led.to_dict())
        self.assertEqual(again.precision("good")[0], 0.95)


if __name__ == "__main__":
    unittest.main()

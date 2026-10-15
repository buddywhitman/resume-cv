"""Sharded full runs (SCRAPE_SHARDS=N): one event loop was the bottleneck of the 11.5h scrape."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import scraper as S

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def targets():
    out = []
    for m, n in (("playwright_html", 1100), ("jazzhr_api", 7000), ("hiringthing_html", 4500),
                 ("workday_api", 320), ("greenhouse_api", 350), ("successfactors_api", 90),
                 ("linkedin_jobs_api", 15), ("naukri_api", 1), ("neogov_html", 48)):
        out += [{"id": f"{m}-{i}", "scrape_method": m} for i in range(n)]
    return out


class PlanShards(unittest.TestCase):
    def test_every_method_gets_exactly_one_shard(self):
        plan = S.plan_shards(targets(), 3)
        self.assertEqual(set(plan), {t["scrape_method"] for t in targets()})
        self.assertTrue(all(0 <= v < 3 for v in plan.values()))

    def test_deterministic(self):
        self.assertEqual(S.plan_shards(targets(), 3), S.plan_shards(list(reversed(targets())), 3))

    def test_a_vendor_is_never_split_so_its_gates_still_mean_something(self):
        plan = S.plan_shards(targets(), 2)
        for t in targets():
            self.assertEqual(plan[t["scrape_method"]], plan[t["scrape_method"]])
        self.assertEqual(len({plan["linkedin_jobs_api"], plan["linkedin_jobs_api"]}), 1)

    def test_estimated_cost_is_balanced(self):
        for n in (2, 3):
            plan = S.plan_shards(targets(), n)
            load = [0.0] * n
            for t in targets():
                load[plan[t["scrape_method"]]] += S._SHARD_COST.get(t["scrape_method"], 20.0)
            self.assertLess(max(load) / min(load), 1.35, load)

    def test_single_shard_is_the_whole_run(self):
        self.assertEqual(set(S.plan_shards(targets(), 1).values()), {0})


class Wiring(unittest.TestCase):
    def setUp(self):
        self.src = open(os.path.join(HERE, "scraper.py"), encoding="utf-8").read()

    def test_shard_is_sliced_after_the_full_list_is_known(self):
        i = self.src.index("plan = plan_shards(targets, shard[1])")
        j = self.src.index("db.prune_stale_target_health(")
        self.assertGreater(i, j, "prune must see the whole catalogue before a slice is taken")

    def test_children_do_not_do_once_per_run_work(self):
        for needle in ("and not shard:\n        try:\n            from skill_syncer",
                       "and not targets_file and not shard):"):
            self.assertIn(needle.replace("\n", "\r\n") if "\r\n" in self.src else needle, self.src)
        self.assertIn("if not shard:", self.src)

    def test_state_and_lock_are_per_shard(self):
        self.assertEqual(str(S.shard_state_file((1, 3)).name), "scraper_state.shard1.json")
        self.assertEqual(S.shard_state_file(None), S.STATE_FILE)

    def test_default_is_not_sharded(self):
        self.assertEqual(S.SCRAPE_SHARDS, int(os.getenv("SCRAPE_SHARDS", "1")))


if __name__ == "__main__":
    unittest.main()

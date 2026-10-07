"""The feed is never empty: relaxation order, work-mode labels, broadened role types."""
import unittest

import dashboard
import feed_relax as fr


class Relax(unittest.TestCase):
    def test_work_mode_labels_become_ids_and_junk_is_dropped(self):
        self.assertEqual(fr.normalize_work_modes(["In office", "Remote", "hybrid", "nonsense"]),
                         ["office", "remote"])
        self.assertEqual(fr.normalize_work_modes(None), [])

    def test_steps_loosen_cumulatively_and_never_mutate_input(self):
        args = {"categories": ["data_ai/ai_ml/nlp"], "cities": ["bengaluru"], "role_types": ["internship"],
                "work_modes": ["on_site"], "employment_kinds": ["full_time"], "user_prefs_str": "x"}
        prefs = {"categories": [], "cities": ["bengaluru"], "modes": ["In office"]}
        out = list(fr.steps(args, prefs))
        labels = [o[0] for o in out]
        self.assertEqual(labels[0], "role types (trainee, entry-level full time)")
        self.assertEqual(labels[-1], "everything else (newest live roles)")
        self.assertEqual(out[1][1]["categories"], ["data_ai/ai_ml"])
        self.assertEqual(out[2][1]["categories"], ["data_ai"])
        city_step = labels.index("city")
        self.assertEqual(out[city_step][1]["cities"], [])
        self.assertEqual(out[-1][2], {})
        self.assertEqual(args["cities"], ["bengaluru"])  # input untouched
        self.assertEqual(prefs["cities"], ["bengaluru"])

    def test_saved_categories_widen_when_no_explicit_chip(self):
        out = list(fr.steps({}, {"categories": ["healthcare/physician/neuro"]}))
        self.assertEqual(out[1][2]["categories"], ["healthcare/physician"])

    def test_category_widens_to_related_fields_before_it_is_dropped(self):
        labels_cats = [(l, a.get("categories")) for l, a, _p in
                       fr.steps({"categories": ["data_ai/ai_ml/nlp"]}, {})]
        labels = [l for l, _ in labels_cats]
        related = dict(labels_cats)["related fields"]
        self.assertEqual(related[0], "data_ai")
        self.assertIn("engineering", related)
        self.assertLess(labels.index("category (top level)"), labels.index("related fields"))
        self.assertLess(labels.index("related fields"), labels.index("category"))

    def test_broad_role_types_add_trainee_and_entry_level_full_time(self):
        exact = dashboard.role_type_condition(["internship"])
        broad = dashboard.role_type_condition(["internship", "new_grad"], broad=True)
        self.assertNotIn("trainee", exact)
        self.assertIn("'trainee'", broad)
        self.assertIn("COALESCE(yoe_min, 0) <= 1", broad)
        self.assertIn("'full_time'", broad)


class GenerousChips(unittest.TestCase):
    """A chip may only remove what the posting contradicts, and chips in one group are OR-ed."""

    def test_internship_and_full_time_are_either_not_both(self):
        sql, params = dashboard.kind_condition(["internship"], ["full_time"])
        self.assertTrue(sql.startswith("(") and " OR " in sql, sql)
        self.assertEqual(params[0], ["internship"])
        self.assertEqual(sql.count("%s"), len(params))

    def test_full_time_keeps_permanent_contract_and_unstated(self):
        sql, params = dashboard.employment_condition(["full_time"])
        self.assertIn("<> ALL(%s)", sql)
        self.assertIn("<> 'internship'", sql)
        for kept in ("permanent", "contract", "fellowship", "full_time"):
            self.assertNotIn(kept, params[0])
        for gone in ("part_time", "volunteer", "freelance"):
            self.assertIn(gone, params[0])

    def test_part_time_stays_exact(self):
        sql, params = dashboard.employment_condition(["part_time"])
        self.assertIn("= ANY(%s)", sql)
        self.assertIn("part-time", params[0])
        self.assertEqual(dashboard.employment_condition([]), ("", []))

    def test_company_chip_drops_only_the_opposite_kind(self):
        self.assertEqual(dashboard.org_type_condition(["mnc"])[1], ["startup"])
        self.assertEqual(dashboard.org_type_condition(["startup"])[1], ["mnc"])
        self.assertEqual(dashboard.org_type_condition(["startup", "mnc"]), ("", []))
        self.assertEqual(dashboard.org_type_condition([]), ("", []))

    def test_work_mode_is_remote_or_office(self):
        remote = dashboard.work_mode_condition(["Remote"])
        office = dashboard.work_mode_condition(["In office"])
        self.assertIn("= 'remote'", remote)
        self.assertTrue(office.startswith("NOT "), office)
        self.assertEqual(dashboard.work_mode_condition(["hybrid"]), office)
        self.assertEqual(dashboard.work_mode_condition(["remote", "on_site"]), "")


class FamiliesAndRanking(unittest.TestCase):
    def test_a_leaf_widens_to_its_family_and_keeps_itself(self):
        import taxonomy
        self.assertEqual(taxonomy.widen_leaves(["data_ai/ai_ml/nlp"]),
                         ["data_ai/ai_ml", "data_ai/ai_ml/nlp"])
        self.assertEqual(taxonomy.widen_leaves(["data_ai/ai_ml"]), ["data_ai/ai_ml"])
        self.assertEqual(taxonomy.widen_leaves(["engineering"]), ["engineering"])

    def test_the_exact_subfield_outranks_its_family(self):
        import taxonomy
        picks = ["data_ai/ai_ml", "data_ai/ai_ml/nlp"]
        self.assertEqual(taxonomy.category_affinity("data_ai/ai_ml/nlp", picks), 1.0)
        self.assertEqual(taxonomy.category_affinity("data_ai/ai_ml/cv", picks), 0.7)
        self.assertEqual(taxonomy.category_affinity("data_ai/ai_ml/cv", ["data_ai/ai_ml"]), 1.0)

    def test_exact_matches_rank_above_loosened_ones(self):
        """build_feed_relaxed tags each row with the first step that admitted it."""
        calls = []

        def fake(cur, **kw):
            calls.append(kw)
            rows = dashboard.ScoredJobs()
            n = 1 if len(calls) == 1 else 30
            rows.extend({"id": i, "match": 50} for i in range(n))
            return rows

        real = dashboard.build_scored_jobs
        dashboard.build_scored_jobs = fake
        try:
            out = dashboard.build_feed_relaxed(None, {"user_prefs_str": "{}", "categories": ["data_ai/ai_ml/nlp"]})
        finally:
            dashboard.build_scored_jobs = real
        self.assertEqual(len(out), 30)
        self.assertEqual([j["tier"] for j in out if j["id"] == 0], [0])
        self.assertTrue(all(j["tier"] >= 1 for j in out if j["id"] != 0))
        # Every step is ranked against what was asked for, not the loosened filters.
        self.assertTrue(all('"data_ai/ai_ml/nlp"' in c["score_prefs_str"] for c in calls))


if __name__ == "__main__":
    unittest.main()

"""The feed is never empty: relaxation order, work-mode labels, broadened role types."""
import unittest

import dashboard
import feed_relax as fr


class Relax(unittest.TestCase):
    def test_work_mode_labels_become_ids_and_junk_is_dropped(self):
        self.assertEqual(fr.normalize_work_modes(["In office", "Remote", "hybrid", "nonsense"]),
                         ["on_site", "remote", "hybrid"])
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

    def test_broad_role_types_add_trainee_and_entry_level_full_time(self):
        exact = dashboard.role_type_condition(["internship"])
        broad = dashboard.role_type_condition(["internship", "new_grad"], broad=True)
        self.assertNotIn("trainee", exact)
        self.assertIn("'trainee'", broad)
        self.assertIn("COALESCE(yoe_min, 0) <= 1", broad)
        self.assertIn("'full_time'", broad)


if __name__ == "__main__":
    unittest.main()

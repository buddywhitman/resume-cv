"""Skills coverage across every top-level category, and the map that opens the right one.

Before this, `SKILL_GROUPS` was 13 areas / 167 skills, all of them white-collar and
software-leaning — a tester's complaint ("no skills related to mechanical engineering")
was one symptom of a bigger gap: HR, teaching, government, every blue-collar trade and
half of media had nowhere to live in it at all. `SKILL_AREAS` replaces it with a
two-level tree meant to be walked as a cascade rather than scrolled as a chip wall.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import taxonomy


class TestCoverage(unittest.TestCase):
    def setUp(self):
        self.areas = taxonomy.SKILL_AREAS
        self.by_key = {k: (label, items) for k, label, items in self.areas}

    def test_every_top_level_category_has_a_reachable_skill_area(self):
        """Every one of the 15 top-level categories in the real tree must resolve to
        some skill area — the whole point of this taxonomy existing."""
        tree = taxonomy.ui_tree()
        tops = [n["path"] for n in tree]
        self.assertEqual(len(tops), 15, "the real category tree's shape changed; "
                          "re-check SKILL_AREA_FOR_CATEGORY against it")
        for top in tops:
            hit = (top in taxonomy.SKILL_AREA_FOR_CATEGORY or
                   any(k.startswith(top + "/") for k in taxonomy.SKILL_AREA_FOR_CATEGORY))
            self.assertTrue(hit, f"no skill area reachable for top-level category '{top}'")

    def test_areas_that_used_to_be_entirely_missing_now_exist(self):
        """The concrete gap from the tester round: HR, teaching, government, every
        trade, and hospitality had zero representation in the old 13-area list."""
        must_exist = ("hr_people", "education_training", "public_policy",
                      "trades_electrical_mech", "trades_construction",
                      "driving_logistics_trade", "hospitality_travel", "gaming_sports",
                      "cybersecurity", "customer_ops")
        for key in must_exist:
            self.assertIn(key, self.by_key, f"'{key}' area is missing")
            self.assertGreaterEqual(len(self.by_key[key][1]), 8,
                                    f"'{key}' has too few skills to be useful")

    def test_no_duplicate_area_keys(self):
        keys = [k for k, _, _ in self.areas]
        self.assertEqual(len(keys), len(set(keys)))

    def test_every_area_has_a_real_label_and_a_nonempty_skill_list(self):
        for key, label, items in self.areas:
            self.assertTrue(label.strip(), key)
            self.assertGreater(len(items), 0, key)
            self.assertEqual(len(items), len(set(items)), f"{key} has an internal duplicate")

    def test_total_size_is_a_real_increase_not_a_relabel(self):
        total = sum(len(items) for _, _, items in self.areas)
        self.assertGreaterEqual(len(self.areas), 20)
        self.assertGreaterEqual(total, 300)


class TestCategoryToAreaMapping(unittest.TestCase):
    """The longest-prefix-first matching rule, mirrored on the client
    (skillAreaForCategories in dashboard_template.html) — pin the server side of it here
    so the two cannot silently drift into disagreement.
    """

    def match(self, path):
        keys = sorted(taxonomy.SKILL_AREA_FOR_CATEGORY, key=len, reverse=True)
        for k in keys:
            if path == k or path.startswith(k + "/"):
                return taxonomy.SKILL_AREA_FOR_CATEGORY[k]
        return None

    def test_specific_child_beats_generic_parent(self):
        self.assertEqual(self.match("engineering/core_eng/mechanical"), "mechanical")
        self.assertEqual(self.match("engineering/core_eng/civil"), "civil")
        # A sibling under the same parent with no specific entry falls back to the parent.
        self.assertEqual(self.match("engineering/core_eng/chemical"), "mechanical")

    def test_bare_top_level_still_resolves(self):
        self.assertEqual(self.match("healthcare"), "healthcare")
        self.assertEqual(self.match("legal"), "law")
        self.assertEqual(self.match("people"), "hr_people")
        self.assertEqual(self.match("trades"), "trades_electrical_mech")

    def test_every_mapped_area_key_actually_exists(self):
        valid = {k for k, _, _ in taxonomy.SKILL_AREAS}
        for cat, area in taxonomy.SKILL_AREA_FOR_CATEGORY.items():
            self.assertIn(area, valid, f"'{cat}' points at nonexistent area '{area}'")

    def test_unknown_category_resolves_to_nothing(self):
        """No match is the honest answer for something outside the mapped set, not a
        guess — the client leaves the cascade fully collapsed rather than defaulting."""
        self.assertIsNone(self.match("not/a/real/category"))


if __name__ == "__main__":
    unittest.main()

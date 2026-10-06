"""'I'm feeling lucky' selection: outside the user's fields, least similar first, no uncategorised roles."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import lucky  # noqa: E402


class InMyFields(unittest.TestCase):
    def test_same_category_or_beneath_counts_as_inside(self):
        self.assertTrue(lucky.in_my_fields("engineering/core_eng/mechanical", ["engineering/core_eng"]))
        self.assertTrue(lucky.in_my_fields("engineering/core_eng", ["engineering/core_eng"]))

    def test_a_sibling_or_parent_is_not_the_same_field(self):
        self.assertFalse(lucky.in_my_fields("engineering/hardware", ["engineering/core_eng"]))
        # A broad parent category overlaps the user's narrower field, so it counts as inside.
        self.assertTrue(lucky.in_my_fields("engineering", ["engineering/core_eng/mechanical"]))

    def test_prefix_without_a_slash_is_not_a_match(self):
        self.assertFalse(lucky.in_my_fields("engineering/core_engineering", ["engineering/core_eng"]))


class Pick(unittest.TestCase):
    JOBS = [
        {"title": "Mech", "category_path": "engineering/core_eng/mechanical", "match": 99, "checked_mins": 5},
        {"title": "Legal", "category_path": "legal/litigation", "match": 12, "checked_mins": 9},
        {"title": "Hospitality", "category_path": "hospitality/hotels", "match": 30, "checked_mins": 2},
        {"title": "Unknown", "category_path": "", "match": 1, "checked_mins": 1},
    ]

    def test_excludes_own_fields_and_uncategorised_roles(self):
        out = lucky.pick(self.JOBS, ["engineering/core_eng"])
        self.assertEqual([j["title"] for j in out], ["Legal", "Hospitality"])

    def test_least_similar_first(self):
        out = lucky.pick(self.JOBS, [])
        self.assertEqual(out[0]["title"], "Legal")

    def test_capped_at_fifteen(self):
        many = [{"title": str(i), "category_path": f"x/{i}", "match": i, "checked_mins": 0} for i in range(40)]
        self.assertEqual(len(lucky.pick(many, [])), 15)

    def test_no_fields_chosen_still_returns_something(self):
        self.assertEqual(len(lucky.pick(self.JOBS, [])), 3)


if __name__ == "__main__":
    unittest.main()

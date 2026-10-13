"""source_exclusion_conditions() backs the Source filter chips (Direct / LinkedIn /
Unstop / Other job boards) - the one filter axis in this codebase that's inverted from
every sibling group: everything shows by default, and a deselected chip EXCLUDES that
bucket rather than an empty selection meaning "show all". See the comment on its call
site in build_scored_jobs() for why.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import dashboard  # noqa: E402


class TestSourceExclusionConditions(unittest.TestCase):
    def test_nothing_excluded_adds_no_conditions(self):
        conditions, params = dashboard.source_exclusion_conditions([])
        self.assertEqual(conditions, [])
        self.assertEqual(params, [])

    def test_excluding_direct_requires_aggregator_rows_only(self):
        conditions, params = dashboard.source_exclusion_conditions(["direct"])
        self.assertIn("is_aggregator IS TRUE", conditions)

    def test_excluding_a_named_platform_targets_its_pattern_only(self):
        conditions, params = dashboard.source_exclusion_conditions(["linkedin"])
        self.assertEqual(len(conditions), 1)
        self.assertIn("linkedin.com", params[0])
        self.assertNotIn("unstop", " ".join(params))

    def test_excluding_other_excludes_every_named_platforms_pattern_too(self):
        """The "other" bucket is defined as NOT any named platform - the exclusion has
        to use the exact same patterns _build_source_options() counts it with, or a
        platform added to SOURCE_PLATFORMS silently drifts out of sync between what's
        counted as "other" and what's excluded as "other"."""
        conditions, params = dashboard.source_exclusion_conditions(["other"])
        for slug, _, pat in dashboard.SOURCE_PLATFORMS:
            self.assertIn(pat, params)

    def test_excluding_every_bucket_is_self_consistent_not_contradictory(self):
        """Deselecting every chip (direct + every named platform + other) should be a
        satisfiable "show nothing" query, not silently drop one of the exclusions."""
        all_slugs = ["direct", "other"] + [s for s, _, _ in dashboard.SOURCE_PLATFORMS]
        conditions, params = dashboard.source_exclusion_conditions(all_slugs)
        self.assertIn("is_aggregator IS TRUE", conditions)
        self.assertEqual(len(conditions), 2 + len(dashboard.SOURCE_PLATFORMS))


if __name__ == "__main__":
    unittest.main(verbosity=2)

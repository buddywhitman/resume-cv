"""The release-notes tool: SemVer from commit subjects, a features-first body, and the changelog files."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "scripts", "release"))
import release_notes as r  # noqa: E402


class Bump(unittest.TestCase):
    def test_a_feature_is_a_patch(self):
        self.assertEqual(r.bump("1.4.2", ["fix: a (#1)", "feat(map): b (#2)"]), "1.4.3")
        self.assertEqual(r.bump("1.8.0", ["feat: a"]), "1.8.1")

    def test_only_fixes_is_a_patch(self):
        self.assertEqual(r.bump("1.4.2", ["fix: a", "docs: b", "chore: c"]), "1.4.3")

    def test_breaking_is_a_patch_unless_the_owner_approved_a_major(self):
        self.assertEqual(r.bump("1.4.2", ["feat!: drop v0 api", "fix: a"]), "1.4.3")
        self.assertEqual(r.bump("1.4.2", ["fix: a\n\nBREAKING CHANGE: x"]), "1.4.3")
        self.assertEqual(r.bump("1.4.2", ["feat!: drop v0 api"], allow_major=True), "2.0.0")
        self.assertEqual(r.bump("1.4.2", ["feat: a"], allow_major=True), "1.4.3")   # approval needs a breaking change

    def test_a_minor_only_with_the_owner_approval(self):
        self.assertEqual(r.bump("1.4.2", ["feat: a"], allow_minor=True), "1.5.0")

    def test_unconventional_titles_never_count_as_features(self):
        self.assertEqual(r.bump("1.4.2", ["Map: real office pins"]), "1.4.3")


class Draft(unittest.TestCase):
    def test_features_come_before_bug_fixes_and_internal_last(self):
        body = r.draft("1.0.0", ["fix(map): count offices once (#5)", "feat(map): office pins (#4)",
                                 "ci: faster prod (#6)", "Tidy copy (#7)"], "2026-12-10")
        self.assertTrue(body.startswith("# Employed v1.0.1 — Map: office pins"))
        self.assertLess(body.index("## Features"), body.index("## Bug fixes"))
        self.assertLess(body.index("## Bug fixes"), body.index("## Improvements"))
        self.assertLess(body.index("## Improvements"), body.index("## Under the hood"))
        self.assertNotIn("(#", body)

    def test_the_draft_parses_back(self):
        e = r.parse_body(r.draft("1.0.0", ["feat: a", "fix: b"], "2026-12-10"))
        self.assertEqual((e["version"], len(e["features"]), len(e["fixes"])), ("1.0.1", 1, 1))


class Body(unittest.TestCase):
    BODY = """# Employed v1.2.0 — Offices on the map

Roles now show at the building they belong to.

## Features

- **Office pins** — every office of a company is a pin.
  Roles tied to one building stay there.
- Near me asks first

## Bug fixes

- **Doubled counts**: same-named buildings are separate pins.

## Under the hood

- faster CI
"""

    def test_parse(self):
        e = r.parse_body(self.BODY, "2026-12-10")
        self.assertEqual(e["title"], "Offices on the map")
        self.assertEqual(e["summary"], "Roles now show at the building they belong to.")
        self.assertEqual(e["features"][0], {"t": "Office pins", "d": "every office of a company is a pin. Roles tied to one building stay there."})
        self.assertEqual(e["features"][1], {"t": "Near me asks first", "d": ""})
        self.assertEqual(e["fixes"][0]["t"], "Doubled counts")
        self.assertEqual(e["internal"][0]["t"], "faster CI")

    def test_a_body_without_a_version_heading_is_refused(self):
        with self.assertRaises(ValueError):
            r.parse_body("## Features\n- a")

    def test_an_empty_release_is_refused(self):
        with self.assertRaises(ValueError):
            r.parse_body("# Employed v1.0.1 — Nothing\n\nNo changes.")

    def test_apply_prepends_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as d:
            j, m = os.path.join(d, "c.json"), os.path.join(d, "CHANGELOG.md")
            r.apply("# Employed v1.0.0 — First\n\nStart.\n\n## Features\n- **a**", j, m, "2026-12-01")
            r.apply(self.BODY, j, m, "2026-12-10")
            r.apply(self.BODY, j, m, "2026-12-10")
            data = json.load(open(j))
            self.assertEqual([x["version"] for x in data["releases"]], ["1.2.0", "1.0.0"])
            self.assertIn("## [1.2.0] - 2026-12-10", open(m).read())
            with self.assertRaises(ValueError):
                r.apply("# Employed v1.1.0 — Older\n\n## Features\n- **x**", j, m)


if __name__ == "__main__":
    unittest.main()

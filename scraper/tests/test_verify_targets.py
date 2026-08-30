"""The URL transform and the bucket names that decide whether a target is deleted.

`verify_targets` is the only thing that removes entries from targets.json, so the two
pieces of logic that feed that decision are worth pinning:

  * `cxs_url_from_human` — the Workday human-URL -> API-URL mapping. It is exact, which
    is what makes acting on its result a repair rather than a guess. If it starts
    producing a wrong-but-plausible URL, a live board reads as `gone` and is removed.
  * the bucket split — `gone` (removable), `mismethod` (reclassified, never removed) and
    `error` (nothing happens). These were wrong once already: a Workday board whose site
    no longer exists was reported as `error`, so it stayed configured, kept reporting
    clean runs and produced nothing, which is exactly the silent zero this tool exists
    to find.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import verify_targets as vt


class TestWorkdayUrlTransform(unittest.TestCase):
    def test_maps_human_url_to_cxs(self):
        self.assertEqual(
            vt.cxs_url_from_human("https://adobe.wd5.myworkdayjobs.com/external_experience"),
            "https://adobe.wd5.myworkdayjobs.com/wday/cxs/adobe/external_experience/jobs")

    def test_locale_prefix_is_not_the_site_name(self):
        # en-US is a locale segment, not the board. Reading it as the site produces a
        # URL that 404s, which would have this target deleted as "gone".
        self.assertEqual(
            vt.cxs_url_from_human("https://nvidia.wd5.myworkdayjobs.com/en-US/NVIDIAExternalCareerSite"),
            "https://nvidia.wd5.myworkdayjobs.com/wday/cxs/nvidia/NVIDIAExternalCareerSite/jobs")

    def test_trailing_slash(self):
        self.assertEqual(
            vt.cxs_url_from_human("https://x.wd1.myworkdayjobs.com/External/"),
            "https://x.wd1.myworkdayjobs.com/wday/cxs/x/External/jobs")

    def test_rejects_non_workday(self):
        for url in ("https://careers.cisco.com/jobs",
                    "https://boards.greenhouse.io/stripe",
                    "", None):
            self.assertIsNone(vt.cxs_url_from_human(url), url)

    def test_already_cxs_is_not_a_human_url(self):
        # Feeding an API URL back through the transform must not double-wrap it.
        self.assertIsNone(vt.cxs_url_from_human(
            "https://adobe.wd5.myworkdayjobs.com/wday/cxs/adobe/x/jobs"))


class TestBuckets(unittest.TestCase):
    def test_a_non_workday_url_on_workday_method_is_mismethod_not_gone(self):
        """A migrated employer keeps a real careers page — reclassify, never delete."""
        state, _ = vt.check_workday({"id": "x", "scrape_method": "workday_api",
                                     "scrape_url": "https://careers.example.com/jobs"})
        self.assertEqual(state, "mismethod")

    def test_only_hard_404_is_evidence_for_html_targets(self):
        """A page that loads but shows nothing is not proof — these targets are
        JS-rendered, which is the whole reason they use Playwright."""
        src = open(vt.__file__, encoding="utf-8").read()
        body = src[src.index("def check_html"):src.index("def check(")]
        self.assertIn("(404, 410)", body)
        self.assertNotIn("(404, 410, 422)", body)

    def test_mismethod_is_acted_on_and_never_removed(self):
        """Classifying a target without acting on it is the failure this whole tool
        exists to find, and it happened here: `mismethod` was detected and printed for
        a release while the apply path did nothing with it."""
        src = open(vt.__file__, encoding="utf-8").read()
        apply_block = src[src.index("shutil.copy2(TARGETS_FILE"):]
        self.assertIn('t["scrape_method"] = "playwright_html"', apply_block)
        # Only `removable` (gone + never produced) may be dropped.
        self.assertIn("set(removable)", apply_block)
        self.assertNotIn("set(mismethod)", apply_block)

    def test_removal_requires_gone_and_never_produced(self):
        src = open(vt.__file__, encoding="utf-8").read()
        self.assertIn("counts.get(tid, 0) == 0", src)
        self.assertIn("if counts is not None", src)

    def test_a_dev_database_cannot_authorise_removals(self):
        """`has this target ever produced a job` read from a local dev DB answers "no"
        for almost everything, so every 404 becomes a removal. That happened: a dev DB
        with 8,899 rows across 122 targets marked 122 live employers removable."""
        self.assertGreaterEqual(vt.MIN_PROVEN_TARGETS, 500)
        src = open(vt.__file__, encoding="utf-8").read()
        body = src[src.index("def load_job_counts"):src.index("def main(")]
        self.assertIn("MIN_PROVEN_TARGETS", body)
        # Fails closed: under the bar it must return None, which makes nothing removable.
        self.assertEqual(body.count("return None"), 2, body)


if __name__ == "__main__":
    unittest.main()

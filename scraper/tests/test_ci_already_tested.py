"""The push-to-main shortcut that skips suites a pull request already passed.

Private repo on the Free plan: 2,000 hosted minutes a month. December 1-6 2026 ran at about
2,400 because a `full-ci` pull request ran all three suites and its squash merge ran them
again. `scripts/ci_already_tested.sh` decides whether the push may skip them. These checks
keep the wiring honest: the suites must still run on pull requests, the deploy must still
require unit-tests to succeed, and the hash must cover exactly the paths the workflow watches
(a watched path left out of the hash would let an untested change deploy).
"""
import re
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "scraper-ci.yml"
SCRIPT = REPO_ROOT / "scripts" / "ci_already_tested.sh"


def _job(text, name):
    m = re.search(rf"^  {name}:\n(.*?)(?=^  [a-z-]+:\n|\Z)", text, re.S | re.M)
    assert m, name
    return m.group(1)


@unittest.skipUnless(WORKFLOW.exists() and SCRIPT.exists(), "needs the repo checkout")
class AlreadyTestedGate(unittest.TestCase):
    def setUp(self):
        self.wf = WORKFLOW.read_text(encoding="utf-8").replace("\r\n", "\n")
        self.sh = SCRIPT.read_text(encoding="utf-8").replace("\r\n", "\n")

    def test_check_runs_only_on_push(self):
        unit = _job(self.wf, "unit-tests")
        self.assertIn("id: prior", unit)
        self.assertIn("if: github.event_name == 'push'", unit)
        self.assertIn("tested: ${{ steps.prior.outputs.tested }}", unit)
        self.assertIn("heavy: ${{ steps.prior.outputs.heavy }}", unit)

    def test_every_unit_step_after_the_check_is_gated(self):
        unit = _job(self.wf, "unit-tests")
        after = unit.split("id: prior", 1)[1]
        steps = re.split(r"\n      - ", after)[1:]
        self.assertTrue(steps)
        for step in steps:
            self.assertIn("steps.prior.outputs.tested != 'true'", step, step[:60])

    def test_suites_skip_only_on_the_output(self):
        for name in ("integration-tests", "browser-shard"):
            job = _job(self.wf, name)
            self.assertIn("needs: unit-tests", job)
            self.assertIn("needs.unit-tests.outputs.heavy != 'skip'", job)

    def test_browser_e2e_is_green_only_when_every_shard_is(self):
        job = _job(self.wf, "browser-e2e")
        self.assertIn("needs: browser-shard", job)
        self.assertIn('test "${{ needs.browser-shard.result }}" = success', job)
        self.assertIn("needs.browser-shard.result != 'skipped'", job)

    def test_the_shards_run_every_suite_exactly_once(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import run_browser_e2e as r
        wf_shards = int(re.search(r"--shard \$\{\{ matrix\.shard \}\}/(\d+)", self.wf).group(1))
        self.assertIn("shard: [%s]" % ", ".join(str(i) for i in range(1, wf_shards + 1)), self.wf)
        parts = [r.shard_of(r.BROWSER_SUITES, i, wf_shards) for i in range(1, wf_shards + 1)]
        self.assertEqual(sorted(s for p in parts for s in p), sorted(r.BROWSER_SUITES))
        self.assertTrue(all(parts))

    def test_deploy_still_requires_unit_tests_success(self):
        deploy = _job(self.wf, "deploy")
        self.assertIn("needs.unit-tests.result == 'success'", deploy)
        self.assertIn("!contains(needs.*.result, 'failure')", deploy)

    def test_needs_read_permissions(self):
        unit = _job(self.wf, "unit-tests")
        self.assertIn("actions: read", unit)
        self.assertIn("pull-requests: read", unit)

    def test_script_requires_all_three_suites_on_a_pull_request_run(self):
        self.assertIn("^(unit-tests|integration-tests|browser-e2e) ", self.sh)
        self.assertIn('[ "$ok" = "3" ]', self.sh)
        self.assertIn("event=pull_request", self.sh)

    def test_script_defaults_to_running_the_suites(self):
        # Two lines can say true, each behind its own proof: a promotion whose beta head passed
        # unit, integration and deploy-beta and differs only by the changelog, or (inside the
        # loop) a pull request run whose watched-files hash matches. The script ends on false.
        trues = [line for line in self.sh.splitlines() if "out true" in line]
        self.assertEqual(len(trues), 2)
        self.assertTrue(any('[ "$theirs" = "$mine" ]' in t for t in trues))
        promo = next(t for t in trues if "promotion" in t)
        self.assertIn('[ -z "$extra" ]', promo)
        self.assertIn("Tested-Beta-Sha", self.sh)
        self.assertIn('[ "$ok" = "3" ]', self.sh)
        self.assertTrue(self.sh.rstrip().splitlines()[-1].startswith("out false"))

    def test_heavy_skip_needs_drift_disjoint_from_the_pr(self):
        # unit tests still run (tested=false); only the heavy suites skip, and only when main's
        # drift since the PR run shares no file with the PR
        self.assertIn('[ -z "$overlap" ] && out false', self.sh)
        self.assertIn("pulls/$number/files", self.sh)
        self.assertIn('[ -n "$drift" ] || continue', self.sh)

    def test_pull_requests_record_the_hash(self):
        unit = _job(self.wf, "unit-tests")
        self.assertIn("if: github.event_name == 'pull_request'", unit)
        self.assertIn("::$(bash scripts/ci_already_tested.sh hash)", unit)
        self.assertIn('echo "watched-files=$(watched_hash HEAD) base=', self.sh)
        self.assertIn('startswith("watched-files=")', self.sh)

    def test_hash_covers_the_workflow_paths(self):
        on_push = self.wf.split("  pull_request:", 1)[0]
        paths = re.findall(r'^      - "([^"!][^"]*)"$', on_push, re.M)
        self.assertIn("scripts/ci_already_tested.sh", paths)
        listed = re.search(r'git ls-tree -r "\$\{1:-HEAD\}" -- (.*?)\n\s*\|', self.sh, re.S).group(1)
        listed = listed.replace("\\", " ").split()
        for p in paths:
            self.assertIn(p.replace("/**", ""), listed, p)
        # the workflow ignores scraper/**/*.md, so the hash must too
        self.assertIn('"!scraper/**/*.md"', self.wf)
        self.assertIn("grep -v -E $'\\tscraper/.*\\.md$'", self.sh)


@unittest.skipUnless(WORKFLOW.exists(), "needs the repo checkout")
class NothingSkipsEverywhere(unittest.TestCase):
    """A suite that skips without a database or a browser must be named where one exists. Nine were not (31 Dec 2026): they
    skipped on the unit-test line, ran nowhere else, and one had been failing since the jobs_now view arrived."""

    HERE = Path(__file__).resolve().parent
    BY_HAND = {"test_feed_eligibility_accuracy"}       # its last class needs a populated jobs table; the rest is a unit test
    NEEDS = re.compile(r"skipUnless\((?:DSN|DB|dsn\(|os\.environ\.get)|[sS]kipTest\([^)]*(?:[Pp]ostgres|database)|sync_playwright|async_playwright")

    def test_the_workflow_runs_every_database_suite(self):
        import run_integration_tests
        wf = _job(WORKFLOW.read_text(encoding="utf-8"), "integration-tests")
        self.assertEqual([m for m in run_integration_tests.INTEGRATION_MODULES if not re.search(rf"\b{m}\b", wf)], [])

    def test_a_suite_that_can_skip_is_listed(self):
        listed = WORKFLOW.read_text(encoding="utf-8") + "".join(
            (self.HERE / f).read_text(encoding="utf-8") for f in ("run_integration_tests.py", "run_browser_e2e.py"))
        lost = [f.stem for f in sorted(self.HERE.glob("test_*.py")) if f != Path(__file__).resolve() and f.stem not in self.BY_HAND
                and self.NEEDS.search(f.read_text(encoding="utf-8")) and not re.search(rf"\b{f.stem}\b", listed)]
        self.assertEqual(lost, [], "add each to run_integration_tests.py and scraper-ci.yml, or to run_browser_e2e.py")


if __name__ == "__main__":
    unittest.main()

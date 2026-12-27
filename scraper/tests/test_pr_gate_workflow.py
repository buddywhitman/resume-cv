"""The required `ci-gate` check, run for real against a fake GitHub.

It went red twice on pull requests whose tests had all passed: a run cancelled before its browser
matrix expanded leaves a check called `browser-shard`, and no later run repeats that name. The
script is taken from the workflow file and executed; `gh` and `sleep` are stand-ins, and reaching
`sleep` means "still waiting".
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
GATE = REPO_ROOT / ".github" / "workflows" / "pr-gate.yml"

FAKE_GH = """#!/usr/bin/env bash
filter=.; url=
while [ $# -gt 0 ]; do
  case "$1" in --jq) filter=$2; shift ;; repos/*) url=$1 ;; esac
  shift
done
case "$url" in
  */files*) f=files ;; */check-runs*) f=checks ;; */actions/runs*) f=runs ;; */pulls/*) f=pull ;;
  *) echo "unexpected $url" >&2; exit 9 ;;
esac
jq -r "$filter" "$FAKE/$f.json"
"""


def _script():
    text = GATE.read_text(encoding="utf-8").replace("\r\n", "\n")
    return textwrap.dedent(re.search(r"        run: \|\n(.*)\Z", text, re.S).group(1))


def _checks(*rows):
    return {"check_runs": [
        {"id": i, "name": n, "status": "completed" if c else "in_progress", "conclusion": c,
         "app": {"slug": "github-actions"}} for i, (n, c) in enumerate(rows, 1)]}


@unittest.skipUnless(GATE.exists() and shutil.which("bash") and shutil.which("jq") and os.name == "posix",
                     "needs the repo checkout, bash and jq")
class PrGate(unittest.TestCase):
    def gate(self, checks, ci="completed", files=("scraper/app.py",)):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            for name, body in (("gh", FAKE_GH), ("sleep", "#!/bin/sh\necho WAITING; exit 1\n")):
                (d / name).write_text(body)
                (d / name).chmod(0o755)
            for name, data in (
                ("files", [{"filename": f} for f in files]),
                ("pull", {"head": {"sha": "abc"}}),
                ("runs", {"workflow_runs": [{"id": 1, "name": "PR gate", "status": "in_progress"},
                                            {"id": 2, "name": "Scraper CI", "status": ci}]}),
                ("checks", _checks(*checks)),
            ):
                (d / f"{name}.json").write_text(json.dumps(data))
            env = {**os.environ, "PATH": f"{d}:{os.environ['PATH']}", "FAKE": str(d), "REPO": "o/r",
                   "PR": "1", "SHA": "abc", "HEAD_REF": "topic", "RUN_ID": "1"}
            r = subprocess.run(["bash", "-c", _script()], env=env, capture_output=True, text=True, timeout=30)
        if "WAITING" in r.stdout:
            return "waiting"
        return "passed" if r.returncode == 0 else f"failed: {r.stdout.strip().splitlines()[-1]}"

    CANCELLED = (("unit-tests", "cancelled"), ("browser-shard", "cancelled"), ("browser-e2e", "cancelled"))
    GREEN = (("unit-tests", "success"), ("integration-tests", "success"),
             ("browser-shard (1)", "success"), ("browser-e2e", "success"))

    def test_checks_left_by_a_replaced_run_do_not_fail_it(self):
        self.assertEqual(self.gate(self.CANCELLED + self.GREEN), "passed")

    def test_waits_while_the_run_has_jobs_still_to_create(self):
        self.assertEqual(self.gate([("unit-tests", "success")], ci="in_progress"), "waiting")
        self.assertEqual(self.gate(self.CANCELLED, ci="queued"), "waiting")
        self.assertEqual(self.gate([], ci="queued"), "waiting")

    def test_a_failure_in_any_suite_fails_it_at_once(self):
        for name in ("unit-tests", "integration-tests", "browser-e2e"):
            with self.subTest(name):
                self.assertIn(f"{name}=failure", self.gate([(name, "failure")], ci="in_progress"))

    def test_a_run_that_was_only_cancelled_does_not_pass(self):
        self.assertIn("cancelled", self.gate(self.CANCELLED))

    def test_a_change_outside_the_watched_paths_passes(self):
        self.assertEqual(self.gate([], files=("docs/x.md", "scraper/README.md")), "passed")


if __name__ == "__main__":
    unittest.main()

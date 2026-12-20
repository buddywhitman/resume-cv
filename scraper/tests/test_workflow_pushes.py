"""main and beta are protected (main only takes releases from beta, docs/releasing.md).
Nothing automated may push to them; generated data reaches beta as a pull request
(.github/actions/data-pr, data-sync-pr.yml), and deploys keep live-only target boards
(scripts/merge_targets.py) so a release never reverts a discovery."""
import importlib.util
import json
import re
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROTECTED = re.compile(r"git\b[^\n]*\bpush\b[^\n]*(HEAD:main|HEAD:beta|refs/heads/(main|beta)\b|\borigin\s+(main|beta)\s*$)", re.M)


def _load_merge():
    spec = importlib.util.spec_from_file_location("merge_targets", ROOT / "scripts" / "merge_targets.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class NoPushToProtected(unittest.TestCase):
    def test_workflows_and_edge_scripts(self):
        files = list((ROOT / ".github").rglob("*.yml")) + [
            ROOT / "ops" / "edge-node" / "bin" / "maintenance.sh", ROOT / "scripts" / "deploy_manual.sh"]
        bad = []
        for f in files:
            for m in PROTECTED.finditer(f.read_text(encoding="utf-8")):
                bad.append(f"{f.relative_to(ROOT)}: {m.group(0).strip()}")
        self.assertEqual(bad, [], "push to a protected branch; open a PR into beta instead")

    def test_data_workflows_use_shared_action(self):
        for name in ("ats-offices", "campus-extract", "overture-offices", "techparks-fetch", "issuer-size"):
            s = (ROOT / ".github" / "workflows" / f"{name}.yml").read_text(encoding="utf-8")
            self.assertIn(".github/actions/data-pr", s, name)
            self.assertNotIn("gh pr create", s, name)

    def test_deploys_keep_live_only_targets(self):
        self.assertIn("merge_targets.py", (ROOT / ".github" / "workflows" / "scraper-ci.yml").read_text(encoding="utf-8"))
        self.assertIn("merge_targets.py", (ROOT / "scripts" / "deploy_manual.sh").read_text(encoding="utf-8"))
        self.assertIn("build_blogs.py", (ROOT / ".github" / "workflows" / "scraper-ci.yml").read_text(encoding="utf-8"))


class MergeTargets(unittest.TestCase):
    def test_repo_wins_and_live_only_kept(self):
        m = _load_merge()
        live = [{"id": "a", "v": "live"}, {"id": "b", "v": "live"}, {"id": "c"}]
        staged = [{"id": "a", "v": "repo"}, {"id": "d"}]
        out, n = m.merge(live, staged)
        self.assertEqual(n, 2)
        self.assertEqual([t["id"] for t in out], ["a", "d", "b", "c"])
        self.assertEqual(out[0]["v"], "repo")

    def test_cli_rewrites_staged_and_tolerates_missing_live(self):
        m = _load_merge()
        with tempfile.TemporaryDirectory() as d:
            live, staged = Path(d) / "live.json", Path(d) / "staged.json"
            staged.write_text(json.dumps([{"id": "a"}]))
            self.assertEqual(m.main(["x", str(live), str(staged)]), 0)  # no live file
            self.assertEqual(json.loads(staged.read_text()), [{"id": "a"}])
            live.write_text(json.dumps([{"id": "a"}, {"id": "z"}]))
            m.main(["x", str(live), str(staged)])
            self.assertEqual([t["id"] for t in json.loads(staged.read_text())], ["a", "z"])


if __name__ == "__main__":
    unittest.main()

"""A release deploys itself (#826): image, containers, cron scripts and root-owned folders.

The shell pieces run here against a fake `docker`, so what is checked is the decision each one
makes; the real build happens on the edge node."""
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = (ROOT / ".github" / "workflows" / "scraper-ci.yml").read_text(encoding="utf-8")
DEPLOY = WORKFLOW[WORKFLOW.index("\n  deploy:"):WORKFLOW.index("\n  deploy-beta:")]


class Shell(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.log = self.home / "docker.log"

    def docker(self, body: str):
        d = self.home / "bin"
        d.mkdir(exist_ok=True)
        f = d / "docker"
        f.write_text(f'#!/bin/bash\necho "$*" >> "{self.log}"\n{body}\n')
        f.chmod(f.stat().st_mode | stat.S_IEXEC)

    def run_sh(self, script, *args):
        env = {**os.environ, "HOME": str(self.home), "PATH": f"{self.home / 'bin'}:{os.environ['PATH']}"}
        return subprocess.run(["bash", str(ROOT / script), *args], env=env, capture_output=True, text=True, timeout=30)

    def calls(self):
        return self.log.read_text() if self.log.exists() else ""


class EnsureImage(Shell):
    def setUp(self):
        super().setUp()
        (self.home / "guaq-ai" / "employed").mkdir(parents=True)

    def go(self):
        return self.run_sh("scripts/edge/ensure_image.sh", str(ROOT / "scraper"))

    def test_nothing_is_built_when_the_image_has_every_pin(self):
        self.docker("exit 0")
        out = self.go()
        self.assertEqual(out.stdout.strip().splitlines()[-1], "current")
        self.assertNotIn("build", self.calls())

    def test_a_missing_pin_rebuilds_both_tags_and_keeps_the_old_image(self):
        built = self.home / "built"
        self.docker(f'case "$1" in run) [ -f "{built}" ];; build) touch "{built}";; esac')
        out = self.go()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.strip().splitlines()[-1], "rebuilt")
        self.assertIn("tag deployment-dashboard deployment-dashboard:rollback", self.calls())
        self.assertIn("-t deployment-dashboard -t deployment-scraper", self.calls())

    def test_a_changed_dockerfile_rebuilds(self):
        (self.home / "guaq-ai" / "employed" / ".dockerfile-sha").write_text("an older one\n")
        self.docker("exit 0")
        self.assertEqual(self.go().stdout.strip().splitlines()[-1], "rebuilt")

    def test_a_build_that_still_misses_a_pin_stops_the_deploy(self):
        self.docker('[ "$1" != run ]')
        self.assertNotEqual(self.go().returncode, 0)


class WorkerRefresh(Shell):
    SCRIPT = "ops/edge-node/bin/worker_refresh.sh"

    def setUp(self):
        super().setUp()
        (self.home / "guaq-ai/employed/scraper/deployment").mkdir(parents=True)
        self.flag = self.home / "ops/state/worker-refresh"
        self.flag.parent.mkdir(parents=True)

    def test_nothing_happens_without_a_request(self):
        self.docker("exit 0")
        self.run_sh(self.SCRIPT)
        self.assertEqual(self.calls(), "")

    def test_a_running_scrape_is_never_interrupted(self):
        self.flag.touch()
        self.docker("exit 0")                         # the process check finds scraper.py
        self.run_sh(self.SCRIPT)
        self.assertNotIn("compose", self.calls())
        self.assertTrue(self.flag.exists())

    def test_an_idle_worker_is_refreshed_once(self):
        self.flag.touch()
        self.docker('[ "$1" != exec ]')
        self.run_sh(self.SCRIPT)
        self.assertIn("compose --env-file ../.env up -d scraper", self.calls())
        self.assertFalse(self.flag.exists())


class TheDeployJob(unittest.TestCase):
    def test_the_image_is_ready_before_any_file_is_swapped(self):
        self.assertLess(DEPLOY.index("ensure_image.sh"), DEPLOY.index("Deploy (stage, swap"))

    def test_a_changed_compose_file_gets_a_new_container(self):
        self.assertIn('docker-compose.yml" || RECREATE=1', DEPLOY)

    def test_the_deploy_never_recreates_the_worker_directly(self):
        self.assertIn("up -d dashboard", DEPLOY)
        self.assertNotRegex(DEPLOY, r"up -d(\s*$|\s*\))")
        self.assertIn("worker_refresh.sh", DEPLOY)

    def test_the_cron_scripts_ship_with_the_release(self):
        self.assertIn("bash ops/edge-node/install.sh", DEPLOY)
        for path in ("ops/edge-node/**", "scripts/edge/**"):
            self.assertEqual(WORKFLOW.count(f'- "{path}"'), 2, path)

    def test_the_scrape_starts_on_the_refreshed_worker(self):
        cron = (ROOT / "ops" / "edge-node" / "crontab").read_text()
        line = next(x for x in cron.splitlines() if "python scraper.py" in x)
        self.assertLess(line.index("worker_refresh.sh"), line.index("python scraper.py"))


class ContainersCanLookUpNames(unittest.TestCase):
    """Docker's own list on the server starts with a router that is gone: 3 s on every lookup."""

    def test_every_host_network_service_names_its_dns_servers(self):
        for name in ("docker-compose.yml", "docker-compose.beta.yml"):
            text = (ROOT / "scraper" / "deployment" / name).read_text()
            self.assertGreater(text.count('network_mode: "host"'), 0, name)
            self.assertEqual(text.count('network_mode: "host"'), text.count('dns: ["1.1.1.1", "8.8.8.8"]'), name)


if __name__ == "__main__":
    unittest.main()

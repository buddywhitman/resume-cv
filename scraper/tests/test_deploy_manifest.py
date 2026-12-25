"""The deploy file list must cover everything the entrypoints import.

Deployment here is a hot-swap: named files are copied into the running container. Whatever
is not named keeps whatever the last *built image* holds. So an omission doesn't fail the
deploy - it silently pins that module to an old version, which is far worse than a crash.

This has now drifted three times:

  * `db_schema.py` was omitted and the deploy crashed on import (the visible failure).
  * `target_resolver.py` - imported at scraper.py's top level - was omitted for much
    longer and produced the invisible one: the container ran a stale copy that kept
    fabricating targets on every scrape, so fixing it locally changed nothing in
    production.
  * `targets.json`, the source of truth for what gets scraped, was never deployed at all.
    Every prune, repair and discovery run rewrites it, and none of that had ever reached
    the edge node.

Two lists have to agree - `deploy.ps1` (manual deploys) and the `FILES=` line in
`.github/workflows/scraper-ci.yml` (the self-hosted runner) - so this checks both.
"""
import ast
import re
import unittest
from pathlib import Path

SCRAPER_DIR = Path(__file__).resolve().parent.parent  # resolve(): run_fast_tests imports with a relative __file__
REPO_ROOT = SCRAPER_DIR.parent
DEPLOY_PS1 = REPO_ROOT / "deploy.ps1"
CI_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "scraper-ci.yml"

ENTRYPOINTS = ["dashboard.py", "scraper.py"]


def _repo_modules():
    """Module names that live in scraper/ - anything else is a pip dependency."""
    return {p.stem for p in SCRAPER_DIR.glob("*.py")}


def _imported_by(path, known):
    """Every repo module `path` imports, including imports inside functions.

    Walking the AST rather than grepping is what catches the lazy ones - `skill_syncer`
    and `referral_finder` are imported inside the functions that use them, and a
    top-of-file grep misses both.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            root = node.module.split(".")[0]
            if root in known:
                found.add(root)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root in known:
                    found.add(root)
    return found


def _transitive_imports():
    known = _repo_modules()
    seen, queue = set(), list(ENTRYPOINTS)
    while queue:
        name = queue.pop()
        stem = name[:-3] if name.endswith(".py") else name
        if stem in seen:
            continue
        seen.add(stem)
        path = SCRAPER_DIR / f"{stem}.py"
        if path.exists():
            queue.extend(_imported_by(path, known))
    return seen


def _deploy_ps1_files():
    text = DEPLOY_PS1.read_text(encoding="utf-8")
    # Anchor on a `)` alone at the start of a line: the array's comments contain
    # parentheses ("(docker exec ... )"), and a non-greedy match stops at the first of
    # those, silently reading only half the list.
    block = re.search(r"\$Files\s*=\s*@\(\s*\n(.*?)^\)", text, re.S | re.M)
    assert block, "could not find the $Files array in deploy.ps1"
    return set(re.findall(r'"([^"]+)"', block.group(1)))


def _ci_files():
    text = CI_WORKFLOW.read_text(encoding="utf-8")
    line = re.search(r'FILES="([^"]+)"', text)
    assert line, "could not find the FILES= line in scraper-ci.yml"
    return set(line.group(1).split())


class TestDeployManifest(unittest.TestCase):
    def test_every_imported_module_is_deployed(self):
        needed = {f"{m}.py" for m in _transitive_imports()}
        shipped = _deploy_ps1_files()
        missing = sorted(needed - shipped)
        self.assertFalse(
            missing,
            "deploy.ps1 does not ship these, so the container keeps running whatever the "
            f"last built image holds for them: {missing}")

    def test_imported_packages_ship_every_module(self):
        """The import walk above follows top-level modules only. A package the entrypoints
        import (evidence/ from scraper.py) must ship every file in it, or the container runs
        a half-updated package."""
        shipped = _deploy_ps1_files()
        for pkg in ("evidence",):
            files = sorted(f"{pkg}/{p.name}" for p in (SCRAPER_DIR / pkg).glob("*.py"))
            missing = [f for f in files if f not in shipped]
            self.assertFalse(missing, f"{pkg}/ is imported by an entrypoint but not shipped: {missing}")

    def test_ci_and_deploy_ps1_agree(self):
        """A file deployed by hand but not by CI (or vice versa) means the two paths
        produce different containers, which is worse than either being wrong alone."""
        only_ps1 = sorted(_deploy_ps1_files() - _ci_files())
        only_ci = sorted(_ci_files() - _deploy_ps1_files())
        self.assertFalse(only_ps1, f"in deploy.ps1 but not in CI: {only_ps1}")
        self.assertFalse(only_ci, f"in CI but not in deploy.ps1: {only_ci}")

    def test_employer_workspace_assets_are_deployed(self):
        for name in ("employer_workspace.html", "employer_workspace.js", "evidence_view.js", "evidence_page.js", "evidence_page.html"):
            self.assertIn(name, _deploy_ps1_files())
            self.assertIn(name, _ci_files())

    def test_targets_json_is_deployed(self):
        """Not an import, but the file that decides what gets scraped at all."""
        self.assertIn("targets.json", _deploy_ps1_files())
        self.assertIn("targets.json", _ci_files())

    def test_requirements_txt_is_deployed(self):
        """Also not an import - but the edge node builds its image FROM the host copy,
        so a stale one installs the wrong dependency set on every rebuild.

        Measured: sentry-sdk sat in the repo's requirements.txt while the host copy
        predated it, so a rebuild installed everything *except* sentry-sdk and
        telemetry.py stayed a silent no-op - the deployment had no error reporting at
        all, and nothing anywhere said so.
        """
        self.assertIn("requirements.txt", _deploy_ps1_files())
        self.assertIn("requirements.txt", _ci_files())

    def test_landing_page_media_assets_are_deployed(self):
        """Also not an import - the hero video/poster/fallback dashboard.py's /assets/
        route reads from disk. Same failure shape as targets.json: an omission doesn't
        crash the deploy, it just leaves the edge node 404ing the landing page's hero
        media forever, invisibly, until someone happens to look."""
        for name in ("assets/hero-product.jpg", "assets/hero-demo.mp4", "assets/hero-poster.jpg"):
            self.assertIn(name, _deploy_ps1_files())
            self.assertIn(name, _ci_files())

    def test_both_deploy_paths_create_a_files_own_subdirectory_before_writing_it(self):
        """The real incident this pins: assets/hero-*.jpg were added to both file
        lists, deploy.ps1 got a one-off `mkdir -p .../assets` for that specific
        directory, and scraper-ci.yml got none - so its `cp scraper/assets/hero-*.jpg
        ...` failed outright with "No such file or directory", `set -e` aborted the
        whole deploy step, and a crash-looping production container went un-deployed
        for two pushes before anyone noticed. Both paths must derive the mkdir from
        each file's own path (dirname), not name one directory by hand, so the next
        nested file can't repeat this silently."""
        ps1 = DEPLOY_PS1.read_text(encoding="utf-8")
        ci = CI_WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("Split-Path $f -Parent", ps1,
                      "deploy.ps1 must mkdir each file's own subdirectory, derived from its path")
        self.assertIn('mkdir -p "$DEST/$(dirname "$f")"', ci,
                      "scraper-ci.yml must mkdir each file's own subdirectory, derived from its path")

    def test_no_docker_cp_in_either_deploy_path(self):
        """The whole scraper directory is bind-mounted at /app now, so `docker cp` is
        both fatal ("device or resource busy" onto a mount) and the source of the
        recreate-wipe bug: it wrote into the container's writable layer, which
        `docker rm` discards, silently reverting production to the last built image.
        The scp/cp onto the host directory is the deploy; a restart re-imports it."""
        ps1 = DEPLOY_PS1.read_text(encoding="utf-8")
        ci = CI_WORKFLOW.read_text(encoding="utf-8")
        for name, text in (("deploy.ps1", ps1), ("scraper-ci.yml", ci)):
            offenders = [ln.strip() for ln in text.splitlines()
                         if "docker cp" in ln and not ln.strip().startswith("#")]
            self.assertFalse(offenders, f"{name} still runs docker cp: {offenders}")

    def test_every_deployed_file_exists(self):
        """A name in the list that isn't in the repo aborts the whole deploy on `scp`."""
        for f in _deploy_ps1_files():
            self.assertTrue((SCRAPER_DIR / f).exists(), f"{f} is deployed but missing")

    def test_the_walker_sees_imports_inside_functions(self):
        """Guards the guard: a top-of-file grep would miss these, and missing them is
        exactly how this check would silently stop protecting anything."""
        found = _transitive_imports()
        self.assertIn("skill_syncer", found,
                      "scraper.py imports skill_syncer inside a function")
        self.assertIn("referral_finder", found,
                      "dashboard.py imports referral_finder inside a request handler")


if __name__ == "__main__":
    unittest.main()

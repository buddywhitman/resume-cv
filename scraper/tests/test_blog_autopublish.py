"""Blog posts merge and go live without a person (docs/blogging.md): what may merge, what the edge
node puts in place, and that the running server takes it up."""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
TICK = ROOT / "ops/edge-node/bin/blog_tick.sh"
MERGE = ROOT / ".github/workflows/blog-automerge.yml"
POST = """---
title: "Post {slug}"
slug: "{slug}"
description: "A description that is long enough for the schema of a post."
published_at: "{when}"
author:
  name: "Team"
  role: "Research"
tags:
  - "hiring"
category: "Career & Hiring"
---

# Post {slug}

{body}
"""


def _checker():
    spec = importlib.util.spec_from_file_location("blog_pr_check", ROOT / "scripts/blog_pr_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _post(folder: Path, slug: str, when: str, body: str = "Text."):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{when[:10]}-{slug}.md").write_text(POST.format(slug=slug, when=when, body=body), encoding="utf-8")


@unittest.skipUnless(MERGE.exists(), "needs the repo checkout")
class WhatMayMerge(unittest.TestCase):
    OK = [("added", "scraper/content/blogs/2027-01-01-a-post.md"), ("modified", "scraper/blog_data.py")]

    def test_only_posts_and_their_built_file(self):
        c = _checker()
        self.assertEqual(c.other_files(self.OK), [])
        for row in (("modified", "scraper/dashboard.py"), ("removed", "scraper/content/blogs/2027-01-01-a-post.md"),
                    ("renamed", "scraper/content/blogs/2027-01-01-a-post.md"), ("removed", "scraper/blog_data.py"),
                    ("added", "scraper/content/blogs/../../x.md"), ("added", "scraper/content/blogs/build.py"),
                    ("added", ".github/workflows/x.yml")):
            self.assertEqual(len(c.other_files(self.OK + [row])), 1, row)

    def test_the_built_file_must_be_the_builders_own(self):
        c = _checker()
        import sys
        sys.path.insert(0, str(ROOT / "scraper/scripts/maintenance"))
        import build_blogs
        with tempfile.TemporaryDirectory() as tmp:
            posts = Path(tmp)
            _post(posts, "one", "2026-01-01T00:00:00Z")
            code = build_blogs.compile_all_blogs(posts, as_of="2026-02-01T00:00:00Z")
            self.assertTrue(c.same_as_built(posts, code))
            self.assertFalse(c.same_as_built(posts, code + "\nimport os\n"))
            self.assertFalse(c.same_as_built(posts, code.replace("BLOG_AS_OF = '2026", "BLOG_AS_OF = f'2026")))
            _post(posts, "one", "2026-01-01T00:00:00Z", "Changed after the build.")
            self.assertFalse(c.same_as_built(posts, code))

    def test_nothing_from_the_branch_runs_and_forks_are_out(self):
        wf = MERGE.read_text(encoding="utf-8")
        self.assertIn("head_repository.full_name == github.repository", wf)
        self.assertNotIn("posts/scripts", wf)
        self.assertNotRegex(wf, r"(python3|bash) posts/")
        self.assertIn('-f sha="$SHA"', wf)
        for expr in re.findall(r"run: [|>]-?\n((?: {10}.*\n)+)", wf):
            self.assertNotIn("${{", expr)        # a branch name never reaches the shell as code


@unittest.skipUnless(MERGE.exists() and shutil.which("jq") and shutil.which("bash") and os.name == "posix",
                     "needs the repo checkout, bash and jq")
class WhenItMerges(unittest.TestCase):
    GH = """#!/usr/bin/env bash
filter=.; url=
while [ $# -gt 0 ]; do case "$1" in --jq) filter=$2; shift ;; repos/*) url=$1 ;; esac; shift; done
case "$url" in */files*) f=files ;; */check-runs*) f=checks ;; */commits/*/pulls) f=pulls ;; */pulls/*) f=pull ;; esac
jq -r "$filter" "$FAKE/$f.json"
"""

    def step(self, checks, draft=False, head="abc"):
        text = MERGE.read_text(encoding="utf-8")
        script = textwrap.dedent(re.search(r"id: pr\n        run: \|\n((?: {10}.*\n)+)", text).group(1))
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "gh").write_text(self.GH)
            (d / "gh").chmod(0o755)
            data = {"files": [{"status": "added", "filename": "x.md"}], "pull": {"draft": draft},
                    "pulls": [{"number": 7, "state": "open", "head": {"sha": head, "repo": {"full_name": "o/r"}},
                               "base": {"ref": "main"}}],
                    "checks": {"check_runs": [{"id": i, "name": n, "status": "completed" if c else "in_progress",
                                               "conclusion": c, "app": {"slug": "github-actions"}}
                                              for i, (n, c) in enumerate(checks)]}}
            for name, body in data.items():
                (d / f"{name}.json").write_text(json.dumps(body))
            env = {**os.environ, "PATH": f"{d}:{os.environ['PATH']}", "FAKE": tmp, "REPO": "o/r", "SHA": "abc",
                   "RUNNER_TEMP": tmp, "GITHUB_OUTPUT": str(d / "out")}
            r = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            return (d / "out").read_text().strip() if (d / "out").exists() else ""

    def test_only_when_every_check_has_passed(self):
        self.assertEqual(self.step([("ci-gate", "success"), ("unit-tests", "success"), ("browser-e2e", "skipped")]),
                         "number=7")
        self.assertEqual(self.step([("ci-gate", "success"), ("unit-tests", None)]), "")
        self.assertEqual(self.step([("ci-gate", "success"), ("unit-tests", "failure")]), "")
        self.assertEqual(self.step([("unit-tests", "failure"), ("unit-tests", "success")]), "number=7")
        self.assertEqual(self.step([("ci-gate", "success")], draft=True), "")
        self.assertEqual(self.step([("ci-gate", "success")], head="newer"), "")


@unittest.skipUnless(TICK.exists() and shutil.which("git") and shutil.which("flock") and os.name == "posix",
                     "needs the repo checkout, git and flock")
class TheEdgeNodePublishes(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.repo, self.dest = self.tmp / "repo", self.tmp / "live"
        self.dest.mkdir()
        for rel in ("scraper/schemas", "scraper/scripts/maintenance"):
            shutil.copytree(ROOT / rel, self.repo / rel, ignore=shutil.ignore_patterns("__pycache__"))
        self.posts = self.repo / "scraper/content/blogs"
        _post(self.posts, "old", "2026-01-01T00:00:00Z")
        self.git("init", "-q", "-b", "main")
        self.commit()
        subprocess.run(["python3", str(self.repo / "scraper/scripts/maintenance/build_blogs.py")], check=True,
                       capture_output=True)
        shutil.copy(self.repo / "scraper/blog_data.py", self.dest / "blog_data.py")
        (self.repo / "scraper/blog_data.py").unlink()
        fake = self.tmp / "bin"
        fake.mkdir()
        (fake / "curl").write_text(f'#!/bin/sh\necho "$@" >> {self.tmp}/curl.log\n')
        (fake / "curl").chmod(0o755)
        self.env = {**os.environ, "PATH": f"{fake}:{os.environ['PATH']}", "BLOG_REPO_URL": f"file://{self.repo}",
                    "BLOG_CLONE": str(self.tmp / "clone"), "BLOG_DEST": str(self.dest), "BLOG_WAIT_TRIES": "1",
                    "BLOG_LOCK": str(self.tmp / "lock"), "https_proxy": "http://127.0.0.1:9",
                    "HTTPS_PROXY": "http://127.0.0.1:9", "PYTHONDONTWRITEBYTECODE": "1"}

    def git(self, *a):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *a], cwd=self.repo, check=True,
                       capture_output=True)

    def commit(self):
        self.git("add", "-A")
        self.git("-c", "commit.gpgsign=false", "commit", "-q", "-m", "x")

    def tick(self):
        return subprocess.run(["bash", str(TICK)], env=self.env, capture_output=True, text=True)

    def live(self):
        return (self.dest / "blog_data.py").read_text(encoding="utf-8")

    def test_due_posts_go_live_and_future_ones_wait(self):
        before = self.live()
        r = self.tick()
        self.assertEqual((r.returncode, r.stdout, self.live()), (0, "", before), r.stderr)
        _post(self.posts, "due", "2026-02-01T00:00:00Z")
        _post(self.posts, "later", "2099-01-01T00:00:00Z")
        self.commit()
        r = self.tick()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("published: due", r.stdout)
        self.assertRegex(self.live(), r"BLOG_SLUGS = \('due', 'old'\)")
        self.assertIn("feed.xml", (self.tmp / "curl.log").read_text())
        self.assertEqual(self.tick().stdout, "")

    def test_an_edited_post_goes_out_and_a_missing_one_is_never_taken_down(self):
        _post(self.posts, "old", "2026-01-01T00:00:00Z", "A corrected sentence.")
        self.commit()
        self.assertIn("published: old", self.tick().stdout)
        self.assertIn("A corrected sentence.", self.live())
        _post(self.posts, "other", "2026-01-02T00:00:00Z")
        next(self.posts.glob("*-old.md")).unlink()
        self.commit()
        before = self.live()
        r = self.tick()
        self.assertEqual((r.returncode, self.live()), (3, before))
        self.assertIn("live but not on main: old", r.stderr)

    def test_cron_and_the_workflow_run_it(self):
        self.assertRegex((ROOT / "ops/edge-node/crontab").read_text(), r"(?m)^40 20 +\* +\* +\* .*/ops/bin/blog_tick\.sh")
        self.assertIn("run: bash ops/edge-node/bin/blog_tick.sh",
                      (ROOT / ".github/workflows/blog-publish.yml").read_text(encoding="utf-8"))


class TheServerReloads(unittest.TestCase):
    def test_a_new_file_is_taken_up_and_a_broken_one_ignored(self):
        import dashboard as d
        keep = {k: getattr(d, k) for k in ("_BLOG_FILE", "_BLOG_LOADED", "BLOG_POSTS", "BLOG_RAW_MARKDOWN", "BLOG_TAGS",
                                           "BLOG_CATEGORIES", "BLOG_INDEX_JSON", "BLOG_FEED_XML", "BLOG_SLUGS")}
        self.addCleanup(lambda: [setattr(d, k, v) for k, v in keep.items()])
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "blog_data.py"
            text = Path(keep["_BLOG_FILE"]).read_text(encoding="utf-8")
            f.write_text(text, encoding="utf-8")
            d._BLOG_FILE = str(f)
            d._BLOG_LOADED = d._blog_stamp()
            self.assertFalse(d.reload_blog_if_changed())
            f.write_text(text + "\nBLOG_SLUGS = BLOG_SLUGS[:2]\n", encoding="utf-8")
            self.assertTrue(d.reload_blog_if_changed())
            self.assertEqual(len(d.BLOG_SLUGS), 2)
            self.assertIn("All (2)", d.render_blog_hub())
            f.write_text("BLOG_SLUGS = (", encoding="utf-8")
            with self.assertLogs(level="ERROR"):
                self.assertFalse(d.reload_blog_if_changed())
            self.assertEqual(len(d.BLOG_SLUGS), 2)


if __name__ == "__main__":
    unittest.main()

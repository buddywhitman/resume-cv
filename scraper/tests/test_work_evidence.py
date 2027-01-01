"""Work evidence (work_evidence.py): who wrote it is proved by account id, skills by changed files, and
absence never counts against anyone."""
import os
import re
import sys
import unittest
from urllib.error import HTTPError

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import account_deletion  # noqa: E402
import work_evidence as E  # noqa: E402

ME, OTHER = 7, 99


def pull(n, repo="up/lib", owner=OTHER, author=ME, merger=OTHER, files=("src/queue.py",), login="ada", patch="+x"):
    return {"n": n, "repo": repo, "owner": owner, "author": author, "merger": merger, "login": login,
            "files": [{"filename": f, "status": "modified", "patch": patch} for f in files]}


def commits(author, n, weeks=5, additions=10):
    return [{"oid": f"{author}-{i}", "url": f"https://github.com/ada/engine/commit/{author}-{i}", "additions": additions,
             "committedDate": f"2026-0{1 + (i % weeks)}-10T00:00:00Z", "parents": {"totalCount": 1},
             "author": {"user": author and {"databaseId": author}}} for i in range(n)]


class GitHub:
    """A fake api.github.com that counts requests."""

    def __init__(self, pulls=(), repos=(), history=None, branches=None, files=None, fail=lambda url: False):
        self.pulls, self.repos, self.history = {f"{p['repo']}#{p['n']}": p for p in pulls}, list(repos), history or {}
        self.branches, self.files, self.fail, self.calls = branches or {}, files or {}, fail, []

    def __call__(self, url, token, body=None):
        self.calls.append(url)
        if self.fail(url):
            raise HTTPError(url, 403, "rate limited", {}, None)
        path = url.removeprefix(E.API)
        if path == "/user":
            return {"id": ME, "node_id": "U_7", "login": "ada-renamed", "html_url": "https://github.com/ada-renamed",
                    "created_at": "2011-01-01", "followers": 4000}
        if path.startswith("/user/repos"):
            return self.repos
        if path.startswith("/search/issues"):
            return {"items": [{"number": p["n"], "user": {"id": p["author"], "login": p["login"]},
                               "html_url": f"https://github.com/{p['repo']}/pull/{p['n']}"} for p in self.pulls.values()]}
        if path == "/graphql":
            name = f"{body['variables']['owner']}/{body['variables']['name']}"
            if "refs(" in body["query"]:
                return {"data": {"repository": {"refs": {"nodes": [
                    {"name": branch, "target": {"history": {"totalCount": n, "nodes": [
                        {"oid": "f1", "url": f"https://github.com/{name}/commit/f1"}][:n]}}}
                    for branch, n in self.branches.get(name, {"main": 0}).items()]}}}}
            nodes, start = self.history.get(name, []), int(body["variables"]["after"] or 0)
            return {"data": {"repository": {"defaultBranchRef": {"target": {"history": {
                "nodes": nodes[start:start + 100],
                "pageInfo": {"hasNextPage": len(nodes) > start + 100, "endCursor": str(start + 100)}}}}}}}
        if m := re.fullmatch(r"/repos/([^/]+/[^/]+)/pulls/(\d+)(/files|/reviews)?(\?.*)?", path):
            p = self.pulls[f"{m[1]}#{m[2]}"]
            if m[3] == "/files":
                return p["files"]
            if m[3] == "/reviews":
                return [{"user": {"id": OTHER}}, {"user": {"id": ME}}, {"user": {"id": 5, "type": "Bot"}}]
            return {"number": p["n"], "title": "Bound the queue", "html_url": f"https://github.com/{p['repo']}/pull/{p['n']}",
                    "user": {"id": p["author"]}, "merged_at": "2025-06-07T10:00:00Z", "merged_by": {"id": p["merger"]},
                    "base": {"repo": {"full_name": p["repo"], "owner": {"id": p["owner"]}}}}
        if m := re.fullmatch(r"/repos/([^/]+/[^/]+)/commits/(.+)", path):
            return {"files": self.files.get(m[1], [{"filename": "engine.rs", "patch": "+fn main() {}"}])}
        raise AssertionError(path)


def repo(name="ada/engine", **more):
    return {"full_name": name, "html_url": f"https://github.com/{name}", "owner": {"id": ME}, "language": "Python",
            "topics": ["kubernetes"], "stargazers_count": 900, **more}


def states(skills, github):
    data = E.collect("t", http=github)
    return {row["skill"]: row for row in E.match(skills, data)}, data


class Ownership(unittest.TestCase):
    def test_a_topic_or_a_main_language_alone_backs_nothing(self):
        by, _ = states(["Kubernetes", "Python"], GitHub(repos=[repo()], history={"ada/engine": commits(ME, 3)}))
        self.assertEqual({row["state"] for row in by.values()}, {"self_attested"})

    def test_an_accepted_pull_request_backs_the_files_it_changed(self):
        by, data = states(["python", "Go"], GitHub(pulls=[pull(4, files=("src/queue.py", "tests/test_queue.py"))]))
        self.assertEqual(by["python"]["state"], "corroborated")
        self.assertEqual(by["python"]["proof"], "2 files you changed in up/lib PR 4")
        self.assertEqual(by["python"]["url"], "https://github.com/up/lib/pull/4/files")
        self.assertEqual(by["Go"], {"skill": "Go", "state": "self_attested", "proof": "", "url": ""})
        facts = [f["fact"] for f in data["items"][0]["facts"]]
        self.assertEqual(facts, ["Merged into up/lib on 7 Jun 2025, by another account",
                                 "2 files changed, 1 test file among them", "Reviewed by 1 other person"])

    def test_someone_elses_pull_request_never_counts(self):
        """Also with their login on it: a login can be renamed and taken by somebody else."""
        _, data = states([], GitHub(pulls=[pull(4, author=OTHER, login="ada-renamed")]))
        self.assertEqual(data["items"], [])

    def test_a_renamed_login_still_counts(self):
        by, data = states(["python"], GitHub(pulls=[pull(4, login="ada-before-the-rename")]))
        self.assertEqual((by["python"]["state"], data["id"]), ("corroborated", ME))

    def test_a_pull_request_merged_by_its_author_in_their_own_repository_does_not_count(self):
        mine = dict(repo="ada/engine", owner=ME)
        self.assertEqual(states([], GitHub(pulls=[pull(1, merger=ME, **mine)]))[1]["items"], [])
        self.assertEqual(len(states([], GitHub(pulls=[pull(1, merger=OTHER, **mine)]))[1]["items"]), 1)

    def test_an_untouched_fork_is_not_evidence_and_work_on_a_second_branch_is(self):
        fork = repo("ada/django", fork=True)
        self.assertEqual(states([], GitHub(repos=[fork], branches={"ada/django": {"main": 0, "dev": 0}}))[1]["items"], [])
        by, data = states(["rust"], GitHub(repos=[fork], branches={"ada/django": {"main": 0, "async-orm": 3}}))
        self.assertEqual(by["rust"]["state"], "corroborated")
        self.assertIn("3 commits of yours on the branch async-orm", data["items"][0]["facts"][0]["fact"])

    def test_vendored_generated_and_lock_files_back_nothing(self):
        files = ("vendor/lib/a.go", "node_modules/x/i.js", "web/app.min.js", "api/thing_pb2.py", "Cargo.lock", "dist/x.ts")
        by, data = states(["go", "javascript", "python", "typescript"], GitHub(pulls=[pull(4, files=files)]))
        self.assertEqual({row["state"] for row in by.values()}, {"self_attested"})
        self.assertIn("0 files changed", data["items"][0]["facts"][1]["fact"])

    def test_imports_dependencies_and_manifests_in_added_lines(self):
        skills, _ = E.file_skills([
            {"filename": "app/main.py", "patch": "+import torch\n+from sklearn.svm import SVC\n-import tensorflow\n django"},
            {"filename": "package.json", "patch": '+    "react": "^18.2.0",\n+    "next": "14"'},
            {"filename": "deploy/api.yaml", "patch": "+apiVersion: apps/v1\n+kind: Deployment"},
            {"filename": "Dockerfile", "patch": "+FROM python:3.12"},
            {"filename": "old.rb", "status": "removed", "patch": "-x"}])
        for skill in ("python", "pytorch", "scikit-learn", "react", "next", "kubernetes", "docker"):
            self.assertIn(skill, skills)
        for skill in ("tensorflow", "django", "ruby"):
            self.assertNotIn(skill, skills)


class Repositories(unittest.TestCase):
    def test_a_repository_they_mostly_wrote_backs_what_they_changed(self):
        by, data = states(["rust"], GitHub(repos=[repo()], history={"ada/engine": commits(ME, 20) + commits(OTHER, 5)}))
        self.assertEqual(by["rust"]["state"], "corroborated")
        self.assertRegex(by["rust"]["url"], r"^https://github\.com/ada/engine/commit/7-")
        self.assertIn("You wrote 20 of the last 25 commits, dated in 5 weeks", data["items"][0]["facts"][0]["fact"])

    def test_thin_and_unlinked_history_is_could_not_tell(self):
        by, data = states(["rust"], GitHub(repos=[repo()], history={"ada/engine": commits(None, 12) + commits(ME, 2)}))
        self.assertEqual(by["rust"]["state"], "self_attested")
        facts = {f["check"]: f for f in data["items"][0]["facts"]}
        self.assertEqual((facts["unlinked"]["result"], facts["depth"]["result"]), ("unknown", "unknown"))
        self.assertIn("could not tell", facts["unlinked"]["fact"])

    def test_at_most_300_commits_are_read(self):
        github = GitHub(repos=[repo()], history={"ada/engine": commits(ME, 900)})
        _, data = states([], github)
        self.assertEqual(sum(url.endswith("/graphql") for url in github.calls), 3)
        self.assertIn("of the last 300 commits", data["items"][0]["facts"][0]["fact"])


class Reading(unittest.TestCase):
    def test_one_refresh_makes_at_most_sixty_requests(self):
        github = GitHub(pulls=[pull(n) for n in range(50)],
                        repos=[repo(f"ada/r{i}") for i in range(30)] + [repo(f"ada/f{i}", fork=True) for i in range(30)],
                        history={f"ada/r{i}": commits(ME, 900) for i in range(30)},
                        branches={f"ada/f{i}": {"main": 2} for i in range(30)})
        data = E.collect("t", http=github)
        self.assertLessEqual(len(github.calls), E.MAX_REQUESTS)
        self.assertEqual((data["requests"], data["missed"]), (len(github.calls), 0))

    def test_a_rate_limit_is_could_not_read_and_never_an_absence(self):
        with self.assertRaises(E.CouldNotRead):
            E.collect("t", http=GitHub(fail=lambda url: True))
        with self.assertRaises(E.CouldNotRead):
            E.collect("t", http=GitHub(pulls=[pull(4)], fail=lambda url: "/pulls/" in url))
        data = E.collect("t", http=GitHub(pulls=[pull(4), pull(5)], fail=lambda url: "/pulls/5" in url))
        self.assertEqual((len(data["items"]), data["missed"]), (1, 1))

    def test_every_fact_has_its_page_check_version_and_time_and_no_vanity_number(self):
        _, data = states([], GitHub(pulls=[pull(4)], repos=[repo()], history={"ada/engine": commits(ME, 20)}))
        for item in data["items"]:
            for fact in item["facts"]:
                self.assertRegex(fact["source_url"], r"^https://github\.com/")
                self.assertEqual(fact["version"], E.VERSION)
                self.assertTrue(fact["observed_at"])
        for fact in (f for item in data["items"] for f in item["facts"]):
            fact.pop("observed_at")         # its microseconds can spell any number
        stored = str(data)
        for value in ("2011-01-01", "4000", "900", "follower", "star", "streak", "kubernetes"):
            self.assertNotIn(value, stored)

    def test_results_from_the_old_check_back_nothing(self):
        old = {"login": "ada", "topics": {"kubernetes": 1}, "languages": {"Python": 2}}
        self.assertEqual(E.match(["Python", "k8s"], old)[0]["state"], "self_attested")

    def test_account_deletion_covers_it(self):
        self.assertIn("work_evidence", account_deletion.BY_CLERK_ID)


if __name__ == "__main__":
    unittest.main()

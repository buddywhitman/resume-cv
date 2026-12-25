"""Evidence for a person's skills from work they can prove is theirs: the first slice of the
evidence ledger (the claim-to-evidence passport).

Source for now: GitHub, read with the token of the account the person signed in with or connected
through Clerk, so nobody can attach somebody else's work. Everything here is counting and string
matching; no model reads anything.

THE RULES
---------
1. OWNERSHIP IS THE NUMERIC ACCOUNT ID. Logins can be renamed and reused.
2. A SKILL IS BACKED BY FILES THE PERSON CHANGED, never by a repository topic, a description or a
   repository's main language: those are labels anyone can type. Lockfiles, vendored, generated and
   minified files do not count.
3. A PULL REQUEST COUNTS when it was merged, its author is this account, and someone else had a say:
   the repository belongs to someone else, or another account merged it.
4. A FORK WITHOUT COMMITS OF ITS OWN IS NOT EVIDENCE. Up to twenty branches are looked at first.
5. ABSENCE IS NOT A MARK AGAINST ANYONE. Thin or unlinked history is "could not tell". A skill we cannot
   see is "self-attested", never "false".
6. EACH FACT CARRIES the page that shows it, the version of the check and when it was read. No account
   age, follower, star or streak number is read into it.
7. NOTHING HERE IS SHOWN TO AN EMPLOYER unless the person shares it (evidence_share.py).
"""
from __future__ import annotations

import json
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

API = "https://api.github.com"
TIMEOUT_S = 10
VERSION = "github-2"
MAX_REQUESTS = 60
MAX_PULLS, MAX_REPOS, MAX_FORKS = 8, 4, 4       # 3 + 8*3 + 4*(3+3) + 4 = 55 requests at most
MAX_COMMITS = 300

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS work_evidence (
    clerk_id   TEXT PRIMARY KEY,
    data       JSONB NOT NULL,
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- Topics and main languages used to count as evidence. They are labels, so they are dropped.
UPDATE work_evidence SET data = data - 'topics' - 'languages' WHERE jsonb_exists_any(data, ARRAY['topics','languages']);
"""

# How people write a skill -> the name used below.
_ALIASES = {"js": "javascript", "node": "javascript", "nodejs": "javascript", "node.js": "javascript",
            "ts": "typescript", "golang": "go", "cpp": "c++", "c plus plus": "c++", "csharp": "c#",
            "react": "react", "reactjs": "react", "react.js": "react", "vuejs": "vue", "vue.js": "vue",
            "k8s": "kubernetes", "postgres": "postgresql", "shell scripting": "shell", "bash": "shell",
            "jupyter": "jupyter notebook", "r_lang": "r", "scikit learn": "scikit-learn", "sklearn": "scikit-learn",
            "torch": "pytorch", "cv2": "opencv", "next.js": "next", "nextjs": "next", "express.js": "express",
            "containerization": "docker", "psycopg2": "postgresql", "psycopg": "postgresql", "pg": "postgresql"}
_EXTENSIONS = {
    "py": "python", "js": "javascript", "jsx": "javascript", "mjs": "javascript", "cjs": "javascript",
    "ts": "typescript", "tsx": "typescript", "go": "go", "rs": "rust", "java": "java", "kt": "kotlin",
    "scala": "scala", "rb": "ruby", "php": "php", "cs": "c#", "cpp": "c++", "cc": "c++", "cxx": "c++", "hpp": "c++",
    "c": "c", "swift": "swift", "sql": "sql", "sh": "shell", "bash": "shell", "r": "r", "jl": "julia",
    "tf": "terraform", "ipynb": "jupyter notebook", "sol": "solidity", "dart": "dart", "ex": "elixir",
    "exs": "elixir", "hs": "haskell", "lua": "lua", "pl": "perl", "html": "html", "css": "css", "scss": "css",
    "vue": "vue", "svelte": "svelte", "v": "verilog", "sv": "systemverilog", "vhd": "vhdl", "proto": "protobuf",
    "graphql": "graphql", "m": "matlab", "tex": "latex"}
_NOT_THEIRS = re.compile(
    r"(^|/)(vendor|vendored|third_party|third-party|node_modules|bower_components|dist|build|out|generated|"
    r"__generated__|__snapshots__|\.yarn)/|\.min\.(js|css)$|\.(lock|snap|map|pb\.go)$|_pb2(_grpc)?\.pyi?$|"
    r"(^|/)(package-lock\.json|yarn\.lock|pnpm-lock\.yaml|npm-shrinkwrap\.json|poetry\.lock|uv\.lock|Cargo\.lock|go\.sum|"
    r"Gemfile\.lock|composer\.lock|Pipfile\.lock)$", re.I)
_TEST = re.compile(r"(^|/)(tests?|__tests__|spec|e2e)/|(^|/)test_[^/]+$|[._-](test|spec)\.[a-z]+$", re.I)
_MANIFEST = re.compile(r"(^|/)(package\.json|requirements[^/]*\.txt|pyproject\.toml|Cargo\.toml|go\.mod|Gemfile|setup\.py)$")
_NAMES = (re.compile(r"^\s*(?:from|import)\s+([A-Za-z_][\w]*)"),
          re.compile(r"""(?:from|require\()\s*["'](@?[\w.-]+)"""),
          re.compile(r"^\s*use\s+([a-z_][\w]*)::"))


class CouldNotRead(Exception):
    """GitHub did not answer, or refused. Says nothing about the person."""


def _http(url: str, token: str, body: dict | None = None):
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body else None, headers={
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
        "User-Agent": "employed", **({"Content-Type": "application/json"} if body else {})})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
        return json.loads(resp.read(8_000_000).decode("utf-8"))


class _Reader:
    """Counts requests and turns every failure into CouldNotRead."""

    def __init__(self, token, http):
        self.token, self.http, self.used, self.lock = token, http, 0, threading.Lock()

    def __call__(self, path, body=None):
        with self.lock:
            if self.used >= MAX_REQUESTS:
                raise CouldNotRead("request limit")
            self.used += 1
        try:
            return self.http(API + path, self.token, body) if body else self.http(API + path, self.token)
        except (urllib.error.URLError, OSError, ValueError) as exc:
            raise CouldNotRead(str(exc)[:120]) from exc

    def graphql(self, query, **variables):
        reply = self("/graphql", {"query": query, "variables": variables})
        if reply.get("errors") or not isinstance(reply.get("data"), dict):
            raise CouldNotRead("graphql")
        return reply["data"]


def _fact(check, fact, url, result="yes"):
    return {"check": check, "version": VERSION, "result": result, "fact": fact, "source_url": url,
            "observed_at": datetime.now(timezone.utc).isoformat()}


def _plural(n, one, many=None):
    return f"{n:,} {one if n == 1 else many or one + 's'}"


def _day(value):
    """7 Jun 2025, from a server-side timestamp."""
    try:
        at = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return "an unknown date"
    return f"{at.day} {at:%b %Y}"


def file_skills(files) -> tuple[dict, list]:
    """({skill: files changed}, the person's own files). Uses the path, and the lines they added."""
    skills, own = {}, []
    for item in files or []:
        path = str(item.get("filename") or "")
        if not path or _NOT_THEIRS.search(path) or item.get("status") == "removed":
            continue
        own.append(path)
        name = path.rsplit("/", 1)[-1]
        added = [line[1:] for line in str(item.get("patch") or "").splitlines()
                 if line.startswith("+") and not line.startswith("+++")]
        seen = set()
        if "." in name and (skill := _EXTENSIONS.get(name.rsplit(".", 1)[-1].lower())):
            seen.add(skill)
        if name.lower().startswith("dockerfile") or name.lower().endswith(".dockerfile"):
            seen.add("docker")
        if "/workflows/" in "/" + path and path.startswith(".github/"):
            seen.add("github actions")
        if name.endswith((".yaml", ".yml")) and any(l.startswith("apiVersion:") for l in added) \
                and any(l.startswith("kind:") for l in added):
            seen.add("kubernetes")
        for line in added[:2000]:
            if _MANIFEST.search(path):
                found = re.match(r"""\s*["']?(@?[A-Za-z][\w./-]*)["']?\s*(?:[:=<>~!\[]|v\d|$)""", line)
                names = [found.group(1)] if found else []
            else:
                names = [m.group(1) for pattern in _NAMES for m in [pattern.search(line)] if m]
            for word in names:
                seen.add(_ALIASES.get(word.lower(), word.lower())[:60])
        for skill in seen:
            skills[skill] = skills.get(skill, 0) + 1
    return dict(sorted(skills.items(), key=lambda kv: (-kv[1], kv[0]))[:120]), own


def _pull(read, me, item):
    """One merged pull request, or None when nobody but the author had a say in it."""
    path = "/repos/" + "/".join(str(item.get("html_url") or "").split("/")[3:5]) + f"/pulls/{int(item['number'])}"
    pull = read(path)
    base = (pull.get("base") or {}).get("repo") or {}
    owner, merger = (base.get("owner") or {}).get("id"), (pull.get("merged_by") or {}).get("id")
    if (pull.get("user") or {}).get("id") != me or not pull.get("merged_at"):
        return None
    if owner == me and merger in (me, None):
        return None
    url, name = pull["html_url"], base.get("full_name") or "a repository"
    skills, own = file_skills(read(path + "/files?per_page=100"))
    when = _day(pull["merged_at"])
    facts = [_fact("merged_pull", f"Merged into {name} on {when}" + (
        ", by another account" if merger not in (me, None) else ", which belongs to someone else"), url)]
    tests = sum(bool(_TEST.search(p)) for p in own)
    facts.append(_fact("size", _plural(len(own), "file") + " changed" + (
        f", {_plural(tests, 'test file')} among them" if tests else ""), url + "/files"))
    try:
        reviewers = {(r.get("user") or {}).get("id") for r in read(path + "/reviews?per_page=100")
                     if (r.get("user") or {}).get("type") != "Bot"} - {me, None}
        facts.append(_fact("reviewed", f"Reviewed by {_plural(len(reviewers), 'other person', 'other people')}"
                           if reviewers else "No recorded review", url))
    except CouldNotRead:
        facts.append(_fact("reviewed", "Reviews could not be read", url, "unknown"))
    return {"kind": "pull", "name": f"{name} PR {pull['number']}", "title": str(pull.get("title") or "")[:160],
            "url": url, "proof_url": url + "/files", "backs": True, "facts": facts, "skills": skills}


_HISTORY = """query($owner:String!,$name:String!,$after:String){repository(owner:$owner,name:$name){
 defaultBranchRef{target{... on Commit{history(first:100,after:$after){pageInfo{hasNextPage endCursor}
 nodes{oid url additions committedDate parents{totalCount} author{user{databaseId}}}}}}}}}"""
_BRANCHES = """query($owner:String!,$name:String!,$me:ID!){repository(owner:$owner,name:$name){
 refs(refPrefix:"refs/heads/",first:20){nodes{name target{... on Commit{history(first:3,author:{id:$me}){
 totalCount nodes{oid url}}}}}}}}"""


def _commit_files(read, full_name, commits):
    skills = {}
    for commit in commits:
        for skill, n in file_skills(read(f"/repos/{full_name}/commits/{commit['oid']}").get("files"))[0].items():
            skills.setdefault(skill, [0, commit["url"]])[0] += n
    return skills


def _repo(read, me, repo):
    """A repository of their own: how much of it they wrote, from at most MAX_COMMITS commits."""
    owner, name = repo["full_name"].split("/", 1)
    commits, after = [], None
    while len(commits) < MAX_COMMITS:
        ref = (read.graphql(_HISTORY, owner=owner, name=name, after=after).get("repository") or {}).get("defaultBranchRef")
        history = ((ref or {}).get("target") or {}).get("history") or {}
        commits += history.get("nodes") or []
        page = history.get("pageInfo") or {}
        after = page.get("endCursor")
        if not page.get("hasNextPage") or not after:
            break
    commits = [c for c in commits if (c.get("parents") or {}).get("totalCount", 1) < 2]
    author = lambda c: ((c.get("author") or {}).get("user") or {}).get("databaseId")
    mine, unlinked = [c for c in commits if author(c) == me], sum(author(c) is None for c in commits)
    url = repo["html_url"]
    page = f"{url}/commits?author={urllib.parse.quote(repo['login'])}"
    item = {"kind": "repository", "name": repo["full_name"], "title": str(repo.get("description") or "")[:160],
            "url": url, "proof_url": page, "backs": False, "facts": [], "skills": {}}
    weeks = len({datetime.fromisoformat(c["committedDate"].replace("Z", "+00:00")).isocalendar()[:2] for c in mine})
    share = len(mine) / len(commits) if commits else 0
    added = sum(c.get("additions") or 0 for c in mine)
    biggest = max((c.get("additions") or 0 for c in mine), default=0) / added if added else 0
    if mine:
        item["facts"].append(_fact("authorship", f"You wrote {len(mine):,} of the last {_plural(len(commits), 'commit')}"
                                   f", dated in {_plural(weeks, 'week')}", page))
    if unlinked:
        item["facts"].append(_fact("unlinked", f"{_plural(unlinked, 'commit')} use an email that is not linked to any "
                                   "GitHub account, so we could not tell who wrote them", url + "/commits", "unknown"))
    if weeks >= 4 and share > .5:
        item["backs"] = True
        if biggest > .8:
            item["facts"].append(_fact("bulk", f"One commit holds {round(biggest * 100)}% of the lines you added", page, "unknown"))
        # The files in their largest commits, leaving out a bulk import when there is anything else.
        ranked = sorted(mine, key=lambda c: -(c.get("additions") or 0))
        found = _commit_files(read, repo["full_name"], (ranked[1:] if biggest > .8 and len(ranked) > 1 else ranked)[:3])
        item["skills"] = {skill: n for skill, (n, _) in found.items()}
        item["skill_urls"] = {skill: link for skill, (_, link) in found.items()}
    else:
        item["facts"].append(_fact("depth", "Too little history to tell more", page, "unknown"))
    return item


def _fork(read, me, node_id, repo):
    """A fork counts only through commits of their own, on any of its first twenty branches."""
    owner, name = repo["full_name"].split("/", 1)
    refs = ((read.graphql(_BRANCHES, owner=owner, name=name, me=node_id).get("repository") or {}).get("refs") or {}).get("nodes") or []
    own = [(ref["name"], (ref.get("target") or {}).get("history") or {}) for ref in refs]
    own = [(branch, history) for branch, history in own if history.get("totalCount")]
    if not own:
        return None
    branch, history = max(own, key=lambda pair: pair[1]["totalCount"])
    commit = history["nodes"][0]
    found = _commit_files(read, repo["full_name"], [commit])
    return {"kind": "fork", "name": repo["full_name"], "title": str(repo.get("description") or "")[:160],
            "url": repo["html_url"], "proof_url": commit["url"], "backs": True,
            "facts": [_fact("fork_commits", f"{_plural(history['totalCount'], 'commit')} of yours on the branch {branch}",
                            f"{repo['html_url']}/commits/{urllib.parse.quote(branch)}?author={urllib.parse.quote(repo['login'])}")],
            "skills": {skill: n for skill, (n, _) in found.items()}}


def collect(token: str, http=_http) -> dict:
    """Everything one refresh reads, in at most MAX_REQUESTS requests. Raises CouldNotRead when GitHub does
    not answer the first questions; a later failure leaves only that item out and says so."""
    read = _Reader(token, http)
    account = read("/user")
    me, login = account.get("id"), account.get("login") or ""
    if not isinstance(me, int):
        raise CouldNotRead("no account id")
    repos = read("/user/repos?affiliation=owner&visibility=public&sort=pushed&per_page=100")
    repos = [{**r, "login": login} for r in repos if not r.get("private") and (r.get("owner") or {}).get("id", me) == me]
    own, forks = [r for r in repos if not r.get("fork")], [r for r in repos if r.get("fork")]
    query = urllib.parse.urlencode({"q": f"type:pr is:merged is:public author:{login}", "sort": "updated", "per_page": 50})
    found = [i for i in read(f"/search/issues?{query}").get("items") or [] if (i.get("user") or {}).get("id") == me]
    # Work in other people's repositories first: it is the evidence someone else already agreed to.
    found.sort(key=lambda i: f"/{login}/".lower() in str(i.get("html_url")).lower())

    missed = 0

    def attempt(job):
        nonlocal missed
        try:
            return job()
        except CouldNotRead:
            missed += 1
            return None

    jobs = ([lambda i=i: _pull(read, me, i) for i in found[:MAX_PULLS]]
            + [lambda r=r: _repo(read, me, r) for r in own[:MAX_REPOS]]
            + [lambda r=r: _fork(read, me, account.get("node_id") or "", r) for r in forks[:MAX_FORKS]])
    with ThreadPoolExecutor(max_workers=6) as workers:
        items = [item for item in workers.map(attempt, jobs) if item]
    if jobs and missed == len(jobs):
        raise CouldNotRead("nothing answered")
    return {"version": VERSION, "id": me, "login": login, "url": account.get("html_url") or "", "items": items,
            "missed": missed, "requests": read.used}


def match(skills: list, data: dict) -> list[dict]:
    """Each skill the person lists, with the work (if any) whose files back it."""
    out = []
    for skill in skills or []:
        key = str(skill).strip().lower()
        key = _ALIASES.get(key, key)
        best = None
        for item in (data.get("items") or []) if data.get("version") == VERSION else []:
            files = item["backs"] and item["skills"].get(key)
            # A pull request someone else accepted comes before the person's own repository.
            if files and (best is None or (item["kind"] == "pull", files) > (best[0]["kind"] == "pull", best[1])):
                best = (item, files)
        row = {"skill": skill, "state": "self_attested", "proof": "", "url": ""}
        if best:
            item, files = best
            row.update(state="corroborated", proof=f"{_plural(files, 'file')} you changed in {item['name']}",
                       url=item.get("skill_urls", {}).get(key) or item["proof_url"])
        out.append(row)
    out.sort(key=lambda r: r["state"] != "corroborated")
    return out


def save(cur, clerk_id: str, data: dict) -> None:
    cur.execute("""INSERT INTO work_evidence (clerk_id, data) VALUES (%s, %s)
                   ON CONFLICT (clerk_id) DO UPDATE SET data = EXCLUDED.data, fetched_at = NOW()""",
                (clerk_id, json.dumps(data)))


def remove(cur, clerk_id: str) -> None:
    cur.execute("DELETE FROM work_evidence WHERE clerk_id = %s", (clerk_id,))


def stored(cur, clerk_id: str):
    """(data, when it was read) or (None, None)."""
    cur.execute("SELECT data, fetched_at FROM work_evidence WHERE clerk_id = %s", (clerk_id,))
    return cur.fetchone() or (None, None)


def view(cur, clerk_id: str) -> dict:
    data, read_at = stored(cur, clerk_id)
    if not data:
        return {"github": None, "skills": []}
    cur.execute("""SELECT p.skills FROM user_preferences p JOIN users u ON u.id = p.user_id
                    WHERE u.clerk_id = %s""", (clerk_id,))
    prefs = cur.fetchone()
    return {"github": {"login": data.get("login"), "url": data.get("url"), "checked_on": read_at.date().isoformat(),
                       "outdated": data.get("version") != VERSION, "missed": data.get("missed") or 0,
                       "items": [{k: item[k] for k in ("kind", "name", "title", "url", "facts")}
                                 for item in data.get("items") or []]},
            "skills": match(list(prefs[0] or []) if prefs else [], data)}

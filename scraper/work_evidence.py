"""Evidence for a person's skills from work they can prove is theirs: the first slice of the
evidence ledger (the claim-to-evidence passport).

Source for now: GitHub, read with the token of the account the person signed in with or connected
through Clerk, so nobody can attach somebody else's work. Everything here is counting and string
matching; no model reads anything.

THE RULES
---------
1. ONLY THE PERSON'S OWN PUBLIC WORK: repositories they own (forks left out) and pull requests
   they authored that were merged.
2. ABSENCE IS NOT A MARK AGAINST ANYONE. A skill we cannot see is "self-attested", never "false".
3. PRIVATE TO THE PERSON. Nothing here is shown to an employer.
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request

API = "https://api.github.com"
TIMEOUT_S = 10

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS work_evidence (
    clerk_id   TEXT PRIMARY KEY,
    data       JSONB NOT NULL,
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""

# How people write a skill -> how GitHub names the language or topic.
_ALIASES = {"js": "javascript", "node": "javascript", "nodejs": "javascript", "node.js": "javascript",
            "ts": "typescript", "golang": "go", "cpp": "c++", "c plus plus": "c++", "csharp": "c#",
            "react": "react", "reactjs": "react", "react.js": "react", "vuejs": "vue", "k8s": "kubernetes",
            "ml": "machine-learning", "postgres": "postgresql", "shell scripting": "shell", "bash": "shell",
            "jupyter": "jupyter notebook", "r_lang": "r"}


def _http(url: str, token: str):
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}",
                                               "Accept": "application/vnd.github+json",
                                               "User-Agent": "employed"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
        return json.loads(resp.read().decode("utf-8"))


def collect(token: str, http=_http) -> dict:
    me = http(f"{API}/user", token)
    login = me.get("login") or ""
    repos = http(f"{API}/user/repos?affiliation=owner&visibility=public&sort=pushed&per_page=100", token)
    own = [r for r in repos if not r.get("fork") and not r.get("private")]
    languages: dict = {}
    topics: dict = {}
    for repo in own:
        if repo.get("language"):
            languages[repo["language"]] = languages.get(repo["language"], 0) + 1
        for topic in repo.get("topics") or []:
            topics[topic.lower()] = topics.get(topic.lower(), 0) + 1
    query = urllib.parse.urlencode({"q": f"type:pr is:merged is:public author:{login}", "per_page": 1})
    merged = http(f"{API}/search/issues?{query}", token).get("total_count", 0) if login else 0
    return {"login": login, "url": me.get("html_url") or "", "repos": len(own),
            "languages": dict(sorted(languages.items(), key=lambda kv: -kv[1])),
            "topics": topics, "merged_prs": int(merged)}


def match(skills: list, data: dict) -> list[dict]:
    """Each skill the person lists, with what (if anything) backs it."""
    languages = {k.lower(): (k, v) for k, v in (data.get("languages") or {}).items()}
    topics = data.get("topics") or {}
    out = []
    for skill in skills or []:
        key = str(skill).strip().lower()
        key = _ALIASES.get(key, key)
        proof = ""
        if key in languages:
            name, n = languages[key]
            proof = f"{n} of your repositories are in {name}" if n > 1 else f"1 of your repositories is in {name}"
        else:
            topic = key.replace(" ", "-")
            if topic in topics:
                n = topics[topic]
                proof = f"tagged on {n} of your repositories" if n > 1 else "tagged on 1 of your repositories"
        out.append({"skill": skill, "state": "corroborated" if proof else "self_attested", "proof": proof})
    out.sort(key=lambda r: r["state"] != "corroborated")
    return out


def save(cur, clerk_id: str, data: dict) -> None:
    cur.execute("""INSERT INTO work_evidence (clerk_id, data) VALUES (%s, %s)
                   ON CONFLICT (clerk_id) DO UPDATE SET data = EXCLUDED.data, fetched_at = NOW()""",
                (clerk_id, json.dumps(data)))


def remove(cur, clerk_id: str) -> None:
    cur.execute("DELETE FROM work_evidence WHERE clerk_id = %s", (clerk_id,))


def view(cur, clerk_id: str) -> dict:
    cur.execute("SELECT data, fetched_at FROM work_evidence WHERE clerk_id = %s", (clerk_id,))
    row = cur.fetchone()
    if not row:
        return {"github": None, "skills": []}
    data = row[0]
    cur.execute("""SELECT p.skills FROM user_preferences p JOIN users u ON u.id = p.user_id
                    WHERE u.clerk_id = %s""", (clerk_id,))
    prefs = cur.fetchone()
    return {"github": {k: data.get(k) for k in ("login", "url", "repos", "merged_prs")}
            | {"languages": list(data.get("languages") or {})[:6], "checked_on": row[1].date().isoformat()},
            "skills": match(list(prefs[0] or []) if prefs else [], data)}

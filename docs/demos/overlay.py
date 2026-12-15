"""Serve an unmerged dashboard_template.html over production for screenshots and recording.

Set DEMO_OVERLAY to the worktree holding the change. Only the hunks that differ from origin/main are
swapped into the live page and app bundle; data and API calls are production's. Nothing is deployed.
"""
import datetime
import difflib
import json
import os
import pathlib
import re
import subprocess

F = "scraper/dashboard_template.html"
URL = re.compile(r"^https://jobs\.guaqai\.me/((\?.*)?(#.*)?|static/app\.[^/]*\.(js|css))$")


def pairs(root):
    old = subprocess.run(["git", "-C", root, "show", "origin/main:" + F], capture_output=True, check=True).stdout.decode("utf-8")
    old = old.replace("\r\n", "\n").split("\n")
    new = (pathlib.Path(root) / F).read_text(encoding="utf-8").replace("\r\n", "\n").split("\n")
    text, spans = "\n".join(old), []
    for g in difflib.SequenceMatcher(None, old, new, autojunk=False).get_grouped_opcodes(2):
        i1, i2, j1, j2 = g[0][1], g[-1][2], g[0][3], g[-1][4]
        # A chunk that occurs twice would patch every copy, so widen it (unchanged lines) until unique.
        while text.count("\n".join(old[i1:i2])) > 1:
            up, down = int(i1 > 0 and j1 > 0), int(i2 < len(old) and j2 < len(new))
            i1, i2, j1, j2 = i1 - up, i2 + down, j1 - up, j2 + down
        while spans and i1 <= spans[-1][1]:
            p1, p2, q1, q2 = spans.pop()
            i1, i2, j1, j2 = min(p1, i1), max(p2, i2), min(q1, j1), max(q2, j2)
        spans.append((i1, i2, j1, j2))
    return [_no_head_end("\n".join(old[i1:i2]), "\n".join(new[j1:j2])) for i1, i2, j1, j2 in spans]


def _no_head_end(a, b):
    """Production's edge injects a script before </head>, so a chunk must not reach across it."""
    a1, cut, a2 = a.partition("\n</head>")
    b1, _, b2 = b.partition("\n</head>")
    return (a1, b1) if cut and a2 == b2 else (a, b)


def attach(ctx):
    root = os.environ.get("DEMO_OVERLAY")
    if not root:
        return
    todo = pairs(root)

    def patch(route):
        r = route.fetch(timeout=120000)
        body = r.text().replace("\r\n", "\n")
        for a, b in todo:
            body = body.replace(a, b)
        route.fulfill(response=r, body=body)

    ctx.route(URL, patch)


# Backend fixes in the same unmerged branch, applied to production's answers so the screen matches it.
VISA_RETAG = "2026-12-09"      # intel.VISA_RETAG_DAYS
WELL_READ = "2026-10-02"       # first panel day at 40% of current coverage (labour_market.growth_map)


def _short_history(o, days):
    if isinstance(o, dict):
        for k in list(o):
            if k == "growth_%dd" % days and o[k] is not None:
                o[k], o["growth_%dd_flag" % days] = None, "short_history"
            else:
                _short_history(o[k], days)
    elif isinstance(o, list):
        for x in o:
            _short_history(x, days)


def _fix(url, d):
    """Apply one fix to one decoded answer `d` for the API path in `url`; mutate in place."""
    today = datetime.date.today()
    if not isinstance(d, dict):
        return
    if "visa_series" in url and isinstance(d.get("series"), list):
        d["series"] = [r for r in d["series"] if VISA_RETAG <= str(r.get("d"))[:10] < today.isoformat()]
        d.update(retag_days=[VISA_RETAG], valid_from=VISA_RETAG, note="Visa tagging changed on " + VISA_RETAG +
                 ", so the line starts there; earlier days used different rules and are not comparable.")
    elif "lm_radar" in url and isinstance(d.get("entrants"), list):
        # ponytail: approximates PR #691's new_board exclusion, which needs the server's board history;
        # a theme entrant with hundreds of first-seen roles in one window is a board we just started reading.
        d["entrants"] = [e for e in d["entrants"] if (e.get("matching_roles") or 0) < 300]
    elif isinstance(d.get("weeks"), list) and "history_starts" in d:      # lm_flow: history from the first well-read week
        k = next((i for i, w in enumerate(d["weeks"]) if w >= WELL_READ), 0)
        if k:
            d["weeks"] = d["weeks"][k:]
            d["history_starts"] = max(d["history_starts"], d["weeks"][0])
            for s in d.get("series") or []:
                s["values"] = (s.get("values") or [])[k:]
    elif (today - datetime.timedelta(days=90)).isoformat() < WELL_READ:
        _short_history(d, 90)


def api_fix(url, body):
    if not os.environ.get("DEMO_OVERLAY") or "/intel/" not in url:
        return body
    try:
        d = json.loads(body)
    except Exception:
        return body
    if "/intel/batch" in url and isinstance(d.get("items"), dict):
        for k, it in d["items"].items():          # batched calls: key is "lm_flow?level=entry&..."
            if isinstance(it, dict):
                _fix(k, it.get("data"))
    else:
        _fix(url, d)
    return json.dumps(d).encode()

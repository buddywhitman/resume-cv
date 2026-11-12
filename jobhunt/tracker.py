#!/usr/bin/env python3
"""Job queue for the job-hunt routines. One JSON file per role on the `jobhunt-state` branch.

    python jobhunt/tracker.py init                      # check out the state branch into .jobhunt-state/
    python jobhunt/tracker.py sync [-m "message"]       # pull, commit and push state
    python jobhunt/tracker.py ingest rows.json --source employed    # add + score a batch (list of posting dicts)
    python jobhunt/tracker.py add --url U --title T --company C [--location L] [--source manual]
    python jobhunt/tracker.py list [--status scored] [--tier deep] [--limit 20]
    python jobhunt/tracker.py show <id>
    python jobhunt/tracker.py set <id> key=value [...]  # e.g. status=applied note="confirmation page seen"
    python jobhunt/tracker.py packet <id> [--overrides o.yaml] [--reviewed]   # fetch JD + tailor → applications/<id>/
    python jobhunt/tracker.py run-mass [--limit 25]     # packet every scored mass-tier role, newest first
    python jobhunt/tracker.py stats

Statuses: new → scored | skipped → tailored | held → applied → (acknowledged | assessment | interview | offer | rejected | ghosted)
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.parse

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kb  # noqa: E402
import fetch_jd  # noqa: E402

STATE = os.environ.get("JOBHUNT_STATE") or os.path.join(kb.ROOT, ".jobhunt-state")
JOBS, APPS = os.path.join(STATE, "jobs"), os.path.join(STATE, "applications")
NOW = lambda: dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: E731


def sh(cmd, cwd=None, check=True):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise SystemExit("command failed: %s\n%s" % (" ".join(cmd), (r.stderr or r.stdout)[-600:]))
    return r


def init():
    if os.path.isdir(os.path.join(STATE, "jobs")):
        print("state already at", STATE)
        return
    sh(["git", "fetch", "origin", "jobhunt-state"], cwd=kb.ROOT)
    sh(["git", "worktree", "prune"], cwd=kb.ROOT)
    r = sh(["git", "worktree", "add", "-B", "jobhunt-state", STATE, "origin/jobhunt-state"], cwd=kb.ROOT, check=False)
    if r.returncode != 0:
        raise SystemExit("could not create the state worktree: " + r.stderr[-400:])
    print("state checked out at", STATE)


def sync(message):
    sh(["git", "add", "-A"], cwd=STATE)
    if sh(["git", "status", "--porcelain"], cwd=STATE).stdout.strip():
        sh(["git", "commit", "-q", "-m", message], cwd=STATE)
    for attempt in range(4):
        sh(["git", "pull", "-q", "--rebase", "origin", "jobhunt-state"], cwd=STATE, check=False)
        r = sh(["git", "push", "-q", "origin", "HEAD:jobhunt-state"], cwd=STATE, check=False)
        if r.returncode == 0:
            print("state synced")
            return
    raise SystemExit("push failed: " + r.stderr[-400:])


def canon(url):
    u = urllib.parse.urlparse(url.strip())
    q = [(k, v) for k, v in urllib.parse.parse_qsl(u.query) if not re.match(r"utm_|gh_src|source|ref|lever-|src", k)]
    return urllib.parse.urlunparse((u.scheme or "https", u.netloc.lower(), u.path.rstrip("/"), "", urllib.parse.urlencode(q), ""))


def job_id(url):
    return hashlib.sha1(canon(url).encode()).hexdigest()[:10]


def path(jid):
    return os.path.join(JOBS, jid + ".json")


def load(jid):
    with open(path(jid), encoding="utf-8") as f:
        return json.load(f)


def save(job):
    job["updated_at"] = NOW()
    os.makedirs(JOBS, exist_ok=True)
    with open(path(job["id"]), "w", encoding="utf-8") as f:
        json.dump(job, f, indent=1, ensure_ascii=False, sort_keys=True)


def all_jobs():
    if not os.path.isdir(JOBS):
        return []
    out = []
    for fn in os.listdir(JOBS):
        if fn.endswith(".json"):
            with open(os.path.join(JOBS, fn), encoding="utf-8") as f:
                out.append(json.load(f))
    return out


def targets():
    with open(os.path.join(kb.HERE, "targets.yaml"), encoding="utf-8") as f:
        return yaml.safe_load(f)["targets"]


def match_target(company):
    c = re.sub(r"[^a-z0-9]", "", (company or "").lower())
    for t in targets():
        for name in [t["name"]] + (t.get("aliases") or []):
            n = re.sub(r"[^a-z0-9]", "", name.lower())
            if n and (c == n or (len(n) > 4 and n in c)):
                return t
    return None


def score(job):
    """Fit score 0-100 with reasons, and the tier. Deterministic; the scout may override with a note."""
    T = kb.config()["targeting"]
    tiers = kb.config()["tiers"]
    title = job.get("title") or ""
    tl = title.lower()
    reasons, total = [], 0
    target = match_target(job.get("company"))
    if any(x.lower() in (job.get("company") or "").lower() for x in T["exclude_companies"]):
        return 0, "skip", ["own employer"], None
    if re.search(T["exclude_title_regex"], tl) and not re.search(r"junior|new grad|intern|early|associate", tl):
        return 0, "skip", ["title outside target seniority/function"], None

    fams = [f["name"] for f in T["role_families"]]
    fam = kb.role_family(title)
    fam_pts = {0: 35, 1: 35, 2: 35, 3: 30, 4: 32, 5: 32, 6: 22, 7: 26, 8: 26}
    pts = fam_pts.get(fams.index(fam), 20) if fam else 6
    total += pts
    reasons.append("role family: %s (+%d)" % (fam or "none", pts))

    rt, yoe = job.get("role_type"), job.get("yoe_min")
    yoe = int(yoe) if str(yoe or "").isdigit() else None
    max_yoe = T["seniority"]["stretch_yoe_for_deep_targets"] if target else T["seniority"]["max_yoe_required"]
    if yoe is not None and yoe > max_yoe:
        return 0, "skip", ["asks for %d+ years" % yoe], None
    if rt in T["seniority"]["accept_role_types"]:
        pts = 25
    elif rt in ("senior", "lead_exec"):
        return 0, "skip", ["seniority: %s" % rt], None
    else:
        pts = 16 if (yoe is None or yoe <= 2) else 8
    total += pts
    reasons.append("seniority %s, yoe_min %s (+%d)" % (rt, yoe, pts))

    scope, loc = (job.get("location_scope") or "").lower(), (job.get("location") or "")
    remote = (job.get("work_mode") or job.get("work_arrangement")) == "remote" or scope == "remote" or re.search(r"\bremote\b", loc, re.I)
    if remote:
        pts, why = 20, "remote"
    elif scope == "india" or re.search(r"india|bengaluru|bangalore|hyderabad|pune|gurgaon|gurugram|noida|mumbai|chennai", loc, re.I):
        blr = any(c.lower() in loc.lower() for c in T["location"]["india_onsite_cities"])
        pts, why = (20, "Bengaluru on-site") if blr else (13, "India on-site, not Bengaluru")
    else:
        visa = job.get("visa_supported") is True or float(job.get("visa_likelihood") or 0) >= 0.6
        pts, why = (13, "abroad, sponsorship likely") if visa else (5, "abroad, no sponsorship signal")
    total += pts
    reasons.append("location: %s (+%d)" % (why, pts))

    stack = " ".join(job.get("tech_stack") or [])
    if stack:
        hits = kb.find_skills(stack)
        pts = min(15, 3 * len(hits))
        reasons.append("stack overlap: %s (+%d)" % (", ".join(sorted(h["form"] for h in hits.values()))[:80], pts))
    else:
        pts = 8
    total += pts
    if target:
        total += 15
        reasons.append("deep target: %s (+15)" % target["name"])
    total = min(100, total)
    if target and total >= tiers["skip_below"] - 10:
        tier = "deep"
    elif total >= 85 and fam in fams[:4] and job.get("stage_ok"):
        tier = "deep"
    elif total >= tiers["skip_below"]:
        tier = "mass"
    else:
        tier = "skip"
    return total, tier, reasons, (kb.pick_tracks(title)[0] if fam else None)


def add(row, source):
    url = row.get("url") or row.get("apply_url")
    if not url:
        return None, False
    jid = job_id(url)
    if os.path.exists(path(jid)):
        return jid, False
    key = re.sub(r"[^a-z0-9]", "", ((row.get("company") or "") + (row.get("title") or "")).lower())
    for j in all_jobs():   # same role re-posted on another board or location
        if key and key == j.get("dedupe_key") and j.get("status") not in ("skipped",):
            return j["id"], False
    job = {"id": jid, "url": canon(url), "source": source, "first_seen": NOW(), "dedupe_key": key, "history": [],
           **{k: row.get(k) for k in ("company", "title", "location", "location_scope", "role_type", "yoe_min", "employment_type",
                                      "tech_stack", "posted_at", "visa_supported", "visa_likelihood", "category_path") if row.get(k) is not None}}
    job["work_mode"] = row.get("work_mode") or row.get("work_arrangement")
    job["ats"] = fetch_jd.detect(url)[0]
    job["score"], job["tier"], job["reasons"], job["track"] = score(job)
    job["status"] = "skipped" if job["tier"] == "skip" else "scored"
    save(job)
    return jid, True


def set_fields(jid, pairs):
    job = load(jid)
    for p in pairs:
        k, v = p.split("=", 1)
        if k == "status" and v != job.get("status"):
            job.setdefault("history", []).append({"at": NOW(), "from": job.get("status"), "to": v})
        try:
            v = json.loads(v)
        except ValueError:
            pass
        job[k] = v
    save(job)
    return job


def packet(jid, overrides=None, reviewed=False):
    job = load(jid)
    out = os.path.join(APPS, jid)
    os.makedirs(out, exist_ok=True)
    jd = fetch_jd.fetch(job["url"])
    if len(jd["text"]) < 300:
        set_fields(jid, ["status=held", "hold_reason=could not read the job description (%s)" % jd.get("api_error", "page text too short")])
        return False
    with open(os.path.join(out, "jd.md"), "w", encoding="utf-8") as f:
        f.write("# %s\n%s · %s\n%s\n\n%s\n" % (jd["title"] or job["title"], job.get("company"), jd["location"] or job.get("location"), job["url"], jd["text"]))
    with open(os.path.join(out, "questions.json"), "w", encoding="utf-8") as f:
        json.dump(jd["questions"], f, indent=1, ensure_ascii=False)
    scope = (job.get("location_scope") or "").lower()
    geo = "india" if scope == "india" else (scope if scope in ("us", "uk", "ca") else "remote")
    mode = "remote" if (job.get("work_mode") == "remote" or scope == "remote") else "onsite"
    cmd = [sys.executable, os.path.join(kb.HERE, "tailor.py"), "--title", job["title"], "--company", job.get("company") or "",
           "--jd", os.path.join(out, "jd.md"), "--out", out, "--geo", geo, "--work-mode", mode]
    ov = overrides or (os.path.join(out, "overrides.yaml") if os.path.exists(os.path.join(out, "overrides.yaml")) else None)
    if ov:
        cmd += ["--overrides", ov]
    if reviewed:
        cmd += ["--reviewed"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    line = (r.stdout.strip().splitlines() or ["{}"])[-1]
    try:
        res = json.loads(line)
    except ValueError:
        res = {"gate": "HOLD: tailor crashed: " + r.stderr[-300:]}
    ok = r.returncode == 0
    set_fields(jid, ["status=%s" % ("tailored" if ok else "held"), "gate=%s" % json.dumps(res.get("gate")),
                     "coverage=%s" % json.dumps(res.get("coverage")), "packet=applications/%s" % jid,
                     "hold_reason=%s" % json.dumps("" if ok else res.get("gate"))])
    print(jid, job.get("company"), "|", job["title"], "→", res.get("gate"))
    return ok


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")
    p = sub.add_parser("sync"); p.add_argument("-m", default="jobhunt: state update")
    p = sub.add_parser("ingest"); p.add_argument("file"); p.add_argument("--source", default="employed")
    p = sub.add_parser("add")
    for a in ("url", "title", "company"):
        p.add_argument("--" + a, required=True)
    for a in ("location", "source", "role_type", "work_mode", "location_scope"):
        p.add_argument("--" + a)
    p = sub.add_parser("list"); p.add_argument("--status"); p.add_argument("--tier"); p.add_argument("--limit", type=int, default=50)
    p = sub.add_parser("show"); p.add_argument("id")
    p = sub.add_parser("set"); p.add_argument("id"); p.add_argument("pairs", nargs="+")
    p = sub.add_parser("packet"); p.add_argument("id"); p.add_argument("--overrides"); p.add_argument("--reviewed", action="store_true")
    p = sub.add_parser("run-mass"); p.add_argument("--limit", type=int)
    sub.add_parser("stats")
    a = ap.parse_args()

    if a.cmd == "init":
        return init()
    if a.cmd == "sync":
        return sync(a.m)
    if a.cmd == "ingest":
        rows = json.load(open(a.file, encoding="utf-8"))
        rows = rows.get("jobs", rows) if isinstance(rows, dict) else rows
        new = [add(r, a.source) for r in rows]
        fresh = [load(j) for j, isnew in new if isnew]
        print(json.dumps({"rows": len(rows), "new": len(fresh),
                          "deep": [(j["id"], j["company"], j["title"], j["score"]) for j in fresh if j["tier"] == "deep"],
                          "mass": len([j for j in fresh if j["tier"] == "mass"]), "skipped": len([j for j in fresh if j["tier"] == "skip"])}, ensure_ascii=False))
    elif a.cmd == "add":
        row = {k: getattr(a, k) for k in ("url", "title", "company", "location", "role_type", "work_mode", "location_scope")}
        jid, isnew = add(row, a.source or "manual")
        print(json.dumps({"id": jid, "new": isnew, **({k: load(jid)[k] for k in ("score", "tier", "status", "reasons")} if jid else {})}, ensure_ascii=False))
    elif a.cmd == "list":
        jobs = [j for j in all_jobs() if (not a.status or j.get("status") == a.status) and (not a.tier or j.get("tier") == a.tier)]
        jobs.sort(key=lambda j: (-(j.get("score") or 0), j.get("first_seen")))
        for j in jobs[: a.limit]:
            print("%s | %3s | %-5s | %-9s | %-8s | %s | %s | %s" % (j["id"], j.get("score"), j.get("tier"), j.get("status"), j.get("ats"),
                                                                 j.get("company"), j.get("title"), j.get("location")))
    elif a.cmd == "show":
        print(json.dumps(load(a.id), indent=1, ensure_ascii=False))
    elif a.cmd == "set":
        print(json.dumps({k: v for k, v in set_fields(a.id, a.pairs).items() if k in ("id", "status", "tier", "score")}))
    elif a.cmd == "packet":
        sys.exit(0 if packet(a.id, a.overrides, a.reviewed) else 2)
    elif a.cmd == "run-mass":
        cap = a.limit or kb.config()["tiers"]["mass"]["max_new_per_day"]
        todo = sorted([j for j in all_jobs() if j.get("status") == "scored" and j.get("tier") == "mass"], key=lambda j: -(j.get("score") or 0))[:cap]
        done = sum(1 for j in todo if packet(j["id"]))
        print(json.dumps({"attempted": len(todo), "passed_gate": done, "held": len(todo) - done}))
    elif a.cmd == "stats":
        from collections import Counter
        jobs = all_jobs()
        print(json.dumps({"total": len(jobs), "by_status": Counter(j.get("status") for j in jobs), "by_tier": Counter(j.get("tier") for j in jobs),
                          "applied_by_track": Counter(j.get("track") for j in jobs if j.get("applied_at")),
                          "responses": Counter(j.get("status") for j in jobs if j.get("status") in ("acknowledged", "assessment", "interview", "offer", "rejected"))}, indent=1))


if __name__ == "__main__":
    main()

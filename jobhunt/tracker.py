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

    python jobhunt/tracker.py check [--limit N]         # read descriptions, apply the eligibility rules (no model calls)
    python jobhunt/tracker.py stage "Company" --stage "Series B" --kind startup --source URL
    python jobhunt/tracker.py elig <id>                 # explain one role's eligibility verdict

Statuses: new → scored | needs_check | watch | skipped | overflow → tailored | held → applied → (acknowledged | assessment | interview | offer | rejected | ghosted)
  needs_check = eligibility undecided (description unread or funding stage not on file); watch = right role, wrong timing; never packeted.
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

import eligibility  # noqa: E402

INDIA = eligibility.INDIA


def jd_blockers(text, job):
    """Kept for callers: the reasons the eligibility gate gives for a hard 'no' on this description."""
    e = eligibility.check(job, text)
    return [r.split(": ", 1)[1] for r in e["reasons"] if r.startswith("no:")] if e["verdict"] == "no" else []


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


SHARED_DICTS = ("companies.json", "boards.json", "sweep.json")          # key → value files that several routines append to
STATUS_RANK = ["skipped", "closed", "new", "needs_check", "watch", "overflow", "scored", "held", "tailored", "dry_run_ok", "applied",
               "acknowledged", "ghosted", "rejected", "assessment", "interview", "offer"]


def _g(*args):
    return subprocess.run(["git", *args], cwd=STATE, capture_output=True, text=True)


def _show_json(ref, rel):
    r = _g("show", "%s:%s" % (ref, rel))
    try:
        return json.loads(r.stdout) if r.returncode == 0 else None
    except ValueError:
        return None


def _merge_remote():
    """Bring in what other routines pushed. Never leaves the worktree mid-merge: shared dictionaries are unioned,
    a role edited on both sides keeps the copy that is further along (applied beats tailored), anything else keeps ours."""
    base = _g("merge-base", "HEAD", "FETCH_HEAD").stdout.strip()
    ours_head = _g("rev-parse", "HEAD").stdout.strip()
    changed = lambda ref: set(_g("diff", "--name-only", base, ref).stdout.split()) if base else set()
    both = changed("HEAD") & changed("FETCH_HEAD")
    r = _g("merge", "--no-edit", "-q", "-X", "ours", "FETCH_HEAD")
    if r.returncode != 0:                      # delete/modify and similar: keep our side of each conflicted path
        for rel in _g("diff", "--name-only", "--diff-filter=U").stdout.split():
            if _g("checkout", "--ours", "--", rel).returncode != 0:
                _g("rm", "-q", "--cached", rel)
        _g("add", "-A")
        _g("commit", "-q", "--no-edit")
    for rel in SHARED_DICTS:
        ours, theirs = _show_json(ours_head, rel) or {}, _show_json("FETCH_HEAD", rel) or {}
        merged = dict(theirs)
        merged.update({k: v for k, v in ours.items() if v is not None or k not in theirs})
        if merged:
            json.dump(merged, open(os.path.join(STATE, rel), "w", encoding="utf-8"), indent=1, sort_keys=True, ensure_ascii=False)
    rank = lambda j: (STATUS_RANK.index(j.get("status")) if j.get("status") in STATUS_RANK else 0, j.get("updated_at") or "")
    for rel in both:
        if rel.startswith("jobs/") and rel.endswith(".json"):
            ours, theirs = _show_json(ours_head, rel), _show_json("FETCH_HEAD", rel)
            if ours and theirs:
                json.dump(max(ours, theirs, key=rank), open(os.path.join(STATE, rel), "w", encoding="utf-8"), indent=1, ensure_ascii=False, sort_keys=True)
    for fn in os.listdir(JOBS) if os.path.isdir(JOBS) else []:     # a line-level merge must never leave a broken record behind
        try:
            json.load(open(os.path.join(JOBS, fn), encoding="utf-8"))
        except ValueError:
            _g("checkout", ours_head, "--", "jobs/" + fn)
    _g("add", "-A")
    if _g("status", "--porcelain").stdout.strip():
        _g("commit", "-q", "-m", "merge state from another routine")


def sync(message):
    _g("rebase", "--abort")                    # leftovers from a run that died mid-sync
    _g("merge", "--abort")
    if not os.path.exists(os.path.join(STATE, ".gitattributes")):
        open(os.path.join(STATE, ".gitattributes"), "w").write("*.md merge=union\n")
    _g("add", "-A")
    if _g("status", "--porcelain").stdout.strip():
        r = _g("commit", "-q", "-m", message)
        if r.returncode != 0:
            raise SystemExit("commit failed: " + (r.stderr or r.stdout)[-400:])
    err = ""
    for attempt in range(4):
        if _g("fetch", "-q", "origin", "jobhunt-state").returncode == 0 and _g("rev-list", "--count", "HEAD..FETCH_HEAD").stdout.strip() not in ("", "0"):
            _merge_remote()
        r = _g("push", "-q", "origin", "HEAD:jobhunt-state")
        err = r.stderr
        if r.returncode == 0:
            _g("fetch", "-q", "origin", "jobhunt-state")
            if _g("rev-parse", "HEAD").stdout == _g("rev-parse", "FETCH_HEAD").stdout:
                print("state synced at", _g("rev-parse", "--short", "HEAD").stdout.strip())
                return
        import time
        time.sleep(2 * (attempt + 1))
    raise SystemExit("state NOT synced (push failed): " + err[-400:])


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
    tmp = path(job["id"]) + ".tmp"              # write-then-rename: another routine reading the queue never sees half a file
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(job, f, indent=1, ensure_ascii=False, sort_keys=True)
    os.replace(tmp, path(job["id"]))


def all_jobs():
    if not os.path.isdir(JOBS):
        return []
    out = []
    for fn in os.listdir(JOBS):
        if fn.endswith(".json"):
            try:
                with open(os.path.join(JOBS, fn), encoding="utf-8") as f:
                    out.append(json.load(f))
            except (ValueError, OSError):
                continue                         # being written by another process right now; it will be there on the next pass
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
        return 0, "skip", ["excluded company (own employer or job aggregator)"], None
    junior_marker = re.search(r"junior|new grad|\bncg\b|new college grad|fresher|\bintern|early career|university|graduate|trainee|pre-?doc|fellow|resident|\bsde[- ]?(1|i)\b|engineer (1|i)\b|associate (software|engineer|member)|entry[- ]level", tl)
    hard = re.search(r"sales|recruit|marketing|account executive|customer success|support engineer|technical support|architect|\bit (systems|support|engineer|admin)|technical (writer|documentation)|documentation|customer experience|onboarding|\bexpert\b|annotat|tutor|\btrainer|evaluation\)|partner|strategist|mandarin|japanese|korean|spanish|speaking|manager|director|head of|\bvp\b|phd|postdoc|federal|public sector|clearance|data scientist, capacity", tl)
    if hard or (re.search(T["exclude_title_regex"], tl) and not junior_marker):
        return 0, "skip", ["title outside target seniority/function"], None

    fams = [f["name"] for f in T["role_families"]]
    fam = kb.role_family(title)
    fam_pts = {0: 35, 1: 35, 2: 35, 3: 30, 4: 32, 5: 32, 6: 22, 7: 26, 8: 26}
    pts = fam_pts.get(fams.index(fam), 20) if fam else 6
    total += pts
    reasons.append("role family: %s (+%d)" % (fam or "none", pts))

    rt, yoe = job.get("role_type"), job.get("yoe_min")
    yoe = int(yoe) if str(yoe or "").isdigit() else None
    max_yoe = min(T["seniority"]["stretch_yoe_for_deep_targets"], T["seniority"]["max_yoe_required"])
    # Listing estimates (Employed's yoe_min) are only skipped when clearly senior; the eligibility check reads the posting itself.
    if yoe is not None and yoe > max_yoe:
        return 0, "skip", ["asks for %d+ years" % yoe], None
    if rt in T["seniority"]["accept_role_types"] or junior_marker:
        pts = 25
    elif rt in ("senior", "lead_exec"):
        return 0, "skip", ["seniority: %s" % rt], None
    else:
        pts = 16 if (yoe is None or yoe <= 2) else 8
    total += pts
    reasons.append("seniority %s, yoe_min %s (+%d)" % (rt, yoe, pts))

    scope, loc = (job.get("location_scope") or "").lower(), (job.get("location") or "")
    flag = (job.get("work_mode") or job.get("work_arrangement")) == "remote"
    india = scope == "india" or bool(INDIA.search(loc))
    text_remote = bool(re.search(r"\bremote\b|anywhere|worldwide|distributed", loc, re.I)) or scope == "remote" or (flag and not loc.strip())
    rest = re.sub(r"remote|friendly|office|hybrid|travel.required|[^a-z ]", " ", loc.lower()).strip()
    if text_remote and (india or not rest or re.search(r"\b(apac|asia|global|worldwide|anywhere|international)\b", rest)):
        pts, why = 20, "remote, open to India"
    elif text_remote:
        pts, why = 14, "remote, listed for %s: open through the contractor route unless the description closes it" % rest[:30]
    elif india:
        blr = any(c.lower() in loc.lower() for c in T["location"]["india_onsite_cities"])
        pts, why = (20, "Bengaluru on-site") if blr else (13, "India on-site, not Bengaluru")
    else:
        visa = job.get("visa_supported") is True
        policy = T["location"].get("abroad_onsite", "sponsorship_stated")
        if policy == "never":
            return 0, "skip", ["on-site abroad (config targeting.location.abroad_onsite: never)"], None
        pts, why = (13, "abroad, sponsorship stated") if visa else (5, "abroad on-site: needs stated sponsorship (checked against the description)")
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


def apply_caps():
    """Per company keep the best N open roles per tier; the rest become `overflow` (re-queued when a slot frees)."""
    caps = kb.config()["targeting"].get("per_company_open_cap", {"deep": 3, "mass": 2})
    by = {}
    for j in all_jobs():
        if j.get("tier") in caps and j.get("status") in ("scored", "overflow"):
            by.setdefault((re.sub(r"[^a-z0-9]", "", (j.get("company") or "").lower()), j["tier"]), []).append(j)
    active = {}
    for j in all_jobs():
        if j.get("status") in ("tailored", "held", "ready", "applied"):
            k = re.sub(r"[^a-z0-9]", "", (j.get("company") or "").lower())
            active[k] = active.get(k, 0) + 1
    changed = 0
    for (comp, tier), jobs in by.items():
        jobs.sort(key=lambda j: (-(j.get("score") or 0), j.get("first_seen") or ""))
        room = max(0, caps[tier] - active.get(comp, 0))
        for i, j in enumerate(jobs):
            want = "scored" if i < room else "overflow"
            if j["status"] != want:
                j["status"] = want
                save(j)
                changed += 1
    return changed


def rescore():
    n = 0
    for j in all_jobs():
        if j.get("status") not in ("scored", "skipped", "overflow", "new", "needs_check", "watch", "tailored", "held"):
            continue
        sc, tier, reasons, track = score(j)
        if j.get("status") in ("tailored", "held"):          # packet already built: only a rule that now excludes the role changes it
            if tier == "skip":
                j.update(score=sc, tier=tier, reasons=reasons, status="skipped", hold_reason="no longer matches targeting: " + "; ".join(reasons[:1]))
                save(j)
                n += 1
            continue
        st = "skipped" if tier == "skip" else "scored"
        if (sc, tier, st) != (j.get("score"), j.get("tier"), j.get("status") if j.get("status") != "overflow" else "scored"):
            n += 1
        j.update(score=sc, tier=tier, reasons=reasons, track=track, status=st)
        if tier != "skip":
            p = jd_path(j["id"])
            gate(j, open(p, encoding="utf-8").read() if os.path.exists(p) else None)
        save(j)
    return n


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
    for k in ("stage", "company_kind", "pay_note"):
        if row.get(k):
            job[k] = row[k]
    job["score"], job["tier"], job["reasons"], job["track"] = score(job)
    job["status"] = "skipped" if job["tier"] == "skip" else "scored"
    text = row.get("_jd") if len(row.get("_jd") or "") >= 300 else None
    if job["tier"] != "skip":
        gate(job, text)
    if job["status"] == "skipped" and source.startswith("board:"):
        return jid, False            # don't store skipped rows from bulk board reads; keeps the state branch small
    if text and job["status"] != "skipped":      # keep the description the board already gave us
        os.makedirs(os.path.join(APPS, jid), exist_ok=True)
        with open(jd_path(jid), "w", encoding="utf-8") as f:
            f.write("# %s\n%s · %s\n%s\n\n%s\n" % (job["title"], job.get("company"), job.get("location"), job["url"], text))
    save(job)
    return jid, True


ELIG_STATUS = {"ok": "scored", "stretch": "scored", "watch": "watch", "unknown": "needs_check", "no": "skipped"}


def gate(job, text=None):
    """Run the eligibility rules and set status from the verdict. `text` is the description when we already have it."""
    e = eligibility.check(job, text)
    job["elig"] = dict({k: e[k] for k in ("verdict", "reasons", "needs", "checked_with_jd")}, remote=e["facts"].get("remote"), contractor_route=e["facts"].get("contractor_route"))
    job["status"] = ELIG_STATUS[e["verdict"]]
    if e["verdict"] == "no":
        job["tier_before_gate"], job["tier"] = job.get("tier"), "skip"
    return e


def jd_path(jid):
    return os.path.join(APPS, jid, "jd.md")


def read_jd(job, max_age_days=5, need_questions=False):
    """Description text for a job: the cached copy if fresh, else fetched from the posting (plain HTTP, no model)."""
    p = jd_path(job["id"])
    fresh = os.path.exists(p) and (dt.datetime.now().timestamp() - os.path.getmtime(p)) < max_age_days * 86400
    if fresh and (not need_questions or os.path.exists(os.path.join(os.path.dirname(p), "questions.json"))):
        return open(p, encoding="utf-8").read(), None
    jd = fetch_jd.fetch(job["url"])
    if len(jd["text"]) < 300:
        return None, jd.get("api_error", "page text too short")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write("# %s\n%s · %s\n%s\n\n%s\n" % (jd["title"] or job["title"], job.get("company"), jd["location"] or job.get("location"), job["url"], jd["text"]))
    with open(os.path.join(os.path.dirname(p), "questions.json"), "w", encoding="utf-8") as f:
        json.dump(jd["questions"], f, indent=1, ensure_ascii=False)
    return open(p, encoding="utf-8").read(), None


def prune():
    """Drop ineligible rows that came from bulk board reads and never had a packet: they are re-evaluated for free on the next read."""
    import shutil
    n = 0
    for j in all_jobs():
        if j.get("status") == "skipped" and str(j.get("source") or "").startswith("board:") and not j.get("gate") and not j.get("applied_at"):
            os.remove(path(j["id"]))
            shutil.rmtree(os.path.join(APPS, j["id"]), ignore_errors=True)
            n += 1
    return n


def check_pending(limit=200, recheck=False):
    """Read the description of every queued role not yet checked against it and apply the eligibility rules."""
    out = {"checked": 0, "ok": 0, "stretch": 0, "watch": 0, "no": 0, "unknown": 0, "unreadable": 0, "needs_stage": []}
    todo = [j for j in all_jobs() if j.get("status") in ("scored", "overflow", "needs_check", "watch", "tailored", "held")
            and not j.get("forced")      # the owner asked for this role past a gate "no": a recheck must not undo it
            and (recheck or not (j.get("elig") or {}).get("checked_with_jd") or (j.get("elig") or {}).get("needs"))]
    for j in sorted(todo, key=lambda j: -(j.get("score") or 0))[:limit]:
        text, err = read_jd(j)
        if text is None:
            out["unreadable"] += 1
            j["jd_failures"] = int(j.get("jd_failures") or 0) + 1
            j["elig"] = {"verdict": "unknown", "reasons": ["unknown: could not read the description (%s)" % err], "needs": ["jd"], "checked_with_jd": False}
            j["status"] = "closed" if j["jd_failures"] >= 2 else "needs_check"     # unreadable on two runs: the posting is gone
            save(j)
            continue
        before = j["status"]
        e = gate(j, text)
        if before in ("overflow", "tailored") and j["status"] == "scored":
            j["status"] = before                   # still eligible: keep its place (and its packet)
        elif before == "held" and j["status"] == "scored" and not str(j.get("hold_reason") or "").startswith("JD blocker"):
            j["status"] = "held"                   # held for another reason (form question, sign-in): leave it held
        save(j)
        out["checked"] += 1
        out[e["verdict"]] += 1
        if "stage" in e["needs"] and j.get("company") not in out["needs_stage"]:
            out["needs_stage"].append(j.get("company"))
    return out


AGGREGATORS = re.compile(r"linkedin\.com/(?!jobs/view)|indeed\.|glassdoor\.|naukri\.com/(?!job-listings)|ziprecruiter\.|simplyhired\.|jooble\.|talent\.com|foundit\.|shine\.com|resumegeni|zerogtalent|refresh\.cv|dreamworkhq|hotfix\.jobs|zapply\.jobs|builtin\.com|remoterocketship|himalayas\.app|jobgether|remote\.co/|weworkremotely|levels\.fyi|unstop\.com|prosple\.com|extern\.com", re.I)


ATS_LINK = re.compile(r"https?://(?:jobs\.ashbyhq\.com/[\w.-]+/[0-9a-f-]{36}|(?:job-boards|boards)(?:\.eu)?\.greenhouse\.io/[\w-]+/jobs/\d+|jobs\.lever\.co/[\w-]+/[0-9a-f-]{36}"
                      r"|apply\.workable\.com/[\w-]+/j/[A-Z0-9]+|[\w-]+\.wd\d+\.myworkdayjobs\.com/[^\s\"'<>]+/job/[^\s\"'<>]+|jobs\.smartrecruiters\.com/[\w-]+/\d+[\w-]*|[\w-]+\.zohorecruit\.(?:in|com)/jobs/Careers/\d+[^\s\"'<>]*)")


def employer_link(url):
    """The employer's own posting linked from an aggregator or investor job-board page, if the page carries one."""
    try:
        html_text = fetch_jd.get(url)
    except Exception:
        return None
    m = ATS_LINK.search(html_text.replace("\\/", "/").replace("\\u002F", "/"))
    return m.group(0).rstrip(".,)") if m else None


def intake(urls, source="web"):
    """Queue postings from bare URLs (what a web search returns). Each posting is read once: title, company and location
    come from the page, then scoring and the eligibility rules decide. A board URL (no single posting) is read as a board."""
    import discover
    out = {"added": [], "not_eligible": [], "duplicates": 0, "closed": 0, "unreadable": [], "aggregator_skipped": [], "boards": []}
    seen, boards_done = set(), set()
    for raw in urls:
        u = (raw or "").strip().strip("<>()[],.\"'")
        if not u.startswith("http") or u in seen:
            continue
        seen.add(u)
        if AGGREGATORS.search(u) or not (fetch_jd.detect(u)[0] != "generic" or discover.board_from_url(u)):
            real = employer_link(u)                           # an aggregator or VC job board: follow it to the employer's own posting
            if real and real not in seen:
                seen.add(real)
                u = real
            elif AGGREGATORS.search(u):
                out["aggregator_skipped"].append(u[:90])      # no employer link on the page; aggregators go stale, so do not queue the copy
                continue
        if os.path.exists(path(job_id(u))):
            out["duplicates"] += 1
            continue
        kind, key = fetch_jd.detect(u)
        board = discover.board_from_url(u)
        def read_board(why):
            if board[1] in boards_done:
                return
            boards_done.add(board[1])
            name = next((t.get("name") for t in discover.catalogue() if discover.board_of(t) == board), None) or board[1].replace("-", " ").title()
            r = discover.read_company(name, board[0], board[1], "board:%s" % board[0])
            out["boards"].append(dict({k: r.get(k) for k in ("company", "board", "open_roles", "new", "error") if r.get(k) is not None}, why=why,
                                      queued=[q[4][:50] for q in (r.get("queued") or [])][:6]))

        if kind == "generic" and board or (board and kind in ("greenhouse", "lever", "ashby") and key is None):
            read_board("board link")
            continue
        try:
            jd = fetch_jd.fetch(u)
        except Exception as e:
            out["unreadable"].append([u[:90], str(e)[:60]])
            continue
        if jd.get("closed"):                               # search indexes lag: the posting is gone, but the company is a live lead
            out["closed"] += 1
            if board:
                read_board("posting closed; read the company's current roles")
            continue
        title = re.sub(r"\s+", " ", (jd.get("title") or "")).strip()
        if len(jd.get("text") or "") < 300 or not title:
            out["unreadable"].append([u[:90], "no description found"])
            continue
        if kind == "generic" and (re.search(r"\b(closed|expired|no longer (available|accepting)|similar (roles|jobs)|page not found|404)\b", title, re.I) or not kb.role_family(title)):
            out["unreadable"].append([u[:90], "not a single open posting (page title: %s)" % title[:50]])
            continue
        company = jd.get("company") or ""
        b = discover.board_from_url(u)
        if b:                                             # ATS slugs ("cerebras", "mistral.ai") → the catalogue's display name where known
            slug_name = re.sub(r"[-_.]+", " ", re.sub(r"\.(ai|io|com|co|dev)$", lambda m: " " + m.group(1).upper() if m.group(1) == "ai" else "", b[1])).strip()
            company = next((t.get("name") for t in discover.catalogue() if discover.board_of(t) == b), None) \
                or (company if company and company != company.lower() else None) or (slug_name.title() if slug_name == slug_name.lower() else slug_name)
        elif re.match(r"https?://jobs\.gem\.com/", u):       # Gem hosts many employers: the first path segment is the employer, never "Gem"
            slug = urllib.parse.urlparse(u).path.strip("/").split("/")[0]
            company = (company if company and company.lower() not in ("gem", slug.lower()) else None) or slug.replace("-", " ").replace("_", " ").title()
        elif not company or company == company.lower():
            m = re.search(r"(?:\bat|@|\|)\s*([A-Z][\w&. ]{1,40})\s*$", title)
            company = (m.group(1).strip() if m else (company or urllib.parse.urlparse(u).netloc.split(".")[-2])).replace("-", " ").title()
            title = re.sub(r"\s*(?:\bat|@|\|)\s*[A-Z][\w&. ]{1,40}\s*$", "", title).strip() or title
        row = discover.infer({"title": title[:140], "url": u, "location": jd.get("location") or "", "_jd": jd["text"]}, company)
        jid, isnew = add(row, source)
        if not isnew:
            out["duplicates"] += 1
            continue
        j = load(jid)
        rec = [jid, j.get("tier"), j.get("score"), (j.get("elig") or {}).get("verdict"), company, title[:70], (j.get("location") or "")[:30]]
        (out["added"] if j["status"] in ("scored", "needs_check", "watch") else out["not_eligible"]).append(rec + ([] if j["status"] == "scored" else [((j.get("elig") or {}).get("reasons") or j.get("reasons") or [""])[0][:110]]))
    apply_caps()
    return out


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


def packet(jid, overrides=None, reviewed=False, force=False):
    job = load(jid)
    out = os.path.join(APPS, jid)
    os.makedirs(out, exist_ok=True)
    text, err = read_jd(job, need_questions=True)
    if text is None:
        set_fields(jid, ["status=held", "hold_reason=could not read the job description (%s)" % err])
        return False
    if force:
        job["forced"] = True
        save(job)
    if not force:
        e = eligibility.check(job, text)
        allowed = (kb.config().get("eligibility") or {}).get("apply_verdicts", {}).get(job.get("tier") or "mass", ["ok", "stretch"])
        if e["verdict"] not in allowed:
            job = load(jid)
            gate(job, text)
            job["packet"] = "applications/%s" % jid
            if e["verdict"] == "no":
                job["status"], job["hold_reason"] = "skipped", "not eligible: " + "; ".join(r.split(": ", 1)[1] for r in e["reasons"] if r.startswith("no:"))
            save(job)
            print(jid, job.get("company"), "|", job["title"], "→ %s:" % e["verdict"].upper(), "; ".join(e["reasons"][:2]))
            return False
        job["elig"] = dict({k: e[k] for k in ("verdict", "reasons", "needs", "checked_with_jd")}, remote=e["facts"].get("remote"), contractor_route=e["facts"].get("contractor_route"))
        save(job)
    scope = (job.get("location_scope") or "").lower()
    if not scope and re.search(r"\b(india|bengaluru|bangalore|hyderabad|pune|mumbai|chennai|gurugram|gurgaon|noida|delhi|kolkata|ahmedabad)\b", job.get("location") or "", re.I):
        scope = "india"      # rows added by intake carry no scope; without this an Indian office printed the abroad (visa) availability line
    geo = "india" if scope == "india" else (scope if scope in ("us", "uk", "ca") else "remote")
    mode = "remote" if (job.get("work_mode") == "remote" or scope == "remote" or (job.get("elig") or {}).get("remote")) else "onsite"
    if (job.get("elig") or {}).get("contractor_route"):
        mode = "contractor"
    cmd = [sys.executable, os.path.join(kb.HERE, "tailor.py"), "--title", job["title"], "--company", job.get("company") or "",
           "--jd", os.path.join(out, "jd.md"), "--out", out, "--geo", geo, "--work-mode", mode]
    ov = overrides or (os.path.join(out, "overrides.yaml") if os.path.exists(os.path.join(out, "overrides.yaml")) else None)
    if ov:
        cmd += ["--overrides", ov]
    if reviewed:
        cmd += ["--reviewed"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    line = (r.stdout.strip().splitlines() or ["{}"])[-1]
    try:        # sweep every holding area of career-kb for this posting (deep and forced packets); the deep routine reads kb_sweep.md before writing overrides
        if job.get("tier") == "deep" or force or job.get("forced"):
            subprocess.run([sys.executable, os.path.join(kb.HERE, "kb_sweep.py"), "--jd", os.path.join(out, "jd.md"), "--title", job["title"],
                            "--company", job.get("company") or "", "--resume", os.path.join(out, "resume.txt"), "--out", os.path.join(out, "kb_sweep.md")],
                           capture_output=True, text=True, timeout=120)
    except Exception as ex:
        print("kb sweep not written: %s" % ex, file=sys.stderr)
    try:
        res = json.loads(line)
    except ValueError:
        res = {"gate": "HOLD: tailor crashed: " + r.stderr[-300:]}
    ok = r.returncode == 0
    try:                                         # match the posting's own form questions to the canonical answers (writes form-answers.json)
        import forms
        forms.fill(out, job=job, mode=mode)
    except Exception as ex:                      # a form-matching problem must never block the packet
        print("form answers not written: %s" % ex, file=sys.stderr)
    set_fields(jid, ["status=%s" % ("tailored" if ok else "held"), "gate=%s" % json.dumps(res.get("gate")),
                     "coverage=%s" % json.dumps(res.get("coverage")), "jd_match=%s" % json.dumps(res.get("jd_match")), "packet=applications/%s" % jid,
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
    for a in ("location", "source", "role_type", "work_mode", "location_scope", "stage", "company_kind"):
        p.add_argument("--" + a)
    p = sub.add_parser("intake", help="queue postings from bare URLs (a file with one URL per line, or URLs as arguments)")
    p.add_argument("items", nargs="+"); p.add_argument("--source", default="web")
    p = sub.add_parser("list"); p.add_argument("--status"); p.add_argument("--tier"); p.add_argument("--limit", type=int, default=50)
    p = sub.add_parser("show"); p.add_argument("id")
    p = sub.add_parser("set"); p.add_argument("id"); p.add_argument("pairs", nargs="+")
    p = sub.add_parser("packet"); p.add_argument("id"); p.add_argument("--overrides"); p.add_argument("--reviewed", action="store_true")
    p.add_argument("--force", action="store_true", help="ignore JD blockers (you checked the posting yourself)")
    p = sub.add_parser("run-mass"); p.add_argument("--limit", type=int)
    sub.add_parser("stats")
    sub.add_parser("rescore")
    p = sub.add_parser("check", help="read descriptions and apply the eligibility rules to queued roles")
    p.add_argument("--limit", type=int, default=200); p.add_argument("--recheck", action="store_true")
    p = sub.add_parser("stage", help="record a company's funding stage (looked up once, kept on the state branch)")
    p.add_argument("company"); p.add_argument("--stage"); p.add_argument("--kind", choices=["startup", "established"]); p.add_argument("--source")
    p.add_argument("--raised", type=float, help="total funding on public record, USD millions"); p.add_argument("--india", action="store_true", help="Indian company (lower funding threshold)")
    p.add_argument("--pay_lpa", type=float, help="pay the owner has been told about (LPA); a startup at or above the floor passes on pay. Use with --source \"owner: heard from X\"")
    p = sub.add_parser("elig", help="explain the eligibility verdict for one role"); p.add_argument("id")
    a = ap.parse_args()

    if a.cmd == "init":
        return init()
    if a.cmd == "sync":
        return sync(a.m)
    if a.cmd == "rescore":
        print(json.dumps({"rescored": rescore(), "capped": apply_caps(), "pruned": prune()}))
        return
    if a.cmd == "intake":
        urls = []
        for it in a.items:
            if os.path.exists(it):
                urls += re.findall(r"https?://[^\s<>\"')\]]+", open(it, encoding="utf-8").read())
            else:
                urls.append(it)
        print(json.dumps(intake(urls, a.source), ensure_ascii=False))
        return
    if a.cmd == "check":
        res = check_pending(a.limit, a.recheck)
        res["capped"] = apply_caps()
        res["pruned"] = prune()
        print(json.dumps(res, ensure_ascii=False))
        return
    if a.cmd == "stage":
        rec = eligibility.learn_stage(a.company, a.stage, a.kind, a.source, a.raised, a.india or None, a.pay_lpa)
        n = 0
        for j in all_jobs():
            same = eligibility._norm(j.get("company")) == eligibility._norm(a.company)
            if same and (j.get("status") == "needs_check" and "stage" in ((j.get("elig") or {}).get("needs") or [])
                         or a.pay_lpa and j.get("status") == "skipped" and not j.get("applied_at")):
                p = jd_path(j["id"])
                gate(j, open(p, encoding="utf-8").read() if os.path.exists(p) else None)
                save(j)
                n += 1
        print(json.dumps({"company": a.company, **rec, "roles_rechecked": n}, ensure_ascii=False))
        return
    if a.cmd == "elig":
        j = load(a.id)
        p = jd_path(a.id)
        print(json.dumps(eligibility.check(j, open(p, encoding="utf-8").read() if os.path.exists(p) else None), indent=1, ensure_ascii=False))
        return
    if a.cmd == "ingest":
        rows = json.load(open(a.file, encoding="utf-8"))
        rows = rows.get("jobs", rows) if isinstance(rows, dict) else rows
        new = [add(r, a.source) for r in rows]
        apply_caps()
        fresh = [load(j) for j, isnew in new if isnew]
        print(json.dumps({"rows": len(rows), "new": len(fresh),
                          "deep": [(j["id"], j["company"], j["title"], j["score"]) for j in fresh if j["tier"] == "deep"],
                          "mass": len([j for j in fresh if j["tier"] == "mass"]), "skipped": len([j for j in fresh if j["tier"] == "skip"])}, ensure_ascii=False))
    elif a.cmd == "add":
        row = {k: getattr(a, k) for k in ("url", "title", "company", "location", "role_type", "work_mode", "location_scope", "stage", "company_kind")}
        jid, isnew = add(row, a.source or "manual")
        if jid and isnew and load(jid)["status"] in ("scored", "needs_check"):   # one posting: read its description now
            j = load(jid)
            text, err = read_jd(j)
            if text:
                gate(j, text)
                save(j)
        print(json.dumps({"id": jid, "new": isnew, **({k: load(jid).get(k) for k in ("score", "tier", "status", "reasons", "elig")} if jid else {})}, ensure_ascii=False))
    elif a.cmd == "list":
        jobs = [j for j in all_jobs() if (not a.status or j.get("status") == a.status) and (not a.tier or j.get("tier") == a.tier)]
        jobs.sort(key=lambda j: (-(j.get("score") or 0), j.get("first_seen")))
        for j in jobs[: a.limit]:
            print("%s | %3s | %-5s | %-11s | %-7s | %-8s | %s | %s | %s" % (j["id"], j.get("score"), j.get("tier"), j.get("status"), (j.get("elig") or {}).get("verdict", "-"),
                                                                           j.get("ats"), j.get("company"), j.get("title"), j.get("location")))
    elif a.cmd == "show":
        print(json.dumps(load(a.id), indent=1, ensure_ascii=False))
    elif a.cmd == "set":
        print(json.dumps({k: v for k, v in set_fields(a.id, a.pairs).items() if k in ("id", "status", "tier", "score")}))
    elif a.cmd == "packet":
        sys.exit(0 if packet(a.id, a.overrides, a.reviewed, a.force) else 2)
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

#!/usr/bin/env python3
"""Read employers' own job boards directly and queue the roles that fit. No API key, no model calls.

    python jobhunt/discover.py --targets                # every company in targets.yaml
    python jobhunt/discover.py --company "LiveKit" [--company ...]
    python jobhunt/discover.py --catalogue "inference|llm|gpu" --limit 150   # companies in scraper/targets.json whose name matches
    python jobhunt/discover.py --board ashby:cursor     # an explicit board
    python jobhunt/discover.py --sweep greenhouse,ashby,lever --limit 200 --rotate   # fallback only: the catalogue, when Employed's API is unavailable

Employed first: when its API is available (jobhunt/employed.py), a company whose board is in Employed's catalogue is read from
Employed, not re-read here. The readers below are for boards Employed does not carry, carries with no roles, or when its API
is down; every such board is noted in .jobhunt-state/employed_gaps.md so it can be added to the catalogue.
    python jobhunt/discover.py --hn                     # latest Hacker News "Who is hiring" thread → hn_candidates.md for the scout to read

Board lookup order: explicit `board:` in targets.yaml → scraper/targets.json (14K verified boards) → slug guessing
against Greenhouse / Ashby / Lever / SmartRecruiters / Workable. Resolved boards are cached in the state
branch (boards.json). Only titles matching a role family in config.yaml are queued; everything goes
through tracker scoring and the eligibility gate (eligibility.py). Greenhouse, Ashby and Lever return each role's
description in the same request, so those roles are checked against the full posting at no extra cost.
Zoho Recruit career sites are read with `--board zoho_recruit:<host>` (for example ultraviolette.zohorecruit.in).
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kb  # noqa: E402
import tracker  # noqa: E402
from fetch_jd import get, strip  # noqa: E402

CACHE = os.path.join(tracker.STATE, "boards.json")
INDIA = re.compile(r"india|bengaluru|bangalore|hyderabad|pune|gurgaon|gurugram|noida|mumbai|chennai|delhi", re.I)


def norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def list_board(ats, slug):
    """→ list of rows (title, url, location, work_mode, posted_at) or None if the board doesn't exist."""
    try:
        if ats == "greenhouse":
            j = json.loads(get("https://boards-api.greenhouse.io/v1/boards/%s/jobs?content=true" % slug))
            return [{"title": x["title"], "url": x["absolute_url"], "location": (x.get("location") or {}).get("name", ""),
                     "posted_at": (x.get("first_published") or x.get("updated_at") or "")[:10], "_raw": x.get("content")} for x in j.get("jobs", [])]
        if ats == "ashby":
            j = json.loads(get("https://api.ashbyhq.com/posting-api/job-board/%s?includeCompensation=true" % slug))
            return [{"title": x["title"], "url": x.get("jobUrl"), "location": x.get("location", ""),
                     "work_mode": "remote" if x.get("isRemote") else None, "employment_type": x.get("employmentType"),
                     "posted_at": (x.get("publishedAt") or "")[:10],
                     "_jd": (x.get("descriptionPlain") or "") + ("\nCompensation: " + c if (c := (x.get("compensation") or {}).get("compensationTierSummary")) else "")}
                    for x in j.get("jobs", []) if x.get("isListed", True)]
        if ats == "lever":
            j = json.loads(get("https://api.lever.co/v0/postings/%s?mode=json" % slug))
            return [{"title": x["text"], "url": x["hostedUrl"], "location": (x.get("categories") or {}).get("location", ""),
                     "work_mode": "remote" if x.get("workplaceType") == "remote" else None,
                     "employment_type": (x.get("categories") or {}).get("commitment"),
                     "_jd": "\n".join([x.get("descriptionPlain") or ""] + ["%s\n%s" % (l.get("text", ""), strip(l.get("content"))) for l in x.get("lists") or []]
                                      + [x.get("additionalPlain") or "", "Compensation: " + (x.get("salaryDescriptionPlain") or "") if x.get("salaryDescriptionPlain") else ""])} for x in j]
        if ats == "smartrecruiters":
            j = json.loads(get("https://api.smartrecruiters.com/v1/companies/%s/postings?limit=100" % slug))
            if not j.get("content"):
                return None
            return [{"title": x["name"], "url": "https://jobs.smartrecruiters.com/%s/%s" % (slug, x["id"]),
                     "location": (x.get("location") or {}).get("fullLocation") or (x.get("location") or {}).get("city", ""),
                     "work_mode": "remote" if (x.get("location") or {}).get("remote") else None,
                     "posted_at": (x.get("releasedDate") or "")[:10]} for x in j["content"]]
        if ats == "workable":
            j = json.loads(get("https://apply.workable.com/api/v1/widget/accounts/%s" % slug))
            return [{"title": x["title"], "url": x.get("url") or x.get("shortlink"), "location": ", ".join(filter(None, [x.get("city"), x.get("country")])),
                     "work_mode": "remote" if x.get("telecommuting") else None, "posted_at": (x.get("published_on") or "")[:10]} for x in j.get("jobs", [])]
        if ats == "zoho_recruit":            # slug is the career-site host, e.g. ultraviolette.zohorecruit.in
            j = json.loads(get("https://%s/recruit/v2/public/Job_Openings?pagename=Careers&source=CareerSite" % slug))
            return [{"title": " ".join(str(x.get("Posting_Title") or x.get("Job_Opening_Name") or "").split()),
                     "url": (x.get("$url") or "https://%s/jobs/Careers/%s" % (slug, x.get("id"))).split("?")[0],
                     "location": ", ".join(dict.fromkeys(str(v).strip() for v in (x.get("City"), x.get("State"), x.get("Country")) if v)),
                     "work_mode": "remote" if x.get("Remote_Job") else None, "employment_type": x.get("Job_Type"),
                     "posted_at": str(x.get("Date_Opened") or "")[:10]} for x in j.get("data") or [] if x.get("Publish") is not False]
    except Exception:
        return None
    return None


_catalogue = None


def catalogue():
    global _catalogue
    if _catalogue is None:
        p = os.path.join(kb.ROOT, "scraper", "targets.json")
        if not os.path.exists(p):
            p = os.path.join(kb.ROOT, "vendor", "targets.json")
        _catalogue = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else []
    return _catalogue


def board_from_url(url):
    m = re.search(r"https?://([\w.-]+)/recruit/v2/public/Job_Openings|https?://([\w-]+\.zohorecruit\.(?:in|com|eu))", url or "")
    if m:
        return "zoho_recruit", m.group(1) or m.group(2)
    for ats, rx in (("greenhouse", r"greenhouse\.io/(?:v1/boards/)?([\w-]+)"), ("ashby", r"ashbyhq\.com/(?:posting-api/job-board/)?([\w.-]+)"),
                    ("lever", r"lever\.co/(?:v0/postings/)?([\w-]+)"), ("smartrecruiters", r"smartrecruiters\.com/(?:v1/companies/)?([\w-]+)"),
                    ("workable", r"workable\.com/(?:api/v1/widget/accounts/)?([\w-]+)")):
        m = re.search(rx, url or "")
        if m and m.group(1) not in ("embed", "v1", "api", "j"):
            return ats, m.group(1)
    return None


def board_of(t):
    """Board for a catalogue entry: from its feed URL, else from the ATS id fields the catalogue carries."""
    b = board_from_url(t.get("scrape_url") or "") or board_from_url(t.get("careers_url") or "")
    if b:
        return b
    for ats, keys in (("greenhouse", ("greenhouse_id", "greenhouse_slug")), ("ashby", ("ashby_slug", "ashby_id")), ("lever", ("lever_slug",)), ("smartrecruiters", ("smartrecruiters_id",))):
        for k in keys:
            if t.get(k):
                return ats, str(t[k])
    return None


def resolve(name, aliases=(), explicit=None, cache=None):
    cache = cache if cache is not None else {}
    key = norm(name)
    if explicit:
        return tuple(explicit.split(":", 1)) if isinstance(explicit, str) else (explicit["ats"], explicit["slug"])
    if cache.get(key):
        return tuple(cache[key])
    names = {norm(n) for n in [name, *aliases]}
    for t in catalogue():
        if norm(t.get("name")) in names or norm(t.get("id")) in names:
            b = board_of(t)
            if b:
                cache[key] = list(b)
                return b
    if key in cache:                # looked up before with no board found: the catalogue was just re-checked above, skip the slow guessing
        return None
    base = [name, *aliases]
    cands = []
    for n in base:
        k = norm(n)
        cands += [k, k + "ai" if not k.endswith("ai") else k[:-2], re.sub(r"[^a-z0-9]+", "-", n.lower()).strip("-"), k + "hq", k + "labs"]
    seen = set()
    for slug in [c for c in cands if c and not (c in seen or seen.add(c))]:
        for ats in ("ashby", "greenhouse", "lever"):
            rows = list_board(ats, slug)
            if rows:
                cache[key] = [ats, slug]
                return ats, slug
    cache[key] = None
    return None


def infer(row, company):
    t, loc = row["title"].lower(), row.get("location") or ""
    row["company"] = company
    if row.get("_raw") and not row.get("_jd"):
        row["_jd"] = strip(row.pop("_raw"))
    if re.search(r"\bintern(ship)?\b|working student|co-?op", t) or re.search(r"intern", str(row.get("employment_type") or ""), re.I):
        row["role_type"] = "internship"
    elif re.search(r"new grad|\bncg\b|new college grad|fresher|university grad|early career|graduate|trainee|entry.level|\bjunior\b|associate (software|engineer|member)|\bsde[- ]?(1|i)\b|engineer (1|i)\b|fellow|pre-?doc|resident", t):
        row["role_type"] = "new_grad"
    says_remote = bool(re.search(r"\bremote\b|anywhere|worldwide", loc, re.I))
    if says_remote or (row.get("work_mode") == "remote" and not loc.strip()):
        row["work_mode"] = "remote"
        row["location_scope"] = "india" if INDIA.search(loc) else "remote"
    else:   # an ATS "remote" flag next to a named city usually means hybrid: score it as that city
        row["work_mode"] = "hybrid" if row.get("work_mode") == "remote" else row.get("work_mode")
        row["location_scope"] = "india" if INDIA.search(loc) else "abroad"
    return row


def wanted(title):
    T = kb.config()["targeting"]
    tl = title.lower()
    if re.search(T["exclude_title_regex"], tl) and not re.search(r"junior|new grad|\bncg\b|fresher|\bintern|early career|university|graduate|trainee|pre-?doc|fellow|resident", tl):
        return False
    return kb.role_family(title) is not None


def in_employed_catalogue(board):
    return any(board_of(t) == tuple(board) for t in catalogue())


def note_gap(company, board, why):
    """Boards Employed does not carry (or carries with no roles): read directly here, and listed for adding to its catalogue."""
    p = os.path.join(tracker.STATE, "employed_gaps.md")
    line = "- %s · `%s:%s` · %s" % (company, board[0], board[1], why)
    old = open(p, encoding="utf-8").read() if os.path.exists(p) else "# Boards read directly because Employed does not cover them\nEach line is a candidate for scraper/targets.json.\n\n"
    if "`%s:%s`" % (board[0], board[1]) not in old:
        os.makedirs(tracker.STATE, exist_ok=True)
        open(p, "w", encoding="utf-8").write(old.rstrip("\n") + "\n" + line + "\n")


def read_company(company, ats, slug, source):
    """One employer's open roles, from Employed when it covers the board, from the board itself only when it does not."""
    import employed
    board = (ats, slug)
    if employed.available() and in_employed_catalogue(board):
        rows = employed.company_rows(company)
        if rows:
            new = [tracker.add(dict(r), "employed") for r in rows if wanted(r.get("title") or "")]
            fresh = [tracker.load(j) for j, isnew in new if isnew and j and os.path.exists(tracker.path(j))]
            return {"company": company, "board": "employed", "open_roles": len(rows), "new": len(fresh),
                    "queued": [(j["id"], j["tier"], j["score"], (j.get("elig") or {}).get("verdict"), j["title"], j.get("location")) for j in fresh if j["status"] == "scored"]}
        note_gap(company, board, "in the catalogue but Employed returned no roles on %s" % __import__("datetime").date.today().isoformat())
    elif not in_employed_catalogue(board):
        note_gap(company, board, "not in the catalogue")
    return scan(company, ats, slug, source)


def scan(company, ats, slug, source):
    rows = list_board(ats, slug)
    if rows is None:
        return {"company": company, "board": "%s:%s" % (ats, slug), "error": "board not readable"}
    keep = [infer(r, company) for r in rows if r.get("url") and wanted(r["title"])]
    new = [tracker.add(r, source) for r in keep]
    fresh = [tracker.load(j) for j, isnew in new if isnew and j]
    return {"company": company, "board": "%s:%s" % (ats, slug), "open_roles": len(rows), "matching_titles": len(keep), "new": len(fresh),
            "queued": [(j["id"], j["tier"], j["score"], (j.get("elig") or {}).get("verdict"), j["title"], j.get("location")) for j in fresh if j["status"] == "scored"],
            "watch": [(j["id"], j["title"], ((j.get("elig") or {}).get("reasons") or [""])[0]) for j in fresh if j["status"] == "watch"],
            "needs_check": [(j["id"], j["title"], (j.get("elig") or {}).get("needs")) for j in fresh if j["status"] == "needs_check"]}


def hn():
    j = json.loads(get("https://hn.algolia.com/api/v1/search_by_date?tags=story,author_whoishiring&hitsPerPage=6"))
    story = next((h for h in j["hits"] if "who is hiring" in h["title"].lower()), None)
    if not story:
        return print("no thread found")
    T = kb.config()["targeting"]
    fam_rx = "|".join(f["title_regex"] for f in T["role_families"][:6])
    out, page = [], 0
    while page < 12:
        c = json.loads(get("https://hn.algolia.com/api/v1/search_by_date?tags=comment,story_%s&hitsPerPage=100&page=%d" % (story["objectID"], page)))
        for h in c["hits"]:
            if h.get("parent_id") != int(story["objectID"]):
                continue
            txt = re.sub(r"<[^>]+>", " ", h.get("comment_text") or "")
            if re.search(fam_rx, txt, re.I) and re.search(r"remote|india|bangalore|bengaluru|intern|new grad|junior|visa", txt, re.I):
                out.append("- https://news.ycombinator.com/item?id=%s\n  %s" % (h["objectID"], re.sub(r"\s+", " ", txt)[:600]))
        if page >= c.get("nbPages", 1) - 1:
            break
        page += 1
    p = os.path.join(tracker.STATE, "hn_candidates.md")
    with open(p, "w", encoding="utf-8") as f:
        f.write("# %s\n%d comments mention a target role family and remote/India/early-career. Read, then `tracker.py add` the real fits.\n\n%s\n" % (story["title"], len(out), "\n".join(out)))
    print(json.dumps({"thread": story["title"], "candidates": len(out), "file": p}))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--targets", action="store_true")
    ap.add_argument("--company", action="append", default=[])
    ap.add_argument("--board", action="append", default=[])
    ap.add_argument("--catalogue")
    ap.add_argument("--limit", type=int, default=100)
    ap.add_argument("--sweep", help="comma-separated ATS names: read every catalogue board on them (greenhouse,ashby,lever,smartrecruiters,workable,zoho_recruit). Fallback for when Employed's API is unavailable")
    ap.add_argument("--offset", type=int, default=0)
    ap.add_argument("--rotate", action="store_true", help="with --sweep: start where the previous run stopped (position kept on the state branch)")
    ap.add_argument("--hn", action="store_true")
    a = ap.parse_args()
    if a.hn:
        return hn()
    cache = json.load(open(CACHE)) if os.path.exists(CACHE) else {}
    todo = []
    if a.targets:
        for t in tracker.targets():
            todo.append((t["name"], t.get("aliases") or [], t.get("board")))
    for c in a.company:
        t = tracker.match_target(c)
        todo.append((t["name"], t.get("aliases") or [], t.get("board")) if t else (c, [], None))
    todo += [(b.split(":", 1)[1], [], b) for b in a.board]
    if a.catalogue:
        rx = re.compile(a.catalogue, re.I)
        hits = [t for t in catalogue() if rx.search(t.get("name") or "") and board_of(t)][: a.limit]
        todo += [(t["name"], [], "%s:%s" % board_of(t)) for t in hits]
    if a.sweep:                                  # every catalogue board on the named ATSs, in slices so a routine can cover all of them over a few runs
        want = set(a.sweep.split(","))
        hits = [t for t in catalogue() if (board_of(t) or ("",))[0] in want]
        if a.rotate:                             # continue where the last run stopped; wraps around at the end of the catalogue
            rp = os.path.join(tracker.STATE, "sweep.json")
            pos = json.load(open(rp)) if os.path.exists(rp) else {}
            a.offset = int(pos.get(a.sweep, 0)) % max(1, len(hits))
            pos[a.sweep] = (a.offset + a.limit) % max(1, len(hits))
            os.makedirs(tracker.STATE, exist_ok=True)
            json.dump(pos, open(rp, "w"), indent=1, sort_keys=True)
        hits = hits[a.offset: a.offset + a.limit]
        todo += [(t["name"], [], "%s:%s" % board_of(t)) for t in hits]
    results, unresolved = [], []
    for name, aliases, explicit in todo:
        b = resolve(name, aliases, explicit, cache)
        if not b:
            unresolved.append(name)
            continue
        results.append(read_company(name, b[0], b[1], "board:%s" % b[0]))
    os.makedirs(tracker.STATE, exist_ok=True)
    json.dump(cache, open(CACHE, "w"), indent=1, sort_keys=True)
    tracker.apply_caps()
    for r in results:
        if r.get("queued") or r.get("error") or r.get("watch") or r.get("needs_check"):
            print(json.dumps(r, ensure_ascii=False))
    print(json.dumps({"companies": len(todo), "boards_read": len([r for r in results if not r.get("error")]),
                      "new_queued": sum(len(r.get("queued", [])) for r in results),
                      "no_public_board (use the browser scout or add board: in targets.yaml)": unresolved}, ensure_ascii=False))


if __name__ == "__main__":
    main()

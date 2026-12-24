#!/usr/bin/env python3
"""Open-web discovery: the next web searches to run, rotating through a large bank so no run repeats the last one.

    python jobhunt/queries.py next [--n 6]      # prints N queries as JSON lines: {"q": ..., "why": ..., "kind": "postings"|"companies"}
    python jobhunt/queries.py size

The routine runs each query with its web search tool, collects posting URLs (employer or ATS pages, not aggregator
listings) into a file, and hands the file to `tracker.py intake`, which reads each posting, applies the eligibility
rules and queues what passes. For "companies" queries it records each company's funding (`tracker.py stage`) and
adds the company's open roles (`discover.py --company`). The position in the bank is kept on the state branch.
"""
import argparse
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kb  # noqa: E402

ATS_SITES = ["jobs.ashbyhq.com", "job-boards.greenhouse.io", "jobs.lever.co", "apply.workable.com", "boards.greenhouse.io",
             "ycombinator.com", "wellfound.com", "jobs.gem.com", "zohorecruit.in", "keka.com", "instahyre.com", "cutshort.io"]
# Roles whose "new grad" / "forward deployed" wording is dominated by US in-office postings (H-1B, OPT, clearance, on-site
# Bay Area/NYC). eligibility.py rejects those after the fact, so these roles are searched with an India/remote-contractor
# place, a non-US exclusion tail and, where it helps, a 2027 India graduate cue, instead of the open "remote worldwide" places.
US_LEAKY = {"forward deployed engineer", "systems engineer new grad", "software engineer new grad 2027"}
NOT_US = '-"United States" -"U.S." -"OPT" -"H-1B" -"security clearance" -"San Francisco" -"New York" -"Seattle"'
LEAKY_WHERE = ['"Bengaluru" OR "Bangalore"', '"India" "2027 graduates" OR "freshers" OR "0-2 years"', '"remote" "India" "contractor" OR "contract"',
               '"remote" "APAC" OR "Singapore" OR "Dubai"', '"remote" "EMEA" OR "London" OR "Berlin" "visa sponsorship" OR "relocation"',
               '"Hyderabad" OR "Pune" OR "Chennai"', '"Gurugram" OR "Mumbai" OR "Noida"']
ROLES = ["inference engineer", "ML infrastructure engineer", "ML systems engineer", "GPU performance engineer", "kernel engineer", "HPC engineer",
         "forward deployed engineer", "founding engineer", "applied AI engineer", "AI engineer", "agent engineer", "full stack engineer AI",
         "research engineer", "research fellow", "pre-doctoral researcher", "embedded software engineer", "firmware engineer",
         "performance engineer", "platform engineer", "member of technical staff", "voice AI engineer", "LLM engineer", "systems engineer new grad",
         "software engineer new grad 2027"]
WHERE = ['"Bengaluru" OR "Bangalore"', '"India"', '"remote" "worldwide" OR "anywhere"', '"remote" "contractor" OR "contract"', '"remote" "APAC" OR "Asia"',
         '"remote" "EMEA" OR "Europe"', '"Hyderabad" OR "Pune"']


def bank():
    month = dt.date.today().strftime("%B %Y")
    out = []
    # 1. postings on applicant-tracking hosts: the search engine as a cross-company job index
    for i, role in enumerate(ROLES):
        for j, where in enumerate(LEAKY_WHERE if role in US_LEAKY else WHERE):
            site = ATS_SITES[(i * 3 + j) % len(ATS_SITES)]
            # the search tool ignores `site:`; its allowed_domains option does restrict results, so the host goes there
            tail = " " + NOT_US if role in US_LEAKY else ""
            out.append({"kind": "postings", "q": '"%s" %s%s' % (role, where, tail), "allowed_domains": [site.split("/")[0]], "why": "%s roles on %s" % (role, site)})
    # 2. postings anywhere (career pages with no ATS host)
    for i, role in enumerate(ROLES):
        tail = " " + NOT_US if role in US_LEAKY else ""
        where = (LEAKY_WHERE if role in US_LEAKY else WHERE)[i % len(WHERE)]
        out.append({"kind": "postings", "q": '"%s" careers apply %s -senior -staff -principal %s%s' % (role, where, month, tail), "why": "%s on company career pages" % role})
    # 3. companies that just raised money and are hiring: new targets nobody has listed yet
    for theme in ["AI infrastructure", "LLM inference", "AI agents", "voice AI", "developer tools AI", "robotics", "semiconductor AI chip", "EV electric vehicle",
                  "AI research lab", "data infrastructure", "fintech AI", "healthcare AI"]:
        out.append({"kind": "companies", "q": '%s startup raises "Series A" OR "Series B" %s hiring engineers' % (theme, month), "why": "%s startups funded this month" % theme})
        out.append({"kind": "companies", "q": 'India %s startup funding round %s crore OR million Bengaluru' % (theme, month), "why": "Indian %s startups funded this month" % theme})
    # 4. programmes and remote-contractor friendly employers
    for q, why in [
        ('"research fellow" OR "pre-doctoral" OR "predoctoral" AI lab India 2027 applications open', "research fellowships opening"),
        ('"AI resident" OR "research residency" 2027 applications remote OR India', "AI residencies"),
        ('companies hiring remote engineers India "contractor" OR "EOR" AI startup %s' % month, "employers that hire Indian remote contractors"),
        ('"hiring" "remote" "anywhere in the world" "inference" OR "ML infrastructure" engineer %s' % month, "work-from-anywhere infra roles"),
        ('site:news.ycombinator.com "Who is hiring" %s remote India OR worldwide inference OR "ML infra"' % month, "HN hiring posts"),
        ('"we are hiring" OR "we\'re hiring" "founding engineer" AI Bengaluru %s' % month, "founder hiring posts"),
        ('"2027 graduates" OR "batch of 2027" OR "freshers 2027" software engineer AI India hiring -"United States" -"OPT" -"H-1B"', "2027 graduate intakes"),
        ('GCC Bengaluru "AI" "new graduate" OR "early career" systems OR compiler OR GPU hiring 2027', "GCC early-career systems roles"),
    ]:
        out.append({"kind": "companies" if "companies" in why or "employers" in why else "postings", "q": q, "why": why})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["next", "size"])
    ap.add_argument("--n", type=int, default=6)
    a = ap.parse_args()
    b = bank()
    if a.cmd == "size":
        return print(len(b))
    state = os.environ.get("JOBHUNT_STATE") or os.path.join(kb.ROOT, ".jobhunt-state")
    p = os.path.join(state, "search_cursor.json")
    pos = json.load(open(p)).get("pos", 0) if os.path.exists(p) else 0
    # interleave kinds: stride through the bank with a step coprime to its size so consecutive runs differ in role, place and site
    step = 37
    picks = [b[(pos + k * step) % len(b)] for k in range(a.n)]
    os.makedirs(state, exist_ok=True)
    json.dump({"pos": (pos + a.n * step) % len(b), "updated": dt.date.today().isoformat()}, open(p, "w"))
    for q in picks:
        print(json.dumps(q, ensure_ascii=False))


if __name__ == "__main__":
    main()

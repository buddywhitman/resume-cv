#!/usr/bin/env python3
"""Close roles whose posting the employer has taken down (owner request 2026-12-14: remove stale jobs).

    python jobhunt/stale_sweep.py                   # dry run: lists what would close
    python jobhunt/stale_sweep.py --apply           # closes them (status closed + note), then run tracker sync
    python jobhunt/stale_sweep.py --statuses tailored needs_check overflow held scored --limit 600

Only roles still open in our queue are checked, and only when the employer's own ATS API answers (Greenhouse, Lever, Ashby,
SmartRecruiters, Workable, Gem, Workday). A 404/410, a missing Ashby id, a non-published Workable state or a Workday
"does not exist" counts as gone. A timeout, a 5xx, an unsupported ATS or any other doubt leaves the role as it is.
Never touches applied roles, forced roles (the owner asked for them) or roles with a recorded application. Makes no model calls.
"""
import argparse
import json
import os
import sys
import urllib.error
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_jd  # noqa: E402
import tracker  # noqa: E402

OPEN = ("tailored", "needs_check", "overflow", "held", "scored")


def status_of(url):
    """('gone', why) | ('live', '') | ('unknown', why) from the employer's ATS API."""
    ats, key = fetch_jd.detect(url)
    try:
        if ats == "greenhouse":
            fetch_jd.get("https://boards-api.greenhouse.io/v1/boards/%s/jobs/%s" % key)
        elif ats == "lever":
            fetch_jd.get("https://api.lever.co/v0/postings/%s/%s" % key)
        elif ats == "smartrecruiters":
            fetch_jd.get("https://api.smartrecruiters.com/v1/companies/%s/postings/%s" % key)
        elif ats == "gem":
            fetch_jd.get("https://api.gem.com/job_board/v0/%s/job_posts/%s" % key)
        elif ats == "workable_jobs":
            j = json.loads(fetch_jd.get("https://jobs.workable.com/api/v1/jobs/%s" % key[0]))
            if j.get("state") not in (None, "published"):
                return "gone", "workable state %s" % j.get("state")
        elif ats == "ashby":
            j = json.loads(fetch_jd.get("https://api.ashbyhq.com/posting-api/job-board/%s" % key[0]))
            jobs = j.get("jobs")
            if not isinstance(jobs, list) or not jobs:
                return "unknown", "ashby board unreadable or empty"
            if not any(p.get("id") == key[1] for p in jobs):
                return "gone", "ashby posting id absent from a readable board"
        elif ats == "workday":
            host, tenant, site, jpath = key
            j = json.loads(fetch_jd.get("https://%s/wday/cxs/%s/%s/%s" % (host, tenant, site, jpath)))
            if not (j.get("jobPostingInfo") or {}).get("title"):
                return "unknown", "workday returned no posting info"
        else:
            return "unknown", "unsupported ATS (%s)" % ats
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):
            return "gone", "%s HTTP %s" % (ats, e.code)
        return "unknown", "%s HTTP %s" % (ats, e.code)
    except Exception as e:                   # timeouts, DNS, bad JSON: never close on a doubt
        return "unknown", "%s %s" % (ats, str(e)[:80])
    return "live", ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--statuses", nargs="*", default=list(OPEN))
    ap.add_argument("--limit", type=int, default=800)
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()
    jobs = [j for j in tracker.all_jobs()
            if j.get("status") in a.statuses and not j.get("forced") and not j.get("applied_at") and j.get("url")][:a.limit]
    with ThreadPoolExecutor(a.workers) as ex:
        res = list(ex.map(lambda j: (j, status_of(j["url"])), jobs))
    gone = [(j, why) for j, (s, why) in res if s == "gone"]
    summary = {"checked": len(jobs), "gone": len(gone), "live": sum(1 for _, (s, _w) in res if s == "live"),
               "unknown": sum(1 for _, (s, _w) in res if s == "unknown"), "applied": a.apply}
    for j, why in gone:
        print("%s | %-9s | %s | %s | %s" % (j["id"], j.get("status"), j.get("company"), j.get("title", "")[:48], why))
        if a.apply:
            tracker.set_fields(j["id"], ["status=closed", "note=Posting gone upstream (%s), swept 2026-12-14." % why])
    print(json.dumps(summary))


if __name__ == "__main__":
    main()

"""Find Indian employers' boards on Keka and PeopleStrong by name.

    python scripts/coverage/india_ats_tenants.py out.json cand1.json [cand2.json ...]

Candidate files are the sector_candidates format ({sector: [[id, name, url, market], ...]}).
Both vendors answer an unknown tenant distinctly, so a hit is evidence, not a guess:

* Keka: `<slug>.keka.com/careers/api/organization/default/careerportalinfo` is JSON naming
  the organisation for a real tenant and an "Invalid Tenant" HTML page otherwise. A hit is
  kept only if that organisation name matches the employer's name.
* PeopleStrong: `POST <slug>careers.peoplestrong.com/api/cp/rest/altone/cp/jobs/v1` returns
  `totalRecords` for a real portal and `response: null` otherwise. Kept only with live jobs.

Slugs come from the employer's full name or id (5+ characters), never a short generic word.
Paced at about one request a second per vendor.
"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..")); from crawl_policy import BOT_UA  # noqa: E402,E401
import json
import re
import sys
import time
from pathlib import Path

import httpx

UA = {"User-Agent": BOT_UA, "Accept": "application/json"}
GAP = 1.0
# Legal and filler words only. Never sector words: without "hospitals", Apollo Hospitals and
# Apollo Tyres are both "apollo".
STOP = re.compile(r"\b(careers?|india|pvt|private|ltd|limited|the|inc|llp|co|company)\b")


def norm(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def slugs(tid, name):
    out = []
    for s in (re.sub(r"-(careers?|india)$", "", tid), re.sub(r"\(.*?\)", "", name),
              STOP.sub(" ", re.sub(r"\(.*?\)", "", name.lower()))):
        s = norm(s)
        if len(s) >= 5 and s not in out:
            out.append(s)
    return out


def same_org(found, wanted):
    a, b = norm(STOP.sub(" ", found.lower())), norm(STOP.sub(" ", re.sub(r"\(.*?\)", "", wanted.lower())))
    return bool(a) and bool(b) and (a in b or b in a)


def keka(c, slug, name):
    time.sleep(GAP)
    try:
        r = c.get(f"https://{slug}.keka.com/careers/api/organization/default/careerportalinfo")
        info = r.json()
    except Exception:
        return None
    org = info.get("name") or ""
    m = re.search(r"/documents/([0-9a-f-]{36})/", r.text)
    if not (org and m and same_org(org, name)):
        return None
    time.sleep(GAP)
    try:
        jobs = c.get(f"https://{slug}.keka.com/careers/api/embedjobs/default/active/{m.group(1)}").json()
    except Exception:
        return None
    if not jobs:
        return None
    return {"scrape_method": "keka_api", "ats": "keka", "careers_url": f"https://{slug}.keka.com/careers/",
            "scrape_url": f"https://{slug}.keka.com/careers/api/embedjobs/default/active/{m.group(1)}",
            "found_name": org, "jobs": len(jobs)}


def peoplestrong(c, slug, name):
    for host in (f"{slug}careers.peoplestrong.com", f"{slug}.peoplestrong.com"):
        time.sleep(GAP)
        try:
            d = c.post(f"https://{host}/api/cp/rest/altone/cp/jobs/v1?offset=0&limit=1", json={}).json()
        except Exception:
            continue
        n = int(d.get("totalRecords") or 0) if isinstance(d, dict) and d.get("response") is not None else 0
        if n:
            return {"scrape_method": "peoplestrong_api", "ats": "peoplestrong",
                    "careers_url": f"https://{host}/job/joblist", "scrape_url": f"https://{host}",
                    "found_name": name, "jobs": n}
    return None


def main():
    out, files = sys.argv[1], sys.argv[2:]
    rows = []
    for f in files:
        for sector, rs in json.loads(Path(f).read_text(encoding="utf-8")).items():
            if not sector.startswith("_"):
                rows += [(tid, name, sector) for tid, name, _url, _m in rs]
    found = []
    with httpx.Client(headers=UA, timeout=20, follow_redirects=True) as c:
        for i, (tid, name, sector) in enumerate(rows):
            for slug in slugs(tid, name):
                hit = keka(c, slug, name) or peoplestrong(c, slug, name)
                if hit:
                    hit.update(id=tid, name=name, sector=sector, slug=slug)
                    found.append(hit)
                    print(f"  + {name} -> {hit['scrape_method']} {hit['scrape_url']} ({hit['jobs']} jobs)", flush=True)
                    break
            if i % 50 == 0:
                print(f"{i}/{len(rows)} checked, {len(found)} found", flush=True)
    Path(out).write_text(json.dumps(found, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{len(rows)} employers, {len(found)} boards")


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        assert slugs("apollo-hospitals-careers", "Apollo Hospitals") == ["apollohospitals"]
        assert "inc42" in slugs("inc42", "Inc42")
        assert same_org("Inc42 Media", "Inc42") and same_org("ANAROCK", "ANAROCK")
        assert not same_org("Apollo Tyres Ltd", "Apollo Hospitals")
        assert not [s for s in slugs("abc", "ABC") if len(s) < 5]
        print("ok")
    else:
        main()

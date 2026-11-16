"""Every SmartRecruiters employer hiring in one country, from SmartRecruiters' own job search.

    python scripts/coverage/smartrecruiters_country.py in out.json [--apply]

jobs.smartrecruiters.com/sr-jobs/search is the public search behind jobs.smartrecruiters.com.
It returns at most 100 postings per query and cannot page or filter by country, but its
keyword also matches locations, and every posting carries `company.identifier`, which IS the
board slug (api.smartrecruiters.com/v1/companies/<identifier>/postings). So: many role x city
keywords, keep identifiers seen on a posting in the country, then verify each board answers
with live roles. Nothing is guessed: the identifier and the employer name come from
SmartRecruiters. With --apply, new boards are appended to targets.json (append only).
"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..")); from crawl_policy import BOT_UA  # noqa: E402,E401
import json
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

SCRAPER = Path(__file__).resolve().parents[2]
UA = BOT_UA
GAP = 1.0
FRESH_DAYS = 180

CITIES = {
    "in": ["India", "Mumbai", "Delhi", "New Delhi", "Bengaluru", "Bangalore", "Hyderabad", "Chennai",
           "Pune", "Kolkata", "Ahmedabad", "Gurugram", "Gurgaon", "Noida", "Jaipur", "Kochi", "Lucknow",
           "Chandigarh", "Indore", "Coimbatore", "Nagpur", "Vadodara", "Surat", "Bhubaneswar",
           "Visakhapatnam", "Thiruvananthapuram", "Mysuru", "Mangaluru", "Goa", "Nashik", "Bhopal",
           "Patna", "Ranchi", "Guwahati", "Dehradun", "Ludhiana", "Raipur", "Madurai", "Vijayawada"],
}
ROLES = ["", "sales", "business development", "relationship manager", "medical representative",
         "nurse", "doctor", "pharmacist", "physiotherapist", "lab technician", "hospital", "healthcare",
         "clinical", "pharma", "designer", "graphic designer", "video editor", "content", "marketing",
         "social media", "photographer", "animator", "creative", "media", "copywriter", "hotel",
         "restaurant", "chef", "retail", "store", "customer service", "operations", "finance",
         "accountant", "hr", "engineer", "software", "data", "intern", "graduate", "manager",
         # Sector titles: each query returns at most 100 postings, so the broad words
         # above saturate and hide smaller employers that these surface.
         "staff nurse", "medical officer", "dentist", "radiographer", "radiology", "pathology",
         "phlebotomist", "dietitian", "optometrist", "clinical research", "pharmacovigilance",
         "medical coding", "medical writer", "regulatory affairs", "quality assurance pharma",
         "patient care", "diagnostics", "medical devices", "biotech", "veterinary",
         "sales executive", "field sales", "area sales manager", "territory manager",
         "key account manager", "inside sales", "telesales", "account executive",
         "sales officer", "channel sales", "insurance", "banking", "real estate", "fmcg",
         "art director", "visualiser", "ui designer", "ux designer", "motion graphics",
         "3d artist", "vfx", "illustrator", "journalist", "content writer", "editor",
         "fashion designer", "interior designer", "architect", "brand", "advertising",
         "front office", "housekeeping", "food and beverage", "steward", "beautician",
         "spa", "travel", "event"]


def get(url, timeout=40):
    time.sleep(GAP)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def harvest(country):
    found = {}
    for city in CITIES[country]:
        for role in ROLES:
            q = (role + " " + city).strip()
            try:
                d = get("https://jobs.smartrecruiters.com/sr-jobs/search?"
                        + urllib.parse.urlencode({"keyword": q}))
            except Exception as e:
                print(f"  {q!r}: {e}", flush=True)
                time.sleep(30)
                continue
            for p in d.get("content") or []:
                if ((p.get("location") or {}).get("country") or "").lower() == country:
                    c = p.get("company") or {}
                    if c.get("identifier"):
                        found.setdefault(c["identifier"], " ".join((c.get("name") or c["identifier"]).split()))
        print(f"  after {city}: {len(found)} employers", flush=True)
    return found


def live_roles(identifier, now=None):
    """Postings released in the last FRESH_DAYS. Abandoned boards keep serving their old
    postings as open (VMware's from 2015, Hortonworks' from 2018), so a non-zero total
    is not evidence that anyone hires through the board."""
    now = now or datetime.now(timezone.utc)
    try:
        d = get(f"https://api.smartrecruiters.com/v1/companies/{urllib.parse.quote(identifier)}/postings?limit=100")
    except Exception:
        return 0
    fresh = 0
    for p in d.get("content") or []:
        try:
            released = datetime.fromisoformat((p.get("releasedDate") or "").replace("Z", "+00:00"))
        except ValueError:
            continue
        fresh += (now - released).days <= FRESH_DAYS
    return fresh


def main():
    country, out = sys.argv[1], sys.argv[2]
    found = harvest(country)
    targets = json.loads((SCRAPER / "targets.json").read_text(encoding="utf-8"))
    have = {(t.get("scrape_url") or "").lower() for t in targets}
    ids = {t["id"] for t in targets}
    new = []
    for ident, name in sorted(found.items()):
        url = f"https://api.smartrecruiters.com/v1/companies/{ident}/postings"
        if url.lower() in have:
            continue
        n = live_roles(ident)
        if n <= 0:
            continue
        tid = ident.lower()
        if tid in ids:
            tid = f"{tid}-smartrecruiters"
        if tid in ids:
            continue
        ids.add(tid)
        new.append({"id": tid, "name": name[:80], "tier": 3, "track": "general", "ats": "smartrecruiters",
                    "careers_url": f"https://careers.smartrecruiters.com/{ident}",
                    "scrape_url": url, "scrape_method": "smartrecruiters_api",
                    "discovered_from": f"smartrecruiters_search_{country}"})
        print(f"  + {name} ({ident}) {n} roles", flush=True)
    Path(out).write_text(json.dumps(new, indent=2), encoding="utf-8")
    print(f"{len(found)} employers seen in {country}; {len(new)} new verified boards -> {out}")
    if "--apply" in sys.argv and new:
        f = SCRAPER / "targets.json"
        body = f.read_text(encoding="utf-8").rstrip()
        chunk = ",\n".join("  " + json.dumps(t, indent=2).replace("\n", "\n  ") for t in new)
        f.write_text(body[:-1].rstrip() + ",\n" + chunk + "\n]\n", encoding="utf-8")
        json.loads(f.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()

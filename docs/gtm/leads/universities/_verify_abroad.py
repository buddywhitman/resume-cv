"""Upgrades 'unverified' abroad routes to 'found' when the mailbox text is on the institution's own careers page (robots.txt obeyed)."""
import csv, re, sys, urllib.robotparser
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse
import requests
UA = "Mozilla/5.0 (compatible; EmployedContactReader/1.0; +https://jobs.guaqai.me/support)"
def check(r):
    if r["status"] != "unverified" or not r["route"]:
        return r
    u = r["page"]
    try:
        host = urlparse(u).netloc
        rp = urllib.robotparser.RobotFileParser()
        t = requests.get(f"https://{host}/robots.txt", timeout=8, headers={"User-Agent": UA})
        rp.parse(t.text.splitlines() if t.ok else [])
        if not rp.can_fetch(UA, u):
            return {**r, "status": "robots"}
        p = requests.get(u, timeout=15, headers={"User-Agent": UA})
        txt = p.text.lower() if p.ok else ""
        if r["route"].lower() in txt or r["route"].lower().replace("@", "[at]") in txt:
            return {**r, "status": "found"}
        return {**r, "status": "not-on-page"}
    except requests.RequestException:
        return {**r, "status": "unreachable"}
rows = list(csv.DictReader(open("abroad-routes.csv", encoding="utf-8")))
with ThreadPoolExecutor(12) as ex:
    out = list(ex.map(check, rows))
w = csv.DictWriter(open("abroad-routes.csv", "w", newline="", encoding="utf-8"), list(out[0])); w.writeheader(); w.writerows(out)
from collections import Counter
print(Counter(r["status"] for r in out))
print(Counter(r["country"] for r in out if r["status"] == "found"))

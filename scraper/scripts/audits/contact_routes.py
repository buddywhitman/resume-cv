"""Finds published role mailboxes on organisations' own sites (#227 outreach). Read-only crawl.

    python scripts/audits/contact_routes.py ../docs/gtm/leads/expansion/domains.csv out.csv

Rules: robots.txt obeyed; at most 8 pages per site; only addresses on the organisation's own
domain whose local part names a role. Personal addresses are never written. Obfuscated
addresses ("name [at] ...") are left alone: the site is asking not to be harvested.
"""
import csv
import re
import sys
import urllib.robotparser
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin, urlparse

import requests

UA = "Mozilla/5.0 (compatible; EmployedContactReader/1.0; +https://jobs.guaqai.me/support)"
# per segment: acceptable local parts, best first
ROLES = {
    "edu": r"placements?|tpo|cdc|training(and)?placements?|careers?(service|centre|center)?|planning(team)?|registrar|dean[._-]?academics?|partnerships?|procurement|purchase|info|enquir(y|ies)|contact",
    "gov": r"research|data|skills|labou?r|economics?|invest(ment|ments|or(s)?services?|inus)?|fdi|promotion|partnerships?|procurement|info|enquir(y|ies)|contact(us)?|helpdesk",
    "econ": r"research|data|economics?|library|partnerships?|info|enquir(y|ies)|contact(us)?",
    "quant": r"data(partners|vendors|sourcing|services)?|vendors?|research|partnerships?|marketdata|info|contact(us)?",
    "fund": r"research|data|partnerships?|platform|portfolio|institutional|info|contact(us)?|hello|enquir(y|ies)",
    "strategy": r"strategy|research|insights?|partnerships?|alliances|procurement|info|contact(us)?|hello",
}
LINK = re.compile(r'href=["\']([^"\'#]+)["\']', re.I)
WANT = re.compile(r"placement|tpo|career|contact|procure|supplier|vendor|research|partner|reach", re.I)
MAIL = re.compile(r"[A-Za-z0-9._+-]{2,40}@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def rank(segment, local):
    for i, alt in enumerate(split_alts(ROLES[segment])):
        if re.fullmatch(rf"({alt})([._-]?(cell|office|dept|team|india|desk))?\d?", local, re.I):
            return i
    return None


def split_alts(pattern):
    out, depth, cur = [], 0, ""
    for ch in pattern:
        depth += (ch == "(") - (ch == ")")
        if ch == "|" and not depth:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    return out + [cur]


def find(row):
    dom, seg = row["domain"], row["segment"]
    s = requests.Session()
    s.headers["User-Agent"] = UA
    rp = urllib.robotparser.RobotFileParser()
    base = None
    for start in (f"https://www.{dom}/", f"https://{dom}/"):
        try:
            r = s.get(start, timeout=12)
            if r.ok:
                base, home = r.url, r
                break
        except requests.RequestException:
            pass
    if not base:
        return {**row, "status": "unreachable"}
    try:
        t = s.get(urljoin(base, "/robots.txt"), timeout=8)
        rp.parse(t.text.splitlines() if t.ok else [])
    except requests.RequestException:
        rp.parse([])
    if not rp.can_fetch(UA, base):
        return {**row, "status": "robots"}
    links = []
    for h in LINK.findall(home.text):
        u = urljoin(base, h)
        if urlparse(u).netloc.endswith(dom) and WANT.search(u) and u not in links and not u.lower().endswith((".pdf", ".jpg", ".png", ".css", ".js")):
            links.append(u)
    links.sort(key=lambda u: 0 if re.search("placement|tpo|research|data", u, re.I) else 1)
    links += [urljoin(base, p) for p in ("/contact", "/contact-us", "/placements", "/contactus", "/about/contact-us", "/placement") if urljoin(base, p) not in links]
    best = None
    for u, r in [(base, home)] + [(u, None) for u in links[:9]]:
        try:
            if r is None:
                if not rp.can_fetch(UA, u):
                    continue
                r = s.get(u, timeout=12)
            if not r.ok or "html" not in r.headers.get("content-type", ""):
                continue
        except requests.RequestException:
            continue
        for m in MAIL.findall(r.text[:1_500_000]):
            local, host = m.rsplit("@", 1)
            host = host.lower().rstrip(".")
            if host != dom and not host.endswith("." + dom):
                continue
            k = rank(seg, local)
            if k is not None and (best is None or k < best[0]):
                best = (k, f"{local}@{host}", u)
    if not best:
        return {**row, "status": "none"}
    generic = re.match(r"info|enquir|contact|hello|registrar", best[1], re.I)
    return {**row, "status": "found", "email": best[1], "quality": "generic" if generic else "role", "page": best[2]}


def main(src, dst):
    rows = list(csv.DictReader(open(src, encoding="utf-8")))
    with ThreadPoolExecutor(16) as ex:
        out = list(ex.map(find, rows))
    with open(dst, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, ["segment", "country", "city", "domain", "status", "quality", "email", "page"])
        w.writeheader()
        w.writerows(out)
    from collections import Counter
    print(Counter((r["status"], r.get("quality", "")) for r in out))
    print(Counter((r["segment"], r["country"]) for r in out if r["status"] == "found"))


if __name__ == "__main__":
    assert rank("edu", "placements") == 0 and rank("edu", "john.smith") is None and rank("edu", "placement.cell") == 0
    main(*sys.argv[1:3])

#!/usr/bin/env python3
"""Fetch a posting's full description and application questions from its ATS.

    python jobhunt/fetch_jd.py <apply url> [--out dir]

Uses each ATS's public JSON where one exists (Greenhouse, Lever, Ashby, Workday, SmartRecruiters) and
falls back to rendering the page in headless Chromium. Prints JSON {ats, title, company, location,
text, questions[], apply_url}; with --out also writes jd.md and questions.json.
"""
import html
import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36",
      "Accept": "application/json, text/html;q=0.8"}


def get(url, data=None, headers=None):
    req = urllib.request.Request(url, data=data, headers={**UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read().decode("utf-8", "replace")


def strip(h):
    h = html.unescape(h or "")
    h = re.sub(r"(?is)<(script|style).*?</\1>", " ", h)
    h = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</h[1-6]>|</tr>", "\n", h)
    h = re.sub(r"(?i)<li[^>]*>", "\n- ", h)
    h = re.sub(r"<[^>]+>", " ", h)
    h = html.unescape(h)
    return re.sub(r"\n\s*\n\s*\n+", "\n\n", re.sub(r"[ \t\xa0]+", " ", h)).strip()


# Eightfold-hosted career sites: host -> (API domain, company). Add a site here and its postings read like any ATS.
EIGHTFOLD = {"apply.careers.microsoft.com": ("microsoft.com", "Microsoft"), "jobs.careers.microsoft.com": ("microsoft.com", "Microsoft"),
             "careers.microsoft.com": ("microsoft.com", "Microsoft"), "jobs.infineon.com": ("infineon.com", "Infineon")}


def detect(url):
    u = urllib.parse.urlparse(url)
    host, path = u.netloc.lower(), u.path
    if "greenhouse.io" in host:
        m = re.search(r"/([^/]+)/jobs/(\d+)", path) or re.search(r"for=([^&]+).*token=(\d+)", u.query)
        return ("greenhouse", m.groups()) if m else ("generic", None)
    if "lever.co" in host:
        m = re.search(r"^/([^/]+)/([0-9a-f-]{36})", path)
        return ("lever", m.groups()) if m else ("generic", None)
    if "ashbyhq.com" in host:
        m = re.search(r"^/([^/]+)/([0-9a-f-]{36})", path)
        return ("ashby", m.groups()) if m else ("generic", None)
    if "myworkdayjobs.com" in host:
        m = re.search(r"^/(?:[a-z]{2}-[A-Z]{2}/)?([^/]+)/(job/.+)$", path)
        return ("workday", (host, host.split(".")[0], m.group(1), m.group(2))) if m else ("generic", None)
    if "smartrecruiters.com" in host:
        m = re.search(r"^/([^/]+)/(\d+)", path)
        return ("smartrecruiters", m.groups()) if m else ("generic", None)
    if host == "jobs.workable.com":
        m = re.search(r"^/view/([A-Za-z0-9]+)", path)
        return ("workable_jobs", (m.group(1),)) if m else ("generic", None)
    if "zohorecruit." in host or re.search(r"^/jobs/Careers/\d+", path):
        return ("zoho_recruit", None)      # description is rendered into the page: read through the browser below
    if host == "jobs.gem.com":   # Gem job boards: /<board>/<post id>; the page is a JS app, its public API serves the posting
        m = re.search(r"^/([^/]+)/([A-Za-z0-9_-]{20,})", path)
        return ("gem", m.groups()) if m else ("generic", None)
    if host in EIGHTFOLD:   # Eightfold career sites (Microsoft, Infineon): /careers/job/<id> or ?pid=<id>
        m = re.search(r"/job/(\d+)", url) or re.search(r"[?&]pid=(\d+)", url)
        return ("eightfold", (host, m.group(1))) if m else ("generic", None)
    return ("generic", None)


def fetch(url):
    ats, key = detect(url)
    out = {"ats": ats, "apply_url": url, "title": "", "company": "", "location": "", "text": "", "questions": []}
    try:
        if ats == "greenhouse":
            j = json.loads(get("https://boards-api.greenhouse.io/v1/boards/%s/jobs/%s?questions=true" % key))
            out.update(title=j.get("title", ""), company=j.get("company_name") or key[0],
                       location=(j.get("location") or {}).get("name", ""), text=strip(j.get("content")))
            for q in j.get("questions", []) or []:
                f = (q.get("fields") or [{}])[0]
                out["questions"].append({"label": q.get("label"), "required": q.get("required"), "type": f.get("type"),
                                         "options": [v.get("label") for v in f.get("values", []) or []]})
        elif ats == "lever":
            j = json.loads(get("https://api.lever.co/v0/postings/%s/%s" % key))
            body = (j.get("descriptionPlain") or "") + "\n" + "\n".join(
                "%s\n%s" % (x.get("text", ""), strip(x.get("content"))) for x in j.get("lists", []) or []) + "\n" + (j.get("additionalPlain") or "")
            out.update(title=j.get("text", ""), company=key[0], location=(j.get("categories") or {}).get("location", ""), text=body.strip())
        elif ats == "ashby":
            j = json.loads(get("https://api.ashbyhq.com/posting-api/job-board/%s?includeCompensation=true" % key[0]))
            for p in j.get("jobs", []):
                if p.get("id") == key[1]:
                    comp = (p.get("compensation") or {}).get("compensationTierSummary") or ""
                    out.update(title=p.get("title", ""), company=key[0], location=p.get("location", ""),
                               text=(p.get("descriptionPlain") or strip(p.get("descriptionHtml"))) + ("\nCompensation: " + comp if comp else ""))
        elif ats == "workday":
            host, tenant, site, jpath = key
            j = json.loads(get("https://%s/wday/cxs/%s/%s/%s" % (host, tenant, site, jpath)))
            info = j.get("jobPostingInfo", {})
            out.update(title=info.get("title", ""), company=tenant, location=info.get("location", ""), text=strip(info.get("jobDescription")))
        elif ats == "smartrecruiters":
            j = json.loads(get("https://api.smartrecruiters.com/v1/companies/%s/postings/%s" % key))
            secs = (j.get("jobAd") or {}).get("sections", {})
            out.update(title=j.get("name", ""), company=(j.get("company") or {}).get("name", key[0]),
                       location=(j.get("location") or {}).get("fullLocation", ""),
                       text="\n\n".join("%s\n%s" % (v.get("title", ""), strip(v.get("text"))) for v in secs.values() if isinstance(v, dict)))
        elif ats == "workable_jobs":      # jobs.workable.com is a JS app, but its public API serves the posting (apply.workable.com's own API rate-limits)
            j = json.loads(get("https://jobs.workable.com/api/v1/jobs/%s" % key[0]))
            loc = j.get("location") or {}
            out.update(title=j.get("title", ""), company=(j.get("company") or {}).get("title", "") if isinstance(j.get("company"), dict) else "",
                       location=", ".join(x for x in (loc.get("city"), loc.get("subregion"), loc.get("countryName")) if x) + (" (remote)" if j.get("workplace") == "remote" else ""),
                       text=strip("\n".join(j.get(k) or "" for k in ("description", "requirementsSection", "benefitsSection"))))
            if j.get("state") not in (None, "published"):
                out["closed"] = True
        elif ats == "gem":                # api.gem.com/job_board/v0/<board>/job_posts/<id>: title, location, work type and plain text
            j = json.loads(get("https://api.gem.com/job_board/v0/%s/job_posts/%s" % key))
            places = [((o.get("location") or {}).get("name") or o.get("name") or "") for o in (j.get("offices") or [])]
            names = [x for x in [(j.get("location") or {}).get("name", "")] + places if x]
            loc = "; ".join(dict.fromkeys(names)) + (" (remote)" if j.get("location_type") == "remote" else "")
            out.update(title=j.get("title", ""), company=key[0].replace("-", " ").title(), location=loc,
                       text=strip("Location: %s\n%s" % (loc, j.get("content_plain") or j.get("content") or "")))
        elif ats == "eightfold":          # the page is a JS app; its public API serves the posting as JSON
            dom, company = EIGHTFOLD[key[0]]
            j = json.loads(get("https://%s/api/apply/v2/jobs/%s?domain=%s" % (key[0], key[1], dom)))
            out.update(title=j.get("posting_name") or j.get("name", ""), company=company,
                       location="; ".join(j.get("locations") or [j.get("location") or ""]),
                       text=strip(j.get("job_description") or ""))
    except Exception as e:  # fall through to the browser
        out["api_error"] = str(e)[:200]
        if ats in ("greenhouse", "lever", "ashby", "smartrecruiters") and re.search(r"\b(404|410)\b", str(e)):
            out["closed"] = True                 # the ATS says this posting no longer exists: its page would only show the board
            return out
    if ats == "ashby" and not out["text"] and "api_error" not in out:
        out["closed"] = True                     # board readable, posting id gone
        return out
    if len(out["text"]) < 300:
        js = ("const {chromium}=require('playwright');(async()=>{const b=await chromium.launch();const p=await b.newPage();"
              "await p.goto(process.argv[1],{waitUntil:'domcontentloaded',timeout:45000});await p.waitForTimeout(3500);"
              "const t=await p.evaluate(()=>({title:document.title,text:document.body.innerText}));console.log(JSON.stringify(t));await b.close()})()"
              ".catch(e=>{console.error(String(e));process.exit(1)})")
        r = subprocess.run(["node", "-e", js, url], capture_output=True, text=True, timeout=90)
        if r.returncode == 0:
            t = json.loads(r.stdout.strip().splitlines()[-1])
            text = t["text"].strip()
            if ats == "zoho_recruit":       # drop the cookie banner and share buttons around the posting
                text = re.sub(r"(?s)^.*?Manage cookies\s*Accept all Decline non-essential\s*", "", text)
                text = re.sub(r"(?s)\n\s*I'm interested\s*View all jobs.*$", "", text)
            out["text"] = text
            out["title"] = out["title"] or t["title"]
    return out


if __name__ == "__main__":
    url = sys.argv[1]
    res = fetch(url)
    if "--out" in sys.argv:
        d = sys.argv[sys.argv.index("--out") + 1]
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "jd.md"), "w", encoding="utf-8") as f:
            f.write("# %s\n%s · %s\n%s\n\n%s\n" % (res["title"], res["company"], res["location"], res["apply_url"], res["text"]))
        with open(os.path.join(d, "questions.json"), "w", encoding="utf-8") as f:
            json.dump(res["questions"], f, indent=1, ensure_ascii=False)
    print(json.dumps({k: (v if k != "text" else v[:300] + "...") for k, v in res.items()}, ensure_ascii=False)[:1500])
    print("chars:", len(res["text"]), "questions:", len(res["questions"]))

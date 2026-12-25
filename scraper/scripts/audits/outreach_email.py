"""Builds one touch-1 outreach email per institution (#227), with its report PDF.

    python scripts/audits/outreach_email.py DATA.json REPORT_DIR LEAD... [--routes routes.csv] (--to ADDR | --send-real) > send.py
    ssh <edge> 'docker exec -i job-scraper-dashboard python -' < send.py      # sends one email per LEAD, 20 s apart

Sending is a separate, explicit step on purpose. --to marks the subject with the real recipient.
"""
import argparse
import base64
import csv
import html
import json

FROM = "Pulkit Kumar <pulkit@guaqai.me>"
REPLY = "pulkit@guaqai.me"
WORDMARK = "https://jobs.guaqai.me/assets/brand/wordmark-light.png"
PAGE = "https://jobs.guaqai.me/hiring-intelligence"
# slug: (kind, real recipient, opening sentence)
LEADS = {
    "huddersfield": ("team", "planning.team@hud.ac.uk", "I read that your Graduate Career Explorer and course-planning dashboard use Lightcast data. We have a second view that may sit well beside it: live roles read directly from employers' own careers boards."),
    "dallas": ("team", "LMIC@DallasCollege.edu", "I read that your Labor Market Intelligence Center checks proposed programs against employment, growth and wages. Live postings read directly from employers' own careers boards may add a useful check on current demand."),
    "lmic": ("team", "research@lmic-cimt.ca", "I read in your FAQ that the Canadian Job Trends Dashboard sources its postings from Lightcast. We hold a different, narrower layer: postings read directly from employers' own careers boards."),
    "falmouth": ("route", "procurement@fxplus.ac.uk", "the team that reviews Falmouth University's course portfolio"),
    "ntu": ("route", "enquiries@ntu.ac.uk", "the Market and Insights team"),
    "winchester": ("route", "collaborate@winchester.ac.uk", "the team that runs CPD course approval and strategy"),
    "bath": ("route", "industryofferings@bathcollege.ac.uk", "whoever leads curriculum planning and careers"),
    "minnesota": ("route", "purchase@umn.edu", "the Office of Distributed Learning"),
    "easternct": ("route", "purchasing@easternct.edu", "academic departments that use labor market information"),
    "austinpeay": ("route", "appurchasing@apsu.edu", "the team that runs Career Coach and the Academic Program Finder"),
}
ACRONYMS = {"aws": "AWS", "bim": "BIM", "crm": "CRM", "sql": "SQL", "ms office": "MS Office", "ci/cd": "CI/CD",
            "agile / scrum": "Agile/Scrum", "azure": "Azure", "python": "Python", "advanced excel": "advanced Excel"}


CITY = {"Bengaluru": "in_bengaluru", "Delhi NCR": "in_delhi", "Mumbai": "in_mumbai", "Pune": "in_pune",
        "Chennai": "in_chennai", "Hyderabad": "in_hyderabad", "Kolkata": "in_kolkata", "Ahmedabad": "in_ahmedabad"}
MARKETS = ("quant", "fund", "strategy")
# segment -> its own page on the site; the university LEADS have no routes row, so "edu" is the default
PAGES = {"edu": "universities", "gov": "government", "econ": "government", "quant": "markets",
         "fund": "investors", "strategy": "investors"}
ASK = {"quant": "Is there a ticker list or sector you would want a free coverage report on? The panel is point in time, with ticker mapping and Parquet download.",
       "fund": "Is there a set of listed names or sectors you follow? I can send a free coverage report showing who is hiring ahead of or behind peers.",
       "strategy": "Which competitors or categories matter to you? I can send a free report on where they are hiring and which technologies they name."}


def expansion(row):
    """(slug in the report data, or None for the sector-table variant; builder row)."""
    seg, country = row["segment"], row["country"]
    if seg in MARKETS:
        return None
    return CITY.get(row["city"], "in_all") if country == "IN" else f"{country.lower()}_all"


def lead_paras(row, data):
    """Paragraphs and subject for a lead found by contact_routes.py."""
    seg = row["segment"]
    if seg in MARKETS:
        top = [f"{r['name']}: {r['open_roles']:,} open roles, {r['chg_30_pct']:+.1f}% over 30 days (same employers)"
               for r in data["sectors"][:5]]
        return "Hiring by sector, read from employers' own careers boards", ["Hello,",
            "I run Employed, a hiring-intelligence layer built on postings read directly from employers' own careers boards.",
            f"The five largest sectors on {data['as_of']}:", top, ASK[seg],
            "Our history starts in September 2026, so this is early data: useful for monitoring, not yet for long backtests.",
            "If this belongs with someone else, a forward would help. If you would rather not hear from us, reply \"no\" and I will not write again."]
    o = data["orgs"][expansion(row)]
    rows = [r for r in o["local"] if r["skills"]]
    tot, ent = (sum(r[k] for r in o["local"]) for k in ("live", "entry"))
    if seg == "edu" and row["country"] != "IN":
        return abroad_paras(row, data, o, tot, ent)
    top = [f"{r['field']}: {r['live']:,} live, {r['entry']:,} entry level. Most named: "
           + ", ".join(f"{ACRONYMS.get(s, s)} {p}%" for s, p in r["skills"][:3]) for r in rows[:4]]
    intro = {"edu": "I run Employed. We read job openings directly from employers' own careers sites every day and turn them into a plain picture of what employers are asking for. Placement cells and academic teams can use it to see who is hiring at entry level and which skills to build into courses and training.",
             "gov": "I run Employed. We read job openings directly from employers' own careers sites every day, which shows which employers are hiring, for which skills and where, as input for skilling and employment programmes.",
             "econ": "I run Employed. We read job openings directly from employers' own careers sites every day and keep a daily panel by employer, field and place that may serve as a labour-demand covariate."}[seg]
    who = {"edu": "your placement cell or academic leadership", "gov": "your skilling or research team", "econ": "your labour research team"}[seg]
    return f"{o['area']}: who is hiring and for which skills", ["Hello,", intro,
        f"In {'the ' + o['area'] if o['area'].startswith('United') else o['area']} on {data['as_of']} we could classify {tot:,} live openings by field, {ent:,} of them entry level. The four largest fields:", top,
        "The attached report covers every field and the largest entry-level employers. Percentages are shares of tagged postings: demand named in adverts, not adoption or placements. Our history starts in September 2026.",
        f"Could you pass this to {who}? A free version for your own programmes or cities is one reply away, and universities and public bodies have a research plan with a free 15-day pilot.",
        "If you would rather not hear from us, reply \"no\" and I will not write again."]


def abroad_paras(row, data, o, tot, ent):
    """Careers services outside India: lead with entry-level roles that state visa sponsorship (employer's own words only)."""
    vis = sum(r.get("visa", 0) for r in o["local"])
    place = o["country"] if not o["country"].startswith("United") else "the " + o["country"]
    stated = f"{vis:,} of them state that the employer sponsors a visa" if vis else "none of them state visa sponsorship in the posting text, and we count only what the posting says"
    others = [f"{r['country']} {r['stated']:,}" for r in data.get("visa_by_country", []) if r["country"] != o["country"]][:3]
    para = (f"In {place} on {data['as_of']} we could classify {tot:,} live openings by field from employers' own careers sites; {ent:,} are entry level "
            f"(internship, new graduate or junior), and {stated}.")
    if others:
        para += " Entry-level postings that state sponsorship elsewhere: " + ", ".join(others) + "."
    return f"{place[0].upper() + place[1:]}: entry-level roles and visa sponsorship stated, for your students", ["Hello,",
        "I run Employed. We read job openings directly from employers' own careers sites every day. Careers and employability teams can use it to show international and domestic students which entry-level roles exist, which employers say they sponsor a visa, and which skills the postings name.",
        para,
        "The attached report breaks this down by field, with the skills named most and the largest entry-level employers. Percentages are shares of tagged postings: demand named in adverts, not placements or advice. Our history starts in September 2026, so it is a snapshot.",
        "Could you pass this to the person who runs employer engagement or international careers? A free version cut to your own programmes, cities or cohorts is one reply away, and universities have a research plan with a free 15-day pilot.",
        "If you would rather not hear from us, reply \"no\" and I will not write again."]


def followup(lead, data, touch):
    """Touches 2-4 (days 5, 12, 21). Short, no attachment; stop the sequence on any reply."""
    row = lead if isinstance(lead, dict) else None
    seg = row["segment"] if row else "edu"
    first = build(lead, data)[0]
    if touch == 2:
        if seg in MARKETS:
            m = max(data["sectors"][:8], key=lambda r: r["chg_30_pct"])
            fact = (f"One number since my note: {m['name']} open roles moved {m['chg_30_pct']:+.1f}% over the 30 days to "
                    f"{data['as_of']}, counting only employers seen on both days.")
        else:
            o = data["orgs"][expansion(row) if row else lead]
            r = [x for x in o["local"] if x["skills"]][1]
            s, p = r["skills"][0]
            fact = (f"One number from {o['area']} on {data['as_of']}: in {r['field']}, {p}% of tagged live postings name "
                    f"{ACRONYMS.get(s, s)} ({r['live']:,} live postings, {r['entry']:,} entry level).")
        paras = ["Hello,", fact, "I can cut a free coverage report to your own list of programmes, cities, sectors or names. What should it cover?"]
    elif touch == 3:
        paras = ["Hello,", "The page for teams like yours, with what is measured and its limits:", f"{PAGE}/{PAGES[seg]}",
                 "There is a free 15-day pilot with 2 seats and API access. Our history starts in September 2026, so judge it on current coverage, not long trends.",
                 "Shall I open one?"]
    else:
        paras = ["Hello,", "This is my last note. If another person or team owns this, a forward would help. If it is not useful, no action is needed and I will not write again."]
    if touch < 4:
        paras.append("To stop these emails, reply \"no\".")
    return render(f"Re: {first}", paras, {"country": ""}, seg)


def build(slug, data):
    seg = slug["segment"] if isinstance(slug, dict) else "edu"
    if isinstance(slug, dict):
        subject, paras = lead_paras(slug, data)
        o = {"country": {"IN": "India", "GB": "United Kingdom", "AU": "Australia", "NZ": "Australia", "IE": "United Kingdom", "SG": "United Kingdom", "MY": "United Kingdom"}.get(slug["country"], "")}
        return render(subject, paras, o, seg)
    kind, _, opener = LEADS[slug]
    o = data["orgs"][slug]
    rows = [r for r in o["local"] if r["skills"]]
    tot, ent = (sum(r[k] for r in o["local"]) for k in ("live", "entry"))
    top = [f"{r['field']}: {r['live']:,} live, {r['entry']:,} entry level. Most named: "
           + ", ".join(f"{ACRONYMS.get(s, s)} {p}%" for s, p in r["skills"][:3]) for r in rows[:4]]
    scope = (f"Across {o['area']}, employers' own careers boards showed {tot:,} live postings on {data['as_of']} "
             f"that we could classify by field, {ent:,} of them entry level.")
    if kind == "team":
        subject = f"{o['area']}: skills employers name, field by field"
        paras = ["Hello,", opener, scope + " The four largest fields:", top,
                 f"The attached report covers all {len(o['local'])} fields locally and nationally, with the largest entry-level employers. "
                 "Percentages are shares of tagged postings: demand named in adverts, not adoption. Our history starts in September 2026, so read it as a snapshot.",
                 "Would a version cut to your own programs or target cities be useful? A 15-minute call or a reply with your list is enough.",
                 "If this is not your area, or you would rather not hear from us, reply \"no\" and I will not write again."]
    else:
        subject = f"Please forward: free skills report for {o['name']}"
        paras = ["Hello,", f"Could you forward this to {opener}?",
                 f"I have attached a free report on the skills employers are naming in {o['area']}, field by field, with the largest entry-level employers. "
                 + scope + " It is a snapshot of demand named in adverts, not adoption.",
                 "If it is useful, I am glad to cut it to specific programs. If not, reply \"no\" and I will not write again."]
    return render(subject, paras, o, seg)


def render(subject, paras, o, seg):
    page = f"{PAGE}/{PAGES[seg]}"
    short = page.removeprefix("https://")
    if o["country"] in ("United Kingdom", "India", "Australia"):
        paras = [p.replace("programs", "programmes") if isinstance(p, str) else p for p in paras]
    sig = ["Pulkit Kumar", "Co-founder and CTO, Employed by Guaq AI", "Guaq AI Private Limited, 162, Ferns City, Doddanekundi, Mahadevapura, Bangalore 560048, India", f"pulkit@guaqai.me | +91 90030 37804 | {page}"]
    text = "\n\n".join("\n".join("- " + i for i in p) if isinstance(p, list) else p for p in paras) + "\n\nRegards,\n" + "\n".join(sig)
    e = html.escape
    body = "".join("<ul>" + "".join(f"<li>{e(i)}</li>" for i in p) + "</ul>" if isinstance(p, list) else f"<p>{e(p)}</p>" for p in paras)
    body = (f'<div style="font:14px/1.55 Arial,sans-serif;max-width:600px">{body}<p>Regards,<br>{e(sig[0])}<br>'
            f'<span style="color:#544F47">Co-founder and CTO</span></p>'
            f'<p style="margin:14px 0 4px"><a href="{page}"><img src="{WORDMARK}" width="180" height="40" alt="Employed by Guaq AI" style="display:block;border:0"></a></p>'
            f'<p style="font-size:12px;color:#6b6b6b;margin:6px 0">Guaq AI Private Limited<br>162, Ferns City, Doddanekundi, Mahadevapura, Bangalore 560048, India<br><a href="mailto:{REPLY}">{REPLY}</a> | <a href="tel:+919003037804">+91 90030 37804</a><br><a href="{page}">{short}</a></p></div>')
    return subject, text, body


def message(lead, data, reports, to, test, touch=1):
    """lead: a LEADS slug or a routes.csv row."""
    subject, text, body = build(lead, data) if touch == 1 else followup(lead, data, touch)
    real = LEADS[lead][1] if isinstance(lead, str) else lead["email"]
    slug = lead if isinstance(lead, str) else expansion(lead)
    msg = dict(to=to or real, subject=f"[TEST for {real}] {subject}" if test else subject, text=text, html_body=body,
               from_address=FROM, reply_to=REPLY, headers={"List-Unsubscribe": f"<mailto:{REPLY}?subject=unsubscribe>"})
    if slug and touch == 1:
        name = f"employed-skills-{slug}.pdf"
        msg["attachments"] = [{"filename": name, "content": base64.b64encode(open(f"{reports}/{name}", "rb").read()).decode()}]
    return msg


def main():
    """Each LEAD is a LEADS slug or an email address from --routes. Real sends need --send-real;
    --to redirects every message (test mode)."""
    ap = argparse.ArgumentParser()
    ap.add_argument("data"), ap.add_argument("reports"), ap.add_argument("leads", nargs="+")
    ap.add_argument("--routes"), ap.add_argument("--skip", help="file of addresses already contacted (one per line): never sent to again"), ap.add_argument("--to"), ap.add_argument("--send-real", action="store_true")
    ap.add_argument("--touch", type=int, choices=(1, 2, 3, 4), default=1)
    a = ap.parse_args()
    if bool(a.to) == a.send_real:
        ap.error("give exactly one of --to (test) or --send-real")
    data = json.load(open(a.data, encoding="utf-8"))
    found = {r["email"]: r for r in csv.DictReader(open(a.routes, encoding="utf-8")) if r["email"]} if a.routes else {}
    msgs = [message(found.get(x, x), data, a.reports, a.to, bool(a.to), a.touch) for x in a.leads]
    skip = {x.strip().lower() for x in open(a.skip, encoding="utf-8")} if a.skip else set()
    # Each recipient is claimed with an exclusive file in /tmp/outreach_claims before sending, so a second copy of this
    # script (or a relaunch after a stall) skips what the first already sent. Never kill and relaunch: re-run is safe.
    print("import json, time, os, hashlib, email_alerts as e")
    print(f"CLAIM = {a.send_real!r}\nSKIP = set({sorted(skip)!r})\nos.makedirs('/tmp/outreach_claims', exist_ok=True)")
    print(f"for m in json.loads({json.dumps(json.dumps(msgs))}):\n"
          "    k = m['to'].lower()\n"
          "    if k in SKIP:\n        print('SKIP', k, flush=True); continue\n"
          "    try:\n        if CLAIM: os.close(os.open('/tmp/outreach_claims/' + hashlib.md5(k.encode()).hexdigest(), os.O_CREAT | os.O_EXCL))\n"
          "    except FileExistsError:\n        print('CLAIMED', k, flush=True); continue\n"
          "    print(m['to'], e.send_campaign(**m), flush=True)\n    time.sleep(20)")

if __name__ == "__main__":
    main()

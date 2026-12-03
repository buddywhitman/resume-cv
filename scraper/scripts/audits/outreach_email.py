"""Builds one touch-1 outreach email per institution (#227), with its report PDF.

    python scripts/audits/outreach_email.py DATA.json REPORT_DIR SLUG --to ADDR [--test] > send.py
    ssh <edge> 'docker exec -i job-scraper-dashboard python -' < send.py      # sends exactly one email

Sending is a separate, explicit step on purpose. --test marks the subject with the real recipient.
"""
import argparse
import base64
import html
import json

FROM = "Pulkit Kumar <pulkit@guaqai.me>"
REPLY = "pulkit@guaqai.me"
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


def build(slug, data):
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
    if o["country"] == "United Kingdom":
        paras = [p.replace("programs", "programmes") if isinstance(p, str) else p for p in paras]
    sig = ["Pulkit Kumar", "Co-founder and CTO, Employed by Guaq AI (Guaq AI Private Limited, India)", f"pulkit@guaqai.me | +91 99451 17488 | {PAGE}"]
    text = "\n\n".join("\n".join("- " + i for i in p) if isinstance(p, list) else p for p in paras) + "\n\nRegards,\n" + "\n".join(sig)
    e = html.escape
    body = "".join("<ul>" + "".join(f"<li>{e(i)}</li>" for i in p) + "</ul>" if isinstance(p, list) else f"<p>{e(p)}</p>" for p in paras)
    body = (f'<div style="font:14px/1.55 Arial,sans-serif;max-width:600px">{body}<p>Regards,<br>{e(sig[0])}<br>'
            f'<span style="color:#544F47">Co-founder and CTO</span></p>'
            f'<p style="margin:14px 0 4px"><span style="font:bold 17px Georgia,serif;background:#CCFF33;color:#14110F;border:2px solid #14110F;padding:2px 7px">Employed</span>'
            f' <span style="font:bold 14px Georgia,serif">by Guaq AI</span></p>'
            f'<p style="font-size:12px;color:#544F47;margin:6px 0">Guaq AI Private Limited, India<br><a href="mailto:{REPLY}">{REPLY}</a> | +91 99451 17488<br><a href="{PAGE}">jobs.guaqai.me/hiring-intelligence</a></p></div>')
    return subject, text, body


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("data"), ap.add_argument("reports"), ap.add_argument("slug", choices=LEADS)
    ap.add_argument("--to", required=True), ap.add_argument("--test", action="store_true")
    a = ap.parse_args()
    subject, text, body = build(a.slug, json.load(open(a.data, encoding="utf-8")))
    if a.test:
        subject = f"[TEST for {LEADS[a.slug][1]}] {subject}"
    name = f"employed-skills-{a.slug}.pdf"
    pdf = base64.b64encode(open(f"{a.reports}/{name}", "rb").read()).decode()
    msg = dict(to=a.to, subject=subject, text=text, html_body=body, from_address=FROM, reply_to=REPLY,
               headers={"List-Unsubscribe": f"<mailto:{REPLY}?subject=unsubscribe>"},
               attachments=[{"filename": name, "content": pdf}])
    print(f"import json, email_alerts as e\nprint(e.send_campaign(**json.loads({json.dumps(msg)!r})))")


if __name__ == "__main__":
    main()

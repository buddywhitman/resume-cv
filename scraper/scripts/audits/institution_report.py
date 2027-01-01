"""Per-institution field and skill report for B2B outreach (#227). Read-only, aggregates only.

    docker exec -i job-scraper-worker python - < scripts/audits/institution_report.py > data.json
    python scripts/audits/institution_report.py --render data.json out_dir   # PDF, needs playwright
"""
import html
import json
import os
import sys

# slug: (organisation, country scope, area label, location regex)
ORGS = {
    "huddersfield": ("University of Huddersfield", "uk", "West and South Yorkshire and Manchester", r"\m(huddersfield|leeds|bradford|halifax|wakefield|sheffield|manchester)\M"),
    "dallas": ("Dallas College", "us", "Dallas-Fort Worth", r"\m(dallas|fort worth|irving|plano|richardson)\M"),
    "lmic": ("Labour Market Information Council", "ca", "Toronto, Montreal and Vancouver", r"\m(toronto|montreal|montréal|vancouver)\M"),
    "falmouth": ("Falmouth University", "uk", "Cornwall and Devon", r"\m(falmouth|truro|cornwall|plymouth|exeter|devon)\M"),
    "ntu": ("Nottingham Trent University", "uk", "the East Midlands", r"\m(nottingham|mansfield|derby|leicester|lincoln)\M"),
    "winchester": ("University of Winchester", "uk", "Hampshire", r"\m(winchester|southampton|portsmouth|basingstoke|hampshire)\M"),
    "bath": ("Bath College", "uk", "Bath and Bristol", r"\m(bath|bristol)\M"),
    "minnesota": ("University of Minnesota Twin Cities", "us", "the Twin Cities and Minnesota", r"\m(minneapolis|saint paul|st\. paul|minnesota)\M|, mn\M"),
    "easternct": ("Eastern Connecticut State University", "us", "Connecticut", r"\mconnecticut\M|, ct\M"),
    "austinpeay": ("Austin Peay State University", "us", "Tennessee", r"\mtennessee\M|, tn\M"),
    "in_bengaluru": ("placement and academic teams in Bengaluru", "india", "Bengaluru", r"\m(bangalore|bengaluru)\M"),
    "in_delhi": ("placement and academic teams in Delhi NCR", "india", "Delhi NCR", r"\m(delhi|gurgaon|gurugram|noida|faridabad|ghaziabad)\M"),
    "in_mumbai": ("placement and academic teams in Mumbai", "india", "Mumbai", r"\mmumbai\M"),
    "in_pune": ("placement and academic teams in Pune", "india", "Pune", r"\mpune\M"),
    "in_chennai": ("placement and academic teams in Chennai", "india", "Chennai", r"\mchennai\M"),
    "in_hyderabad": ("placement and academic teams in Hyderabad", "india", "Hyderabad", r"\mhyderabad\M"),
    "in_kolkata": ("placement and academic teams in Kolkata", "india", "Kolkata", r"\mkolkata\M"),
    "in_ahmedabad": ("placement and academic teams in Ahmedabad", "india", "Ahmedabad", r"\m(ahmedabad|gandhinagar)\M"),
    "in_all": ("institutions in India", "india", "India", r"."),
    "us_all": ("teams in the United States", "us", "the United States", r"."),
    "ca_all": ("teams in Canada", "ca", "Canada", r"."),
    "au_all": ("teams in Australia", "au", "Australia", r"."),
    "ae_all": ("teams in the United Arab Emirates", "ae", "the United Arab Emirates", r"."),
    "sg_all": ("teams in Singapore", "sg", "Singapore", r"."),
    "ie_all": ("teams in Ireland", "ie", "Ireland", r"."),
    "gb_all": ("teams in the United Kingdom", "uk", "United Kingdom", r"."),
    "nz_all": ("teams in New Zealand", "nz", "New Zealand", r"."),
    "my_all": ("teams in Malaysia", "my", "Malaysia", r"."),
    "qa_all": ("teams in Qatar", "qa", "Qatar", r"."),
    "sa_all": ("teams in Saudi Arabia", "sa", "Saudi Arabia", r"."),
    "om_all": ("teams in Oman", "om", "Oman", r"."),
}
COUNTRY = {"nz": "New Zealand", "my": "Malaysia", "qa": "Qatar", "sa": "Saudi Arabia", "om": "Oman", "au": "Australia", "ae": "the United Arab Emirates", "sg": "Singapore", "ie": "Ireland", "india": "India", "uk": "United Kingdom", "us": "United States", "ca": "Canada"}
FIELDS = {"engineering": "Engineering and software", "data_ai": "Data and AI", "product": "Product",
          "design": "Design", "media": "Media", "business": "Business, sales and marketing",
          "finance": "Finance", "legal": "Legal", "people": "People and HR", "operations": "Operations",
          "healthcare": "Healthcare", "education": "Education", "hospitality": "Hospitality",
          "trades": "Skilled trades", "environment": "Agriculture and environment"}
# Boilerplate or mis-tagged strings: they come from employer footers (or "safe" matching SAFe),
# so showing them to a curriculum team would be wrong. ponytail: fix in the tagger, then delete.
NOISE = ["safe", "diversity and inclusion", "data protection", "partnerships", "social media strategy"]
MIN_FIELD = 20      # fewer tagged postings than this: field listed as thin, no skill ranking
ENTRY = ("new_grad", "internship", "junior")


def collect():
    """One streamed pass over the live rows of the countries needed, aggregated here: a few
    hundred GROUP BYs made the production database slow enough to fail health checks."""
    import re
    from collections import Counter, defaultdict

    import psycopg2
    c = psycopg2.connect(os.environ["DATABASE_URL"],
                         options="-c default_transaction_read_only=on -c statement_timeout=180000")
    scopes = sorted({v[1] for v in ORGS.values()})
    rx = {k: re.compile(v[3].replace(r"\m", "\\b").replace(r"\M", "\\b"), re.I) for k, v in ORGS.items()}

    def blank():
        return defaultdict(lambda: [0, 0, 0, Counter(), Counter(), 0])   # live, entry, tagged, skills, employers, entry with stated visa sponsorship

    areas = defaultdict(blank)
    cur = c.cursor("rows")
    cur.itersize = 5000
    cur.execute("SELECT location_scope, COALESCE(location,''), split_part(category_path,'/',1), role_type, company, tech_stack, (visa_basis = 'explicit_yes' AND visa_supported) "
                "FROM jobs WHERE is_active AND NOT COALESCE(is_aggregator,false) AND location_scope = ANY(%s)", (scopes,))
    for scope, loc, field, role, company, stack, visa in cur:
        if field not in FIELDS:
            continue
        keys = [scope] + [k for k, v in ORGS.items() if v[1] == scope and rx[k].search(loc)]
        for k in keys:
            a = areas[k][field]
            a[0] += 1
            if stack:
                a[2] += 1
                a[3].update(set(stack) - set(NOISE))
            if role in ENTRY:
                a[1] += 1
                a[4][company] += 1
                a[5] += 1 if visa else 0

    def rows(k):
        return [{"field": FIELDS[f], "live": n, "entry": e, "tagged": t,
                 "skills": [[s, round(100 * i / t)] for s, i in sk.most_common(8)] if t >= MIN_FIELD else [],
                 "employers": emp.most_common(4), "visa": v}
                for f, (n, e, t, sk, emp, v) in sorted(areas[k].items(), key=lambda x: -x[1][0])]

    vc = c.cursor()
    vc.execute("SELECT location_scope, count(*) FILTER (WHERE role_type = ANY(%s)) , count(*) FILTER (WHERE role_type = ANY(%s) AND visa_basis = 'explicit_yes' AND visa_supported) "
               "FROM jobs WHERE is_active AND NOT COALESCE(is_aggregator,false) GROUP BY 1", (list(ENTRY), list(ENTRY)))
    names = {"us": "United States", "uk": "United Kingdom", **{k: v for k, v in COUNTRY.items()}}
    visa_by_country = sorted(({"country": names[sc], "entry": en, "stated": st} for sc, en, st in vc.fetchall() if sc in names and st),
                             key=lambda r: -r["stated"])
    import intel
    as_of = __import__("datetime").date.today().isoformat()
    sec = intel.sectors(psycopg2.connect(os.environ["DATABASE_URL"], options="-c default_transaction_read_only=on -c statement_timeout=240000"), days=30)
    json.dump({"as_of": as_of, "sectors": sec["rows"], "visa_by_country": visa_by_country, "orgs": {
        slug: {"name": name, "country": COUNTRY[scope], "area": label, "local": rows(slug), "national": rows(scope)}
        for slug, (name, scope, label, _) in ORGS.items()}}, sys.stdout)


def wordmark():
    import base64
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "assets", "brand", "wordmark-light.png")
    return "data:image/png;base64," + base64.b64encode(open(p, "rb").read()).decode()


def page(o, as_of, visa=()):
    e = html.escape

    def table(rows):
        body = "".join(
            f"<tr><td><b>{e(r['field'])}</b></td><td class=n>{r['live']:,}</td><td class=n>{r['entry']:,}</td><td class=n>{r.get('visa', 0):,}</td>"
            f"<td>{', '.join(f'{e(s)} {p}%' for s, p in r['skills']) or '<i>too few to rank</i>'}</td>"
            f"<td>{', '.join(f'{e(c)} ({k})' for c, k in r['employers']) or '-'}</td></tr>" for r in rows)
        return ("<table><tr><th>Field</th><th>Live</th><th>Entry level</th><th>Entry level, visa sponsorship stated</th><th width=38%>Most named skills (% of tagged postings)</th>"
                f"<th width=28%>Largest entry-level employers (postings)</th></tr>{body}</table>")

    tot = sum(r["live"] for r in o["local"])
    ent = sum(r["entry"] for r in o["local"])
    return f"""<!doctype html><meta charset=utf-8><style>
body{{font:9px/1.35 Arial,sans-serif;color:#14110F}} h1{{font-size:18px;margin:10px 0 4px}} h2{{font-size:12px;margin:14px 0 4px}}
table{{border-collapse:collapse;width:100%}} td,th{{border:1px solid #d8d2c4;padding:3px 5px;vertical-align:top;text-align:left}}
th{{background:#FFF9EC}} .n{{text-align:right;white-space:nowrap}} tr{{page-break-inside:avoid}} p{{margin:4px 0}}</style>
<img src="{wordmark()}" width=160 alt="Employed by Guaq AI">
<h1>Skills and employers by field: {e(o['area'])}</h1>
<p>Prepared for {e(o['name'])}. Live postings on {as_of}, read from employers' own careers boards: {tot:,} classified by field in the area, {ent:,} of them entry level (internship, new graduate or junior).</p>
<h2>{e(o['area'])}</h2>{table(o['local'])}
{"" if o["area"] == o["country"] else f"<h2>{e(o['country'])}, all areas</h2>" + table(o["national"])}
{visa_section(visa)}
<h2>How to read this</h2>
<p>A skill share is the percentage of postings in the field, among those with at least one tagged skill, that name the skill. It is demand named in postings, not adoption or headcount. Tagging is automatic pattern matching and can be wrong; coverage differs by field and employer. Area figures come from each posting's location text. Our history starts on 2026-09-06: this is a snapshot, not a trend. The visa column counts entry-level postings whose own text states sponsorship. Skills are not ranked where fewer than {MIN_FIELD} postings in a field have tagged skills.</p>
<p>pulkit@guaqai.me | +91 90030 37804 | https://jobs.guaqai.me/hiring-intelligence</p>"""


def visa_section(rows):
    if not rows:
        return ""
    body = "".join(f"<tr><td><b>{html.escape(r['country'])}</b></td><td class=n>{r['entry']:,}</td><td class=n>{r['stated']:,}</td></tr>" for r in rows[:10])
    return ("<h2>Entry-level roles that state visa sponsorship, by country</h2>"
            "<table><tr><th>Country</th><th>Live entry-level postings</th><th>Of which the employer states it sponsors a visa</th></tr>" + body + "</table>"
            "<p>Only what the employer's own posting says. A posting that is silent is not counted, and nothing here is a prediction or immigration advice.</p>")


def render(path, out):
    from playwright.sync_api import sync_playwright
    d = json.load(open(path, encoding="utf-8"))
    os.makedirs(out, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page()
        for slug, o in d["orgs"].items():
            pg.set_content(page(o, d["as_of"], d.get("visa_by_country", ())))
            pg.pdf(path=os.path.join(out, f"employed-skills-{slug}.pdf"), format="A4", landscape=True,
                   print_background=True, margin={"top": "10mm", "bottom": "10mm", "left": "10mm", "right": "10mm"})
        b.close()


if __name__ == "__main__":
    if sys.argv[1:2] == ["--render"]:
        render(*sys.argv[2:4])
    else:
        collect()

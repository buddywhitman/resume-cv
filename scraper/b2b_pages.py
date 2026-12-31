"""The public B2B page: /intel (also served at the older /hiring-intelligence).

Pure content, like connector_pages.py: dashboard.py wraps it in the site shell. Every number
on the page comes from FACTS below, which mirrors docs/gtm/metrics-ledger-2026-12-09.md and
carries its own date, so a reader always sees how old a figure is. The live-countable figures
(LIVE_KEYS) are replaced daily from the database by apply_live(); the rest stay dated by
ledger_as_of. Refresh the ledger-only figures and the ledger together; tests/test_b2b_page.py
fails if a figure is shown without a date.

What the page does NOT say, on purpose (docs/compliance/ has the evidence):
  - nothing about robots.txt handling, the crawler's user agent or an availability figure:
    the 2026-11-16 audit found the code does not back those statements yet;
  - no startup funding stage, no market share, no "predicts" or "alpha";
  - no competitor prices.
Billing is manual: the page sells a conversation, not a checkout.
"""
from __future__ import annotations

import datetime
import html

import public_numbers

SALES_EMAIL = "hello@guaqai.me"
SALES_PHONE_DISPLAY = "+91 90030 37804"
SALES_PHONE_TEL = "+919003037804"
SLUG = "intel"   # canonical; /hiring-intelligence serves the same pages (canonical tag points here)

# The headline counts and their date are public_numbers.SNAPSHOT, the one dated set every
# static page cites; the panel figures below were measured on that same day.
FACTS = {
    "as_of": public_numbers.SNAPSHOT["as_of"],
    # The figures below the live block were measured by hand on this day (metrics ledger) and
    # cannot be counted at request time; the page shows this date beside them, never as_of.
    "ledger_as_of": "2026-12-09",
    "live_postings": public_numbers.SNAPSHOT["live_postings"],
    "boards": public_numbers.SNAPSHOT["boards"],
    "employers": public_numbers.SNAPSHOT["employers"],
    "tickers": 699,
    "ticker_share_pct": 54.3,
    "location_scopes": 175,
    "panel_days": 79,
    "panel_start": "2026-09-06",
    "export_rows": 22_791,
    "export_symbols": 330,
    "sized_entities": 979,
    "sectors": 13,
    "industries": 169,
}

LIVE_KEYS = ("live_postings", "boards", "employers", "location_scopes", "panel_days")
OPTIONAL_LIVE = ("new_24h",)


def apply_live(live: dict | None) -> bool:
    """Replace the live-countable FACTS with figures read from the database today.

    live is public_numbers.build_b2b(cur) or None. None (read failed, no database) leaves the dated
    FACTS untouched, so the page keeps showing its old figures under their old date: it never
    shows a made-up number and never a fresh date over a stale one."""
    global DAYS_JS
    if not live or any(live.get(k) is None for k in LIVE_KEYS + ("as_of",)):
        return False
    FACTS.update({k: live[k] for k in LIVE_KEYS}, as_of=live["as_of"])
    FACTS.update({k: live[k] for k in OPTIONAL_LIVE if live.get(k) is not None})
    DAYS_JS = _days_js()
    return True


# (dataset, rows, megabytes, what is in it) - catalog read 2026-11-16.
DATASETS = [
    ("company_breakdown", 25_927_718, 107.7, "Per employer and day: function, seniority, country, skills"),
    ("entity_map", 2_420_751, 59.3, "Security master as we held it each day: employer to ticker, sector, size band"),
    ("company_daily", 1_716_065, 44.3, "Per employer and day: open roles, opens, closes, coverage flags"),
    ("market_breakdown", 2_874_200, 37.8, "Market totals by dimension, raw and ex-coverage-change"),
    ("ticker_features", 16_994, 0.9, "Chained same-store index, 7 and 28 day change, knowledge_ts"),
    ("earnings_events", 9, 0.05, "Hiring before each report next to the price move (one snapshot)"),
]

# Share of mentions inside each tool category: (title, mentions now, [(tool, share %, change in points)]).
# Same employers on both days, window 2026-11-03 to 2026-12-03 (intel.skill_trends(category=...)).
VENDOR_WINDOW = ("2026-11-03", "2026-12-03")
VENDOR_CATEGORIES = [
    ("Data platforms", 12_001, [('Databricks', 40.2, -0.2), ('Snowflake', 32.6, -0.2), ('BigQuery', 11.8, -0.5), ('Redshift', 5.6, -0.1), ('Synapse', 4.2, 0.5), ('ClickHouse', 4.0, 0.5)]),
    ("AI and machine learning", 10_285, [('Anthropic API', 26.1, 1.2), ('TensorFlow', 18.3, -0.4), ('LangChain', 17.6, -0.1), ('OpenAI API', 7.1, 0.9), ('MLflow', 6.8, -0.3), ('Hugging Face', 6.4, -0.1)]),
    ("Data engineering", 10_890, [('Kafka', 36.8, -0.6), ('Spark', 25.1, -0.4), ('Airflow', 16.1, 0.3), ('dbt', 14.3, 0.1), ('Flink', 4.7, 0.2), ('Fivetran', 2.2, 0.3)]),
    ("Databases", 14_501, [('PostgreSQL', 35.9, -1.4), ('MongoDB', 13.7, 0.8), ('MySQL', 12.4, -0.9), ('Elasticsearch', 11.2, 0.2), ('Redis', 9.5, -0.0), ('DynamoDB', 6.0, 0.5)]),
    ("BI and analytics", 19_330, [('Power BI', 59.0, 1.7), ('Tableau', 31.4, -1.3), ('Looker', 6.6, -0.2), ('Qlik', 3.1, -0.1)]),
    ("Infrastructure as code and platforms", 14_817, [('Terraform', 40.1, 0.1), ('Ansible', 24.2, 0.4), ('VMware', 15.7, -0.1), ('OpenShift', 9.0, -0.1), ('Argo CD', 5.9, -0.4), ('Pulumi', 2.1, 0.1)]),
    ("Observability", 10_738, [('Grafana', 26.5, 0.2), ('Splunk', 20.7, 0.3), ('Prometheus', 19.3, 0.2), ('Datadog', 14.1, -0.2), ('OpenTelemetry', 11.7, -0.4), ('Dynatrace', 5.0, -0.2)]),
    ("Security", 4_808, [('Palo Alto', 33.8, -1.1), ('Okta', 21.1, -1.5), ('CrowdStrike', 18.0, 2.2), ('Zscaler', 11.5, -0.1), ('CyberArk', 5.6, 0.0), ('SailPoint', 5.3, -0.2)]),
    ("Enterprise applications", 28_614, [('Salesforce', 51.9, 0.2), ('ServiceNow', 20.0, -0.2), ('HubSpot', 10.0, 0.4), ('SAP', 9.0, -0.7), ('NetSuite', 4.0, 0.1), ('Dynamics 365', 3.3, 0.1)]),
]

TIERS = [
    {"id": "trial", "name": "Trial", "price": "Free", "price_note": "15 days from the day we create it",
     "for": "Any organisation evaluating the data", "seats": "2", "calls": "500", "history": "Full panel",
     "datasets": "No", "export": "No",
     "support": "Coverage report on your names"},
    {"id": "research", "name": "Research", "price": "from US$6,000", "price_note": "a year, up to US$12,000",
     "for": "Universities, statistical agencies, government workforce and economic-development bodies, non-profit research",
     "seats": "5", "calls": "20,000", "history": "Full panel", "datasets": "Yes", "export": "Yes",
     "support": "Email support, method notes"},
    {"id": "team", "name": "Team", "price": "from US$18,000", "price_note": "a year, up to US$30,000",
     "for": "Funds, family offices, venture capital, private equity, banks, corporate strategy",
     "seats": "5", "calls": "20,000", "history": "Full panel", "datasets": "Yes", "export": "Yes",
     "support": "Email support, coverage review of your universe"},
    {"id": "enterprise", "name": "Enterprise", "price": "Quoted", "price_note": "from US$48,000 a year",
     "for": "Multi-desk firms, quants who need bulk delivery, procurement-heavy buyers",
     "seats": "25", "calls": "Unlimited", "history": "Full panel", "datasets": "Yes", "export": "Yes", "support": "Due-diligence questionnaire and security review support"},
]

SEGMENTS = [
    {"id": "econ", "label": "Economists and statistical agencies",
     "question": "Is hiring accelerating or slowing, in which sectors, countries and cities, before the official series say so?",
     "uses": ["Same-store open-role index by sector, country and city as a high-frequency covariate",
              "Skill share of mentions by country or city",
              "A cross-check on vacancy surveys using employer-board postings with no aggregator duplicates"],
     "endpoints": ["/v1/intel/series", "/v1/intel/sectors", "/v1/intel/geography", "market_breakdown"],
     "code": 'g.intel("series", entity="S:Health Care", days=60, dim="country", key="GB")\n'
             'g.intel("geography", level="city", days=30)',
     "tier": "Research or Team"},
    {"id": "gov", "label": "Workforce and economic development",
     "question": "Which employers in my region are expanding, in which functions and skills, and who competes for the same talent?",
     "uses": ["Regional employer tracking for investment attraction",
              "Sector growth and skills-gap evidence for training funding",
              "Talent-competitor maps for a named employer"],
     "endpoints": ["/v1/intel/movers", "/v1/intel/geography", "/v1/intel/skill_trends", "/v1/intel/company"],
     "code": 'g.intel("movers", group="industry", days=30, entity="S:Information Technology")\n'
             'g.intel("skill_trends", days=30, entity="S:Information Technology")',
     "tier": "Research"},
    {"id": "edu", "label": "Universities and training providers",
     "question": "Which skills are emerging or fading in the fields and cities our graduates enter, and which tools should a course teach?",
     "uses": ["Annual curriculum review evidence",
              "Employer-demand sections of accreditation reports",
              "Entry-level demand using role_type=new_grad"],
     "endpoints": ["/v1/intel/skill_trends", "/v1/intel/skills", "/v1/intel/facets", "/v1/jobs"],
     "code": 'g.intel("skill_trends", days=30, category="data_platform")\n'
             'g.intel("skill_trends", days=30, entity="S:Industrials", limit=30)',
     "tier": "Research"},
    {"id": "quant", "label": "Quants and systematic funds",
     "question": "Is there a clean, point-in-time hiring feature per ticker that I can join to my price panel?",
     "uses": ["Daily Parquet joined to a price panel on knowledge_ts",
              "Employer-to-ticker mapping with its own dates, so a past day keeps the mapping we held then",
              "Finished days are never rewritten; our own method changes are a dated dataset"],
     "endpoints": ["ticker_features", "company_daily", "entity_map", "/v1/intel/series"],
     "code": "guaq datasets ticker_features --download ./employed --since 2026-10-01\n"
             "duckdb -c \"SELECT * FROM read_parquet('employed/ticker_features/**/*.parquet', hive_partitioning=1)\"",
     "tier": "Team or Enterprise"},
    {"id": "fund", "label": "Funds, PE, VC and banks",
     "question": "Is this company hiring ahead of or behind its peers, where, and in what functions? What happened before the last report?",
     "uses": ["Up to eight employers side by side with function mix",
              "Hiring before each earnings report next to the price move",
              "Parent roll-ups and talent competitors for diligence"],
     "endpoints": ["/v1/intel/compare", "/v1/intel/earnings", "/v1/intel/company", "/v1/intel/lifecycle"],
     "code": 'g.intel("compare", entity="T:NVDA,T:AMD,T:AVGO", days=60, dim="function")',
     "tier": "Team"},
    {"id": "strategy", "label": "Corporate strategy and competitive intelligence",
     "question": "Where are competitors expanding, which technologies do they hire for, and which vendor is mentioned most in my category?",
     "uses": ["Competitor hiring by function and geography",
              "Vendor share of mentions by category",
              "Technology demand by employer"],
     "endpoints": ["/v1/intel/compare", "/v1/intel/technologies", "/v1/intel/vendors", "/v1/intel/skill_trends"],
     "code": 'g.intel("vendors", category="data_platform")\n'
             'g.intel("technologies", entity="C:Stripe")',
     "tier": "Team"},
]

FAQ = [
    ("How far back does the data go?",
     f"The daily panel starts on {FACTS['panel_start']} and grows every day ({{DAYS}} days as of {{TODAY}})."),
    ("Where does the data come from?",
     "Public careers pages and applicant-tracking-system endpoints that employers publish, read directly from the employer's own board. We do not buy aggregator feeds. Source-by-source rights are documented in our due-diligence answers, available on request."),
    ("How do I buy?",
     f"Email {SALES_EMAIL} or call {SALES_PHONE_DISPLAY}. We send a coverage report, open a 15-day pilot organisation, and then issue an agreement and an invoice. There is no online checkout."),
    ("Does the data predict prices?",
     "We make no such claim. The panel is descriptive: it records what employers are hiring for, and you decide what to do with it."),
    ("Do you carry material non-public information?",
     "No. The data comes from pages any visitor can read. We are willing to put a no-MNPI covenant in the agreement."),
    ("Who owns what I download?",
     "You license the data for internal use under the agreement. Redistribution and resale are not included; the standard terms are in the agreement we send."),
]


def panel_days_today(today: datetime.date | None = None) -> int:
    """Days of history now: the count measured on as_of plus the days since.
    ponytail: assumes the panel was read every day since as_of; refresh FACTS after an outage."""
    today = today or datetime.date.today()
    return FACTS["panel_days"] + max(0, (today - datetime.date.fromisoformat(FACTS["as_of"])).days)


def _live(markup: str) -> str:
    """{DAYS}/{TODAY} placeholders as spans that DAYS_JS keeps current in the browser."""
    return (markup.replace("{BOARDS}", _n(FACTS["boards"])).replace("{DAYS}", f'<span data-pdays>{panel_days_today()}</span>')
            .replace("{TODAY}", f'<span data-today>{datetime.date.today().isoformat()}</span>'))


def _plain(text: str) -> str:
    return text.replace("{BOARDS}", _n(FACTS["boards"])).replace("{DAYS}", str(panel_days_today())).replace("{TODAY}", datetime.date.today().isoformat())


def _days_js() -> str:
    return _DAYS_JS_T % (FACTS["panel_days"], FACTS["as_of"])


_DAYS_JS_T = """
(function(){
  var base=%d,asof=Date.parse("%s"),now=new Date();
  var days=base+Math.max(0,Math.floor((now.getTime()-asof)/864e5));
  [].forEach.call(document.querySelectorAll("[data-pdays]"),function(e){e.textContent=days;});
  [].forEach.call(document.querySelectorAll("[data-today]"),function(e){e.textContent=now.toISOString().slice(0,10);});
})();
"""
DAYS_JS = _days_js()


def _e(s) -> str:
    return html.escape(str(s), quote=True)


def _n(v) -> str:
    return f"{v:,}"


def _mailto(subject: str, body: str = "") -> str:
    import urllib.parse
    q = urllib.parse.urlencode({"subject": subject, "body": body}, quote_via=urllib.parse.quote)
    return f"mailto:{SALES_EMAIL}?{q}"


PAGE_CSS = """
.b2b .b-vcats{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(320px,100%),1fr));gap:24px 32px;margin-top:18px}
.b2b .b-vcats .b-note{font-size:13px}
.b2b .b-vend .b-p small{color:var(--muted);font-weight:600;display:inline-block;min-width:34px}
.b2b{max-width:1180px;margin:0 auto;padding:0 24px 88px;overflow-wrap:anywhere}
.b2b h1,.b2b h2,.b2b h3{font-family:'Bricolage Grotesque',sans-serif;color:var(--text)}
.b2b h1{font-weight:800;font-size:clamp(32px,5.4vw,60px);line-height:1.04;letter-spacing:-.028em;margin:0;text-wrap:balance}
.b2b h2{font-weight:800;font-size:clamp(25px,3.4vw,38px);line-height:1.1;letter-spacing:-.024em;margin:0 0 10px;text-wrap:balance}
.b2b h3{font-weight:800;font-size:clamp(18px,2vw,22px);line-height:1.2;letter-spacing:-.018em;margin:0 0 8px}
.b2b p{margin:0 0 12px;max-width:none;text-wrap:pretty}
.b2b .b-lede{font-size:clamp(17px,1.7vw,20px);line-height:1.58;color:var(--muted);max-width:none;margin:20px 0 26px}
.b2b section{padding:56px 0 0}
.b2b .b-num{font-variant-numeric:tabular-nums}
.b2b,.b2b table,.b2b th,.b2b td,.b2b summary,.b2b details p,.b2b li,.b2b code{color:var(--text)}
.b2b .b-lede,.b2b .b-asof,.b2b .b-row .b-c,.b2b .b-tiers .b-pn,.b2b .b-note{color:var(--muted)}
.b2b .b-tbl,.b2b .b-sheet,.b2b details,.b2b .b-steps li,.b2b .b-panel,.b2b .b-contact{color:var(--text)}
.b2b form{display:grid;gap:12px}
.b2b label{display:grid;gap:4px;font-weight:700;font-size:14px}
.b2b input,.b2b textarea{width:100%;padding:11px 12px;border:var(--bd);background:var(--bg);color:var(--text);font-size:16px;font-weight:500}
.b2b input:focus-visible,.b2b textarea:focus-visible{outline:3px solid var(--violet);outline-offset:1px}
.b2b .b-hp{position:absolute;left:-9999px;width:1px;height:1px;overflow:hidden}
.b2b .b-status{min-height:1.4em;font-size:14px;margin:0}
.b2b .b-theme{position:fixed;right:12px;bottom:12px;z-index:5;padding:8px 12px;border:var(--bd);background:var(--surface);
  color:var(--text);font-size:13px;font-weight:700;box-shadow:var(--sh)}
.b2b a.u{text-decoration:underline;text-underline-offset:3px}
.b2b a:focus-visible,.b2b button:focus-visible,.b2b summary:focus-visible{outline:3px solid var(--violet);outline-offset:2px}
.b2b .b-hero{display:grid;grid-template-columns:minmax(0,1.05fr) minmax(0,1fr);gap:40px;align-items:start;padding-top:44px}
.b2b .b-cta-row{display:flex;flex-wrap:wrap;gap:12px}
.b2b .b-seek{margin:14px 0 0;font-weight:700}.b2b .b-seek a{color:var(--link,var(--violet))}
.b2b .b-tele{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:0;margin:32px 0 6px;border:var(--bd);background:var(--surface);box-shadow:var(--sh)}
.b2b .b-tile{display:flex;flex-direction:column;gap:2px;padding:14px 16px;border-right:1px solid var(--line-soft);border-bottom:1px solid var(--line-soft);color:var(--text);text-decoration:none;min-width:0}
.b2b .b-tile:hover{background:var(--surface-2)}
.b2b .b-tile .b-tk{font:700 12px/1.3 'JetBrains Mono',monospace;text-transform:uppercase;letter-spacing:.04em;color:var(--muted)}
.b2b .b-tile b{font:800 clamp(24px,2.6vw,32px)/1.1 'Bricolage Grotesque',sans-serif}
.b2b .b-tile .b-tc{font-size:13px;line-height:1.4;color:var(--muted)}
.b2b .b-steps.b-fly{grid-template-columns:repeat(3,minmax(0,1fr))}
.b2b .b-fly b{display:block;font-family:'Bricolage Grotesque',sans-serif;font-weight:800;font-size:17px;margin:8px 0 4px}
@media (max-width:760px){.b2b .b-steps.b-fly{grid-template-columns:1fr}}
.b2b .b-cta-row .btn{display:inline-block}
.b2b .b-sheet{background:var(--surface);border:var(--bd);box-shadow:var(--sh-lg)}
.b2b .b-sheet-h{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;padding:12px 16px;border-bottom:var(--bd);
  font-family:'Bricolage Grotesque',sans-serif;font-weight:800;font-size:15px}
.b2b .b-sheet-h span{font-weight:600;color:var(--muted);font-family:'Hanken Grotesk',sans-serif}
.b2b .b-row{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:2px 16px;padding:12px 16px;border-bottom:1px solid var(--line-soft)}
.b2b .b-row:last-child{border-bottom:0}
.b2b .b-row .b-v{font-family:'Bricolage Grotesque',sans-serif;font-weight:800;font-size:clamp(22px,2.6vw,30px);line-height:1.1;
  letter-spacing:-.02em;font-variant-numeric:tabular-nums;text-align:right;grid-row:1/3;grid-column:2;align-self:center}
.b2b .b-row .b-l{font-weight:700;font-size:15px}
.b2b .b-row .b-c{font-size:13.5px;line-height:1.45;color:var(--muted);grid-column:1}
.b2b .b-limits{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:0;border:var(--bd);background:var(--surface)}
.b2b .b-limits div{padding:14px 16px;border-right:1px solid var(--line-soft);border-bottom:1px solid var(--line-soft);font-size:14.5px;line-height:1.5}
.b2b .b-limits b{display:block;font-family:'Bricolage Grotesque',sans-serif;font-weight:800;font-size:16px;margin-bottom:2px}
.b2b .b-tabs{display:flex;flex-wrap:wrap;gap:8px;margin:18px 0 0}
.b2b .b-tabs button{padding:9px 14px;border:var(--bd);background:var(--surface);font-weight:700;font-size:14.5px;line-height:1.2;min-height:40px;text-align:left}
.b2b .b-tabs button[aria-selected="true"]{background:var(--lime);color:var(--ink);border-color:var(--ink);box-shadow:3px 3px 0 var(--ink)}
.b2b .b-panel{border:var(--bd);background:var(--surface);padding:22px;margin-top:14px;display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.1fr);gap:26px}
.b2b .b-panel[hidden]{display:none}
.b2b .b-panel ul{margin:0 0 14px;padding-left:20px}
.b2b .b-panel li{margin:3px 0}
.b2b .b-chips{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 14px;padding:0;list-style:none}
.b2b .b-chips li{border:1px solid var(--line-soft);padding:2px 9px;font-size:13px;font-weight:700;background:var(--surface-2);margin:0}
.b2b pre{margin:0 0 12px;padding:14px;background:var(--ink);color:#FFF9EC;font-size:13px;line-height:1.55;overflow-x:auto;max-width:100%;border:1px solid var(--line-soft)}
:root[data-theme="dark"] .b2b pre{background:#0C0A09}
.b2b pre code{color:inherit;font-family:ui-monospace,'Cascadia Mono',Menlo,Consolas,monospace;white-space:pre}
.b2b .b-note{font-size:14px;line-height:1.5;color:var(--muted);border-left:3px solid var(--violet);padding-left:12px;margin:0}
.b2b .b-tbl{overflow-x:auto;max-width:100%;border:var(--bd);background:var(--surface)}
.b2b table{border-collapse:collapse;width:100%;font-size:14.5px;font-variant-numeric:tabular-nums}
.b2b th,.b2b td{padding:10px 14px;text-align:left;vertical-align:top;border-bottom:1px solid var(--line-soft)}
.b2b thead th{font-family:'Bricolage Grotesque',sans-serif;font-weight:800;font-size:15px;white-space:nowrap}
.b2b tbody tr:last-child td,.b2b tbody tr:last-child th{border-bottom:0}
.b2b td.r,.b2b th.r{text-align:right}
.b2b .b-bar{display:block;height:8px;background:var(--surface-2);min-width:90px}
.b2b .b-bar i{display:block;height:100%;background:var(--violet)}
.b2b .b-two{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:28px;align-items:start}
.b2b .b-vend{display:grid;grid-template-columns:112px minmax(0,1fr) auto;gap:10px;align-items:center;padding:6px 0;font-size:14.5px}
.b2b .b-vend .b-bar{height:14px}
.b2b .b-vend .b-p{white-space:nowrap;min-width:84px;text-align:right;font-weight:700;font-variant-numeric:tabular-nums}
.b2b .b-tiers th[scope=row]{font-weight:700;white-space:nowrap;background:var(--surface-2);position:sticky;left:0}
.b2b .b-tiers td,.b2b .b-tiers thead th{min-width:150px}
.b2b .b-tiers .b-price{font-family:'Bricolage Grotesque',sans-serif;font-weight:800;font-size:19px;line-height:1.15}
.b2b .b-tiers .b-pn{font-size:13px;color:var(--muted);font-weight:500}
.b2b .b-steps{margin:0;padding:0;list-style:none;display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:14px;counter-reset:s}
.b2b .b-steps li{border:var(--bd);background:var(--surface);padding:16px;counter-increment:s}
.b2b .b-steps li:before{content:counter(s);display:inline-grid;place-items:center;width:28px;height:28px;background:var(--ink);color:var(--cream);
  font-family:'Bricolage Grotesque',sans-serif;font-weight:800;margin:0 10px 8px 0;vertical-align:middle}
:root[data-theme="dark"] .b2b .b-steps li:before{background:var(--lime);color:var(--ink)}
.b2b details{border:var(--bd);background:var(--surface);margin:0 0 8px}
.b2b summary{cursor:pointer;padding:14px 16px;font-weight:700;list-style-position:inside}
.b2b details p{padding:0 16px 14px;margin:0}
.b2b .b-contact{border:2px solid var(--ink);background:var(--surface);padding:28px;display:grid;grid-template-columns:minmax(0,1.2fr) minmax(0,1fr);gap:28px;box-shadow:var(--sh-lg)}
:root[data-theme="dark"] .b2b .b-contact{border-color:var(--line-soft)}
.b2b .b-contact .btn{display:block;margin-bottom:10px}
.b2b .b-asof{font-size:13px;color:var(--muted)}
@media(max-width:900px){
  .b2b .b-hero,.b2b .b-panel,.b2b .b-two,.b2b .b-contact{grid-template-columns:minmax(0,1fr)}
  .b2b{padding:0 16px 64px}
  .b2b section{padding-top:44px}
}
@media(max-width:480px){
  .b2b .b-vend{grid-template-columns:104px minmax(0,1fr) auto}
  .b2b .b-panel,.b2b .b-contact{padding:16px}
}
@media(prefers-reduced-motion:reduce){.b2b *{transition:none!important}}
"""

FORM_JS = """
(function(){
  var f=document.getElementById('b2bForm'); if(!f) return;
  var st=document.getElementById('b2bStatus'), btn=f.querySelector('button[type=submit]');
  f.addEventListener('submit',function(e){
    e.preventDefault();
    if(f.elements._honey && f.elements._honey.value) return;
    btn.disabled=true; st.textContent='Sending...';
    var d={}; new FormData(f).forEach(function(v,k){d[k]=v});
    fetch('https://formsubmit.co/ajax/hello@guaqai.me',{method:'POST',
      headers:{'Content-Type':'application/json','Accept':'application/json'},body:JSON.stringify(d)})
      .then(function(r){return r.json().then(function(j){if(!r.ok||j.success==='false'||j.success===false) throw 0; return j;})})
      .then(function(){f.reset(); st.textContent='Thanks. We will reply from hello@guaqai.me within one working day.';})
      .catch(function(){st.innerHTML='That did not send. Please email <a class="u" href="mailto:hello@guaqai.me">hello@guaqai.me</a> instead.';})
      .then(function(){btn.disabled=false;});
  });
})();
(function(){
  var t=document.getElementById('b2bTheme'); if(!t) return;
  function dark(){return document.documentElement.getAttribute('data-theme')==='dark';}
  function label(){t.textContent=dark()?'Light mode':'Dark mode';}
  label();
  t.addEventListener('click',function(){
    var n=dark()?'light':'dark'; document.documentElement.setAttribute('data-theme',n);
    try{localStorage.setItem('guaq.theme',n);}catch(e){} label();
  });
})();
"""

TABS_JS = """
(function(){
  var tabs=[].slice.call(document.querySelectorAll('.b2b [role=tab]'));
  if(!tabs.length) return;
  function show(t,focus){
    tabs.forEach(function(x){
      var on=x===t;
      x.setAttribute('aria-selected',on?'true':'false');
      x.tabIndex=on?0:-1;
      document.getElementById(x.getAttribute('aria-controls')).hidden=!on;
    });
    if(focus) t.focus();
  }
  tabs.forEach(function(t,i){
    t.addEventListener('click',function(){show(t,false)});
    t.addEventListener('keydown',function(e){
      var j=e.key==='ArrowRight'?i+1:e.key==='ArrowLeft'?i-1:e.key==='Home'?0:e.key==='End'?tabs.length-1:-1;
      if(j<0) return;
      e.preventDefault(); show(tabs[(j+tabs.length)%tabs.length],true);
    });
  });
  var h=(location.hash||'').replace('#','');
  var m=tabs.filter(function(t){return t.id==='tab-'+h})[0];
  show(m||tabs[0],false);
})();
"""


def _signed(v, unit="%") -> str:
    return "" if v is None else f"{v:+.1f}{unit}"


def movers(snap: dict | None, n: int = 3) -> list:
    """The n products whose share of their category moved most in 30 days, each with 50+ mentions.
    Read from the daily index snapshot; empty when there is none, so nothing is ever made up."""
    rows = []
    for cat, vs in ((snap or {}).get("vendors") or {}).items():
        for r in vs:
            if (r.get("mentions_now") or 0) >= 50 and r.get("share_change_pts") is not None:
                rows.append((abs(r["share_change_pts"]), cat, r))
    rows.sort(key=lambda x: -x[0])
    return [(cat, r) for _a, cat, r in rows[:n]]


def _telemetry(f, snap) -> str:
    """The live strip under the hero: the index, today's panel and the three biggest product moves."""
    from vendors import category_label, skill_label
    tiles = []
    if snap:
        tiles.append(("Hiring Index", f"{snap['index']:.1f}",
                      f"{_signed((snap.get('chg') or {}).get('30'))} in 30 days, base 100", "/index"))
    tiles.append(("Live roles", _n(f["live_postings"]), f"on {_n(f['boards'])} employer boards", "/jobs"))
    if f.get("new_24h"):
        tiles.append(("New in 24 hours", _n(f["new_24h"]), "first seen on the employer's own board", "/jobs"))
    for cat, r in movers(snap):
        label = category_label(cat)
        tiles.append((skill_label(r["skill"]), f"{r['share_change_pts']:+.2f} pts",
                      f"share of {label} mentions, 30 days", "/index/vendors"))
    cells = "".join(f'<a class="b-tile" href="{_e(u)}"><span class="b-tk">{_e(k)}</span><b>{_e(v)}</b>'
                    f'<span class="b-tc">{_e(c)}</span></a>' for k, v, c, u in tiles)
    asof = f"Index and products as of {_e(snap['as_of'])}; " if snap else ""
    return (f'<div class="b-tele" role="group" aria-label="Live figures">{cells}</div>'
            f'<p class="b-asof">{asof}roles and boards as of {_e(f["as_of"])}.</p>')


def _hero(f, snap=None) -> str:
    rows = [
        ("Live postings", _n(f["live_postings"]), f"Read from the employer's own board. Not a count of employers or of people."),
        ("Employer boards", _n(f["boards"]), f"{_n(f['employers'])} employer names; {f['location_scopes']} location scopes."),
        ("Tickers mapped", _n(f["tickers"]), f"{f['ticker_share_pct']}% of live postings, read {f['ledger_as_of']}. Reviewed mapping; no merge by name similarity."),
        ("Days of history", "{DAYS}", f"Since {f['panel_start']}, updated daily."),
        ("Point-in-time rows", _n(f["export_rows"]), f"{f['export_symbols']} symbols, read {f['ledger_as_of']}; each row with asof_ts and knowledge_ts."),
    ]
    rows_html = "".join(
        f'<div class="b-row"><span class="b-l">{_e(l)}</span><span class="b-v">{_e(v)}</span><span class="b-c">{_e(c)}</span></div>'
        for l, v, c in rows)
    diff = _mailto("Hiring diff request",
                   "Organisation:\nCompanies, programme or region to compare:\nWhat decision it feeds:\n")
    return f"""
<div class="b-hero">
  <div>
    <h1>Live hiring data from {_n(f['boards'])} employer boards, read every day.</h1>
    <p class="b-lede">Same-store hiring, skill shifts and visa signals, read straight from employers' own hiring systems.
    Published once a day and never revised. By API, daily Parquet or a one-page brief.</p>
    <div class="b-cta-row">
      <a class="btn primary" href="/index">Explore the live index</a>
      <a class="btn" href="{_e(diff)}">Get a hiring diff for your names</a>
    </div>
    <p class="b-seek"><a href="/">Looking for a job? Search live roles &rarr;</a></p>
  </div>
  <div class="b-sheet" role="group" aria-label="The panel today">
    <div class="b-sheet-h">The panel today <span>as of {_e(f['as_of'])}</span></div>
    {rows_html}
  </div>
</div>
{_telemetry(f, snap)}"""


def _flywheel(f) -> str:
    steps = [
        ("Read at the source", f"{_n(f['boards'])} employer boards and applicant-tracking systems, read daily. No aggregators, no reposts."),
        ("Used by job seekers and AI assistants", "People search the same roles here and through Claude, ChatGPT and Cursor, so a stale or wrong row gets reported and fixed."),
        ("Sold as intelligence", "The cleaned panel becomes same-store indices, skill shares and visa signals for funds, universities and governments."),
    ]
    items = "".join(f"<li><b>{_e(t)}</b>{_e(d)}</li>" for t, d in steps)
    return f"""
<section id="why" aria-labelledby="h-why">
  <h2 id="h-why">Why the data company runs a job board</h2>
  <ol class="b-steps b-fly">{items}</ol>
</section>"""


def _segments() -> str:
    tabs, panels = [], []
    for i, s in enumerate(SEGMENTS):
        sel = "true" if i == 0 else "false"
        tabs.append(f'<button role="tab" id="tab-{s["id"]}" aria-selected="{sel}" aria-controls="panel-{s["id"]}" '
                    f'tabindex="{0 if i == 0 else -1}">{_e(s["label"])}</button>')
        uses = "".join(f"<li>{_e(u)}</li>" for u in s["uses"])
        chips = "".join(f"<li>{_e(c)}</li>" for c in s["endpoints"])
        panels.append(f"""
<div class="b-panel" role="tabpanel" id="panel-{s['id']}" aria-labelledby="tab-{s['id']}"{'' if i == 0 else ' hidden'}>
  <div>
    <h3>{_e(s['question'])}</h3>
    <ul>{uses}</ul>
  </div>
  <div>
    <ul class="b-chips" aria-label="Endpoints and datasets">{chips}</ul>
    <pre tabindex="0"><code>{_e(s['code'])}</code></pre>
    <p class="b-asof">Usual plan: {_e(s['tier'])}. Python client, CLI and MCP tool are on the <a class="b-u" href="/docs">documentation page</a>.</p>
  </div>
</div>""")
    return f"""
<section id="who" aria-labelledby="h-who">
  <h2 id="h-who">The question each team asks, and the call that answers it</h2>
  <p>Every endpoint below is live today.</p>
  <div class="b-tabs" role="tablist" aria-label="Choose your team">{''.join(tabs)}</div>
  {''.join(panels)}
</section>"""


def _delivery(f) -> str:
    biggest = max(d[2] for d in DATASETS)
    rows = "".join(
        f'<tr><th scope="row"><code>{_e(n)}</code></th><td class="b-r">{_n(r)}</td>'
        f'<td class="b-r">{mb:g} MB</td><td><span class="b-bar" aria-hidden="true"><i style="width:{max(2, round(mb / biggest * 100))}%"></i></span></td>'
        f'<td>{_e(d)}</td></tr>'
        for n, r, mb, d in DATASETS)
    return f"""
<section id="delivery" aria-labelledby="h-delivery">
  <h2 id="h-delivery">Delivered the way research desks already work</h2>
  <p>Nine Parquet datasets for pandas, DuckDB, Polars or Spark (six daily panels, Hive-partitioned, and three snapshots; zstd, sha256 catalog), and every workspace view
  as a <code>/v1/intel</code> endpoint. Catalog read 2026-11-16, 64 daily partitions each.</p>
  <div class="b-tbl"><table>
    <thead><tr><th>Dataset</th><th class="b-r">Rows</th><th class="b-r">Size</th><th><span style="position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap">Relative size</span></th><th>What is in it</th></tr></thead>
    <tbody>{rows}</tbody>
  </table></div>
</section>"""


def _vendors() -> str:
    since, until = VENDOR_WINDOW
    cards = []
    for title, mentions, tools in VENDOR_CATEGORIES:
        top = tools[0][1]
        bars = "".join(
            f'<div class="b-vend"><span>{_e(n)}</span><span class="b-bar" role="img" aria-label="{_e(n)} {p}%, {c:+} points"><i style="width:{p / top * 100:.1f}%"></i></span>'
            f'<span class="b-p">{p}% <small>{c + 0:+.1f}</small></span></div>' for n, p, c in tools)
        cards.append(f'<div role="group" aria-label="Share of {_e(title.lower())} mentions"><h3>{_e(title)}</h3>'
                     f'<p class="b-note">{_n(mentions)} mentions</p>{bars}</div>')
    return f"""
<section id="skills" aria-labelledby="h-skills">
  <h2 id="h-skills">What skills data shows</h2>
  <p>Each tool's share of its category on {until}, and the change since {since}, on the same employers both days.</p>
  <div class="b-vcats">{"".join(cards)}</div>
</section>"""


def _method() -> str:
    items = [
        ("Same-store indices", "A board we add or repair is excluded from the chain, so a data change does not read as hiring. Raw counts are also provided, labelled raw."),
        ("Point in time", "Every row carries knowledge_ts, when we computed it, and a finished day's file never changes. Mapping changes are stored with their dates; days from before that history are marked reconstructed."),
        ("Our own changes are dated", "Changes to how we read, tag or map are listed by day in the method_changes dataset. A board whose number jumped because of us is flagged on its rows."),
        ("Stated is not inferred", "Visa sponsorship is only ever what the posting says. Sectors from GICS, ICB or NSE labels are kept apart from our inferred ones."),
        ("No fabricated fields", "A missing value stays missing. We would rather drop a row than guess a sector, size or employer."),
        ("What is read", "Public careers pages and applicant-tracking endpoints that employers publish. No logins, no proxies, no CAPTCHA solving."),
    ]
    cells = "".join(f"<div><b>{_e(t)}</b>{_e(d)}</div>" for t, d in items)
    return f"""
<section id="method" aria-labelledby="h-method">
  <h2 id="h-method">How the numbers are kept honest</h2>
  <div class="b-limits">{cells}</div>
  <p style="margin-top:14px">We carry no material non-public information, and will covenant that in the agreement. Our answers to the standard
  data-vendor due-diligence questionnaire are available under NDA on request.</p>
</section>"""


def _plans() -> str:
    """Buying steps only: B2B prices are not public."""
    return f"""
<section id="buy" aria-labelledby="h-buy">
  <h2 id="h-buy">How buying works</h2>
  <p>By conversation and invoice, not card checkout, so the licence, seats and delivery fit what you need.</p>
  <ol class="b-steps">
    <li><b>Coverage report</b><p>You send the names, sectors or region. We reply with what we cover, how well, and where the gaps are. Free.</p></li>
    <li><b>15-day pilot</b><p>We create a pilot organisation with two seats and the API. You test the endpoints on your own questions.</p></li>
    <li><b>Agreement</b><p>A short licence: internal use, no redistribution, a no-MNPI covenant. Security and due-diligence answers on request.</p></li>
    <li><b>Invoice and seats</b><p>We invoice, add your analysts and issue organisation API keys. Paid plans include the daily Parquet files.</p></li>
  </ol>
</section>"""


# The one public header (design brief P1). Every page outside the app wears it: job
# hubs, blog, legal, help, connectors and the hiring-intelligence pages. Two entry points
# lead ("For job seekers", "For organisations"), then the job-seeker sections; the
# hiring-intelligence pages add their own section sub-nav as a second row. The landing
# page carries the same links in the app template (it also has the language picker).
HEADER_CSS = """
.b-hdr .links a.n{white-space:nowrap}
.b-hdr:not(.collapsed) .links{gap:16px}
.b-hdr .hamburger-btn{display:none}
.site-header .b-hdr:not(.collapsed) .links,.site-header .b-hdr .links.open{display:flex !important}
.b-hdr .logo{flex:none}
.b-hdr.collapsed .hamburger-btn{display:grid;place-items:center;order:2;margin-left:12px;width:auto;height:auto;padding:12px;border:var(--bd);background:var(--surface);box-shadow:var(--sh)}
.b-hdr.collapsed .links.open .menu-cta{display:flex}
.b-hdr .nav-actions{display:flex;align-items:center;gap:8px}
.nav .links a.n-entry[aria-current="page"]{background:var(--lime-soft);color:var(--text);box-shadow:inset 0 -2px 0 var(--line)}
.b-hdr:not(.collapsed) .links a.n-entry[data-entry="orgs"]{margin-right:8px}
.b-hdr:not(.collapsed) .links a.n-entry[data-entry="orgs"]::after{content:"";position:absolute;right:-13px;top:20%;bottom:20%;border-right:1.5px solid var(--line-soft)}
.b-hdr .links a.n-entry{position:relative}
.b-sub{border-top:1.5px solid var(--line-soft);background:var(--surface-2)}
.b-sub .wrap{display:flex;gap:4px;overflow-x:auto;scrollbar-width:none;padding-top:6px;padding-bottom:6px}
.b-sub .wrap::-webkit-scrollbar{display:none}
.b-sub a{flex:none;font-weight:700;font-size:14px;padding:7px 10px;color:var(--text);text-decoration:none;white-space:nowrap;min-height:32px;display:inline-flex;align-items:center}
.b-sub a:hover{background:var(--lime-soft)}
.b-sub a[aria-current="page"]{box-shadow:inset 0 -3px 0 var(--violet)}
.b-sub .b-sub-cta{margin-left:auto;color:var(--link,#4A2FB8)}
@media (max-width:520px){.b-hdr .logo-by{display:none}}
"""

ENTRY_LINKS = (("seekers", "For job seekers", "/"), ("orgs", "For organisations", f"/{SLUG}"))
SEEKER_LINKS = (("Job boards", "/#boards"), ("Earn coins", "/#refer"), ("Docs", "/docs"))


# Outside the f-strings below: a backslash inside an f-string expression is a SyntaxError
# before Python 3.12, and CI runs 3.11.
_CUR = ' aria-current="page"'


def subnav_html(current: str = "") -> str:
    """The hiring-intelligence section nav, a second header row on those pages only."""
    links = [("Overview", f"/{SLUG}")]
    for a in AUDIENCES.values():
        links.append((a["slug"].title(), f"/{SLUG}/{a['slug']}"))
    links += [("New adopters", "/intel/adopters"), ("Skills", f"/{SLUG}#skills"), ("API docs", "/docs"),
              ("Employers", "/employers")]
    items = "".join(
        f'<a href="{h}"{_CUR if h == current else ""}>{_e(t)}</a>' for t, h in links)
    return (f'<nav class="b-sub" aria-label="Hiring intelligence"><div class="wrap">{items}'
            f'<a class="b-sub-cta" href="/{SLUG}#contact">Get in touch</a></div></nav>')


def header_html(logo: str, active: str = "", subnav: str = "", extra_actions: str = "") -> str:
    """The public header. `active` is "seekers" or "orgs" (marks that entry point as the
    current section), `subnav` a second row (subnav_html), `extra_actions` controls placed
    before Sign in (the site pages' theme toggle)."""
    entries = "".join(
        f'<a href="{h}" class="n n-entry" data-entry="{k}"{_CUR if k == active else ""}>{_e(t)}</a>'
        for k, t, h in ENTRY_LINKS)
    rest = "".join(f'<a href="{h}" class="n">{_e(t)}</a>' for t, h in SEEKER_LINKS)
    primary = (f'<a class="btn primary" href="/{SLUG}#contact">Get in touch</a>' if active == "orgs"
               else '<a class="btn primary" href="/?auth=sign-up">Get started</a>')
    return f"""<header class="site-header"><div class="wrap nav b-hdr" id="bHdr">{logo}
<nav class="links" id="bLinks" aria-label="Site">{entries}{rest}
<div class="menu-cta"><a class="btn" href="/?auth=sign-in">Sign in</a>{primary}</div></nav>
<div class="nav-actions">{extra_actions}<a class="btn primary" href="/?auth=sign-in">Sign in</a></div>
<button class="icon-btn hamburger-btn" id="bBurger" type="button" aria-label="Menu" aria-expanded="false" aria-controls="bLinks">
<svg viewBox="0 0 24 24" class="ico-burger" fill="none" stroke="currentColor"><path d="M4 7h16M4 12h16M4 17h16"/></svg>
<svg viewBox="0 0 24 24" class="ico-close" fill="none" stroke="currentColor"><path d="M6 6l12 12M18 6L6 18"/></svg></button>
</div>{subnav}</header><script>{HEADER_JS}</script>"""


HEADER_JS = """
(function(){
  var h=document.getElementById("bHdr"),l=document.getElementById("bLinks"),b=document.getElementById("bBurger");
  if(!h||!b) return;
  // --top-h places the open menu under the nav row. It is also the row's min-height, so
  // it is measured from the row alone (not the header, which has the sub-nav under it:
  // that fed the sub-nav's height back into the row) and only while the menu is open.
  var root=document.documentElement.style;
  function set(open){l.classList.toggle("open",open);b.setAttribute("aria-expanded",open?"true":"false");root.overflow=open?"hidden":"";
    if(open) root.setProperty("--top-h",h.getBoundingClientRect().bottom+"px"); else root.removeProperty("--top-h");}
  var mq=window.matchMedia("(max-width:1020px)");
  function fit(){h.classList.toggle("collapsed",mq.matches);if(!mq.matches)set(false);}
  mq.addEventListener?mq.addEventListener("change",fit):mq.addListener(fit);fit();
  b.addEventListener("click",function(){set(!l.classList.contains("open"));});
  l.addEventListener("click",function(e){if(e.target.tagName==="A")set(false);});
  document.addEventListener("keydown",function(e){if(e.key==="Escape")set(false);});
})();
"""


def _faq() -> str:
    items = "".join(f"<details><summary>{_e(q)}</summary><p>{_e(a)}</p></details>" for q, a in FAQ)
    return f"""
<section id="faq" aria-labelledby="h-faq">
  <h2 id="h-faq">Questions we are asked first</h2>
  {items}
</section>"""


def _contact() -> str:
    sales = _mailto("Hiring intelligence enquiry",
                    "Organisation:\nTeam / use case:\nUniverse (names, sectors or region):\nNumber of analysts:\nWhat you want to measure:\n")
    return f"""
<section id="contact" aria-labelledby="h-contact">
  <div class="b-contact">
    <div>
      <h2 id="h-contact">Tell us the universe you cover</h2>
      <p>Send your names or sectors and how many analysts need access. You get a coverage read and a quote from the people who built the pipeline.</p>
      <p><a class="btn primary" href="{_e(sales)}">Email {SALES_EMAIL}</a></p>
      <p><a class="btn" href="tel:{SALES_PHONE_TEL}">{SALES_PHONE_DISPLAY}</a></p>
      <p class="b-asof">Security reports and support: support@guaqai.me.</p>
    </div>
    <form id="b2bForm" novalidate>
      <input type="hidden" name="_subject" value="Hiring intelligence enquiry (jobs.guaqai.me)">
      <input type="hidden" name="_template" value="table">
      <div class="b-hp" aria-hidden="true"><label>Leave this empty<input type="text" name="_honey" tabindex="-1" autocomplete="off"></label></div>
      <label>Name<input name="name" autocomplete="name" required></label>
      <label>Work email<input name="email" type="email" autocomplete="email" required></label>
      <label>Organisation<input name="organisation" autocomplete="organization" required></label>
      <label>What would you like to measure?<textarea name="message" rows="4" required></textarea></label>
      <button class="btn primary" type="submit">Get in touch</button>
      <p class="b-status" id="b2bStatus" role="status" aria-live="polite"></p>
      <p class="b-asof">Your message is delivered to hello@guaqai.me through formsubmit.co and used only to reply to you.</p>
    </form>
  </div>
</section>"""


def page(base: str, snap: dict | None = None) -> tuple[str, str, str, list]:
    """(title, meta description, body html, json-ld blocks) for /hiring-intelligence."""
    f = FACTS
    title = "Live hiring data from employers' own boards"
    description = (f"Daily hiring panel from {_n(f['boards'])} employer boards, mapped to {_n(f['tickers'])} tickers, "
                   "by API and Parquet, with same-store indices and stated limits. 15-day pilot.")
    body = (f'<div class="b2b-wrap">{_hero(f, snap)}<!--film-->{_audience_chooser()}{_flywheel(f)}{_segments()}{_delivery(f)}{_vendors()}{_method()}{_plans()}'
            f'{_faq()}{_contact()}</div><button type="button" class="b-theme" id="b2bTheme">Dark mode</button><script>{TABS_JS}</script><script>{FORM_JS}</script><script>{DAYS_JS}</script>')
    body = _live(body)
    url = f"{base}/{SLUG}"
    ld = [
        {"@context": "https://schema.org", "@type": "Service", "name": "Employed hiring intelligence",
         "serviceType": "Alternative data: employer hiring panel", "url": url, "description": description,
         "provider": {"@type": "Organization", "name": "Guaq AI", "url": "https://guaqai.me",
                      "contactPoint": {"@type": "ContactPoint", "contactType": "sales", "email": SALES_EMAIL,
                                       "telephone": SALES_PHONE_TEL}},
         },
        {"@context": "https://schema.org", "@type": "FAQPage",
         "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": _plain(a)}} for q, a in FAQ]},
        {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Employed", "item": base + "/"},
            {"@type": "ListItem", "position": 2, "name": "Hiring intelligence", "item": url}]},
    ]
    return title, description, body, ld


def _persona_endpoints() -> str:
    """Endpoint names per audience, read from audience_access so llms.txt cannot drift from the gate."""
    import audience_access as aa
    labels = {"university": "universities", "government": "government", "private_markets": "private markets",
              "public_markets": "public markets"}
    parts = [f"{labels[k]}: " + ", ".join(sorted(v)) for k, v in aa.BY_AUDIENCE.items()]
    parts.append("shared by every audience: " + ", ".join(sorted(n for n in aa.SHARED if n not in ("settings", "data"))))
    return "; ".join(parts)


def llms_section(base: str) -> str:
    """The block llms.txt carries about the B2B product. Same facts, same dates as the page."""
    f = FACTS
    return (f"## Hiring intelligence for research desks, funds and institutions\n"
            f"- [Hiring intelligence page]({base}/{SLUG}): daily employer-board hiring panel "
            f"({_n(f['live_postings'])} live postings and {_n(f['boards'])} boards as of {f['as_of']}, "
            f"{_n(f['tickers'])} tickers as of {f['ledger_as_of']}, "
            f"{panel_days_today()} days of history as of {datetime.date.today().isoformat()}), by API (/v1/intel) and as Parquet datasets (/v1/datasets)\n"
            f"{audience_llms_lines(base)}"
            f"- Persona endpoints (GET /v1/intel/<name>, per audience): {_persona_endpoints()}. "
            f"Also in the hosted MCP connector (one intel_ tool per view) and the guaq CLI (guaq intel <endpoint> --param key=value); GET /v1/intel lists the ones your organisation may call\n"
            f"- Access: free 15-day pilot and coverage report, then sold by invoice; contact {SALES_EMAIL}\n"
            "")


# ---------------------------------------------------------------------------------------
# Audience pages: /hiring-intelligence/{universities,government,investors,markets}.
# Features map to docs/b2b-personas.md (the lm_* endpoints and persona workspaces). Figures
# come from FACTS only. Pricing mirrors TIERS (docs/gtm/pricing-strategy.md).
# ---------------------------------------------------------------------------------------
AUDIENCE_CSS = """
.b2b .b-aud{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:14px;margin-top:16px}
.b2b .b-aud a{display:block;border:var(--bd);background:var(--surface);padding:18px;text-decoration:none;color:var(--text)}
.b2b .b-aud a:hover{box-shadow:var(--sh)}
.b2b .b-aud b{display:block;font-family:'Bricolage Grotesque',sans-serif;font-weight:800;font-size:19px;margin-bottom:6px}
.b2b .b-aud span{font-size:14.5px;line-height:1.5;color:var(--muted)}
.b2b .b-uc{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:14px;margin-top:16px}
.b2b .b-uc article{border:var(--bd);background:var(--surface);padding:18px}
.b2b .b-uc .b-feat{font-size:13px;font-weight:700;color:var(--muted);margin:8px 0 0}
.b2b .b-crumb{font-size:14px;padding-top:18px}
"""

AUDIENCES = {
    "universities": {
        "slug": "universities", "nav": "Universities and colleges", "tier": "research",
        "short": "See what employers ask of graduates, by place and field, and where your syllabus falls short.",
        "title": "Hiring intelligence for universities and colleges",
        "h1": "Teach what employers are asking for this term",
        "lede": ("Live entry-level demand by city, field and skill, set against the programmes you teach. "
                 "For deans, curriculum committees and placement offices."),
        "who": "Universities, colleges, bootcamps, placement and career offices, skilling missions.",
        "cases": [
            ("Read your brochures and syllabi", "Upload a brochure, course plan or syllabus (PDF, DOCX or TXT), or pick from our degree catalogue. Read by fixed rules, not an AI model; you confirm the result and the file is never stored.", "Document upload and programme catalogue"),
            ("Curriculum gap against entry-level demand", "How many entry-level postings ask for a skill you teach, which demanded skills you miss, which are rising, and which taught skills nobody asks for.", "Curriculum"),
            ("Demand for each programme", "Entry-level roles, employers, cities, internships, stated pay, graduating years and visa-sponsored roles abroad, per programme.", "Programmes"),
            ("Programme, campus and peer comparison", "Set programmes, campuses or schools against each other, or against a peer you define, on market demand only.", "Compare"),
            ("Tool and concept tracking", "Track a tool like vLLM beside a concept like distributed training: seniority split, top employers, weekly flow.", "Concept tracker, skills with co-occurrence"),
            ("Placement outreach", "Employers hiring your graduates, ranked by open roles and by how well your syllabus fits. One list for the office, with a stage, owner and next step for each.", "Employers"),
            ("Evidence for accreditation and funding reviews", "A printable report and a CSV with every figure's basis and date, ready for NAAC, NIRF and funding files.", "Reports"),
        ],
        "faq": [
            ("Can this tell us which graduates get hired?", "No. It measures what employers are asking for in live postings. It does not track individuals or placement outcomes."),
            ("Does it cover our country?", "Coverage differs by country and employer. We send a coverage report for your region and fields before any trial, free."),
            ("Is the history long enough to show trends?", f"The panel has {{DAYS}} days as of {{TODAY}} and grows daily. It supports current demand and recent movement, not multi-year trends yet."),
        ],
    },
    "government": {
        "slug": "government", "nav": "Government and investment promotion", "tier": "research",
        "short": "A scorecard for your state, city or country, the employers hiring in peer regions and not in yours, and a one-page brief.",
        "title": "Hiring intelligence for government, policy and investment-promotion bodies",
        "h1": "Know which employers are growing, and where they are not yet",
        "lede": ("What employers advertise in your state or city, who arrived, who went quiet, and who hires next door but not with you. "
                 "For investment-promotion agencies, SEZ and park authorities, and labour ministries."),
        "who": "Investment-promotion agencies, SEZ and park authorities, state IT and industry departments, labour ministries, research staff.",
        "cases": [
            ("Regional scorecards", "A state, a city, a country or several places together: roles, employers, functions, sectors and the 30-day change at the same employers, with the base behind every figure.", "Region scorecard"),
            ("Foreign employers", "Who is here from abroad by sourced headquarters, who arrived in the last 30 days and who has gone quiet. Inferred headquarters are labelled.", "Foreign employers"),
            ("Prospect lists for outreach", "Employers hiring in peer regions with no roles seen in yours on the boards we read, ranked and exported to CSV.", "Not here yet"),
            ("Demand for skilling plans", "Job families by city or state, skills with their entry-level share, and the education and experience asked.", "Skills and jobs"),
            ("A one-page brief", "One A4 page for a minister or a committee. Freeze it and its figures stay as they were on that date.", "Regional brief"),
            ("SEZ and cluster site ranking", "Rank candidate states, cities or countries on demand, growth, experienced-talent share and number of employers, with the weights you chose shown on the page.", "Cluster ranking"),
            ("Eight-week demand forecast", "Weekly new-posting flow with a damped-trend forecast and 80% interval, always shown with the history it extends.", "Flow and forecast"),
        ],
        "faq": [
            ("Are these forecasts reliable?", "They are labelled forecasts with an interval and the method named, shown beside the history they extend. With a short history they are a planning aid, not a prediction of record."),
            ("Can we trust the foreign-employer labels?", "Two labels are kept apart: headquarters country from a sourced entity record, and the country holding most of an employer's postings, always marked inferred."),
            ("Do you cover districts?", "Not yet. We place roles in cities and in the states of India and the United States. For many districts the honest answer today is a short list of postings in the nearest towns."),
            ("Does it count jobs created?", "No. It counts live postings read from employer boards. A posting is demand a firm has advertised, not a hire or a job created."),
        ],
    },
    "investors": {
        "slug": "investors", "nav": "Private markets: VC, PE, angels", "tier": "team",
        "short": "Private-company portfolios of any size against competitors, a deal screener, thesis market maps and a threat radar.",
        "title": "Hiring intelligence for venture capital, private equity, angels and accelerators",
        "h1": "Watch hiring across your portfolio, your competitors and your thesis",
        "lede": ("Paste your portfolio. See who is scaling, who is stalling and who is moving into their market, "
                 "from the roles they post. For VC, PE, angels, accelerators and corporate development."),
        "who": "Venture capital, private equity, family offices, angel networks, accelerators, corporate development.",
        "cases": [
            ("What changed this week", "Dated changes at your companies: hiring that stopped, postings removed, a jump, a first role in a new place. Each has its before and after numbers and opens the postings behind it.", "This week"),
            ("Any portfolio, any size", "Up to 500 companies, private or listed. Each is matched to the boards we read; missing ones can be requested. Hiring, locations, skills, vendors and competitors, with CSV export.", "Companies"),
            ("Portfolio against competitors", "Same-store 30 and 90 day change, open roles and seniority for one company against peers of its size that hire the same skills in the same cities. Edit the peers.", "Peer benchmark"),
            ("Private-company deal screener", "Unlisted employers ranked by same-store change in open roles over 30 days, with how many could not be ranked and why. Search any employer we read.", "Deal screener"),
            ("Thesis market maps", "Enter skills or keywords for a theme and see which companies hire for it, how focused they are and how fast they grow.", "Thesis map"),
            ("Threat and M&A radar", "Employers that hire for your theme now and did not in the two months before, companies down 30% or more, and employers after the same skills as your portfolio.", "Threat radar"),
            ("Tools your portfolio asks for", "Vendors and tools named in your companies' postings, with their share against the market.", "Companies"),
        ],
        "faq": [
            ("Does it show funding stage or valuation?", "Only where a licensed source supplies it. We do not guess a funding stage, and private employers without one show it blank."),
            ("Is hiring a signal of company performance?", "It is a descriptive signal of what employers are advertising. We do not claim it predicts outcomes; you judge what it means for a deal."),
            ("Do you carry material non-public information?", "No. The data comes from public careers pages. We will put a no-MNPI covenant in the agreement."),
        ],
    },
    "markets": {
        "slug": "markets", "nav": "Public markets: funds, quant, research", "tier": "team",
        "short": "Point-in-time hiring features per ticker, same-store series, datasets and an API.",
        "title": "Hiring data for public-markets funds, quant and research desks",
        "h1": "A clean, point-in-time hiring feature per ticker",
        "lede": ("A daily hiring panel resolved to tickers: same-store chain, restatement flags, point-in-time keys, Parquet delivery. "
                 "For hedge funds, systematic desks, banks and research."),
        "who": "Hedge funds, HFT, systematic managers, investment banks, equity research, macro.",
        "cases": [
            ("Ticker hiring features", "Chained same-store index, 7 and 28 day change and knowledge_ts per ticker, joinable to a price panel on the time each row was known. Rows we computed later are marked.", "Tickers and series"),
            ("Same-store series", "Boards we add or repair stay out of the chain, so coverage never reads as a surge. Raw counts are labelled raw.", "Same-store index"),
            ("Movers, sectors and visa breaks", "Biggest changes by sector, industry and size band; stated visa-sponsorship shifts only, never inferred.", "Movers, sectors"),
            ("Daily Parquet datasets", "Nine Parquet datasets with a sha256 catalog, readable from pandas, DuckDB, Polars or Spark.", "Datasets"),
            ("API, client, CLI and MCP", "Every workspace view is an endpoint under /v1/intel on an organisation API key.", "Data and API"),
        ],
        "faq": [
            ("Does the data predict prices?", "We make no such claim. The panel is descriptive and you decide what to do with it."),
            ("How long is the history?", f"{{DAYS}} days as of {{TODAY}}, from {FACTS['panel_start']}. Buyers used to multi-year panels should treat this as a growing pilot."),
            ("Is the mapping point in time?", "Each mapping change is stored with the day we made it, and a finished day keeps the mapping we held then. Days from before that history began are marked reconstructed. Every row carries knowledge_ts."),
        ],
    },
}
AUDIENCE_SLUGS = tuple(AUDIENCES)

MEASURED = [
    ("First seen, not posted", "A posting's date is when we first saw it on the employer's board, not when it was written. Boards new to us are excluded from flow counts so coverage growth is never read as hiring growth."),
    ("Same-store chain", "Trend views chain only boards present in both periods, so adding an employer never looks like growth."),
    ("Sourced and inferred stay apart", "Headquarters from an entity record is sourced; the country holding most of an employer's postings is inferred and labelled. Visa is only ever what a posting states."),
    ("Live employer boards", f"Roles are read from about {{BOARDS}} employer boards on their own applicant-tracking systems and careers pages. We do not buy aggregator feeds, and aggregator rows are excluded from employer views."),
]


def _audience_chooser() -> str:
    cards = "".join(f'<a href="/{SLUG}/{a["slug"]}"><b>{_e(a["nav"])}</b><span>{_e(a["short"])}</span></a>'
                    for a in AUDIENCES.values())
    return f"""
<section id="audiences" aria-labelledby="h-aud">
  <h2 id="h-aud">Choose your team</h2>
  <nav class="b-aud" aria-label="Audiences">{cards}</nav>
  <p class="b-seek"><a href="/intel/adopters">For sales teams: who just started hiring for a tool &rarr;</a></p>
</section>"""


def audience_page(slug: str, base: str) -> tuple[str, str, str, list]:
    """(title, meta description, body html, json-ld blocks) for /hiring-intelligence/<slug>."""
    a = AUDIENCES[slug]
    f = FACTS
    url = f"{base}/{SLUG}/{slug}"
    description = (f"{a['short']} Daily panel from {_n(f['boards'])} employer boards, "
                   "first-seen dates and same-store series. 15-day pilot.")
    faq = a["faq"] + [FAQ[2]]
    cases = "".join(f'<article><h3>{_e(t)}</h3><p>{_e(d)}</p><p class="b-feat">Workspace: {_e(w)}</p></article>'
                    for t, d, w in a["cases"])
    measured = "".join(f"<div><b>{_e(t)}</b>{_e(d)}</div>" for t, d in MEASURED)
    t = next(x for x in TIERS if x["id"] == a["tier"])
    trial = TIERS[0]
    cta = _mailto(f"{a['nav']}: coverage report request",
                  "Organisation:\nRegion, fields, names or sectors to cover:\nWhat you want to measure:\nNumber of users:\n")
    others = "".join(f'<li><a class="u" href="/{SLUG}/{o["slug"]}">{_e(o["nav"])}</a></li>'
                     for o in AUDIENCES.values() if o["slug"] != slug)
    faq_html = "".join(f"<details><summary>{_e(q)}</summary><p>{_e(x)}</p></details>" for q, x in faq)
    if slug == "universities":
        # Owner, 2026-12-24: the campus demo is the main button; the trial button goes to the contact form.
        buttons = ('<a class="btn primary" href="/campus">Open the demo</a><!--vh-cta-->'
                   f'<a class="btn" href="/{SLUG}#contact">Start a 15-day pilot</a>')
    else:
        buttons = (f'<a class="btn primary" href="{_e(cta)}">Get a free coverage report</a>\n'
                   '      <a class="btn" href="#plan">Start a 15-day pilot</a><!--vh-cta-->')
    body = f"""<div class="b2b-wrap">
<p class="b-crumb"><a class="u" href="/{SLUG}">Hiring intelligence</a> / {_e(a['nav'])}</p>
<!--vh-open--><div class="b-hero" style="padding-top:20px">
  <div>
    <h1>{_e(a['h1'])}</h1>
    <p class="b-lede">{_e(a['lede'])}</p>
    <div class="b-cta-row">
      {buttons}
    </div>
    <p class="b-asof" style="margin-top:14px">Figures as of {_e(f['as_of'])}. Built for: {_e(a['who'])}</p>
  </div>
  <div class="b-sheet" role="group" aria-label="The panel today">
    <div class="b-sheet-h">The panel today <span>as of {_e(f['as_of'])}</span></div>
    <div class="b-row"><span class="b-l">Live postings</span><span class="b-v">{_n(f['live_postings'])}</span><span class="b-c">Read from the employer's own board.</span></div>
    <div class="b-row"><span class="b-l">Employer boards</span><span class="b-v">{_n(f['boards'])}</span><span class="b-c">{f['location_scopes']} location scopes.</span></div>
    <div class="b-row"><span class="b-l">Days of history</span><span class="b-v">{{DAYS}}</span><span class="b-c">Since {_e(f['panel_start'])}, updated daily.</span></div>
  </div>
</div><!--vh-close-->
<section id="cases" aria-labelledby="h-cases">
  <h2 id="h-cases">What you can do with it</h2>
  <div class="b-uc">{cases}</div>
</section>
<section id="measured" aria-labelledby="h-measured">
  <h2 id="h-measured">How it is measured</h2>
  <div class="b-limits">{measured}</div>
  <p style="margin-top:14px">Coverage differs by employer, country and source, so we send a coverage report for your region or names before any trial.</p>
</section>
<section id="plan" aria-labelledby="h-plan">
  <h2 id="h-plan">Free trial</h2>
  <p>15 days free: {_e(trial['seats'])} seats and the API on your own questions. Then seats, history and Parquet delivery
  sized to your team, by invoice.</p>
  <p class="b-cta-row"><a class="btn primary" href="{_e(cta)}">Email {SALES_EMAIL}</a><a class="btn" href="tel:{SALES_PHONE_TEL}">{SALES_PHONE_DISPLAY}</a></p>
</section>
<section id="faq" aria-labelledby="h-faq"><h2 id="h-faq">Questions we are asked first</h2>{faq_html}</section>
<section aria-labelledby="h-other"><h2 id="h-other">Other teams</h2><ul>{others}</ul></section>
</div><button type="button" class="b-theme" id="b2bTheme">Dark mode</button><script>{FORM_JS}</script><script>{DAYS_JS}</script>"""
    body = _live(body)
    ld = [
        {"@context": "https://schema.org", "@type": "WebPage", "name": a["title"], "url": url, "description": description},
        {"@context": "https://schema.org", "@type": "FAQPage",
         "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": _plain(x)}} for q, x in faq]},
        {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Employed", "item": base + "/"},
            {"@type": "ListItem", "position": 2, "name": "Hiring intelligence", "item": f"{base}/{SLUG}"},
            {"@type": "ListItem", "position": 3, "name": a["nav"], "item": url}]},
    ]
    return a["title"], description, body, ld


def audience_llms_lines(base: str) -> str:
    return "".join(f"- [{a['title']}]({base}/{SLUG}/{a['slug']}): {a['short']}\n" for a in AUDIENCES.values())


PAGE_CSS = PAGE_CSS + AUDIENCE_CSS

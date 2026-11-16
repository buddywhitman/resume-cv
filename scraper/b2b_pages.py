"""The public B2B page: /hiring-intelligence.

Pure content, like connector_pages.py: dashboard.py wraps it in the site shell. Every number
on the page comes from FACTS below, which mirrors docs/gtm/metrics-ledger-2026-11-15.md and
carries its own date, so a reader always sees how old a figure is. Refresh FACTS (and the
ledger) together; tests/test_b2b_page.py fails if a figure is shown without a date.

What the page does NOT say, on purpose (docs/compliance/ has the evidence):
  - nothing about robots.txt handling, the crawler's user agent or an availability figure:
    the 2026-11-16 audit found the code does not back those statements yet;
  - no startup funding stage, no market share, no "predicts" or "alpha";
  - no competitor prices.
Billing is manual: the page sells a conversation, not a checkout.
"""
from __future__ import annotations

import html

SALES_EMAIL = "hello@guaqai.me"
SALES_PHONE_DISPLAY = "+91 99451 17488"
SALES_PHONE_TEL = "+919945117488"
SLUG = "hiring-intelligence"

FACTS = {
    "as_of": "2026-11-15",
    "live_postings": 676_980,
    "boards": 13_725,
    "employers": 21_857,
    "tickers": 698,
    "ticker_share_pct": 53.5,
    "location_scopes": 175,
    "panel_days": 64,
    "panel_start": "2026-09-06",
    "export_rows": 16_691,
    "export_symbols": 318,
    "sized_entities": 960,
    "sectors": 13,
    "industries": 169,
}

# (dataset, rows, megabytes, what is in it) - catalog read 2026-11-16.
DATASETS = [
    ("company_breakdown", 25_927_718, 107.7, "Per employer and day: function, seniority, country, skills"),
    ("entity_map", 2_420_751, 59.3, "Security master as of each day: employer to ticker, sector, size band"),
    ("company_daily", 1_716_065, 44.3, "Per employer and day: open roles, opens, closes, coverage flags"),
    ("market_breakdown", 2_874_200, 37.8, "Market totals by dimension, raw and ex-coverage-change"),
    ("ticker_features", 16_994, 0.9, "Chained same-store index, 7 and 28 day change, knowledge_ts"),
    ("earnings_events", 9, 0.05, "Hiring before each report next to the price move (one snapshot)"),
]

# Share of mentions inside the data-platform category, window 2026-10-16 to 2026-11-15.
VENDORS = [("Databricks", 39.3), ("Snowflake", 33.2), ("BigQuery", 12.4),
           ("Redshift", 5.7), ("ClickHouse", 4.2), ("Synapse", 3.6)]
VENDOR_MENTIONS = 12_598

TIERS = [
    {"id": "trial", "name": "Trial", "price": "Free", "price_note": "30 days from the day we create it",
     "for": "Any organisation evaluating the data", "seats": "2", "calls": "500", "history": "30 days",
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
              "Security master as of each day, so history is not rewritten",
              "A dated restatement log for every change in how we read a board"],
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
     f"The daily panel starts on {FACTS['panel_start']} and grows every day ({FACTS['panel_days']} days as of {FACTS['as_of']})."),
    ("Where does the data come from?",
     "Public careers pages and applicant-tracking-system endpoints that employers publish, read directly from the employer's own board. We do not buy aggregator feeds. Source-by-source rights are documented in our due-diligence answers, available on request."),
    ("How do I buy?",
     f"Email {SALES_EMAIL} or call {SALES_PHONE_DISPLAY}. We send a coverage report, open a 30-day trial organisation, and then issue an agreement and an invoice. There is no online checkout."),
    ("Does the data predict prices?",
     "We make no such claim. The panel is descriptive: it records what employers are hiring for, and you decide what to do with it."),
    ("Do you carry material non-public information?",
     "No. The data comes from pages any visitor can read. We are willing to put a no-MNPI covenant in the agreement."),
    ("Who owns what I download?",
     "You license the data for internal use under the agreement. Redistribution and resale are not included; the standard terms are in the agreement we send."),
]


def _e(s) -> str:
    return html.escape(str(s), quote=True)


def _n(v) -> str:
    return f"{v:,}"


def _mailto(subject: str, body: str = "") -> str:
    import urllib.parse
    q = urllib.parse.urlencode({"subject": subject, "body": body}, quote_via=urllib.parse.quote)
    return f"mailto:{SALES_EMAIL}?{q}"


PAGE_CSS = """
.b2b{max-width:1180px;margin:0 auto;padding:0 24px 88px;overflow-wrap:anywhere}
.b2b h1,.b2b h2,.b2b h3{font-family:'Bricolage Grotesque',sans-serif;color:var(--text)}
.b2b h1{font-weight:800;font-size:clamp(32px,5.4vw,60px);line-height:1.04;letter-spacing:-.028em;margin:0;text-wrap:balance}
.b2b h2{font-weight:800;font-size:clamp(25px,3.4vw,38px);line-height:1.1;letter-spacing:-.024em;margin:0 0 10px;text-wrap:balance}
.b2b h3{font-weight:800;font-size:clamp(18px,2vw,22px);line-height:1.2;letter-spacing:-.018em;margin:0 0 8px}
.b2b p{margin:0 0 12px;max-width:68ch;text-wrap:pretty}
.b2b .b-lede{font-size:clamp(17px,1.7vw,20px);line-height:1.58;color:var(--muted);max-width:56ch;margin:20px 0 26px}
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
.b2b pre code{font-family:ui-monospace,'Cascadia Mono',Menlo,Consolas,monospace;white-space:pre}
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
.b2b .b-vend{display:grid;grid-template-columns:96px minmax(0,1fr) 52px;gap:10px;align-items:center;padding:6px 0;font-size:14.5px}
.b2b .b-vend .b-bar{height:14px}
.b2b .b-vend .b-p{text-align:right;font-weight:700;font-variant-numeric:tabular-nums}
.b2b .b-tiers th[scope=row]{font-weight:700;white-space:nowrap;background:var(--surface-2);position:sticky;left:0}
.b2b .b-tiers td,.b2b .b-tiers thead th{min-width:150px}
.b2b .b-tiers .b-price{font-family:'Bricolage Grotesque',sans-serif;font-weight:800;font-size:19px;line-height:1.15}
.b2b .b-tiers .b-pn{font-size:13px;color:var(--muted);font-weight:500}
.b2b .b-steps{margin:0;padding:0;list-style:none;display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:14px;counter-reset:s}
.b2b .b-steps li{border:var(--bd);background:var(--surface);padding:16px;counter-increment:s}
.b2b .b-steps li:before{content:counter(s);display:inline-grid;place-items:center;width:28px;height:28px;background:var(--ink);color:var(--cream);
  font-family:'Bricolage Grotesque',sans-serif;font-weight:800;margin-bottom:8px}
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
  .b2b .b-vend{grid-template-columns:78px minmax(0,1fr) 46px}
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


def _hero(f) -> str:
    rows = [
        ("Live postings", _n(f["live_postings"]), f"Read from the employer's own board. Not a count of employers or of people."),
        ("Employer boards", _n(f["boards"]), f"{_n(f['employers'])} employer names; {f['location_scopes']} location scopes."),
        ("Tickers mapped", _n(f["tickers"]), f"{f['ticker_share_pct']}% of live postings. Reviewed mapping; no merge by name similarity."),
        ("Days of history", str(f["panel_days"]), f"Since {f['panel_start']}, updated daily."),
        ("Point-in-time rows", _n(f["export_rows"]), f"{f['export_symbols']} symbols, each row with asof_ts and knowledge_ts."),
    ]
    rows_html = "".join(
        f'<div class="b-row"><span class="b-l">{_e(l)}</span><span class="b-v">{_e(v)}</span><span class="b-c">{_e(c)}</span></div>'
        for l, v, c in rows)
    cover = _mailto("Coverage report request",
                    "Organisation:\nNames, sectors or region to cover:\nWhat you want to measure:\nNumber of analysts:\n")
    return f"""
<div class="b-hero">
  <div>
    <h1>Hiring data from the employer's own careers page</h1>
    <p class="b-lede">A daily panel of live roles read from {_n(f['boards'])} employer boards, resolved to {_n(f['tickers'])} tickers,
    with same-store indices so a board we add never looks like a hiring surge. Delivered by API and as daily Parquet.
    Every series is flagged where our own reading changed.</p>
    <div class="b-cta-row">
      <a class="btn primary" href="{_e(cover)}">Get a coverage report for your names</a>
      <a class="btn" href="#plans">See plans and the 30-day trial</a>
    </div>
    <p class="b-asof" style="margin-top:14px">Figures as of {_e(f['as_of'])}. Coverage reports are free and carry no obligation.</p>
  </div>
  <div class="b-sheet" role="group" aria-label="The panel today">
    <div class="b-sheet-h">The panel today <span>as of {_e(f['as_of'])}</span></div>
    {rows_html}
  </div>
</div>"""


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
    <pre><code>{_e(s['code'])}</code></pre>
    <p class="b-asof">Usual plan: {_e(s['tier'])}. Python client, CLI and MCP tool are on the <a class="b-u" href="/docs">documentation page</a>.</p>
  </div>
</div>""")
    return f"""
<section id="who" aria-labelledby="h-who">
  <h2 id="h-who">The question each team asks, and the call that answers it</h2>
  <p>Every endpoint below exists today. Entity keys: <code>T:NVDA</code> ticker, <code>S:Financials</code> sector,
  <code>I:Semiconductors</code> industry, <code>C:Name</code> employer. Add <code>|sourced</code> to drop inferred sector labels.</p>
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
  <p>Six daily Hive-partitioned Parquet datasets (<code>name/date=YYYY-MM-DD/part-0.parquet</code>, zstd) with a sha256 <code>_catalog.json</code>,
  readable from pandas, DuckDB, Polars or Spark. Every workspace view is also an endpoint under <code>/v1/intel</code> on an organisation API key.
  Catalog read 2026-11-16, 64 daily partitions each.</p>
  <div class="b-tbl"><table>
    <thead><tr><th>Dataset</th><th class="b-r">Rows</th><th class="b-r">Size</th><th aria-label="Relative size"></th><th>What is in it</th></tr></thead>
    <tbody>{rows}</tbody>
  </table></div>
</section>"""


def _vendors() -> str:
    top = VENDORS[0][1]
    bars = "".join(
        f'<div class="b-vend"><span>{_e(n)}</span><span class="b-bar" role="img" aria-label="{_e(n)} {p}%"><i style="width:{p / top * 100:.1f}%"></i></span>'
        f'<span class="b-p">{p}%</span></div>' for n, p in VENDORS)
    return f"""
<section id="skills" aria-labelledby="h-skills">
  <h2 id="h-skills">What skills data shows</h2>
  <div class="b-two">
    <div>
      <p>Share of mentions among data-platform tools in the last 30 days, across {_n(VENDOR_MENTIONS)} mentions (2026-10-16 to 2026-11-15).
      Shares are measured after our last tagging change, so a change in how we read postings cannot fake a trend.</p>
      <p class="b-note">Demand named in postings over the last 30 days.</p>
    </div>
    <div role="group" aria-label="Share of data-platform mentions, last 30 days">{bars}</div>
  </div>
</section>"""


def _method() -> str:
    items = [
        ("Same-store indices", "A board we add or repair is excluded from the chain, so a data change does not read as hiring. Raw counts are also provided, labelled raw."),
        ("Point in time", "Every feature row carries asof_ts and knowledge_ts. The security master is stored as of each day, so history is not silently rewritten."),
        ("A restatement log", "When we change how a board is read, the change is dated in a log and flagged on the affected rows."),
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
    def cell(t, key):
        return _e(t[key])
    head = "".join(f'<th scope="col">{_e(t["name"])}</th>' for t in TIERS)
    price = "".join(f'<td><div class="b-price">{_e(t["price"])}</div><div class="b-pn">{_e(t["price_note"])}</div></td>' for t in TIERS)

    def row(label, key):
        return f'<tr><th scope="row">{label}</th>' + "".join(f"<td>{cell(t, key)}</td>" for t in TIERS) + "</tr>"
    body = (f'<tr><th scope="row">Price</th>{price}</tr>' + row("Who it is for", "for") + row("Seats", "seats")
            + row("API calls a day", "calls") + row("History", "history") + row("Daily Parquet datasets", "datasets")
            + row("Bulk export", "export") + row("Support", "support"))
    return f"""
<section id="plans" aria-labelledby="h-plans">
  <h2 id="h-plans">Plans, and a 30-day trial first</h2>
  <p>Prices are per organisation per year, exclude taxes, and move with seats, universe and term. The first five organisations
  on a paid plan can ask about design-partner terms. We raise list prices as the panel gets longer; an agreed price holds for its term.</p>
  <div class="b-tbl b-tiers"><table>
    <thead><tr><th scope="col"><span class="sr-only">Plan</span></th>{head}</tr></thead>
    <tbody>{body}</tbody>
  </table></div>
  <p class="b-asof" style="margin-top:10px">A trial organisation works for 30 days from the day we create it, with the limits above. After that its seats stop until it moves to a paid plan; nothing is deleted.</p>
</section>
<section id="buy" aria-labelledby="h-buy">
  <h2 id="h-buy">How buying works</h2>
  <p>We sell by conversation and invoice, not by card checkout. That keeps the data licence, the seats and the delivery matched to what you need.</p>
  <ol class="b-steps">
    <li><b>Coverage report</b><p>You send the names, sectors or region. We reply with what we cover, how well, and where the gaps are. Free.</p></li>
    <li><b>30-day trial</b><p>We create a trial organisation with two seats and the API. You test the endpoints on your own questions.</p></li>
    <li><b>Agreement</b><p>A short licence: internal use, no redistribution, a no-MNPI covenant. Security and due-diligence answers on request.</p></li>
    <li><b>Invoice and seats</b><p>We invoice, add your analysts and issue organisation API keys. Paid plans include the daily Parquet files.</p></li>
  </ol>
</section>"""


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
      <p>Send the names or sectors, how many analysts need access, and what you want to measure. We reply with a coverage read on your names
      and a quote. Email reaches the people who built the pipeline, not a queue.</p>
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


def page(base: str) -> tuple[str, str, str, list]:
    """(title, meta description, body html, json-ld blocks) for /hiring-intelligence."""
    f = FACTS
    title = "Hiring intelligence for research desks and funds"
    description = (f"Daily hiring panel from {_n(f['boards'])} employer boards, mapped to {_n(f['tickers'])} tickers, "
                   "by API and Parquet, with same-store indices and stated limits. 30-day trial.")
    body = (f'<div class="b2b-wrap">{_hero(f)}{_segments()}{_delivery(f)}{_vendors()}{_method()}{_plans()}'
            f'{_faq()}{_contact()}</div><button type="button" class="b-theme" id="b2bTheme">Dark mode</button><script>{TABS_JS}</script><script>{FORM_JS}</script>')
    url = f"{base}/{SLUG}"
    price = {"trial": "0", "research": "6000", "team": "18000", "enterprise": "48000"}
    offers = [{"@type": "Offer", "name": t["name"], "description": t["for"],
               "price": price[t["id"]], "priceCurrency": "USD"} for t in TIERS]
    ld = [
        {"@context": "https://schema.org", "@type": "Service", "name": "Employed hiring intelligence",
         "serviceType": "Alternative data: employer hiring panel", "url": url, "description": description,
         "provider": {"@type": "Organization", "name": "Guaq AI", "url": "https://guaqai.me",
                      "contactPoint": {"@type": "ContactPoint", "contactType": "sales", "email": SALES_EMAIL,
                                       "telephone": SALES_PHONE_TEL}},
         "offers": offers},
        {"@context": "https://schema.org", "@type": "FAQPage",
         "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in FAQ]},
        {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Employed", "item": base + "/"},
            {"@type": "ListItem", "position": 2, "name": "Hiring intelligence", "item": url}]},
    ]
    return title, description, body, ld


def llms_section(base: str) -> str:
    """The block llms.txt carries about the B2B product. Same facts, same dates as the page."""
    f = FACTS
    return (f"## Hiring intelligence for research desks, funds and institutions\n"
            f"- [Hiring intelligence page]({base}/{SLUG}): daily employer-board hiring panel "
            f"({_n(f['live_postings'])} live postings, {_n(f['boards'])} boards, {_n(f['tickers'])} tickers, "
            f"{f['panel_days']} days of history as of {f['as_of']}), by API (/v1/intel) and as six daily Parquet datasets (/v1/datasets)\n"
            f"- Plans: 30-day trial; Research from US$6,000 a year (universities, statistical agencies, government workforce bodies); "
            f"Team from US$18,000 a year (funds, banks, strategy); Enterprise quoted. Sold by invoice, contact {SALES_EMAIL}\n"
            "")

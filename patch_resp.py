import re
p="dashboard_template.html"
CR=chr(13);LF=chr(10);s=open(p,encoding="utf-8",newline="").read().replace(CR+LF,LF)
def rep(a,b,cnt=1):
    global s
    assert s.count(a)==cnt, (s.count(a), a[:80])
    s=s.replace(a,b)

# A. markup
rep('<div class="screen on ia-shell" id="intelScreen" style="padding:32px; max-width:1280px; margin:0 auto; height:100vh; overflow-y:auto;">',
    '<div class="screen on ia-shell" id="intelScreen">')
rep('''    <label class="ia-navsel"><span>Section</span><select id="iaNavSel" aria-label="Hiring intelligence section"></select></label>
''','''    <div class="ia-mbar" id="iaMbar">
      <button type="button" class="icon-btn ia-burger" id="iaBurger" aria-label="Open sections menu" aria-expanded="false" aria-controls="iaDrawer" aria-haspopup="dialog">
        <svg viewBox="0 0 24 24" class="ico-burger" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/></svg>
      </button>
      <div class="ia-mb-cur" id="iaCurTab" aria-live="polite"></div>
      <button type="button" class="ia-mb-btn" id="iaFiltBtn" aria-expanded="false" aria-controls="iaFilters" aria-haspopup="dialog" hidden>Filters<span class="ia-mb-n" id="iaFiltN" hidden></span></button>
    </div>
    <div class="ia-scrim" id="iaScrim"></div>
    <aside class="ia-drawer" id="iaDrawer" role="dialog" aria-modal="true" aria-label="Sections">
      <div class="ia-dr-head"><b>Sections</b><button type="button" class="icon-btn ia-burger" id="iaDrClose" aria-label="Close sections menu"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button></div>
      <div class="ia-dr-body" id="iaDrawerNav"></div>
    </aside>
''')

# B. CSS
rep("#intelScreen.ia-shell > #iaNav{grid-column:1;grid-row:1 / span 80;position:sticky;top:0;align-self:start;max-height:calc(100vh - 80px);overflow-y:auto}",
    "#intelScreen.ia-shell > #iaNav{grid-column:1;grid-row:1 / span 80;position:static;align-self:start}")
rep("#iaFilters{position:sticky;top:-32px;","#iaFilters{position:sticky;top:var(--ia-hh,64px);")
rep("  #iaFilters{top:-14px}\n","")
rep("@media (max-width:900px){.ia-navsel{display:flex}#iaNav{display:none !important}}\n","@media (max-width:900px){#iaNav{display:none !important}}\n")
rep("@media (forced-colors: active){.ia-line{stroke:CanvasText}.ia-div i{background:CanvasText}}\n", r'''@media (forced-colors: active){.ia-line{stroke:CanvasText}.ia-div i{background:CanvasText}}

/* ---- Responsive intel workspace. Generic on purpose: .ia-cc (collapsible card), .ia-sheet-*
   (bottom sheet), .ia-drawer (off-canvas menu), .ia-table (labelled, stacks on phones) are
   not tied to a tab, so any workspace section picks them up by using .ia-card / .ia-table. ---- */
#view-org{--ia-hh:64px}
/* Full width on desktop. The page is the only vertical scroller: #intelScreen used to be a
   max-width:1280px box with height:100vh and overflow-y:auto, which is the scrollbar that
   showed up mid-screen on wide monitors. */
#intelScreen.ia-shell{padding:24px clamp(14px,2.4vw,40px) 40px;max-width:none;width:100%;margin:0;height:auto;overflow:visible}
@media (min-width:901px) and (min-height:880px){#intelScreen.ia-shell > #iaNav{position:sticky;top:calc(var(--ia-hh) + 12px)}}
.ia-mbar,.ia-drawer,.ia-scrim,.ia-sheet-head,.ia-sheet-foot,#iaRlBar{display:none}
.ia-cc-btn{flex:none;display:inline-grid;place-items:center;width:32px;height:32px;margin:-4px 2px -4px -6px;padding:0;border:0;border-radius:8px;background:transparent;color:var(--muted);cursor:pointer}
.ia-cc-btn:hover{background:var(--surface-2);color:var(--text)}
.ia-cc-btn:focus-visible{outline:2px solid var(--ia-s1,#2a78d6);outline-offset:2px}
.ia-cc-btn svg{width:18px;height:18px;transition:transform .15s}
.ia-cc[data-cc="0"] .ia-cc-btn svg{transform:rotate(-90deg)}
.ia-cc > .ia-cardhead{cursor:pointer;justify-content:flex-start}
.ia-cc > .ia-cardhead > .sec-h{flex:1 1 auto;min-width:0}
.ia-cc[data-cc="0"] > :not(.ia-cardhead){display:none !important}
.ia-cc[data-cc="0"] > .ia-cardhead{margin-bottom:0}
.ia-ccbar{display:flex;gap:8px;justify-content:flex-end;margin:0 0 10px}
.ia-ccbar .ia-btn{padding:4px 10px;font-size:12px}
.ia-tablewrap{position:relative}
.ia-table th:first-child,.ia-table td:first-child{position:sticky;left:0;z-index:1;background:var(--surface);box-shadow:1px 0 0 var(--surface-2)}
.ia-table th:first-child{z-index:2}
.ia-table tr.ia-click:hover td:first-child{background:var(--surface-2)}
.ia-table tbody tr.ia-more-row{display:none}
.ia-showall{display:flex;justify-content:center;margin:8px 0 0}
.ia-icon-svg,.ia-burger svg{fill:none;stroke:currentColor;stroke-width:2.4;stroke-linecap:round;stroke-linejoin:round}
.ia-burger svg{width:22px;height:22px}
.ia-mb-n{display:inline-grid;place-items:center;min-width:20px;height:20px;margin-left:6px;padding:0 5px;border-radius:999px;background:var(--text);color:var(--bg);font-size:12px}
@media (max-width:900px){
  #view-org{--ia-hh:0px}
  #view-org header.site-header{position:static}
  #intelScreen.ia-shell{padding:0 14px 28px !important}
  .ia-tourbtn{display:none}
  #iaPersonas{flex-wrap:nowrap;overflow-x:auto;-webkit-overflow-scrolling:touch}
  .ia-mbar{display:flex;align-items:center;gap:8px;position:sticky;top:0;z-index:60;background:var(--bg);margin:0 -14px 12px;padding:8px 14px;border-bottom:1px solid var(--surface-2)}
  .ia-burger{width:44px;height:44px;flex:none}
  .ia-mb-cur{flex:1 1 auto;min-width:0;font-weight:700;font-size:16px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .ia-mb-btn{display:inline-flex;align-items:center;justify-content:center;min-width:44px;height:44px;padding:0 14px;border:1px solid var(--line);border-radius:12px;background:var(--surface);color:var(--text);font:inherit;font-size:14px;font-weight:600;cursor:pointer}
  .ia-mb-btn[hidden],.ia-mb-n[hidden]{display:none}
  .ia-scrim{display:block;position:fixed;inset:0;z-index:2090;background:rgba(0,0,0,.5);opacity:0;pointer-events:none;transition:opacity .2s}
  .ia-scrim.on{opacity:1;pointer-events:auto}
  .ia-drawer{display:flex;flex-direction:column;position:fixed;top:0;bottom:0;left:0;z-index:2100;width:min(320px,86vw);background:var(--surface);color:var(--text);transform:translateX(-102%);visibility:hidden;transition:transform .22s ease,visibility 0s linear .22s;box-shadow:8px 0 30px rgba(0,0,0,.25)}
  .ia-drawer.ia-on{transform:none;visibility:visible;transition:transform .22s ease}
  .ia-dr-head{display:flex;align-items:center;justify-content:space-between;padding:10px 12px 10px 18px;border-bottom:1px solid var(--line);font-size:16px}
  .ia-dr-body{flex:1;overflow-y:auto;padding:12px;display:flex;flex-direction:column;gap:14px}
  .ia-drawer .ia-sitem{min-height:44px;font-size:15px}
  .ia-dr-body .ia-sgrp{display:flex;flex-direction:column;gap:2px}
  /* Cards: one column, one hairline, no offset shadow. */
  #intelScreen .ia-card{box-shadow:none;border:1px solid var(--line);border-radius:12px;padding:14px;margin-bottom:12px;cursor:default}
  .ia-cc-btn{width:44px;height:44px;margin:-10px 0 -10px -12px}
  .ia-kpis{grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
  /* Bottom sheets: the global filters and the role explorer form. */
  #iaFilters,#iaRlForm{position:fixed;left:0;right:0;bottom:0;top:auto;z-index:2100;display:flex;flex-direction:column;flex-wrap:nowrap;align-items:stretch;gap:10px;max-height:86dvh;overflow-y:auto;margin:0;padding:0 16px;background:var(--surface);color:var(--text);border:0;border-radius:16px 16px 0 0;box-shadow:0 -10px 34px rgba(0,0,0,.3);transform:translateY(105%);visibility:hidden;transition:transform .22s ease,visibility 0s linear .22s}
  #iaFilters[hidden]{display:none}
  #iaFilters.ia-on,#iaRlForm.ia-on{transform:none;visibility:visible;transition:transform .22s ease}
  #iaFilters .ia-fl,#iaFClear,#iaRlReset{display:none}
  .ia-sheet-head{display:flex;position:sticky;top:0;z-index:2;align-items:center;justify-content:space-between;margin:0 -16px;padding:10px 12px 10px 16px;background:var(--surface);border-bottom:1px solid var(--line);font-size:16px}
  .ia-sheet-foot{display:flex;position:sticky;bottom:0;z-index:2;gap:10px;margin:0 -16px;padding:12px 16px calc(12px + env(safe-area-inset-bottom));background:var(--surface);border-top:1px solid var(--line)}
  .ia-sheet-foot .ia-btn{flex:1;min-height:44px;font-size:15px}
  .ia-sheet-foot .ia-primary{background:var(--text);color:var(--bg);border-color:var(--text)}
  #iaFilters .ia-dd summary{max-width:none;min-height:44px;display:flex;align-items:center;border-radius:12px}
  #iaFilters .ia-ddp{position:static;width:auto;max-height:260px;margin-top:6px;box-shadow:none}
  #iaRlForm .ia-f input,#iaRlForm .ia-f select{min-height:44px;font-size:16px;width:100%}
  #iaRlBar{display:flex;align-items:center;gap:8px;margin:0 -14px 10px;padding:0 14px}
  #iaRlChips{display:flex;gap:8px;flex-wrap:nowrap;overflow-x:auto;scroll-snap-type:x proximity;scrollbar-width:none;padding:2px 0;flex:1;min-width:0}
  #iaRlChips::-webkit-scrollbar{display:none}
  .ia-chip{flex:none;scroll-snap-align:start;min-height:44px;padding:0 14px;border:1px solid var(--line);border-radius:999px;background:var(--surface);color:var(--text);font:inherit;font-size:14px;white-space:nowrap;cursor:pointer}
  .ia-chip.on{background:var(--text);color:var(--bg);border-color:var(--text)}
  .ia-ccbar{display:none}
}
@media (max-width:640px){
  /* Tables stack: each row becomes a card, the first column its title, the rest label/value pairs. */
  .ia-table:not(.ia-heat):not(.ia-keep) thead{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
  .ia-table:not(.ia-heat):not(.ia-keep),.ia-table:not(.ia-heat):not(.ia-keep) tbody,.ia-table:not(.ia-heat):not(.ia-keep) tr,.ia-table:not(.ia-heat):not(.ia-keep) td{display:block;width:100%}
  .ia-table:not(.ia-heat):not(.ia-keep) tr{padding:10px 0;border-bottom:1px solid var(--surface-2)}
  .ia-table:not(.ia-heat):not(.ia-keep) td{display:flex;justify-content:space-between;align-items:baseline;gap:12px;padding:3px 0;border:0;text-align:right;min-width:0;overflow-wrap:anywhere}
  .ia-table:not(.ia-heat):not(.ia-keep) td::before{content:attr(data-label);flex:none;max-width:45%;color:var(--muted);font-size:12px;font-weight:600;text-align:left}
  .ia-table:not(.ia-heat):not(.ia-keep) td:not([data-label])::before{display:none}
  .ia-table:not(.ia-heat):not(.ia-keep) td:first-child{position:static;display:block;box-shadow:none;background:transparent;text-align:left;font-weight:700;padding-bottom:4px}
  .ia-table:not(.ia-heat):not(.ia-keep) td:first-child::before{display:none}
  .ia-table .num{text-align:right}
}
@media (prefers-reduced-motion:reduce){.ia-drawer,.ia-scrim,#iaFilters,#iaRlForm,.ia-cc-btn svg{transition:none !important}}
''')

# C. JS: iaTable limit
rep("""  opts = opts || {};
  var sortKey = opts.sortKey || null, dir = -1;
  function draw(){""","""  opts = opts || {};
  var sortKey = opts.sortKey || null, dir = -1, expanded = !!opts.all, lim = opts.limit || 15;
  function draw(){""")
rep("""    }).join("") + "</tr></thead><tbody>" + (data.length ? data.map(function(r){
      return "<tr>" + shown.map(function(c){""","""    }).join("") + "</tr></thead><tbody>" + (data.length ? data.map(function(r, ri){
      return "<tr" + (!expanded && ri >= lim ? " class='ia-more-row'" : "") + ">" + shown.map(function(c){""")
rep("""    if (opts.csv) h += "<button type='button' class='ia-btn ia-csv'>Download CSV</button>";
    el.innerHTML = h;""","""    if (!opts.all && data.length > lim + 3) h += "<div class='ia-showall'><button type='button' class='ia-btn ia-showall-btn' aria-expanded='" + expanded + "'>" + (expanded ? "Show first " + lim : "Show all " + data.length) + "</button></div>";
    if (opts.csv) h += "<button type='button' class='ia-btn ia-csv'>Download CSV</button>";
    el.innerHTML = h;
    var sa = el.querySelector(".ia-showall-btn");
    if (sa) sa.onclick = function(){ expanded = !expanded; draw(); var nb = el.querySelector(".ia-showall-btn"); if (nb) nb.focus(); };""")
# rows hidden by default must still map to data index: unchanged (tr order). iaCsv uses data (all rows).
rep("""], d.rows || [], { csv: "roles_page", empty: "No live roles match these filters." });""","""], d.rows || [], { csv: "roles_page", all: true, empty: "No live roles match these filters." });""")
rep("""iaTable($("vhList"), CS, rows, { sortKey: "roles", csv: "portfolio", empty: "No data." })""","""iaTable($("vhList"), CS, rows, { sortKey: "roles", csv: "portfolio", all: true, empty: "No data." })""")

# D. iaShow tweaks
rep("""  if ($("iaNavSel")) $("iaNavSel").value = tab;
""","""  iaCurTab(tab);
  iaCcInit();
""")
rep("""  var sc = $("intelScreen"); if (sc) sc.scrollTop = 0;
}""","""  iaLayer(IA._layer && IA._layer.el, false);
  window.scrollTo(0, 0);
}""")

# E. chrome: drawer nav, remove select
old=s[s.index("  if (sel) {\n    sel.innerHTML"):s.index("function iaSetPersona")]
new='''  var dn = $("iaDrawerNav");
  if (dn) {
    dn.innerHTML = P.groups.map(function(g){ return grp(g[0], g[1]); }).join("") + grp("Tools", IA_TOOLS) +
      "<div class='ia-sgrp'><button type='button' class='ia-sitem' id='iaDrTour'>Take the tour</button></div>";
    dn.querySelectorAll("[data-itab]").forEach(function(b){ b.onclick = function(){ iaShow(b.getAttribute("data-itab")); }; });
    $("iaDrTour").onclick = function(){ iaLayer($("iaDrawer"), false); var t = $("iaTourBtn"); if (t) t.click(); };
  }
  iaCurTab(IA.tab); iaMeasure();
}
'''
s=s.replace(old,new)
rep('var P = IA_PERSONAS[IA.persona], nav = $("iaNav"), sel = $("iaNavSel");','var P = IA_PERSONAS[IA.persona], nav = $("iaNav");')
rep('{ sel: "#iaNav|#iaNavSel",','{ sel: "#iaNav|#iaBurger",',4)
open(p,"w",encoding="utf-8",newline="").write(s.replace(LF,CR+LF))
print("ok")

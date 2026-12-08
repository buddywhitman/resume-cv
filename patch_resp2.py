CR=chr(13);LF=chr(10)
p="dashboard_template.html"
s=open(p,encoding="utf-8",newline="").read().replace(CR+LF,LF)
def rep(a,b,cnt=1):
    global s
    assert s.count(a)==cnt,(s.count(a),a[:80])
    s=s.replace(a,b)

JS = open("../resp_block.js",encoding="utf-8").read()
rep("function iaSetPersona(p, opt){", JS + "\nfunction iaSetPersona(p, opt){")

# filters sheet head/foot + count
rep('''  bar.innerHTML = "<span class='ia-fl'>Filters</span>" + vis.map(''','''  bar.innerHTML = "<div class='ia-sheet-head'><b>Filters</b><button type='button' class='icon-btn ia-burger' id='iaFClose' aria-label='Close filters'>" + IA_X_SVG + "</button></div><span class='ia-fl'>Filters</span>" + vis.map(''')
rep('''}).join("") + "<button type='button' class='ia-btn' id='iaFClear'>Clear</button>";
  bar.querySelectorAll("details").forEach(function(dd){''','''}).join("") + "<button type='button' class='ia-btn' id='iaFClear'>Clear</button><div class='ia-sheet-foot'><button type='button' class='ia-btn' id='iaFReset'>Reset</button><button type='button' class='ia-btn ia-primary' id='iaFApply'>Done</button></div>";
  iaFiltCount();
  bar.querySelectorAll("details").forEach(function(dd){''')
rep('''  $("iaFClear").onclick = function(){ vis.forEach(function(k){ IA.f[k] = []; }); iaFiltersChanged(); iaBuildFilters(); };
}''','''  var clr = function(){ vis.forEach(function(k){ IA.f[k] = []; }); iaFiltersChanged(); iaBuildFilters(); };
  $("iaFClear").onclick = clr; $("iaFReset").onclick = clr;
  $("iaFClose").onclick = function(){ iaLayer(bar, false); };
  $("iaFApply").onclick = function(){ iaLayer(bar, false); };
}''')
rep('''  IA.f[k] = vals; iaFiltersChanged();''','''  IA.f[k] = vals; iaFiltersChanged(); iaFiltCount();''')

# roles sheet
rep('''"<button type='button' class='ia-btn' id='iaRlReset'>Clear filters</button></div><div id='iaRlViews'></div>" +''','''"<button type='button' class='ia-btn' id='iaRlReset'>Clear filters</button>" +
      "<div class='ia-sheet-foot'><button type='button' class='ia-btn' id='iaRlReset2'>Reset</button><button type='button' class='ia-btn ia-primary' id='iaRlApply'>Show roles</button></div></div><div id='iaRlViews'></div>" +''')
rep('''    sec.innerHTML = "<div class='ia-head'><h3>Role explorer</h3>''','''    sec.innerHTML = "<div class='ia-head'><h3>Role explorer</h3>''')
rep('''      "<div class='ia-controls' id='iaRlForm'><label class='ia-f'>''','''      "<div id='iaRlBar'><button type='button' class='ia-chip ia-chip-main' id='iaRlOpen' aria-haspopup='dialog' aria-expanded='false' aria-controls='iaRlForm'>Filters<span class='ia-mb-n' id='iaRlN' hidden></span></button><div id='iaRlChips' role='group' aria-label='Active and quick filters'></div></div>" +
      "<div class='ia-controls' id='iaRlForm'><div class='ia-sheet-head'><b>Role filters</b><button type='button' class='icon-btn ia-burger' id='iaRlClose' aria-label='Close filters'>" + IA_X_SVG + "</button></div><label class='ia-f'>''')
rep('''    $("iaRlReset").onclick = function(){ sec.querySelectorAll("#iaRlForm [data-f]").forEach(function(i){ i.value = ""; }); ent.clear(); reload(); };''','''    var rlReset = function(){ sec.querySelectorAll("#iaRlForm [data-f]").forEach(function(i){ i.value = ""; }); ent.clear(); reload(); iaRlChips(); };
    $("iaRlReset").onclick = rlReset; $("iaRlReset2").onclick = rlReset;
    sec.querySelectorAll("#iaRlForm [data-f]").forEach(function(i){ i.addEventListener("input", iaRlChips); i.addEventListener("change", iaRlChips); });
    ent.querySelector("input").addEventListener("change", iaRlChips);
    $("iaRlOpen").onclick = function(){ iaLayer($("iaRlForm"), true, $("iaRlOpen")); };
    $("iaRlClose").onclick = function(){ iaLayer($("iaRlForm"), false); };
    $("iaRlApply").onclick = function(){ iaLayer($("iaRlForm"), false); IA.roleOffset = 0; loadRoles(); };
    iaRlChips();''')
open(p,"w",encoding="utf-8",newline="").write(s.replace(LF,CR+LF))
print("ok")

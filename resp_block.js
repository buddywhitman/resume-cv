// ---- Responsive workspace: collapsible cards, labelled tables, off-canvas menu, bottom sheets ----
// Generic on purpose: anything rendered as .ia-card / table.ia-table inside #intelScreen is picked
// up by a MutationObserver, so tabs (including ones another change adds) need no wiring.
var IA_X_SVG = "<svg viewBox='0 0 24 24' aria-hidden='true'><path d='M6 6l12 12M18 6L6 18'/></svg>";
var IA_CHEV_SVG = "<svg viewBox='0 0 20 20' aria-hidden='true'><path d='M5 7.5l5 5 5-5' fill='none' stroke='currentColor' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'/></svg>";
var IA_CC_KEY = "guaq.ia.cc";
function iaCcState(){ try { return JSON.parse(localStorage.getItem(IA_CC_KEY) || "{}") || {}; } catch (e) { return {}; } }
function iaCcKey(card){
  var sec = card.closest("section[data-itab]"), tab = sec ? sec.getAttribute("data-itab") : "x";
  var id = card.getAttribute("data-iacard");
  if (!id) { var inner = card.querySelector("[id]"); id = inner ? inner.id : ""; }
  if (!id) { var h = card.querySelector(".sec-h"); id = h ? h.textContent.toLowerCase().replace(/[0-9,.%]+/g, "").replace(/[^a-z]+/g, "-").slice(0, 40) : "card"; }
  return tab + "." + id;
}
function iaEnhanceCard(card){
  var head = null, kids = card.children, i, t = null;
  for (i = 0; i < kids.length; i++) { if (kids[i].classList.contains("ia-cardhead")) { head = kids[i]; break; } }
  if (!head) {
    for (i = 0; i < kids.length; i++) { if (kids[i].classList.contains("sec-h")) { t = kids[i]; break; } }
    if (!t) return;
    head = document.createElement("div"); head.className = "ia-cardhead";
    card.insertBefore(head, t); head.appendChild(t);
  }
  card.setAttribute("data-cc-done", "1"); card.classList.add("ia-cc");
  var title = head.querySelector(".sec-h"), btn = document.createElement("button");
  btn.type = "button"; btn.className = "ia-cc-btn"; btn.innerHTML = IA_CHEV_SVG;
  head.insertBefore(btn, head.firstChild);
  var key = iaCcKey(card);
  function set(open, save){
    card.setAttribute("data-cc", open ? "1" : "0"); btn.setAttribute("aria-expanded", String(open));
    btn.setAttribute("aria-label", (open ? "Collapse " : "Expand ") + (title ? title.textContent.trim().slice(0, 60) : "section"));
    if (save) { var st = iaCcState(); st[key] = open ? 1 : 0; try { localStorage.setItem(IA_CC_KEY, JSON.stringify(st)); } catch (e) {} }
  }
  var st0 = iaCcState();
  set(st0[key] === undefined ? card.getAttribute("data-cc-default") !== "closed" : st0[key] === 1, false);
  btn.onclick = function(e){ e.stopPropagation(); set(card.getAttribute("data-cc") !== "1", true); };
  head.addEventListener("click", function(e){
    if (e.target.closest("button,a,input,select,textarea,summary,label,details")) return;
    set(card.getAttribute("data-cc") !== "1", true);
  });
  card._ccSet = set;
}
function iaLabelTable(t){
  t.setAttribute("data-lbl", "1");
  var ths = t.querySelectorAll("thead th"); if (!ths.length) return;
  t.querySelectorAll("tbody tr").forEach(function(tr){
    var c = 0;
    Array.prototype.forEach.call(tr.children, function(td){
      var th = ths[c];
      if (th && !td.getAttribute("colspan")) td.setAttribute("data-label", th.textContent.replace(/[▲▼]/g, "").trim());
      c += Number(td.getAttribute("colspan") || 1);
    });
  });
}
function iaCcBar(sec){
  var cards = sec.querySelectorAll(".ia-cc");
  if (cards.length < 3 || sec.querySelector(".ia-ccbar")) return;
  var bar = document.createElement("div"); bar.className = "ia-ccbar";
  bar.innerHTML = "<button type='button' class='ia-btn' data-all='0'>Collapse all</button><button type='button' class='ia-btn' data-all='1'>Expand all</button>";
  bar.querySelectorAll("button").forEach(function(b){ b.onclick = function(){
    var open = b.getAttribute("data-all") === "1";
    sec.querySelectorAll(".ia-cc").forEach(function(c){ if (c._ccSet) c._ccSet(open, true); });
  }; });
  var head = sec.querySelector(".ia-head");
  if (head && head.parentNode === sec) sec.insertBefore(bar, head.nextSibling); else sec.insertBefore(bar, sec.firstChild);
}
var iaCcPending = false;
function iaEnhanceAll(){
  iaCcPending = false;
  var root = $("intelScreen"); if (!root) return;
  root.querySelectorAll(".ia-card:not([data-cc-done])").forEach(iaEnhanceCard);
  root.querySelectorAll("table.ia-table:not([data-lbl])").forEach(iaLabelTable);
  root.querySelectorAll("section[data-itab]").forEach(iaCcBar);
}
function iaCcInit(){
  var root = $("intelScreen"); if (!root || root._ccObs) return;
  root._ccObs = new MutationObserver(function(){ if (!iaCcPending) { iaCcPending = true; requestAnimationFrame(iaEnhanceAll); } });
  root._ccObs.observe(root, { childList: true, subtree: true });
  iaEnhanceAll();
}
function iaCurTab(tab){ var c = $("iaCurTab"); if (c) c.textContent = iaTabLabel(tab); var dn = $("iaDrawerNav"); if (dn) dn.querySelectorAll("[data-itab]").forEach(function(b){ b.setAttribute("aria-current", b.getAttribute("data-itab") === tab ? "true" : "false"); }); }
// The sticky header's height, so the sticky filter bar sits right under it.
function iaMeasure(){
  var h = document.querySelector("#view-org header.site-header"), v = $("view-org");
  if (h && v && window.innerWidth > 900) v.style.setProperty("--ia-hh", Math.round(h.getBoundingClientRect().height) + "px");
  else if (v) v.style.removeProperty("--ia-hh");
}
window.addEventListener("resize", iaDebounce(function(){ iaMeasure(); if (window.innerWidth > 900 && IA._layer) iaLayer(IA._layer.el, false); }, 150));
function iaFiltCount(){
  var n = 0, vis = iaTabFilters(IA.tab);
  vis.forEach(function(k){ n += (IA.f[k] || []).length; });
  var b = $("iaFiltBtn"), c = $("iaFiltN");
  if (b) b.hidden = !vis.length;
  if (c) { c.hidden = !n; c.textContent = n; }
  return n;
}
// One modal layer at a time: drawer or bottom sheet. Esc closes, Tab stays inside, focus returns.
IA._layer = null;
function iaLayerKey(e){
  var L = IA._layer; if (!L) return;
  if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); iaLayer(L.el, false); return; }
  if (e.key !== "Tab") return;
  var f = Array.prototype.filter.call(L.el.querySelectorAll("button,a[href],input,select,textarea,summary,[tabindex='0']"), function(x){ return !x.disabled && x.offsetParent !== null; });
  if (!f.length) return;
  var first = f[0], last = f[f.length - 1], out = !L.el.contains(document.activeElement);
  if (e.shiftKey && (document.activeElement === first || out)) { e.preventDefault(); last.focus(); }
  else if (!e.shiftKey && (document.activeElement === last || out)) { e.preventDefault(); first.focus(); }
}
function iaLayer(el, open, opener){
  var scrim = $("iaScrim");
  if (!el) return;
  if (open) {
    if (IA._layer) iaLayer(IA._layer.el, false);
    el.classList.add("ia-on");
    if (el.id !== "iaDrawer") { el.setAttribute("role", "dialog"); el.setAttribute("aria-modal", "true"); }
    if (scrim) scrim.classList.add("on");
    IA._layer = { el: el, opener: opener || null };
    document.body.style.overflow = "hidden";
    document.addEventListener("keydown", iaLayerKey, true);
    if (opener) opener.setAttribute("aria-expanded", "true");
    var f = el.querySelector("[aria-current='true']") || el.querySelector("button,input,select,summary");
    if (f) setTimeout(function(){ try { f.focus(); } catch (e) {} }, 30);
  } else {
    var L = IA._layer; if (!L || L.el !== el) return;
    el.classList.remove("ia-on");
    if (el.id !== "iaDrawer") { el.setAttribute("role", "group"); el.removeAttribute("aria-modal"); }
    if (scrim) scrim.classList.remove("on");
    IA._layer = null; document.body.style.overflow = "";
    document.removeEventListener("keydown", iaLayerKey, true);
    if (L.opener) { L.opener.setAttribute("aria-expanded", "false"); try { L.opener.focus(); } catch (e) {} }
  }
}
(function(){
  function wire(){
    var b = $("iaBurger"), d = $("iaDrawer"), sc = $("iaScrim"), fb = $("iaFiltBtn");
    if (!b || b._w) return; b._w = 1;
    b.onclick = function(){ iaLayer(d, !d.classList.contains("ia-on"), b); };
    $("iaDrClose").onclick = function(){ iaLayer(d, false); };
    d.addEventListener("click", function(e){ if (e.target.closest("[data-itab]")) iaLayer(d, false); });
    sc.onclick = function(){ if (IA._layer) iaLayer(IA._layer.el, false); };
    fb.onclick = function(){ iaLayer($("iaFilters"), true, fb); };
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", wire); else wire();
})();
// Role explorer on a phone: active filters as removable chips plus quick chips in one scrolling row.
function iaRlChips(){
  var box = $("iaRlChips"); if (!box) return;
  var h = "", n = 0, quick = ["location_scope", "role_type", "work_mode", "tech"];
  IA_ROLE_FILTERS.forEach(function(f){
    var el = document.querySelector("#iaRlForm [data-f='" + f[0] + "']"); if (!el) return;
    var v = (el.value || "").trim();
    if (v) { n++; var lab = el.tagName === "SELECT" && el.selectedOptions[0] ? el.selectedOptions[0].text : v; h += "<button type='button' class='ia-chip on' data-clear='" + esc(f[0]) + "' aria-label='Remove filter " + esc(f[1]) + ": " + esc(lab) + "'>" + esc(f[1]) + ": " + esc(lab) + " &times;</button>"; }
    else if (quick.indexOf(f[0]) >= 0) h += "<button type='button' class='ia-chip' data-open='" + esc(f[0]) + "'>" + esc(f[1]) + "</button>";
  });
  var ent = IA.rlEnt ? IA.rlEnt.value() : "";
  if (ent) { n++; h = "<button type='button' class='ia-chip on' data-clear='__ent' aria-label='Remove employer filter'>" + esc(ent) + " &times;</button>" + h; }
  box.innerHTML = h;
  var c = $("iaRlN"); if (c) { c.hidden = !n; c.textContent = n; }
  box.querySelectorAll("[data-clear]").forEach(function(b){ b.onclick = function(){
    var k = b.getAttribute("data-clear");
    if (k === "__ent") { if (IA.rlEnt) IA.rlEnt.clear(); }
    else { var el = document.querySelector("#iaRlForm [data-f='" + k + "']"); if (el) { el.value = ""; el.dispatchEvent(new Event("input", { bubbles: true })); } }
    IA.roleOffset = 0; loadRoles(); iaRlChips();
  }; });
  box.querySelectorAll("[data-open]").forEach(function(b){ b.onclick = function(){
    iaLayer($("iaRlForm"), true, $("iaRlOpen"));
    var el = document.querySelector("#iaRlForm [data-f='" + b.getAttribute("data-open") + "']"); if (el) setTimeout(function(){ el.focus(); }, 60);
  }; });
}

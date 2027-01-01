/* The interactive job map: an OpenStreetMap basemap (OpenFreeMap vector tiles, drawn by MapLibre GL) with
   place names at every level, and our pins on top - /api/map/pins (one per city, cached at the edge) and
   /api/map/place (one city's employers, fetched only when zoomed in). Pins cluster recursively into count
   bubbles that split into their parts as you zoom (MapLibre's built-in supercluster). Used by the public
   /map pages and by the app's Map view.
   JobMap.mount(el, {focus:{lat,lng,z}, geolocate, auth:{state,signIn,upgrade,save,saved}, cta}) */
(function(){
"use strict";
var CSS = ".jm{position:relative;width:100%;height:100%;min-height:380px;overflow:hidden;background:var(--jm-bg,#f4f1ea);border:2px solid var(--jm-line,#14110F);touch-action:none;user-select:none;-webkit-user-select:none;font:13px/1.35 system-ui,sans-serif;color:var(--jm-ink,#14110F)}" +
".jm .jm-gl{position:absolute;inset:0}" +
".jm-p{position:absolute;transform:translate(-50%,-50%);pointer-events:auto;cursor:pointer;display:flex;align-items:center;gap:0;background:var(--jm-pin,#c8ff2e);color:#14110F;border:2px solid #14110F;border-radius:999px;padding:2px 8px 2px 2px;font-weight:700;box-shadow:2px 2px 0 #14110F;white-space:nowrap;min-height:28px}" +
".jm-p.c{padding:0;justify-content:center;min-width:34px;height:34px;border-radius:50%;background:#14110F;color:#fff;border-color:#fff;box-shadow:0 0 0 2px #14110F}" +
".jm-p.co{padding:2px}.jm-p .lg{width:24px;height:24px;border-radius:50%;background:#fff;object-fit:contain;flex:none;margin-right:6px;display:grid;place-items:center;font-size:11px;border:1px solid #14110F33}" +
".jm-p.co .lg{margin:0}.jm-p .nm{font-weight:600;max-width:130px;overflow:hidden;text-overflow:ellipsis;margin-right:6px}.jm-p:hover{z-index:5;transform:translate(-50%,-50%) scale(1.06)}" +
".jm-side{position:absolute;left:0;top:0;bottom:0;width:min(300px,86%);background:var(--jm-surface,#fff);border-right:2px solid #14110F;z-index:8;display:flex;flex-direction:column;transition:transform .18s;font:13px/1.4 system-ui,sans-serif;color:var(--jm-ink,#14110F)}" +
".jm-side.off{transform:translateX(-102%)}.jm-sh{display:flex;align-items:center;gap:8px;padding:12px 14px;border-bottom:2px solid #14110F}.jm-sh b{flex:1;font-size:15px}" +
".jm-sh button,.jm-sidetab{border:2px solid #14110F;background:#fff;color:#14110F;font:700 12px system-ui;cursor:pointer;padding:4px 9px}" +
".jm-sb{padding:12px 14px;overflow:auto;flex:1}.jm-sb h4{margin:14px 0 6px;font-size:12px;text-transform:uppercase;letter-spacing:.06em;color:var(--jm-muted,#5b554f)}.jm-sb h4:first-child{margin-top:0}.jm-sb [data-more]{margin-top:14px}" +
".jm-sb .r{display:flex;flex-wrap:wrap;gap:6px}.jm-sb .r button,.jm-sb .near{border:1.5px solid #14110F;background:#fff;color:#14110F;font:600 12.5px system-ui;padding:6px 10px;cursor:pointer}" +
".jm-sb .r button[aria-pressed=true]{background:#14110F;color:#fff}.jm-sb .near{width:100%;text-align:left;font-weight:700}.jm-sb p{margin:12px 0 0;font-size:12px;color:var(--jm-muted,#5b554f);line-height:1.45}" +
".jm-sidetab{position:absolute;left:10px;top:10px;z-index:6;box-shadow:2px 2px 0 #14110F;padding:8px 12px;font-size:13px}.jm-sidetab[hidden]{display:none}" +
".jm.pan .maplibregl-ctrl-bottom-right{right:min(400px,100%)}" +
".jm-panel{position:absolute;right:0;top:0;bottom:0;width:min(400px,100%);background:var(--jm-surface,#fff);border-left:2px solid #14110F;display:flex;flex-direction:column;z-index:8;transform:translateX(102%);transition:transform .18s}" +
".jm-panel.on{transform:none}.jm-ph{display:flex;gap:10px;align-items:center;padding:12px 14px;border-bottom:2px solid #14110F}.jm-ph b{flex:1;font-size:15px}.jm-ph button{border:2px solid var(--jm-ink,#14110F);background:transparent;color:var(--jm-ink,#14110F);padding:4px 9px;font-weight:700;cursor:pointer}" +
".jm-pl{flex:1;overflow:auto;overscroll-behavior:contain;container-type:inline-size}" +
".jm-import{display:block;margin:10px 0 2px;color:inherit;font-weight:700;text-decoration:underline;text-underline-offset:3px}" +
".jm-it.shared{box-shadow:inset 4px 0 0 #c8ff2e}.jm-it .ic.ok{background:#c8ff2e;color:#14110F}" +
".jm-it{display:grid;grid-template-columns:34px minmax(0,1fr);grid-template-areas:'lg t' 'lg s' 'lg s2' 'a a';gap:3px 10px;padding:11px 14px;border-bottom:1px solid #14110F22;align-items:start}" +
".jm-it .lg{grid-area:lg;width:34px;height:34px;border-radius:6px;object-fit:contain;background:#fff;display:grid;place-items:center;border:1px solid #14110F22}" +
".jm-it .t{grid-area:t;font-weight:700;overflow-wrap:anywhere}.jm-it .s{grid-area:s;color:#6b665d;font-size:12px;overflow-wrap:anywhere}.jm-it .s2{grid-area:s2}" +
".jm-it .a{grid-area:a;display:flex;flex-wrap:wrap;gap:6px;margin-top:6px}.jm-it a,.jm-it button{border:2px solid #14110F;background:#c8ff2e;color:#14110F;padding:5px 10px;font-weight:700;text-decoration:none;cursor:pointer;font-size:12.5px;min-height:32px;display:inline-flex;align-items:center;gap:5px}" +
".jm-it .ic{padding:5px 8px;background:#fff}.jm-it .ic svg{display:block}" +
".jm-sk{display:grid;grid-template-columns:34px 1fr;gap:6px 10px;padding:12px 14px;border-bottom:1px solid #14110F22}.jm-sk i{display:block;background:linear-gradient(90deg,#14110F14 25%,#14110F26 50%,#14110F14 75%);background-size:200% 100%;animation:jmsk 1.1s linear infinite;border-radius:4px;height:12px}" +
".jm-sk i:first-child{grid-row:span 3;width:34px;height:34px;border-radius:6px}.jm-sk i:nth-child(2){width:70%;height:14px}.jm-sk i:nth-child(3){width:50%}.jm-sk i:nth-child(4){width:35%}@keyframes jmsk{to{background-position:-200% 0}}" +
"@media (prefers-reduced-motion:reduce){.jm-sk i{animation:none}}" +
".jm-prog{padding:6px 14px 8px;font-size:12.5px;font-weight:700}.jm-prog[hidden]{display:none}.jm-prog i{display:block;height:4px;margin-bottom:5px;border-radius:2px;background:linear-gradient(90deg,#14110F1f 0 30%,var(--jm-ink,#14110F) 50%,#14110F1f 70% 100%);background-size:300% 100%;animation:jmsk 1s linear infinite}" +
".jm-it button{background:#fff}.jm-cta{padding:18px 14px;text-align:center}.jm-cta b{display:block;font-size:15px;margin-bottom:6px}.jm-cta a,.jm-cta button{display:inline-block;margin-top:10px;border:2px solid #14110F;background:#c8ff2e;color:#14110F;padding:8px 14px;font-weight:700;text-decoration:none;cursor:pointer}" +
".jm-lock{position:relative;min-height:320px}.jm-blur{filter:blur(6px);opacity:.55;pointer-events:none;user-select:none}.jm-lock .jm-cta{position:absolute;left:12px;right:12px;top:24px;background:var(--jm-surface,#fff);border:2px solid #14110F;box-shadow:4px 4px 0 #14110F}" +
".jm-note{position:absolute;left:10px;bottom:8px;font-size:11px;background:#fffd;padding:2px 6px;z-index:4}" +
".jm-note.near{right:10px;bottom:34px;font-size:13px;padding:8px 10px;color:#14110F;background:#fff;border:1.5px solid #14110F}" +
".jm-p .bd{margin-left:4px;font-size:11px;background:#14110F;color:#fff;border-radius:9px;padding:0 5px}" +
".jm-lock{margin-top:16px;display:grid;gap:6px;justify-items:start}.jm-blur{filter:blur(2.5px);opacity:.65;pointer-events:none;user-select:none}.jm-blur span{display:inline-block;border:2px solid #14110F;padding:4px 10px;margin:0 6px 6px 0}" +
".jm-lock a{border:2px solid #14110F;background:#c8ff2e;color:#14110F;padding:9px 14px;font-weight:800;text-decoration:none;box-shadow:3px 3px 0 #14110F;align-self:start}.jm-lock small{color:var(--jm-muted,#5b554f);font-size:12px}" +
".jm-dock{position:absolute;left:50%;bottom:40px;z-index:7;transform:translate(-50%,0);transition:transform .45s cubic-bezier(.2,.9,.25,1.15),opacity .3s ease}" +
".jm-dock.off{transform:translate(-50%,160%);opacity:0;pointer-events:none}" +
".jm-dock a,.jm-dock button{display:inline-block;border:2px solid #14110F;background:#c8ff2e;color:#14110F;padding:10px 18px;font-weight:800;font-size:14px;text-decoration:none;cursor:pointer;box-shadow:3px 3px 0 #14110F;white-space:nowrap}" +
".jm-dock.sheet{left:0;right:0;bottom:0;transform:none;background:#fff;border-top:2px solid #14110F;padding:14px 16px;display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;box-shadow:0 -8px 24px rgba(0,0,0,.18)}" +
".jm-dock.sheet.off{transform:translateY(110%)}.jm-dock.sheet b{font-size:15px}.jm-dock.sheet span{font-size:13px;color:#4a463f}" +
"@media (prefers-reduced-motion:reduce){.jm-dock{transition:none}}" +
"@media (max-width:700px){.jm-panel{top:auto;height:62%;width:100%;border-left:0;border-top:2px solid #14110F;transform:translateY(102%)}}";
// The public map on a phone (opts.float): laid out the way a phone map app is. The map is the whole
// screen; everything over it floats with a margin, and nothing is a full-width bar.
var GM_CSS = "body:has(.mh-stage .jm.gm){margin:0;padding:0!important}body:has(.mh-stage .jm.gm) header{display:none!important}" +
"body:has(.mh-stage .jm.gm) .hub-doc{padding:0 16px 48px!important}" +
// In the app the header and the view switch give way to the same floating controls; the menu
// they held opens from the round button in the search pill.
"body.map-view:has(.jm.gm){--map-head:66px}body.map-view:has(.jm.gm) #view-app header.site-header{visibility:hidden}" +
"body.map-view:has(.jm.gm) #view-app .tabs.open{visibility:visible;z-index:60;left:10px!important;right:10px!important;width:auto!important;bottom:auto!important;height:auto!important;min-height:0!important;max-height:calc(100dvh - 90px);overflow:auto;border-radius:20px;box-shadow:0 4px 16px rgba(0,0,0,.3)}body.map-view:has(.jm.gm) #s-feed .list-head.list-head{display:none!important}" +
"body.map-view:has(.jm.gm) .feed-map{z-index:40}" +
".jm.gm{border:0;font-family:Roboto,system-ui,sans-serif;--g-bg:#fff;--g-ink:#202124;--g-sub:#5f6368;--g-line:#e8eaed;--g-sh:0 1px 3px rgba(0,0,0,.3),0 4px 8px rgba(0,0,0,.15)}" +
"html[data-theme=dark] .jm.gm{--g-bg:#202124;--g-ink:#e8eaed;--g-sub:#9aa0a6;--g-line:#3c4043}" +
".jm.gm .jm-side,.jm.gm .jm-sidetab,.jm.gm .jm-dock,.jm.gm .maplibregl-ctrl-zoom-in,.jm.gm .maplibregl-ctrl-zoom-out,.jm.gm .maplibregl-ctrl-group{display:none!important}" +
".gm-bar{position:absolute;left:12px;right:12px;top:calc(10px + env(safe-area-inset-top));z-index:7;display:flex;align-items:center;gap:8px;height:48px;padding:0 6px;background:var(--g-bg);color:var(--g-ink);border-radius:24px;box-shadow:var(--g-sh)}" +
".gm-home{flex:none;width:36px;height:36px;border-radius:50%;display:grid;place-items:center;background:#c8ff2e;color:#14110F;font:800 19px Georgia,serif;text-decoration:none}" +
".gm-bar input{flex:1;min-width:0;border:0;outline:0;background:transparent;color:var(--g-ink);font:400 16px Roboto,system-ui,sans-serif}.gm-bar input::placeholder{color:var(--g-sub)}" +
".gm-in{border:0;cursor:pointer;flex:none;height:36px;display:grid;place-items:center;padding:0 14px;border-radius:18px;background:var(--g-ink);color:var(--g-bg);font-weight:600;font-size:13px;text-decoration:none}" +
".gm-sug{position:absolute;left:12px;right:12px;top:calc(64px + env(safe-area-inset-top));z-index:9;margin:0;padding:6px 0;list-style:none;background:var(--g-bg);color:var(--g-ink);border-radius:16px;box-shadow:var(--g-sh);max-height:50%;overflow:auto}.gm-sug[hidden]{display:none}" +
".gm-sug{box-sizing:border-box}.gm-sug li{margin:0!important;padding:0!important;border:0!important;list-style:none}" +
".gm-sug button{box-sizing:border-box;margin:0;display:flex;justify-content:space-between;gap:12px;width:100%;border:0;background:transparent;color:inherit;text-align:left;font:400 15px Roboto,system-ui,sans-serif;padding:12px 18px;cursor:pointer}.gm-sug small{color:var(--g-sub);white-space:nowrap}" +
".gm-chips{position:absolute;left:0;right:0;top:calc(66px + env(safe-area-inset-top));z-index:6;display:flex;gap:8px;overflow-x:auto;padding:2px 12px 8px;scrollbar-width:none;touch-action:pan-x}.gm-chips::-webkit-scrollbar{display:none}" +
".gm-chips button{flex:none;height:34px;padding:0 14px;border:0;border-radius:17px;background:var(--g-bg);color:var(--g-ink);box-shadow:0 1px 3px rgba(0,0,0,.3);font:500 13.5px Roboto,system-ui,sans-serif;cursor:pointer}.gm-chips button[aria-pressed=true]{background:#14110F;color:#c8ff2e}" +
".gm-sheet{position:absolute;left:8px;right:8px;bottom:8px;max-height:68%;z-index:10;display:flex;flex-direction:column;background:var(--g-bg);color:var(--g-ink);border-radius:20px;box-shadow:var(--g-sh);overflow:hidden}.gm-sheet[hidden]{display:none}" +
".gm-scroll{overflow:auto;padding:14px 16px;touch-action:pan-y;overscroll-behavior:contain}.gm-scroll h4{margin:14px 0 8px;font:700 14px Roboto,system-ui,sans-serif}.gm-scroll h4:first-child{margin-top:0}.gm-scroll p{margin:0 0 12px;color:var(--g-sub)}.gm-scroll .r{display:flex;flex-wrap:wrap;gap:8px}" +
".gm-sheet .r button,.gm-foot button{margin:0;border:1px solid var(--g-line);border-radius:18px;background:var(--g-bg);color:var(--g-ink);font:500 13.5px Roboto,system-ui,sans-serif;padding:8px 14px;cursor:pointer}.gm-sheet .r button[aria-pressed=true]{background:#c8ff2e;border-color:#c8ff2e;color:#14110F}" +
".gm-foot{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:10px 12px;border-top:1px solid var(--g-line)}" +
".gm-fabs{position:absolute;right:12px;bottom:calc(28px + env(safe-area-inset-bottom));z-index:6;display:flex;flex-direction:column;align-items:flex-end;gap:12px}" +
".gm-me{width:48px;height:48px;border:0;border-radius:16px;background:var(--g-bg);color:var(--g-ink);box-shadow:var(--g-sh);display:grid;place-items:center;cursor:pointer}" +
".gm-go{display:flex;align-items:center;height:52px;padding:0 20px;border-radius:18px;background:#c8ff2e;color:#14110F;box-shadow:var(--g-sh);font-weight:700;font-size:14.5px;text-decoration:none}" +
"body:has(#guaq-consent) .jm.gm .gm-fabs{bottom:120px}" +
"body:has(.jm.gm) #guaq-consent{left:10px!important;right:10px!important;bottom:10px!important;border:0!important;border-radius:18px!important;box-shadow:0 2px 12px rgba(0,0,0,.3)!important}" +
"body .jm.gm .jm-panel,body.map-view .jm.gm .jm-panel{top:auto;height:62%;left:8px;right:8px;width:auto;bottom:8px;border:0;border-radius:20px;box-shadow:var(--g-sh);overflow:hidden;transform:translateY(110%)}body .jm.gm .jm-panel.on,body.map-view .jm.gm .jm-panel.on{transform:none;z-index:9}" +
".jm.gm .jm-note{left:12px;right:auto;border-radius:8px}.jm.gm .jm-note.near{left:12px;right:72px;bottom:96px;border:0;border-radius:12px;box-shadow:var(--g-sh)}" +
".jm.gm .jm-ph{border-bottom:1px solid var(--g-line)}.jm.gm .jm-ph button{width:36px;height:36px;padding:0;border:0;border-radius:50%;background:var(--g-line);font-size:20px}" +
".jm.gm .jm-it{border-bottom-color:var(--g-line)}.jm.gm .jm-it a,.jm.gm .jm-it button{border:1px solid var(--g-line);border-radius:18px;padding:5px 16px}.jm.gm .jm-it a{border-color:#c8ff2e}.jm.gm .jm-it .ic{padding:5px 12px}" +
".jm.gm .jm-p{box-shadow:0 1px 4px rgba(0,0,0,.35);border-width:1.5px}.jm.gm .jm-p.c{box-shadow:0 1px 4px rgba(0,0,0,.35)}";
function addCss(){ if (document.getElementById("jm-css")) return; var s = document.createElement("style"); s.id = "jm-css"; s.textContent = CSS; document.head.appendChild(s); }
function esc(s){ return String(s == null ? "" : s).replace(/[&<>"']/g, function(c){ return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]; }); }
function logo(co, dom, cls){
  if (!dom) return '<span class="' + (cls || "lg") + '">' + esc((co || "?").charAt(0)) + '</span>';
  return '<img class="' + (cls || "lg") + '" alt="" loading="lazy" src="https://logos.hunter.io/' + esc(dom) + '" data-i="' + esc((co || "?").charAt(0)) + '">';
}
document.addEventListener("error", function(e){
  var i = e.target; if (i && i.tagName === "IMG" && i.dataset && i.dataset.i && i.closest && i.closest(".jm")) {
    var s = document.createElement("span"); s.className = i.className; s.textContent = i.dataset.i; i.replaceWith(s); }
}, true);
function ago(m){ if (m == null) return ""; if (m < 60) return m + "m"; if (m < 1440) return Math.round(m / 60) + "h"; return Math.round(m / 1440) + "d"; }


var ML_VER = "4.7.1", ML_BASE = "https://cdnjs.cloudflare.com/ajax/libs/maplibre-gl/" + ML_VER + "/maplibre-gl", STYLE = "https://tiles.openfreemap.org/styles/liberty";
var mlLoading = null;
function loadMapLibre(){
  if (window.maplibregl) return Promise.resolve();
  if (mlLoading) return mlLoading;
  return mlLoading = new Promise(function(res, rej){
    var l = document.createElement("link"); l.rel = "stylesheet"; l.href = ML_BASE + ".css"; document.head.appendChild(l);
    var s = document.createElement("script"); s.src = ML_BASE + ".js"; s.onload = res; s.onerror = rej; document.head.appendChild(s);
  });
}
function fmt(n){ return n >= 10000 ? Math.round(n / 1000) + "k" : n >= 1000 ? (n / 1000).toFixed(1).replace(/\.0$/, "") + "k" : String(n); }

function mount(host, opts){
  opts = opts || {}; addCss();
  // Funnel events for the host's analytics: view, pin, filter, apply, upgrade, sign-in. A host
  // that does not pass `track` loses nothing; the campaign and creator ride on the host's
  // super properties, never on anything here.
  function ev(name, props){ try { if (opts.track) opts.track(name, props || {}); } catch (x) {} }
  ev("map_view", { surface: "map" });
  var auth = opts.auth || { state: "anon" }, T = opts.tl || function(x){ return x; };
  // The third answer to "What can I apply for?": a résumé or LinkedIn export, read at the first step after sign-up.
  function importLink(){ return '<a class="jm-import" data-from="import" href="' + esc(opts.signinHref || "/feed?view=map") + '">' + esc(T("Import your résumé or LinkedIn export")) + '</a>'; }
  host.innerHTML = '<div class="jm"><div class="jm-gl"></div>' +
    '<button class="jm-sidetab" data-side-toggle aria-expanded="false" hidden>\u2630 ' + esc(T("Filters")) + '</button>' +
    '<aside class="jm-side" aria-label="' + esc(T("Map filters")) + '"><div class="jm-sh"><b>' + esc(T("Explore")) + '</b><button data-side-toggle aria-label="' + esc(T("Hide the filters panel")) + '" title="' + esc(T("Hide the filters panel")) + '">\u2039</button></div>' +
    '<div class="jm-sb"><h4>' + esc(T("Where")) + '</h4><button class="near" data-near>\u25ce ' + esc(T("Near me")) + '</button>' +
    '<h4>' + esc(T("What can I apply for?")) + '</h4><div class="r" data-g="w"></div><h4>' + esc(T("How experienced are you?")) + '</h4><div class="r" data-g="l"></div><p data-segn></p>' +
    (auth.state === "anon" ? importLink() : '<div data-more></div>') +
    // Signed out: the filters an account adds, shown locked with the one way to unlock them.
    (auth.state === "anon" ? '<div class="jm-lock"><div class="jm-blur" aria-hidden="true"><h4>' + esc(T("More filters")) + '</h4><div class="r">' +
      ["Field", "Your skills", "Visa sponsorship", "Posted this week"].map(function(l){ return '<span>' + esc(T(l)) + '</span>'; }).join("") +
      '</div></div><a href="' + esc(opts.signinHref || "/feed?view=map") + '">' + esc(T("See jobs for you")) + ' \u2192</a><small>' +
      esc(T("Free account. Filter by field, skills, visa and date.")) + '</small></div>' : '') +
    '</div></aside>' +
    '<div class="jm-panel" role="dialog" aria-label="' + esc(T("Roles here")) + '"><div class="jm-ph"><b></b><button data-x aria-label="' + esc(T("Close")) + '">×</button></div><div class="jm-prog" role="status" hidden><i></i><span></span></div><div class="jm-pl"></div></div><div class="jm-dock off"></div></div>';
  var root = host.firstChild, panel = root.querySelector(".jm-panel"), plist = panel.querySelector(".jm-pl"), ptitle = panel.querySelector("b");
  var floating = !!(opts.float && window.matchMedia && matchMedia("(max-width:900px)").matches);
  function floatUi(){
    if (!document.getElementById("jm-gm-css")) { var st = document.createElement("style"); st.id = "jm-gm-css"; st.textContent = GM_CSS; document.head.appendChild(st); }
    root.classList.add("gm");
    var go = esc(opts.signinHref || "/feed?view=map");
    root.insertAdjacentHTML("beforeend",
      '<div class="gm-bar" role="search"><a class="gm-home" href="/" aria-label="Employed home">E</a>' +
      '<input type="search" enterkeyhint="search" autocomplete="off" placeholder="' + esc(T("Search a city")) + '" aria-label="' + esc(T("Search a city")) + '">' +
      (auth.state === "anon" || !opts.onList ? '<a class="gm-in" href="' + go + '">' + esc(T("Sign in")) + '</a>'
        : '<button type="button" class="gm-in" data-list>' + esc(T("List")) + '</button>') + '</div>' +
      '<ul class="gm-sug" hidden></ul><div class="gm-chips" data-chips></div>' +
      '<div class="gm-sheet" role="dialog" aria-label="' + esc(T("Filters")) + '" hidden></div>' +
      '<div class="gm-fabs"><button type="button" class="gm-me" data-me aria-label="' + esc(T("Near me")) + '"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="7"/><circle cx="12" cy="12" r="2.5" fill="currentColor"/><path d="M12 1v4M12 19v4M1 12h4M19 12h4"/></svg></button>' +
      (auth.state === "anon" ? '<a class="gm-go" href="' + go + '">' + esc(T("See jobs for you")) + ' \u2192</a>' : '') + '</div>');
    var list = root.querySelector("[data-list]"); if (list) list.onclick = function(){ opts.onList(); };
    if (opts.onMenu) root.querySelector(".gm-home").addEventListener("click", function(e){ e.preventDefault(); e.stopPropagation(); setTimeout(opts.onMenu, 0); });
    var input = root.querySelector(".gm-bar input"), sug = root.querySelector(".gm-sug");
    function matches(){
      var q = input.value.trim().toLowerCase(); if (q.length < 2) return [];
      return cities.filter(function(c){ return String(c.name || "").toLowerCase().indexOf(q) === 0; })
        .sort(function(a, b){ return b.n - a.n; }).slice(0, 6);
    }
    function pick(c){ input.value = c.name; sug.hidden = true; input.blur(); touched = true; if (map) map.flyTo({ center: [c.lng, c.lat], zoom: 10 }); }
    input.addEventListener("input", function(){
      var found = matches(); sug.hidden = !found.length;
      sug.innerHTML = found.map(function(c, i){ return '<li><button type="button" data-i="' + i + '"><span>' + esc(c.name) + '</span><small>' + fmt(c.n) + ' ' + esc(T("roles")) + '</small></button></li>'; }).join("");
      sug.onclick = function(e){ var b = e.target.closest("[data-i]"); if (b) pick(found[+b.getAttribute("data-i")]); };
    });
    input.addEventListener("keydown", function(e){ if (e.key === "Enter") { var f = matches()[0]; if (f) pick(f); } });
    root.querySelector("[data-me]").addEventListener("click", function(){ touched = true; locate(true); });
    root.querySelector("[data-chips]").addEventListener("click", function(e){
      if (e.target.closest("[data-sheet]")) { sheetOpen = !sheetOpen; sheetDraw(); return; }
      var b = e.target.closest("[data-c]"); if (!b) return;
      var p = b.getAttribute("data-c").split(":"), v = +p[1]; seg[p[0]] = seg[p[0]] === v ? -1 : v; segApply(); chipsDraw();
    });
    var sheet = root.querySelector(".gm-sheet");
    sheet.addEventListener("click", function(e){
      var b = e.target.closest("button"); if (!b) return;
      if (b.hasAttribute("data-done")) { sheetOpen = false; return sheetDraw(); }
      if (b.hasAttribute("data-clear")) { picked = {}; seg.w = seg.l = -1; }
      else { var f = b.getAttribute("data-f").split(":"); toggle(f[0], f[1]); }
      segApply(); chipsDraw();
    });
    chipsDraw();
  }
  var sheetOpen = false;
  function sheetDraw(){
    var sheet = root.querySelector(".gm-sheet"); if (!sheet) return;
    sheet.hidden = !sheetOpen; if (!sheetOpen) return;
    var at = sheet.querySelector(".gm-scroll"), top = at ? at.scrollTop : 0;
    sheet.innerHTML = '<div class="gm-scroll">' + (auth.state === "anon"
      ? '<h4>' + esc(T("More filters")) + '</h4><p>' + esc(T("Free account. Filter by field, skills, visa and date.")) + '</p>' + importLink() + '<a class="gm-go" href="' + esc(opts.signinHref || "/feed?view=map") + '">' + esc(T("Sign in")) + '</a>'
      : moreHtml()) + '</div><div class="gm-foot"><button type="button" data-clear>' + esc(T("Clear")) + '</button><b>' + matchTotal().toLocaleString() + ' ' + esc(T("roles")) + '</b><button type="button" data-done>' + esc(T("Done")) + '</button></div>';
    sheet.querySelector(".gm-scroll").scrollTop = top;
  }
  function chipsDraw(){
    var row = root.querySelector("[data-chips]"); if (!row) return;
    var n = Object.keys(picked).length;
    row.innerHTML = '<button type="button" data-sheet aria-pressed="' + (n > 0) + '">\u2630 ' + esc(T("Filters")) + (n ? " \u00b7 " + n : "") + '</button>' + [["l", LEVELS], ["w", WORKS]].map(function(g){ return g[1].map(function(lbl, i){
      return '<button type="button" data-c="' + g[0] + ':' + i + '" aria-pressed="' + (seg[g[0]] === i) + '">' + esc(T(lbl)) + '</button>'; }).join(""); }).join("");
  }
  // The prompt along the bottom of the map. Paid: never. Signed out: one button, always.
  // Free: nothing here; once their ten map roles are used the roles panel blurs and asks to upgrade.
  var dock = root.querySelector(".jm-dock");
  function showDock(kind){
    if (auth.state === "paid") return;
    if (kind === "signin") dock.innerHTML = '<a href="' + esc(opts.signinHref || "/feed?view=map") + '">' + esc(T("See jobs for you")) + ' \u2192</a>';
    else return;
    requestAnimationFrame(function(){ requestAnimationFrame(function(){ dock.classList.remove("off"); }); });
  }
  function noteLeft(){}   // the upgrade prompt lives in the roles panel, never over the map
  if (auth.state === "anon") showDock("signin");
  var panelSeq = 0, cities = [], places = {}, placeSets = { "": places }, loadingPlace = {}, markers = {}, map = null, ready = false, focus = opts.focus;
  var api = { flyTo: function(lat, lng, z){ if (map) map.flyTo({ center: [lng, lat], zoom: z }); },
    // Fly to the busiest pin with this city name (a search suggestion picked while the map is showing).
    flyToName: function(name){
      var want = String(name || "").trim().toLowerCase(), best = null;
      for (var i = 0; i < cities.length; i++) { var c = cities[i];
        if (String(c.name || "").toLowerCase() === want && (!best || c.n > best.n)) best = c; }
      if (!best || !map) return false;
      map.flyTo({ center: [best.lng, best.lat], zoom: 10 }); return true;
    }, destroy: function(){ if (map) map.remove(); host.innerHTML = ""; } };

  // The pins (and, when nothing sets the start, the IP position) are fetched now, in parallel with the
  // map library and the style, instead of after the map has loaded: the three used to run one after another.
  var pinsP = cachedJSON("/api/map/pins", 15 * 60e3).catch(function(){ return null; });
  loadMapLibre().then(init).catch(failed);
  function failed(){
    // No WebGL or the map library was blocked: say so plainly and offer the list instead.
    root.querySelector(".jm-gl").innerHTML = '<div style="position:absolute;inset:0;display:grid;place-items:center;text-align:center;padding:24px">' +
      '<div style="background:var(--jm-surface,#fff);color:var(--jm-ink,#14110F);border:2px solid var(--jm-line,#14110F);padding:16px 18px;max-width:340px"><b style="display:block;font-size:15px;margin-bottom:6px">' + esc(T("The street map could not load in this browser.")) + '</b>' +
      '<a href="' + esc(opts.listHref || "/jobs") + '" style="font-weight:700;color:inherit">' + esc(T("See the roles as a list")) + ' \u2192</a></div></div>';
  }

  // On its own page the map fills the window, so a plain scroll belongs to the page: it is how people reach what is
  // below. Pinch, ctrl/cmd + scroll, double click and the buttons zoom. In the app the map keeps the wheel.
  if (opts.page) root.addEventListener("wheel", function(e){ if (!e.ctrlKey && !e.metaKey) e.stopPropagation(); }, { capture: true, passive: true });

  function init(){
    if (typeof maplibregl.supported === "function" && !maplibregl.supported()) { failed(); return; }
    try {
      map = new maplibregl.Map({ container: root.querySelector(".jm-gl"), style: STYLE,
        center: focus ? [focus.lng, focus.lat] : [10, 25], zoom: focus ? focus.z : 1.6, minZoom: 1, maxZoom: 18,
        attributionControl: { compact: true }, dragRotate: false, pitchWithRotate: false });
    } catch (x) { map = null; failed(); return; }
    map.touchZoomRotate.disableRotation();
    if (window.ResizeObserver) new ResizeObserver(function(){ map.resize(); }).observe(root);
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "bottom-right");
    map.on("load", function(){
      ready = true;
      // The compact attribution opens expanded until the first drag; on a phone it covers the
      // bottom of the map and the sign-in button. Start it folded (the (i) still opens it).
      root.querySelectorAll(".maplibregl-ctrl-attrib").forEach(function(a){ a.classList.remove("maplibregl-compact-show"); a.removeAttribute("open"); });
      map.addSource("cities", { type: "geojson", data: fc([]), cluster: true, clusterRadius: 52, clusterMaxZoom: 9,
        clusterProperties: { sum: ["+", ["get", "n"]] } });
      // "w" is a pin's share of its roles: a company with three offices in a city shows all of its
      // roles at each office, so a cluster adds the shares, not the counts, and a role counts once.
      map.addSource("cos", { type: "geojson", data: fc([]), cluster: true, clusterRadius: 44, clusterMaxZoom: 17,
        clusterProperties: { sum: ["+", ["get", "w"]] } });
      // invisible layers: they exist so queryRenderedFeatures tells us what is on screen
      ["cities", "cos"].forEach(function(id){
        map.addLayer({ id: id + "-q", type: "circle", source: id, paint: { "circle-radius": 1, "circle-opacity": 0 } });
      });
      map.on("move", refresh); map.on("idle", refresh); map.on("moveend", moved);   // not "render": that fires every frame while tiles stream in
      pinsP.then(function(d){
        cities = (d && d.cities) || []; setCities(); refresh(); moved();
        if (!openShared() && !focus) startPosition();
      });
    });
  }
  // Where to open: the real position when the browser already lets us (no prompt, nothing is asked),
  // else the densest area near the visitor's IP position. Asking permission is left to Near me.
  var touched = false; root.addEventListener("pointerdown", function(){ touched = true; }, true);
  function startPosition(){
    var fromIp = function(){
      fetch("/api/map/home", { credentials: "same-origin" }).then(function(r){ return r.ok ? r.json() : null; }).then(function(d){
        var h = d && d.home; if (h && map && !touched) map.jumpTo({ center: [h.lng, h.lat], zoom: h.z });
        if (d && d.left != null) noteLeft(d.left);
      }).catch(function(){});
    };
    if (!opts.geolocate || !navigator.permissions || !navigator.permissions.query) return fromIp();
    navigator.permissions.query({ name: "geolocation" }).then(function(p){
      if (p.state === "granted") { touched = true; locate(false); }   // the real position wins over the IP guess
      fromIp();
    }).catch(fromIp);
  }
  // A shared link (/map?place=&co=&role=) opens the map on that city with the role first in the list.
  function openShared(){
    var q = new URLSearchParams(opts.page ? location.search : ""), at = q.get("place");
    var c = at && cities.filter(function(x){ return x.k === at; })[0];
    if (!c) return false;
    touched = true; map.jumpTo({ center: [c.lng, c.lat], zoom: 11 }); openPanel(c, q.get("co") || "", null, null, +q.get("role") || 0);
    return true;
  }
  function fc(f){ return { type: "FeatureCollection", features: f }; }
  // "What can I apply for?": the counts are re-added in the browser from the segment table every city
  // already carries (s = [work, level, roles]), so asking costs the server nothing. A posting that does
  // not state its work type or level is never guessed into a bucket; it only counts under "Any".
  var seg = { w: -1, l: -1 }, WORKS = ["On-site", "Hybrid", "Remote"], LEVELS = ["Entry level", "Junior", "Experienced"];
  // Signed in: the rest of the filters. [query key, heading, [[value, label]], pick one or many]
  var MORE = [
    ["age", "First seen", [["1", "Past 24 hours"], ["7", "Past week"], ["30", "Past month"]], false],
    ["visa", "Visa", [["1", "States visa sponsorship"]], false],
    ["role", "Seniority", [["internship", "Internship"], ["new_grad", "New grad"], ["junior", "Junior"], ["mid", "Mid level"], ["senior", "Senior"], ["lead_exec", "Lead or exec"], ["founding_engineer", "Founding engineer"]], true],
    ["type", "Job type", [["full_time", "Full time"], ["part_time", "Part time"], ["contract", "Contract"], ["internship", "Internship"], ["apprenticeship", "Apprenticeship"], ["trainee", "Trainee"], ["fellowship", "Fellowship"], ["freelance", "Freelance"]], true],
    ["field", "Field", [["tech", "Software"], ["data", "Data"], ["ai_ml", "AI and ML"], ["devops_cloud", "DevOps and cloud"], ["security", "Security"], ["embedded", "Embedded"], ["hardware_engineering", "Hardware"], ["product", "Product"], ["design_media", "Design and media"], ["business", "Business and sales"], ["marketing", "Marketing"], ["finance", "Finance"], ["consulting", "Consulting"], ["operations", "Operations"], ["hr_people", "HR and people"], ["law_policy", "Law and policy"], ["life_sciences", "Life sciences"], ["research", "Research"]], true]];
  // The person's own skills (the host passes them from the profile). A role asking for any of the picked ones matches.
  var mine = (opts.skills || []).map(function(x){ return [String(x).trim().toLowerCase(), String(x).trim()]; })
    .filter(function(o, i, all){ return /^[a-z0-9][a-z0-9 .+#\/&()-]{0,39}$/.test(o[0]) && all.findIndex(function(b){ return b[0] === o[0]; }) === i; }).slice(0, 12);
  if (mine.length) MORE.unshift(["skill", "Your skills", mine, true]);
  var picked = {}, serverN = null, filterSeq = 0;
  function extraOn(){ return Object.keys(picked).length > 0; }
  function segOn(){ return seg.w >= 0 || seg.l >= 0 || extraOn(); }
  function filterQuery(){
    var q = [];
    if (seg.w >= 0) q.push("w=" + seg.w); if (seg.l >= 0) q.push("l=" + seg.l);
    MORE.forEach(function(g){ if (picked[g[0]]) q.push(g[0] + "=" + encodeURIComponent(picked[g[0]].join(","))); });
    return q.join("&");
  }
  function toggle(key, value){
    var many = false; MORE.forEach(function(g){ if (g[0] === key) many = g[3]; });
    var have = picked[key] || [], on = have.indexOf(value) >= 0;
    var next = on ? have.filter(function(v){ return v !== value; }) : (many ? have.concat(value) : [value]);
    if (next.length) picked[key] = next; else delete picked[key];
  }
  function moreHtml(){
    return MORE.map(function(g){ return '<h4>' + esc(T(g[1])) + '</h4><div class="r">' + g[2].map(function(o){
      return '<button type="button" data-f="' + g[0] + ':' + o[0] + '" aria-pressed="' + ((picked[g[0]] || []).indexOf(o[0]) >= 0) + '">' + esc(g[0] === "skill" ? o[1] : T(o[1])) + '</button>'; }).join("") + '</div>'; }).join("");
  }
  function matchTotal(){ var tot = 0; cities.forEach(function(c){ tot += cn(c); }); return tot; }
  function cn(c){
    if (!segOn()) return c.n;
    if (serverN) return serverN[c.k] || 0;
    if (extraOn()) return c.n;
    var t = 0; (c.s || [[3, 3, c.n]]).forEach(function(x){ if ((seg.w < 0 || x[0] === seg.w) && (seg.l < 0 || x[1] === seg.l)) t += x[2]; });
    return t;
  }
  function setCities(){
    map.getSource("cities").setData(fc(cities.filter(function(c){ return cn(c) > 0; }).map(function(c){
      return { type: "Feature", geometry: { type: "Point", coordinates: [c.lng, c.lat] }, properties: { k: c.k, n: cn(c) } }; })));
  }
  // The filters live in a left panel that starts folded into a "Filters" tab, so the map has the
  // whole box (the street names are what people navigate by). Opening or closing it is remembered.
  var side = root.querySelector(".jm-side"), sideTab = root.querySelector(".jm-sidetab");
  function sideSet(open, remember){
    side.classList.toggle("off", !open); sideTab.hidden = open; sideTab.setAttribute("aria-expanded", String(open));
    if (open) segDraw();
    if (remember) try { localStorage.setItem("jm.side", open ? "1" : "0"); } catch (x) {}
  }
  if (floating) floatUi();
  var sidePref = null; try { sidePref = localStorage.getItem("jm.side"); } catch (x) {}
  sideSet(sidePref === "1" && host.clientWidth >= 760);
  function segDraw(){
    [["w", WORKS], ["l", LEVELS]].forEach(function(g){
      root.querySelector('[data-g="' + g[0] + '"]').innerHTML = ["Any"].concat(g[1]).map(function(lbl, i){ lbl = T(lbl);
        return '<button type="button" data-sv="' + g[0] + ':' + (i - 1) + '" aria-pressed="' + (seg[g[0]] === i - 1) + '">' + lbl + '</button>'; }).join("");
    });
    var more = root.querySelector("[data-more]"); if (more) more.innerHTML = moreHtml();
    var tot = matchTotal();
    root.querySelector("[data-segn]").textContent = segOn() && seg.w < 0 && seg.l < 0 ? tot.toLocaleString() + " " + T("roles") : segOn()
      ? tot.toLocaleString() + " " + T("roles match. Postings that do not say their work type or level are left out. Zoom in for the full list in each city.")
      : T("Pick what suits you and the map shows only the places with matching roles.");
  }
  function redraw(){
    segDraw(); if (typeof sheetDraw === "function") sheetDraw();
    if (map && ready) { setCities(); setCos(); Object.keys(markers).forEach(function(id){ markers[id].remove(); delete markers[id]; }); refresh(); }
  }
  function segApply(){
    if (segOn()) ev("map_filter", { work: seg.w, level: seg.l, more: Object.keys(picked).join(",") });
    // Work and level alone are counted here from the shared pins; anything more asks the server.
    var seq = ++filterSeq; serverN = null; places = placesFor();
    panel.classList.remove("on"); root.classList.remove("pan");
    if (extraOn()) (opts.fetch || fetch)("/api/map/pins?" + filterQuery(), { credentials: "same-origin" })
      .then(function(r){ return r.ok ? r.json() : null; }).then(function(d){ if (d && seq === filterSeq) { serverN = d.n; redraw(); moved(); } });
    redraw(); moved();
    sideTab.textContent = segOn() ? "\u2630 " + T("Filters") + " \u00b7 " + (Object.keys(picked).length + (seg.w >= 0) + (seg.l >= 0)) : "\u2630 " + T("Filters");
  }
  // Employer pins count what the filters ask for, so each set of filters keeps its own.
  function placesFor(){ var q = segOn() ? filterQuery() : ""; return placeSets[q] || (placeSets[q] = {}); }
  var byKey = function(){ var o = {}; cities.forEach(function(c){ o[c.k] = c; }); return o; };
  var cityMap = null;
  function setCos(){
    // Employers that share their city's point are spread on a small spiral (a few hundred metres) so
    // they separate as you zoom in; a named office keeps its own point.
    var f = [];
    if (!cityMap) cityMap = byKey();
    Object.keys(places).forEach(function(k){
      var c = cityMap[k], i = 0; if (!c) return;
      places[k].pins.forEach(function(p){
        var lat = p.lat, lng = p.lng;
        if (!p.office) { var a = i * 2.39996, area = !!p.area, r = (area ? 0.0012 : 0.0035) * Math.sqrt(i + 1), cy = area ? p.lat : c.lat, cx = area ? p.lng : c.lng; lat = cy + Math.sin(a) * r; lng = cx + Math.cos(a) * r / Math.max(0.2, Math.cos(cy * Math.PI / 180)); i++; }
        f.push({ type: "Feature", geometry: { type: "Point", coordinates: [lng, lat] }, properties: { k: k, co: p.co, logo: p.logo || "", n: p.n, w: p.w != null ? p.w : p.n, office: p.office || "", lat: p.lat, lng: p.lng } });
      });
    });
    map.getSource("cos").setData(fc(f));
  }

  // --- DOM markers for what is on screen (cluster bubbles and logo pins)
  var tick = 0;
  // The map fires `render` every frame while panning; rebuilding the markers that often is the
  // cost people feel. Coalesce to one pass per ~90 ms, the last one always runs.
  var _rt = 0;
  function refresh(){ if (_rt) return; _rt = setTimeout(function(){ _rt = 0; refreshNow(); }, 90); }
  function refreshNow(){
    if (!ready || !cities.length) return;
    if (!cityMap) cityMap = byKey();
    var deep = map.getZoom() >= 9, keep = {};
    var feats = map.queryRenderedFeatures({ layers: ["cities-q"] }).concat(deep ? map.queryRenderedFeatures({ layers: ["cos-q"] }) : []);
    feats.forEach(function(f){
      var p = f.properties, cl = p.cluster, layer = f.layer.id === "cos-q" ? "o" : "c";
      var id = layer + (cl ? "k" + p.cluster_id : ":" + (layer === "o" ? p.k + "|" + p.co + "|" + p.office : p.k));
      if (layer === "c" && !cl && deep && places[p.k] && places[p.k].pins.length) return;       // replaced by its employers
      if (keep[id]) return; keep[id] = 1;
      var coords = f.geometry.coordinates.slice();
      if (markers[id]) { markers[id].setLngLat(coords); return; }
      var el = document.createElement("div"); el.className = "jm-p" + (cl ? " c" : layer === "o" ? " co" : "");
      if (cl) { var n = Math.max(1, Math.round(p.sum)), d = Math.min(64, 30 + Math.log(n) * 4.2); el.style.width = el.style.height = d.toFixed(0) + "px"; el.textContent = fmt(n);
        el.onclick = function(){ var src = map.getSource(layer === "o" ? "cos" : "cities"); src.getClusterExpansionZoom(p.cluster_id).then(function(z){ map.easeTo({ center: coords, zoom: Math.min(z + 0.2, 18) }); }); }; }
      else if (layer === "c") { var c = cityMap[p.k]; if (!c) return; var top = c.top[0] || [];
        el.innerHTML = logo(top[0], top[1]) + (map.getZoom() >= 4 ? '<span class="nm">' + esc(c.name) + '</span>' : '') + fmt(cn(c));
        el.onclick = function(){ openPanel(c, ""); ensurePlace(c); map.easeTo({ center: coords, zoom: Math.max(map.getZoom(), 10) }); }; }
      else { el.title = p.co + (p.office ? " · " + p.office : "") + " · " + p.n; el.innerHTML = logo(p.co, p.logo) + (p.n > 1 ? '<span class="bd">' + fmt(p.n) + '</span>' : "");
        el.onclick = function(){ var c = cityMap[p.k]; openPanel(c, p.co, p.office, [p.lng, p.lat]); }; }     // its true point, not where the pin was spread to
      markers[id] = new maplibregl.Marker({ element: el }).setLngLat(coords).addTo(map);
    });
    Object.keys(markers).forEach(function(id){ if (!keep[id]) { markers[id].remove(); delete markers[id]; } });
  }
  // Public, per-city data survives navigation within the tab: a revisit (map -> feed -> map, a reload)
  // reads it from sessionStorage instead of asking the server again. Never used for per-visitor data.
  function cachedJSON(url, ttl){
    var key = "jm:" + url;
    try {
      var hit = JSON.parse(sessionStorage.getItem(key) || "null");
      if (hit && Date.now() - hit.t < ttl) return Promise.resolve(hit.d);
    } catch (e) {}
    return fetch(url).then(function(r){ return r.ok ? r.json() : null; }).then(function(d){
      if (d) { try { sessionStorage.setItem(key, JSON.stringify({ t: Date.now(), d: d })); } catch (e) {} }
      return d;
    });
  }
  var _mt = 0;
  function moved(){ clearTimeout(_mt); _mt = setTimeout(movedNow, 120); }
  function movedNow(){
    if (!ready || map.getZoom() < 8) return;
    var b = map.getBounds();
    if (extraOn() && !serverN) return;      // the city counts come first: they say which cities to ask about
    cities.forEach(function(c){ if (cn(c) > 0 && c.lng >= b.getWest() - 0.3 && c.lng <= b.getEast() + 0.3 && c.lat >= b.getSouth() - 0.3 && c.lat <= b.getNorth() + 0.3) ensurePlace(c); });
  }
  function ensurePlace(c){
    var into = places, q = segOn() ? filterQuery() : "", id = q + "|" + c.k, url = "/api/map/place?k=" + encodeURIComponent(c.k);
    if (into[c.k] || loadingPlace[id]) return; loadingPlace[id] = 1;
    // Filtered pins are asked for as the person (some filters need an account) and kept for this visit only.
    (q ? (opts.fetch || fetch)(url + "&" + q, { credentials: "same-origin" }).then(function(r){ return r.ok ? r.json() : null; }) : cachedJSON(url, 15 * 60e3)).then(function(d){
      loadingPlace[id] = 0; if (d && d.pins) { into[c.k] = d; if (into === places) setCos(); } }).catch(function(){ loadingPlace[id] = 0; });
  }

  // --- roles panel
  // Something is always moving while the panel waits, and the words change if it takes long.
  var slowT = 0;
  function waiting(on){
    var bar = root.querySelector(".jm-prog"), say = bar.querySelector("span");
    clearTimeout(slowT); bar.hidden = !on; if (!on) return;
    say.textContent = T("Loading roles…");
    slowT = setTimeout(function(){ say.textContent = T("Still loading, a busy city takes a moment…"); }, 4000);
  }
  function openPanel(c, co, office, at, role){
    ev("map_pin_open", { place: c.k, employer: !!co });
    panel.classList.add("on"); root.classList.add("pan"); plist.innerHTML = skel(); plist.setAttribute("aria-busy","true"); ptitle.textContent = (co ? co + " · " : "") + c.name;
    var st = { off: 0, done: false, busy: false }, seq = (panelSeq = (panelSeq || 0) + 1);
    function more(){
      if (st.busy || st.done) return; st.busy = true; waiting(true);
      (opts.fetch || fetch)("/api/map/jobs?k=" + encodeURIComponent(c.k) + "&co=" + encodeURIComponent(co || "") + (at ? "&lat=" + at[1] + "&lng=" + at[0] : "") + (role && !st.off ? "&role=" + role : "") + "&offset=" + st.off + (segOn() ? "&" + filterQuery() : ""), { credentials: "same-origin" })
        .then(function(r){ return r.ok ? r.json() : null; }).then(function(d){
          st.busy = false; if (seq !== panelSeq) return;   // a newer pin was opened meanwhile
          waiting(false);
          var sk = plist.querySelectorAll(".jm-sk"); for (var q = 0; q < sk.length; q++) sk[q].remove(); plist.removeAttribute("aria-busy");
          if (!d) { st.done = true; if (!st.off) loadFailed(); return; }
          d.jobs.forEach(function(j){ if (!plist.querySelector('[data-role="' + j.id + '"]')) plist.insertAdjacentHTML("beforeend", item(j, c)); });
          if (role && !st.off) { var mark = plist.querySelector('[data-role="' + role + '"]'); if (mark) mark.classList.add("shared"); }
          st.off += d.jobs.length - (d.extra || 0);
          if (d.total != null) ptitle.textContent = (co ? co + " · " : "") + c.name + " · " + d.total.toLocaleString();
          if (d.left != null) noteLeft(d.left);
          if (d.gate || !d.more) { st.done = true; if (d.gate && auth.state !== "paid") plist.insertAdjacentHTML("beforeend", cta(d, !st.off)); }
        }).catch(function(){
          st.busy = false; if (seq !== panelSeq) return;
          waiting(false);
          var sk = plist.querySelectorAll(".jm-sk"); for (var q = 0; q < sk.length; q++) sk[q].remove(); plist.removeAttribute("aria-busy");
          if (!st.off) loadFailed();
        });
    }
    // A failed request used to leave the panel empty, which read as "no roles here".
    function loadFailed(){
      plist.insertAdjacentHTML("beforeend", '<div class="jm-cta" role="alert"><b>' + esc(T("These roles did not load")) + '</b><br><button type="button" class="jm-retry">' + esc(T("Try again")) + '</button></div>');
      plist.querySelector(".jm-retry").onclick = function(){ openPanel(c, co, office, at, role); };
    }
    plist.onscroll = function(){ if (plist.scrollTop + plist.clientHeight > plist.scrollHeight - 160) more(); };
    more();
  }
  function skel(){ var h = ""; for (var i = 0; i < 6; i++) h += '<div class="jm-sk" aria-hidden="true"><i></i><i></i><i></i><i></i></div>'; return h; }
  var IC_FLAG = '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1z"/><line x1="4" y1="22" x2="4" y2="15"/></svg>';
  var IC_SHARE = '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><path d="M8.6 10.5l6.8-4M8.6 13.5l6.8 4"/></svg>';
  function shareRole(b){
    var id = +b.dataset.jmshare, p = new URLSearchParams({ place: b.dataset.k, co: b.dataset.co, role: id, utm_source: "share", utm_medium: "map", utm_campaign: "role" });
    var url = location.origin + "/map?" + p, title = b.dataset.t + " · " + b.dataset.co;
    ev("map_role_share", { id: id });
    if (opts.share) { opts.share(id, url, title); return; }
    if (navigator.share) { navigator.share({ title: title, url: url }).catch(function(){}); return; }
    try { navigator.clipboard.writeText(url).then(function(){ b.setAttribute("aria-label", T("Link copied")); b.classList.add("ok"); setTimeout(function(){ b.classList.remove("ok"); b.setAttribute("aria-label", T("Share this role")); }, 1800); }); } catch (x) {}
  }
  function item(j, c){
    var pin = places[c.k] && places[c.k].pins.filter(function(p){ return p.co === j.co; })[0];
    var top = (c.top || []).filter(function(t){ return t[0] === j.co; })[0] || [];
    var saved = auth.saved && auth.saved(j.id);
    return '<div class="jm-it" data-role="' + j.id + '">' + logo(j.co, top[1] || (pin && pin.logo)) +
      '<div class="t">' + esc(j.role) + '</div><div class="a"><a href="/go/' + j.id + '" data-co="' + esc(j.co || "") + '" target="_blank" rel="noopener nofollow">' + esc(T("Apply")) + ' ↗</a>' +
      (auth.state !== "anon" ? '<button data-jmsave="' + j.id + '">' + esc(T(saved ? "Saved" : "Save")) + '</button>' : "") +
      (opts.report ? '<button class="ic" data-jmreport="' + j.id + '" aria-label="' + esc(T("Report role")) + '" title="' + esc(T("Report role")) + '">' + IC_FLAG + '</button>' : "") +
      '<button class="ic" data-jmshare="' + j.id + '" data-k="' + esc(c.k) + '" data-co="' + esc(j.co || "") + '" data-t="' + esc(j.role) + '" aria-label="' + esc(T("Share this role")) + '" title="' + esc(T("Share this role")) + '">' + IC_SHARE + '</button></div>' +
      '<div class="s">' + esc(j.co) + ' · ' + esc(j.city) + ' · ' + esc(ago(j.mins)) + '</div>' +
      '<div class="s s2">' + esc(T(ARR[j.arr] || "Work type not stated")) + ' · ' + esc(T(LVL[j.type] || "Level not stated")) + '</div></div>';
  }
  var ARR = {onsite: "On-site", hybrid: "Hybrid", remote: "Remote"};
  var LVL = {internship: "Internship", intern: "Internship", new_grad: "New grad", junior: "Junior", mid: "Mid level", senior: "Senior", lead: "Lead", staff: "Staff", principal: "Principal", manager: "Manager", director: "Director", executive: "Executive"};
  function lockRows(){
    var h = "";
    for (var i = 0; i < 5; i++) h += '<div class="jm-it" aria-hidden="true"><div class="lg"></div><div class="t">' + esc(T("Role title held back")) + '</div><div class="a"><a>' + esc(T("Apply")) + '</a></div><div class="s">Employer \u00b7 City \u00b7 today</div></div>';
    return '<div class="jm-blur" aria-hidden="true">' + h + '</div>';
  }
  function cta(d, empty){
    var c = ctaBody(d);
    // Nothing from this pin could be shown: blur stand-in rows behind the prompt. Some shown:
    // the prompt just closes the list.
    return empty ? '<div class="jm-lock">' + lockRows() + c + '</div>' : c;
  }
  function ctaBody(d){
    if (d.gate === "signin") return '<div class="jm-cta"><b>' + esc(T("Find roles for you →")) + '</b>' + esc(T("Sign in and tell us what you look for; we show only roles you can apply to.")) + '<br><a href="' + esc(d.href || "/feed?view=map") + '">' + esc(T("Sign in or create a profile")) + '</a></div>';
    return '<div class="jm-cta"><b>' + esc(T("You have seen your 10 free roles for today")) + '</b>' + esc(T("Pro and Ultimate show every role at every pin.")) + '<br><button data-upgrade>' + esc(T("See plans")) + '</button></div>';
  }
  root.addEventListener("click", function(e){
    if (e.target.closest("[data-x]")) { panel.classList.remove("on"); root.classList.remove("pan"); return; }
    if (e.target.closest("[data-near]")) { locate(true); return; }
    if (e.target.closest("[data-side-toggle]")) { sideSet(side.classList.contains("off"), true); return; }
    var sv = e.target.closest("[data-sv]");
    if (sv) { var q = sv.getAttribute("data-sv").split(":"); seg[q[0]] = +q[1]; segApply(); return; }
    var mf = e.target.closest("[data-more] [data-f]");
    if (mf) { var fv = mf.getAttribute("data-f").split(":"); toggle(fv[0], fv[1]); segApply(); return; }
    var rp = e.target.closest("[data-jmreport]"); if (rp) { var rid = +rp.dataset.jmreport; if (opts.report) opts.report(rid); return; }
    var sh = e.target.closest("[data-jmshare]"); if (sh) { shareRole(sh); return; }
    var s = e.target.closest("[data-jmsave]"); if (s && auth.save) { auth.save(+s.dataset.jmsave); s.textContent = T("Saved"); }
    if (e.target.closest("[data-upgrade]")) ev("map_upgrade_click", { tier: auth.state });
    if (e.target.closest("[data-upgrade]") && auth.upgrade) auth.upgrade();
    var ap = e.target.closest('a[href^="/go/"]');
    // D6 (#448): a signed-out visitor signs in (free) before the employer's page opens. The
    // role is remembered for this tab, and the app offers it again right after sign-in.
    if (ap && auth.state === "anon" && opts.applyGate !== false) {
      e.preventDefault();
      var gid = +((ap.getAttribute("href").match(/\/go\/(\d+)/) || [])[1] || 0);
      var gco = ap.getAttribute("data-co") || "";
      try { sessionStorage.setItem("guaq.pendingApply", JSON.stringify({ id: gid, co: gco, surface: "map", at: Date.now() })); } catch (x) {}
      ev("apply_gate_shown", { surface: "map", company: gco });
      if (auth.signIn) auth.signIn(); else location.href = opts.signinHref || "/feed?view=map";
      return;
    }
    // A free account at its daily application limit gets the plans sheet, not the tab.
    if (ap && auth.state === "free" && auth.canApply &&
        !auth.canApply(+((ap.getAttribute("href").match(/\/go\/(\d+)/) || [])[1] || 0))) { e.preventDefault(); return; }
    if (ap) ev("map_apply_click", { tier: auth.state });
    var si = e.target.closest(".jm-dock a, .jm-cta a, .jm-lock a, .jm-import, a.gm-in, a.gm-go");
    if (si) ev("map_signin_click", { from: si.dataset.from || (si.closest(".jm-cta") ? "roles" : si.closest(".jm-lock, .gm-sheet") ? "filters" : si.closest(".gm-bar") ? "bar" : "map") });
  });

  function nearNote(msg){
    var n = root.querySelector(".jm-note.near"); if (!n) { n = document.createElement("div"); n.className = "jm-note near"; root.appendChild(n); }
    n.textContent = msg; clearTimeout(n._t); n._t = setTimeout(function(){ if (n.parentNode) n.parentNode.removeChild(n); }, 6000);
  }
  function locate(force){
    var btn = root.querySelector("[data-near]");
    if (!map) return;
    if (!navigator.geolocation) { if (force) nearNote(T("This browser cannot share your location.")); return; }
    var denied = false; try { denied = localStorage.getItem("jm_geo") === "no"; } catch (x) {}
    if (denied && !force) return;
    if (force && btn) { btn.disabled = true; btn.textContent = T("Locating…"); }
    if (force && navigator.permissions && navigator.permissions.query) {
      navigator.permissions.query({ name: "geolocation" }).then(function(p){
        if (p.state === "prompt") nearNote(T("Your browser will ask to share your location. Choose Allow to centre the map on you."));
        else if (p.state === "denied") nearNote(T("Location is turned off for this site. Turn it on in your browser's site settings, then tap Near me again."));
      }).catch(function(){});
    }
    var done = function(){ if (btn) { btn.disabled = false; btn.textContent = T("Near me"); } };
    navigator.geolocation.getCurrentPosition(function(p){
      done(); try { localStorage.removeItem("jm_geo"); } catch (x) {}
      map.flyTo({ center: [p.coords.longitude, p.coords.latitude], zoom: 9 });
    }, function(err){
      done();
      if (err && err.code === 1) { try { localStorage.setItem("jm_geo", "no"); } catch (x) {}
        if (force) nearNote(T("Location is blocked. Allow it for this site in your browser settings, then tap Near me again.")); }
      else if (force) nearNote(T("Could not get your location. Check GPS or try again."));
    }, { maximumAge: 600000, timeout: 15000, enableHighAccuracy: false });
  }
  return api;
}
window.JobMap = { mount: mount };
})();

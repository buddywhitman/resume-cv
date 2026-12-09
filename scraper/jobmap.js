/* The interactive job map. No map library and no map tiles: a dotted land bitmap from /api/map/land,
   pins from /api/map/pins (one per city, cached at the edge) and /api/map/place (one city's employers,
   fetched only when zoomed in). Used by the public /map pages and by the app's Map view.
   JobMap.mount(el, {focus:{lat,lng,z}, geolocate, auth:{state,signIn,upgrade,save,saved}, cta}) */
(function(){
"use strict";
var CSS = ".jm{position:relative;width:100%;height:100%;min-height:380px;overflow:hidden;background:var(--jm-bg,#f4f1ea);border:2px solid var(--jm-line,#14110F);touch-action:none;user-select:none;-webkit-user-select:none;font:13px/1.35 system-ui,sans-serif;color:var(--jm-ink,#14110F)}" +
".jm canvas{position:absolute;inset:0;width:100%;height:100%}.jm-l{position:absolute;inset:0;pointer-events:none}" +
".jm-p{position:absolute;transform:translate(-50%,-50%);pointer-events:auto;cursor:pointer;display:flex;align-items:center;gap:0;background:var(--jm-pin,#c8ff2e);color:#14110F;border:2px solid #14110F;border-radius:999px;padding:2px 8px 2px 2px;font-weight:700;box-shadow:2px 2px 0 #14110F;white-space:nowrap;min-height:28px}" +
".jm-p.c{padding:0;justify-content:center;min-width:36px;height:36px;border-radius:50%;background:#14110F;color:#fff;border-color:#fff;box-shadow:0 0 0 2px #14110F}" +
".jm-p.co{padding:2px}.jm-p .lg{width:24px;height:24px;border-radius:50%;background:#fff;object-fit:contain;flex:none;margin-right:6px;display:grid;place-items:center;font-size:11px;border:1px solid #14110F33}" +
".jm-p.co .lg{margin:0}.jm-p .nm{font-weight:600;max-width:130px;overflow:hidden;text-overflow:ellipsis;margin-right:6px}.jm-p:hover{z-index:5;transform:translate(-50%,-50%) scale(1.06)}" +
".jm-ctl{position:absolute;left:10px;top:10px;display:flex;flex-direction:column;gap:6px;z-index:6}.jm-ctl button{width:34px;height:34px;border:2px solid #14110F;background:#fff;font:700 16px system-ui;cursor:pointer;color:#14110F}" +
".jm-ctl button.w{width:auto;padding:0 10px;font-size:12px}" +
".jm-panel{position:absolute;right:0;top:0;bottom:0;width:min(400px,100%);background:var(--jm-surface,#fff);border-left:2px solid #14110F;display:flex;flex-direction:column;z-index:8;transform:translateX(102%);transition:transform .18s}" +
".jm-panel.on{transform:none}.jm-ph{display:flex;gap:10px;align-items:center;padding:12px 14px;border-bottom:2px solid #14110F}.jm-ph b{flex:1;font-size:15px}.jm-ph button{border:2px solid #14110F;background:#fff;padding:4px 9px;font-weight:700;cursor:pointer}" +
".jm-pl{flex:1;overflow:auto;overscroll-behavior:contain}.jm-it{display:grid;grid-template-columns:34px 1fr auto;gap:4px 10px;padding:11px 14px;border-bottom:1px solid #14110F22;align-items:center}" +
".jm-it .lg{width:34px;height:34px;border-radius:6px;grid-row:span 2;object-fit:contain;background:#fff;display:grid;place-items:center;border:1px solid #14110F22}" +
".jm-it .t{font-weight:700}.jm-it .s{color:#6b665d;font-size:12px}.jm-it .a{grid-row:span 2;display:flex;gap:6px}.jm-it a,.jm-it button{border:2px solid #14110F;background:#c8ff2e;color:#14110F;padding:5px 10px;font-weight:700;text-decoration:none;cursor:pointer;font-size:12.5px}" +
".jm-it button{background:#fff}.jm-cta{padding:18px 14px;text-align:center}.jm-cta b{display:block;font-size:15px;margin-bottom:6px}.jm-cta a,.jm-cta button{display:inline-block;margin-top:10px;border:2px solid #14110F;background:#c8ff2e;color:#14110F;padding:8px 14px;font-weight:700;text-decoration:none;cursor:pointer}" +
".jm-note{position:absolute;left:10px;bottom:8px;font-size:11px;background:#fffd;padding:2px 6px;z-index:4}" +
"@media (max-width:700px){.jm-panel{top:auto;height:62%;width:100%;border-left:0;border-top:2px solid #14110F;transform:translateY(102%)}}";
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

function mount(host, opts){
  opts = opts || {}; addCss();
  var auth = opts.auth || { state: "anon" };
  host.innerHTML = '<div class="jm"><canvas></canvas><div class="jm-l"></div>' +
    '<div class="jm-ctl"><button data-z="1" aria-label="Zoom in">+</button><button data-z="-1" aria-label="Zoom out">−</button>' +
    '<button class="w" data-near>Near me</button><button class="w" data-world>World</button></div>' +
    '<div class="jm-panel" role="dialog" aria-label="Roles here"><div class="jm-ph"><b></b><button data-x aria-label="Close">×</button></div><div class="jm-pl"></div></div>' +
    '<div class="jm-note"></div></div>';
  var root = host.firstChild, cv = root.querySelector("canvas"), g = cv.getContext("2d"), layer = root.querySelector(".jm-l"),
      panel = root.querySelector(".jm-panel"), plist = panel.querySelector(".jm-pl"), ptitle = panel.querySelector("b"), note = root.querySelector(".jm-note");
  var W = 0, H = 0, dpr = Math.min(2, window.devicePixelRatio || 1);
  var v = { lat: 20, lng: 10, z: 1 };
  var cities = [], land = null, places = {}, loadingPlace = {}, raf = 0, pk = null;
  var focus = opts.focus; if (focus) { v.lat = focus.lat; v.lng = focus.lng; v.z = focus.z || 6; }

  function scale(z){ return 256 * Math.pow(2, z == null ? v.z : z) / 360; }
  function minZ(){ return Math.max(0, Math.log(Math.max(W, 2 * H) / 256) / Math.LN2); }
  function px(lat, lng){ var s = scale(); return [(lng - v.lng) * s + W / 2, (v.lat - lat) * s + H / 2]; }
  function clamp(){ v.z = Math.max(minZ(), Math.min(14, v.z)); v.lat = Math.max(-80, Math.min(84, v.lat)); v.lng = Math.max(-180, Math.min(180, v.lng)); }
  function size(){ var r = root.getBoundingClientRect(); W = Math.max(200, r.width); H = Math.max(200, r.height);
    cv.width = W * dpr; cv.height = H * dpr; g.setTransform(dpr, 0, 0, dpr, 0, 0); clamp(); draw(); }
  function draw(){ if (!raf) raf = requestAnimationFrame(paint); }

  function paint(){
    raf = 0; g.clearRect(0, 0, W, H);
    var s = scale();
    if (land) {
      g.fillStyle = getComputedStyle(root).getPropertyValue("--jm-dot") || "#bdb6a6";
      var r = Math.min(3.5, Math.max(0.7, land.deg * s * 0.32)), a = land.pts;
      for (var i = 0; i < a.length; i += 2) {
        var x = (a[i] - v.lng) * s + W / 2, y = (v.lat - a[i + 1]) * s + H / 2;
        if (x < -8 || y < -8 || x > W + 8 || y > H + 8) continue;
        g.beginPath(); g.arc(x, y, r, 0, 6.2832); g.fill();
      }
    }
    pins();
  }

  function pins(){
    var s = scale(), cell = 70, buckets = {}, out = [], deep = v.z >= 8;
    var pad = 60;
    cities.forEach(function(c){
      var x = (c.lng - v.lng) * s + W / 2, y = (v.lat - c.lat) * s + H / 2;
      if (x < -pad || y < -pad || x > W + pad || y > H + pad) return;
      if (deep && places[c.k]) {
        // Named offices sit at their own points. Everything else shares the city's point, so the
        // biggest employers fan out around it and the rest stay behind one "more" bubble.
        var ring = [], P = places[c.k].pins;
        P.forEach(function(p){
          if (p.office) out.push({ t: "co", x: (p.lng - v.lng) * s + W / 2, y: (v.lat - p.lat) * s + H / 2, p: p, c: c });
          else ring.push(p);
        });
        var show = Math.min(ring.length, ring.length > 10 ? 9 : 10), R = 30 + show * 2.5, extra = ring.slice(show);
        ring.slice(0, show).forEach(function(p, i){
          var a = i / show * 6.2832 - 1.5708;
          out.push({ t: "co", x: x + Math.cos(a) * R, y: y + Math.sin(a) * R, p: p, c: c });
        });
        if (extra.length) out.push({ t: "more", x: x, y: y, n: extra.reduce(function(a, p){ return a + p.n; }, 0), k: extra.length, c: c });
        else if (show > 1) out.push({ t: "more", x: x, y: y, n: c.n, k: 0, c: c });
        return;
      }
      var k = Math.floor(x / cell) + "," + Math.floor(y / cell), b = buckets[k];
      if (!b) b = buckets[k] = { n: 0, x: 0, y: 0, m: [], big: c };
      b.n += c.n; b.x += x * c.n; b.y += y * c.n; b.m.push(c); if (c.n > b.big.n) b.big = c;
    });
    Object.keys(buckets).forEach(function(k){ var b = buckets[k];
      out.push(b.m.length > 1 ? { t: "cl", x: b.x / b.n, y: b.y / b.n, n: b.n, m: b.m } : { t: "city", x: b.x / b.n, y: b.y / b.n, c: b.m[0] }); });
    var html = out.map(function(o, i){
      var st = 'style="left:' + o.x.toFixed(1) + 'px;top:' + o.y.toFixed(1) + 'px"';
      if (o.t === "cl") return '<div class="jm-p c" ' + st + ' data-i="' + i + '">' + fmt(o.n) + '</div>';
      if (o.t === "more") return '<div class="jm-p c" ' + st + ' data-i="' + i + '" title="All roles in ' + esc(o.c.name) + '">' + (o.k ? "+" + o.k : fmt(o.n)) + '</div>';
      if (o.t === "city") { var top = o.c.top[0] || []; return '<div class="jm-p" ' + st + ' data-i="' + i + '">' + logo(top[0], top[1]) +
        (v.z >= 4 ? '<span class="nm">' + esc(o.c.name) + '</span>' : '') + fmt(o.c.n) + '</div>'; }
      return '<div class="jm-p co" ' + st + ' data-i="' + i + '" title="' + esc(o.p.co + (o.p.office ? " · " + o.p.office : "") + " · " + o.p.n) + '">' + logo(o.p.co, o.p.logo) + '</div>';
    }).join("");
    layer.innerHTML = html; layer._o = out;
    if (v.z >= 6.5) out.forEach(function(o){ if (o.t === "city") ensurePlace(o.c); });
    note.textContent = out.length ? "" : "";
  }
  function fmt(n){ return n >= 10000 ? Math.round(n / 1000) + "k" : n >= 1000 ? (n / 1000).toFixed(1).replace(/\.0$/, "") + "k" : String(n); }
  function ensurePlace(c){
    if (places[c.k] || loadingPlace[c.k]) return; loadingPlace[c.k] = 1;
    fetch("/api/map/place?k=" + encodeURIComponent(c.k)).then(function(r){ return r.ok ? r.json() : null; }).then(function(d){
      loadingPlace[c.k] = 0; if (d && d.pins) { places[c.k] = d; draw(); } }).catch(function(){ loadingPlace[c.k] = 0; });
  }

  // --- input
  var ptrs = {}, last = null, moved = 0;
  root.addEventListener("pointerdown", function(e){
    if (e.target.closest(".jm-panel,.jm-ctl")) return;
    ptrs[e.pointerId] = [e.clientX, e.clientY]; moved = 0;
    last = null; pk = null;
  });
  root.addEventListener("pointermove", function(e){
    if (!ptrs[e.pointerId]) return;
    var prev = ptrs[e.pointerId], ids = Object.keys(ptrs);
    if (ids.length === 2) {
      var o = ptrs[ids[0] == e.pointerId ? ids[1] : ids[0]];
      var d0 = Math.hypot(prev[0] - o[0], prev[1] - o[1]), d1 = Math.hypot(e.clientX - o[0], e.clientY - o[1]);
      if (d0 > 0) { v.z += Math.log(d1 / d0) / Math.LN2; clamp(); draw(); }
    } else {
      var s = scale(); v.lng -= (e.clientX - prev[0]) / s; v.lat += (e.clientY - prev[1]) / s; clamp(); draw();
    }
    moved += Math.abs(e.clientX - prev[0]) + Math.abs(e.clientY - prev[1]);
    if (moved > 6) { try { root.setPointerCapture(e.pointerId); } catch (x) {} }
    ptrs[e.pointerId] = [e.clientX, e.clientY];
  });
  function up(e){ delete ptrs[e.pointerId]; }
  root.addEventListener("pointerup", up); root.addEventListener("pointercancel", up);
  root.addEventListener("wheel", function(e){
    if (e.target.closest(".jm-panel")) return; e.preventDefault();
    zoomAt(e.clientX, e.clientY, -e.deltaY * (e.ctrlKey ? 0.01 : 0.0022));
  }, { passive: false });
  function zoomAt(cx, cy, dz){
    var r = root.getBoundingClientRect(), x = cx - r.left, y = cy - r.top, s0 = scale();
    var lng = v.lng + (x - W / 2) / s0, lat = v.lat - (y - H / 2) / s0;
    v.z += dz; clamp(); var s1 = scale(); v.lng = lng - (x - W / 2) / s1; v.lat = lat + (y - H / 2) / s1; clamp(); draw();
  }
  function flyTo(lat, lng, z){ // short eased move
    var a = { lat: v.lat, lng: v.lng, z: v.z }, t0 = performance.now();
    (function step(t){ var k = Math.min(1, (t - t0) / 380), e = 1 - Math.pow(1 - k, 3);
      v.lat = a.lat + (lat - a.lat) * e; v.lng = a.lng + (lng - a.lng) * e; v.z = a.z + (z - a.z) * e; clamp(); draw();
      if (k < 1) requestAnimationFrame(step); })(t0);
  }
  layer.addEventListener("click", function(e){ });
  root.addEventListener("click", function(e){
    var ctl = e.target.closest(".jm-ctl button");
    if (ctl) {
      if (ctl.dataset.z) zoomAt(root.getBoundingClientRect().left + W / 2, root.getBoundingClientRect().top + H / 2, +ctl.dataset.z);
      else if (ctl.hasAttribute("data-near")) locate(true); else flyTo(20, 10, minZ());
      return;
    }
    if (e.target.closest("[data-x]")) { panel.classList.remove("on"); return; }
    if (moved > 6) return;
    var pin = e.target.closest(".jm-p"); if (!pin) return;
    var o = layer._o[+pin.dataset.i]; if (!o) return;
    if (o.t === "cl") {
      var la = o.m.map(function(c){ return c.lat; }), ln = o.m.map(function(c){ return c.lng; });
      var span = Math.max(Math.max.apply(0, la) - Math.min.apply(0, la), (Math.max.apply(0, ln) - Math.min.apply(0, ln)) / 2, 0.5) * 1.6;
      flyTo((Math.max.apply(0, la) + Math.min.apply(0, la)) / 2, (Math.max.apply(0, ln) + Math.min.apply(0, ln)) / 2,
        Math.min(12, Math.max(v.z + 1, Math.log(Math.min(W, H * 2) / span / 256 * 360) / Math.LN2)));
    } else if (o.t === "more") { openPanel(o.c, ""); }
    else if (o.t === "city") { openPanel(o.c, ""); flyTo(o.c.lat, o.c.lng, Math.max(v.z, 8.5)); }
    else openPanel(o.c, o.p.co, o.p.office);
  });

  // --- roles panel
  function openPanel(c, co, office){
    panel.classList.add("on"); plist.innerHTML = ""; ptitle.textContent = (co ? co + " · " : "") + c.name;
    var st = { off: 0, done: false, busy: false };
    function more(){
      if (st.busy || st.done) return; st.busy = true;
      (opts.fetch || fetch)("/api/map/jobs?k=" + encodeURIComponent(c.k) + "&co=" + encodeURIComponent(co || "") + "&offset=" + st.off, { credentials: "same-origin" })
        .then(function(r){ return r.ok ? r.json() : null; }).then(function(d){
          st.busy = false; if (!d) { st.done = true; return; }
          d.jobs.forEach(function(j){ plist.insertAdjacentHTML("beforeend", item(j, c)); });
          st.off += d.jobs.length;
          if (d.total != null) ptitle.textContent = (co ? co + " · " : "") + c.name + " · " + d.total.toLocaleString();
          if (d.gate || !d.more) { st.done = true; if (d.gate) plist.insertAdjacentHTML("beforeend", cta(d)); }
        }).catch(function(){ st.busy = false; });
    }
    plist.onscroll = function(){ if (plist.scrollTop + plist.clientHeight > plist.scrollHeight - 160) more(); };
    more();
  }
  function item(j, c){
    var top = (c.top || []).filter(function(t){ return t[0] === j.co; })[0] || [];
    var saved = auth.saved && auth.saved(j.id);
    return '<div class="jm-it">' + logo(j.co, top[1] || (places[c.k] && (places[c.k].pins.filter(function(p){ return p.co === j.co; })[0] || {}).logo)) +
      '<div class="t">' + esc(j.role) + '</div><div class="a"><a href="/go/' + j.id + '" target="_blank" rel="noopener nofollow">Apply ↗</a>' +
      (auth.state !== "anon" ? '<button data-jmsave="' + j.id + '">' + (saved ? "Saved" : "Save") + '</button>' : "") + '</div>' +
      '<div class="s">' + esc(j.co) + ' · ' + esc(j.city) + ' · ' + esc(ago(j.mins)) + '</div></div>';
  }
  function cta(d){
    if (d.gate === "signin") return '<div class="jm-cta"><b>Find roles for you →</b>Sign in and tell us what you look for; we show only roles you can apply to.<br><a href="' + esc(d.href || "/?signin=1&next=map") + '">Sign in or create a profile</a></div>';
    return '<div class="jm-cta"><b>You have seen your 10 free roles</b>Pro and Ultimate show every role at every pin.<br><button data-upgrade>See plans</button></div>';
  }
  plist.addEventListener("click", function(e){
    var s = e.target.closest("[data-jmsave]"); if (s && auth.save) { auth.save(+s.dataset.jmsave); s.textContent = "Saved"; }
    if (e.target.closest("[data-upgrade]") && auth.upgrade) auth.upgrade();
  });

  // --- location
  function locate(force){
    if (!navigator.geolocation) return;
    var denied = false; try { denied = localStorage.getItem("jm_geo") === "no"; } catch (x) {}
    if (denied && !force) return;
    navigator.geolocation.getCurrentPosition(function(p){
      flyTo(p.coords.latitude, p.coords.longitude, 8);
    }, function(){ try { localStorage.setItem("jm_geo", "no"); } catch (x) {} }, { maximumAge: 3600000, timeout: 8000 });
  }

  // --- data
  fetch("/api/map/land").then(function(r){ return r.json(); }).then(function(d){
    var bin = atob(d.land), Wd = d.land_w, Hd = d.land_h, deg = d.land_deg, pts = [];
    for (var i = 0; i < Wd * Hd; i++) if ((bin.charCodeAt(i >> 3) >> (i & 7)) & 1) pts.push((i % Wd) * deg - 180 + deg / 2, 90 - (Math.floor(i / Wd) * deg) - deg / 2);
    land = { pts: pts, deg: deg }; draw();
  }).catch(function(){});
  fetch("/api/map/pins").then(function(r){ return r.json(); }).then(function(d){
    cities = d.cities || []; if (!focus && cities.length) {
      // No place asked for: fit the busiest cities, then try the visitor's own.
      v.lat = 25; v.lng = 10; v.z = minZ();
    }
    draw(); if (opts.geolocate && !focus) locate(false);
  });
  if (window.ResizeObserver) new ResizeObserver(size).observe(root); else window.addEventListener("resize", size);
  size();
  return { flyTo: flyTo, destroy: function(){ host.innerHTML = ""; } };
}
window.JobMap = { mount: mount };
})();

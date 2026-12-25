"""Help pages and the in-product help layer.

* /help                 chooser + the shared basics
* /help/basics          key concepts, signing in, glossary, FAQ, troubleshooting, API basics
* /help/<audience>      universities | government | investors | markets : one guide each
* /api/help             JSON for the in-product help (own audience only; see payload())
* /help/center.js       the in-product help layer (tab coach, "?" cards, Help menu)

Content lives in help_content.py. These pages carry no customer data and are public, in the same
shell and style as /hiring-intelligence. dashboard.py wraps them in the site shell.
"""
from __future__ import annotations

import html
import json

import b2b_pages
import help_content as C

SLUG = "help"
DESCRIPTION = ("Plain-language guides for the Employed hiring-intelligence workspaces: "
               "getting started, key concepts, step-by-step tasks, glossary, FAQ and API equivalents.")


def _e(s) -> str:
    return html.escape(str(s), quote=True)


def _anchor(s: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in s.lower()).strip("-")


# The names the workspaces carry on /hiring-intelligence/<slug>.
def audience_title(audience: str) -> str:
    return C.GUIDES[audience]["name"]


def slugs() -> tuple:
    return tuple(C.AUDIENCE_OF_SLUG)


PAGE_CSS = """
.b2b .h-wrap{max-width:none;margin:0 auto}
.b2b .h-crumb{font-size:14px;padding-top:18px}
.b2b .h-toc{display:flex;flex-wrap:wrap;gap:8px;margin:18px 0 0;padding:0;list-style:none}
.b2b .h-toc a{display:inline-block;border:var(--bd);background:var(--surface);padding:7px 12px;font-weight:700;font-size:14px;text-decoration:none;color:var(--text);min-height:36px}
.b2b .h-toc a:hover{box-shadow:var(--sh)}
.b2b .h-card{border:var(--bd);background:var(--surface);padding:18px;margin:12px 0}
.b2b .h-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(260px,100%),1fr));gap:14px;margin-top:14px}
.b2b .h-grid a{display:block;border:var(--bd);background:var(--surface);padding:18px;text-decoration:none;color:var(--text)}
.b2b .h-grid a:hover{box-shadow:var(--sh)}
.b2b .h-grid b{display:block;font-family:'Bricolage Grotesque',sans-serif;font-weight:800;font-size:19px;margin-bottom:6px}
.b2b .h-grid span{font-size:14.5px;line-height:1.5;color:var(--muted)}
.b2b ol.h-steps{margin:8px 0 12px;padding-left:22px}
.b2b ol.h-steps li{margin:6px 0;line-height:1.55}
.b2b .h-meta{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 10px;padding:0;list-style:none}
.b2b .h-meta li{border:1px solid var(--line-soft);padding:2px 9px;font-size:13px;font-weight:700;background:var(--surface-2)}
.b2b .h-watch{border-left:3px solid var(--violet);padding-left:12px;color:var(--muted);margin:8px 0}
.b2b .h-watch p{margin:4px 0}
.b2b dl.h-gl{display:grid;grid-template-columns:minmax(120px,max-content) 1fr;gap:6px 18px;margin:10px 0}
.b2b dl.h-gl dt{font-weight:800}
.b2b dl.h-gl dd{margin:0}
@media (max-width:560px){.b2b dl.h-gl{grid-template-columns:1fr}.b2b dl.h-gl dd{margin-bottom:8px}}
/* min-width: b2b_pages gives wide tables 660px inside a scroller; here the table is its own scroller. */
.b2b .h-tbl{width:100%;min-width:0;border-collapse:collapse;font-size:14.5px;display:block;overflow-x:auto}
.b2b .h-tbl th,.b2b .h-tbl td{border:1px solid var(--line-soft);padding:8px 10px;text-align:left;vertical-align:top}
.b2b .h-tbl th{background:var(--surface-2)}
.b2b .h-rt{font-size:13px;color:var(--muted)}
.b2b details{border:var(--bd);background:var(--surface);padding:10px 14px;margin:8px 0}
.b2b details summary{font-weight:700;cursor:pointer;min-height:32px}
"""


def _list(items) -> str:
    return "<ul>" + "".join(f"<li>{_e(i)}</li>" for i in items) + "</ul>"


def _steps(items) -> str:
    return '<ol class="h-steps">' + "".join(f"<li>{_e(i)}</li>" for i in items) + "</ol>"


def _concepts(items) -> str:
    return "".join(f'<div class="h-card"><h3>{_e(t)}</h3>' + "".join(f"<p>{_e(p)}</p>" for p in ps) + "</div>"
                   for t, ps in items)


def _glossary(pairs) -> str:
    pairs = sorted(pairs, key=lambda p: p[0].lower())
    return '<dl class="h-gl">' + "".join(f"<dt>{_e(t)}</dt><dd>{_e(d)}</dd>" for t, d in pairs) + "</dl>"


def _faq(items) -> str:
    return "".join(f"<details><summary>{_e(q)}</summary><p>{_e(a)}</p></details>" for q, a in items)


def _trouble(items) -> str:
    return "".join(f"<details><summary>{_e(p)}</summary><p>{_e(f)}</p></details>" for p, f in items)


def _task(t: dict) -> str:
    watch = ('<div class="h-watch">' + "".join(f"<p>Watch out: {_e(w)}</p>" for w in t["watch"]) + "</div>") if t.get("watch") else ""
    api = f'<p class="h-rt">API equivalent: <code>{_e(t["api"])}</code></p>' if t.get("api") else ""
    return (f'<article class="h-card" id="task-{_e(t["id"])}"><h3>{_e(t["title"])}</h3>'
            f'<ul class="h-meta"><li>{_e(t["time"])}</li></ul>'
            f'<p><b>Goal.</b> {_e(t["goal"])}</p>{_steps(t["steps"])}'
            f'<p><b>You end with.</b> {_e(t["result"])}</p>{watch}{api}</article>')


def _tabs_table(audience: str) -> str:
    rows = "".join(f"<tr><td>{_e(label)}</td><td>{_e(purpose)}</td></tr>"
                   for tab, (aud, label, purpose) in C.TABS.items() if aud == audience)
    shared = "".join(f"<tr><td>{_e(label)}</td><td>{_e(purpose)}</td></tr>"
                     for tab, (aud, label, purpose) in C.TABS.items() if aud is None)
    return (f'<table class="h-tbl"><thead><tr><th>Page</th><th>What it is for</th></tr></thead><tbody>{rows}</tbody></table>'
            f'<h3 style="margin-top:18px">Tools every workspace has</h3>'
            f'<table class="h-tbl"><thead><tr><th>Page</th><th>What it is for</th></tr></thead><tbody>{shared}</tbody></table>')


def _api_table(g: dict) -> str:
    rows = "".join(f"<tr><td>{_e(task)}</td><td><code>{_e(ep)}</code></td><td><code>{_e(code)}</code></td></tr>"
                   for task, ep, code in g["api"])
    return ('<table class="h-tbl"><thead><tr><th>Task</th><th>Endpoint</th><th>Example</th></tr></thead>'
            f"<tbody>{rows}</tbody></table>")


def _contact() -> str:
    return (f'<section id="support"><h2>Still stuck?</h2><p>Email <a class="u" href="mailto:{C.SUPPORT_EMAIL}">'
            f"{C.SUPPORT_EMAIL}</a>. Tell us the page name, what you expected and what you saw. "
            "We reply within one working day.</p></section>")


def _shell(inner: str, crumb: str) -> str:
    return (f'<div class="h-wrap"><p class="h-crumb"><a class="u" href="/{SLUG}">Help</a>{crumb}</p>{inner}</div>'
            '<button type="button" class="b-theme" id="b2bTheme">Dark mode</button>'
            f"<script>{b2b_pages.FORM_JS}</script>")


def _faq_ld(items) -> dict:
    return {"@context": "https://schema.org", "@type": "FAQPage",
            "mainEntity": [{"@type": "Question", "name": q,
                            "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in items]}


def _howto_ld(t: dict, url: str) -> dict:
    return {"@context": "https://schema.org", "@type": "HowTo", "name": t["title"], "description": t["goal"],
            "url": f"{url}#task-{t['id']}",
            "step": [{"@type": "HowToStep", "position": i + 1, "text": s} for i, s in enumerate(t["steps"])]}


def index_page(base: str):
    cards = "".join(
        f'<a href="/{SLUG}/{C.SLUGS[a]}"><b>{_e(C.GUIDES[a]["name"])}</b><span>{_e(C.GUIDES[a]["who"])}</span></a>'
        for a in C.SLUGS)
    inner = f"""<h1>Help for the hiring-intelligence workspaces</h1>
<p class="b-lede">Short guides, step by step. Start with the guide for your team. Signed-in users see their own team's guide from the Help menu.</p>
<section id="guides"><h2>Choose your team</h2><nav class="h-grid" aria-label="Guides">{cards}</nav></section>
<section id="basics"><h2>Shared basics</h2>
<p>Every workspace follows the same rules about data. Read them once.</p>
<nav class="h-grid" aria-label="Basics"><a href="/{SLUG}/basics"><b>Key concepts, glossary and FAQ</b><span>Fact and deduction, freshness, panel history, signing in, troubleshooting, API basics.</span></a></nav></section>
{_contact()}"""
    body = _shell(inner, "")
    ld = [{"@context": "https://schema.org", "@type": "WebPage", "name": "Help", "url": f"{base}/{SLUG}",
           "description": DESCRIPTION}]
    return "Help for the hiring-intelligence workspaces", DESCRIPTION, body, ld


def basics_page(base: str):
    faq = C.SHARED_FAQ
    inner = f"""<h1>Key concepts and basics</h1>
<p class="b-lede">The rules every number follows, how to sign in, and what to do when something looks wrong.</p>
<ul class="h-toc"><li><a href="#concepts">Key concepts</a></li><li><a href="#sign-in">Signing in</a></li><li><a href="#glossary">Glossary</a></li><li><a href="#faq">FAQ</a></li><li><a href="#trouble">Troubleshooting</a></li><li><a href="#api">API basics</a></li></ul>
<section id="concepts"><h2>Key concepts</h2>{_concepts(C.CONCEPTS)}</section>
<section id="sign-in"><h2>Signing in</h2>{_list(C.SIGN_IN)}</section>
<section id="glossary"><h2>Glossary</h2>{_glossary(C.SHARED_GLOSSARY)}</section>
<section id="faq"><h2>FAQ</h2>{_faq(faq)}</section>
<section id="trouble"><h2>Troubleshooting</h2>{_trouble(C.SHARED_TROUBLE)}</section>
<section id="api"><h2>API basics</h2>{_list(C.API_BASICS)}</section>
{_contact()}"""
    body = _shell(inner, " / Key concepts")
    ld = [{"@context": "https://schema.org", "@type": "WebPage", "name": "Key concepts and basics",
           "url": f"{base}/{SLUG}/basics", "description": DESCRIPTION}, _faq_ld(faq)]
    return "Key concepts and basics", DESCRIPTION, body, ld


def guide_page(slug: str, base: str):
    audience = C.AUDIENCE_OF_SLUG[slug]
    g = C.GUIDES[audience]
    url = f"{base}/{SLUG}/{slug}"
    faq = g["faq"] + C.SHARED_FAQ[:3]
    trouble = g["trouble"] + C.SHARED_TROUBLE[:3]
    tasks = "".join(_task(t) for t in g["tasks"])
    task_links = "".join(f'<li><a href="#task-{_e(t["id"])}">{_e(t["title"])}</a></li>' for t in g["tasks"])
    other = "".join(f'<li><a class="u" href="/{SLUG}/{C.SLUGS[a]}">{_e(C.GUIDES[a]["name"])}</a></li>'
                    for a in C.SLUGS if a != audience)
    inner = f"""<h1>Guide: {_e(g['name'])}</h1>
<p class="b-lede">Built for {_e(g['who'])}</p>
<ul class="h-toc"><li><a href="#start">Getting started</a></li><li><a href="#concepts">Key concepts</a></li><li><a href="#tasks">How to</a></li><li><a href="#pages">Pages</a></li><li><a href="#api">API and connector</a></li><li><a href="#glossary">Glossary</a></li><li><a href="#faq">FAQ</a></li><li><a href="#trouble">Troubleshooting</a></li></ul>
<section id="start"><h2>Getting started</h2>
<p>This workspace answers three questions:</p>{_list(g['questions'])}
<h3>Your first ten minutes</h3>{_steps(g['start'])}
<p>You will see a short tip card the first time you open each page. Close it with Got it. Replay it any time from the Help menu.</p></section>
<section id="concepts"><h2>Key concepts</h2>{_concepts(g['concepts'] + C.CONCEPTS[:3])}
<p><a class="u" href="/{SLUG}/basics">Read all shared concepts</a>.</p></section>
<section id="tasks"><h2>How to</h2><ul>{task_links}</ul>{tasks}</section>
<section id="pages"><h2>Pages in your workspace</h2>{_tabs_table(audience)}</section>
<section id="api"><h2>API and connector equivalents</h2>
<p>Everything on a page is also available over the API. Use these when you want to script it, schedule it or ask an AI assistant.</p>
{_api_table(g)}{_list(C.API_BASICS)}</section>
<section id="glossary"><h2>Glossary</h2>{_glossary(g['glossary'] + C.SHARED_GLOSSARY)}</section>
<section id="faq"><h2>FAQ</h2>{_faq(faq)}</section>
<section id="trouble"><h2>Troubleshooting</h2>{_trouble(trouble)}</section>
{_contact()}
<section><h2>Other teams</h2><ul>{other}</ul></section>"""
    body = _shell(inner, f" / {_e(g['name'])}")
    ld = [{"@context": "https://schema.org", "@type": "WebPage", "name": f"Guide: {g['name']}", "url": url,
           "description": f"Step-by-step guide for {g['who']}"},
          _faq_ld(faq)] + [_howto_ld(t, url) for t in g["tasks"]] + [
          {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
              {"@type": "ListItem", "position": 1, "name": "Employed", "item": base + "/"},
              {"@type": "ListItem", "position": 2, "name": "Help", "item": f"{base}/{SLUG}"},
              {"@type": "ListItem", "position": 3, "name": g["name"], "item": url}]}]
    return f"Guide: {g['name']}", f"Step-by-step guide for {g['who']}", body, ld


def llms_lines(base: str) -> str:
    out = [f"- [Help]({base}/{SLUG}): guides for each hiring-intelligence workspace\n",
           f"- [Key concepts and basics]({base}/{SLUG}/basics): fact and deduction, freshness, panel history, glossary, FAQ\n"]
    for a, s in C.SLUGS.items():
        g = C.GUIDES[a]
        out.append(f"- [Guide: {g['name']}]({base}/{SLUG}/{s}): {len(g['tasks'])} step-by-step tasks, "
                   "glossary, FAQ, troubleshooting, API equivalents\n")
    return "".join(out)


def sitemap_paths() -> list:
    return [f"/{SLUG}", f"/{SLUG}/basics"] + [f"/{SLUG}/{s}" for s in C.SLUGS.values()]


# ---------------------------------------------------------------------------------------
# In-product help (signed in). Only the caller's own audience's content is returned.
# ---------------------------------------------------------------------------------------
def tabs_for(audience: str) -> list:
    """Tab ids whose help belongs to this audience: its own pages plus the shared tools."""
    return [t for t, (a, _l, _p) in C.TABS.items() if a in (audience, None)]


def payload(audience: str) -> dict:
    """The help data for one audience. Never includes another audience's tabs or guide."""
    if audience not in C.GUIDES:
        raise KeyError(audience)
    g = C.GUIDES[audience]
    tabs = tabs_for(audience)
    return {
        "audience": audience, "name": g["name"], "slug": C.SLUGS[audience],
        "guide_url": f"/{SLUG}/{C.SLUGS[audience]}", "basics_url": f"/{SLUG}/basics",
        "support": C.SUPPORT_EMAIL,
        "tabs": {t: dict(C.TAB_HELP[t], label=C.TABS[t][1], purpose=C.TABS[t][2],
                         guide=f"/{SLUG}/{C.SLUGS[audience]}#pages") for t in tabs},
        "cards": C.CARD_HELP,
        "tasks": [{"id": t["id"], "title": t["title"], "time": t["time"]} for t in g["tasks"]],
    }


CENTER_JS = r"""
(function(){
  if (window.__guaqHelp) return; window.__guaqHelp = true;
  var H = null, loading = false, lastTab = "", seenKey = "guaq.help.seen.";
  function $(id){ return document.getElementById(id); }
  function esc(s){ return String(s == null ? "" : s).replace(/[&<>"']/g, function(c){ return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]; }); }
  var css = document.createElement("style");
  css.textContent = ".gh-q{margin-left:8px;width:24px;height:24px;border-radius:50%;border:1.5px solid var(--ink,#14110F);background:var(--surface,#fff);color:var(--ink,#14110F);font:800 13px/1 inherit;cursor:pointer;padding:0;flex:none;display:inline-grid;place-items:center}" +
    ".gh-q:hover,.gh-q[aria-expanded=true]{background:var(--lime,#CCFF33);color:#14110F}.gh-q:focus-visible,.gh-btn:focus-visible{outline:3px solid var(--violet,#6C3BF4);outline-offset:2px}" +
    ".gh-pop{position:fixed;z-index:2147483000;max-width:min(360px,calc(100vw - 24px));background:var(--surface,#fff);color:var(--text,#14110F);border:2px solid var(--ink,#14110F);box-shadow:5px 5px 0 rgba(20,17,15,.2);padding:14px 16px;font-size:14px;line-height:1.5}" +
    ".gh-pop h4{margin:0 0 6px;font-size:15px}.gh-pop dl{margin:0}.gh-pop dt{font-weight:800;margin-top:8px}.gh-pop dd{margin:0}.gh-pop a{color:var(--link,#4A2FB8);font-weight:700}" +
    ".gh-coach{border:2px solid var(--ink,#14110F);background:var(--surface,#fff);color:var(--text,#14110F);padding:14px 16px;margin:0 0 14px;box-shadow:4px 4px 0 var(--lime,#CCFF33)}" +
    ".gh-coach h4{margin:0 0 4px;font-size:16px}.gh-coach p{margin:0 0 8px;max-width:none}.gh-coach ol{margin:0 0 10px;padding-left:20px}.gh-coach li{margin:3px 0}" +
    ".gh-row{display:flex;flex-wrap:wrap;gap:8px}.gh-btn{border:2px solid var(--ink,#14110F);background:var(--surface,#fff);color:var(--text,#14110F);padding:7px 12px;font-weight:700;font-size:14px;cursor:pointer;min-height:36px;text-decoration:none;display:inline-block}" +
    ".gh-btn.primary{background:var(--lime,#CCFF33);color:#14110F}.gh-next{margin-top:8px;font-size:13.5px;color:var(--muted,#544F47)}" +
    ".gh-menu{position:fixed;z-index:2147483000;right:12px;top:56px;min-width:240px;max-width:calc(100vw - 24px);background:var(--surface,#fff);color:var(--text,#14110F);border:2px solid var(--ink,#14110F);box-shadow:5px 5px 0 rgba(20,17,15,.2);padding:6px}" +
    ".gh-menu button,.gh-menu a{display:block;width:100%;text-align:left;border:0;background:none;color:inherit;padding:10px 12px;font:600 14px/1.3 inherit;cursor:pointer;text-decoration:none;min-height:40px}.gh-menu button:hover,.gh-menu a:hover{background:var(--surface-2,#F3EFE3)}.gh-menu hr{border:0;border-top:1px solid var(--line-soft,#ccc);margin:4px 0}" +
    "@media (max-width:560px){.gh-menu{left:12px;right:12px}}";
  document.head.appendChild(css);

  function tab(){ return (window.IA && window.IA.tab) || ""; }
  function section(){ var t = tab(); return t ? document.querySelector("#intelScreen [data-itab='" + t + "']") : null; }
  function load(){
    if (H || loading || typeof window.authFetch !== "function") return Promise.resolve(H);
    loading = true;
    // A locked seat gets its own audience from the server. Staff pick the workspace on screen.
    var q = (window.IA && !window.IA.locked) ? "?persona=" + encodeURIComponent(window.IA.persona || "quant") : "";
    return window.authFetch("/api/help" + q).then(function(r){ return r.ok ? r.json() : null; }).then(function(d){
      H = d && d.tabs ? d : null; loading = false; return H;
    }).catch(function(){ loading = false; return null; });
  }
  function seen(t){ try { return localStorage.getItem(seenKey + t) === "1"; } catch (e) { return false; } }
  function mark(t, v){ try { if (v) localStorage.setItem(seenKey + t, "1"); else localStorage.removeItem(seenKey + t); } catch (e) {} }

  function closePop(){ var p = document.querySelector(".gh-pop"); if (p) { var b = p._btn; p.remove(); if (b) { b.setAttribute("aria-expanded", "false"); try { b.focus(); } catch (e) {} } } }
  function place(pop, anchor){
    var r = anchor.getBoundingClientRect(), vw = window.innerWidth, vh = window.innerHeight;
    var w = pop.offsetWidth, h = pop.offsetHeight;
    pop.style.left = Math.max(12, Math.min(vw - w - 12, r.left)) + "px";
    pop.style.top = (r.bottom + 8 + h < vh ? r.bottom + 8 : Math.max(12, r.top - h - 8)) + "px";
  }
  function cardKey(btn){
    var h = btn.parentNode.querySelector(".sec-h") || btn.parentNode;
    var c = h.cloneNode(true); Array.prototype.forEach.call(c.querySelectorAll("button,.ia-tag"), function(n){ n.remove(); });
    return c.textContent.trim().toLowerCase();
  }
  function openCard(btn){
    var open = document.querySelector(".gh-pop"); closePop(); if (open && open._btn === btn) return;
    var t = tab(), th = (H.tabs[t] || {}), key = cardKey(btn), ch = H.cards[key] || null, own = ch || th;
    var title = ch ? key.charAt(0).toUpperCase() + key.slice(1) : (th.label || "This page");
    var pop = document.createElement("div"); pop.className = "gh-pop"; pop.setAttribute("role", "dialog"); pop.setAttribute("aria-label", "About " + title);
    pop.innerHTML = "<h4>" + esc(title) + "</h4><dl><dt>What it measures</dt><dd>" + esc(own.measures || th.measures || "") + "</dd><dt>Where it comes from</dt><dd>" + esc(own.source || th.source || "") +
      "</dd><dt>Watch out</dt><dd>" + esc(own.caveat || th.caveat || "") + "</dd></dl><p style='margin:10px 0 0'><a href='" + esc(H.guide_url) + "' target='_blank' rel='noopener'>Open the guide</a></p>";
    pop._btn = btn; document.body.appendChild(pop); btn.setAttribute("aria-expanded", "true"); place(pop, btn);
  }
  document.addEventListener("keydown", function(e){ if (e.key === "Escape") { closePop(); closeMenu(); } });
  document.addEventListener("click", function(e){
    var t = e.target;
    if (t.closest && (t.closest(".gh-pop") || t.closest(".gh-q") || t.closest(".gh-menu") || t.closest("#iaHelpBtn"))) return;
    closePop(); closeMenu();
  });

  function decorate(){
    if (!H) return; var sec = section(); if (!sec) return;
    var heads = sec.querySelectorAll(".ia-cardhead, .card > .sec-h");
    Array.prototype.forEach.call(heads, function(h){
      if (h.querySelector(".gh-q")) return;
      var b = document.createElement("button"); b.type = "button"; b.className = "gh-q"; b.textContent = "?";
      var nm = (h.querySelector(".sec-h") || h).textContent.trim();
      b.setAttribute("aria-label", "About " + (nm || "this card")); b.setAttribute("aria-expanded", "false");
      b.onclick = function(e){ e.stopPropagation(); openCard(b); };
      h.appendChild(b);
    });
    var th = H.tabs[tab()] || {};
    Array.prototype.forEach.call(sec.querySelectorAll(".ia-empty"), function(el){
      if (el.querySelector(".gh-next") || !th.empty) return;
      var d = document.createElement("div"); d.className = "gh-next";
      d.innerHTML = "What to do next: " + esc(th.empty) + " <a href='" + esc(H.guide_url) + "' target='_blank' rel='noopener'>Open the guide</a>";
      el.appendChild(d);
    });
  }

  function coach(force){
    if (!H) return; var t = tab(), th = H.tabs[t], sec = section();
    if (!th || !sec || !th.first) return;
    var old = sec.querySelector(".gh-coach"); if (old) old.remove();
    if (!force && seen(t)) return;
    var el = document.createElement("aside"); el.className = "gh-coach"; el.setAttribute("role", "region"); el.setAttribute("aria-label", "First time on " + th.label);
    el.innerHTML = "<h4>First time on " + esc(th.label) + "?</h4><p>" + esc(th.purpose) + "</p><ol>" + th.first.map(function(s){ return "<li>" + esc(s) + "</li>"; }).join("") +
      "</ol><div class='gh-row'><button type='button' class='gh-btn primary' data-a='ok'>Got it</button><button type='button' class='gh-btn' data-a='tour'>Show me around</button><a class='gh-btn' href='" + esc(H.guide_url) + "' target='_blank' rel='noopener'>Open the guide</a></div>";
    el.querySelector("[data-a=ok]").onclick = function(){ mark(t, true); el.remove(); };
    el.querySelector("[data-a=tour]").onclick = function(){ mark(t, true); el.remove(); if (typeof window.iaTour === "function") window.iaTour(window.IA && window.IA.persona); };
    sec.insertBefore(el, sec.firstChild);
  }

  function closeMenu(){ var m = document.querySelector(".gh-menu"); if (m) { m.remove(); var b = $("iaHelpBtn"); if (b) b.setAttribute("aria-expanded", "false"); } }
  function menu(){
    if (document.querySelector(".gh-menu")) { closeMenu(); return; }
    var m = document.createElement("div"); m.className = "gh-menu"; m.setAttribute("role", "menu");
    var items = [["Tips for this page", function(){ coach(true); }], ["Take the full tour", function(){ if (typeof window.iaTour === "function") window.iaTour(window.IA && window.IA.persona); }]];
    m.innerHTML = "";
    items.forEach(function(it){ var b = document.createElement("button"); b.type = "button"; b.setAttribute("role", "menuitem"); b.textContent = it[0]; b.onclick = function(){ closeMenu(); it[1](); }; m.appendChild(b); });
    m.appendChild(document.createElement("hr"));
    [["Open the " + (H ? H.name : "") + " guide", H ? H.guide_url : "/help"], ["Key concepts and glossary", H ? H.basics_url : "/help/basics"]].forEach(function(l){
      var a = document.createElement("a"); a.setAttribute("role", "menuitem"); a.href = l[1]; a.target = "_blank"; a.rel = "noopener"; a.textContent = l[0]; m.appendChild(a); });
    var a2 = document.createElement("a"); a2.setAttribute("role", "menuitem"); a2.href = "mailto:" + (H ? H.support : "hello@guaqai.me"); a2.textContent = "Email support"; m.appendChild(a2);
    m.appendChild(document.createElement("hr"));
    var rs = document.createElement("button"); rs.type = "button"; rs.setAttribute("role", "menuitem"); rs.textContent = "Show all first-time tips again";
    rs.onclick = function(){ Object.keys((H && H.tabs) || {}).forEach(function(t){ mark(t, false); }); closeMenu(); coach(false); }; m.appendChild(rs);
    document.body.appendChild(m); $("iaHelpBtn").setAttribute("aria-expanded", "true"); var f = m.querySelector("button"); if (f) f.focus();
  }
  function addButton(){
    if ($("iaHelpBtn")) return; var tb = $("iaTourBtn"); if (!tb || !tb.parentNode) return;
    var b = document.createElement("button"); b.type = "button"; b.id = "iaHelpBtn"; b.className = "ia-btn ia-tourbtn"; b.textContent = "Help";
    b.setAttribute("aria-haspopup", "menu"); b.setAttribute("aria-expanded", "false"); b.onclick = function(e){ e.stopPropagation(); menu(); };
    tb.parentNode.insertBefore(b, tb.nextSibling);
  }

  var timer = null;
  function schedule(){ clearTimeout(timer); timer = setTimeout(function(){ addButton(); decorate(); }, 250); }
  function tick(){
    var screen = $("intelScreen"); if (!screen || screen.offsetParent === null) return;
    addButton();
    load().then(function(){
      var t = tab(); if (!t) return;
      if (t !== lastTab) { lastTab = t; setTimeout(function(){ coach(false); decorate(); }, 450); }
    });
  }
  setInterval(tick, 700);
  var mo = new MutationObserver(function(){ if (H) schedule(); });
  function observe(){ var s = $("intelScreen"); if (s) mo.observe(s, { childList: true, subtree: true }); else setTimeout(observe, 800); }
  observe();
  window.guaqHelp = { coach: coach, decorate: decorate, reload: function(){ H = null; return load(); } };
})();
"""

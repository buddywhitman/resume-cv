"""The interactive result widget of the hosted Employed connector (MCP Apps + ChatGPT Apps SDK).

ONE dependency-free HTML document renders every result the connector returns: job cards (with
an Apply link to the employer's own application page), a single posting, an employer hiring
profile, an employer list and a count. It is served as an MCP *resource* and referenced from
the tools' `_meta`, so a host that supports UI shows cards and a host that does not still gets
the full text result (the tools never depend on the widget).

TWO HOSTS, ONE FILE
-------------------
* Claude and any other MCP Apps host (SEP-1865, modelcontextprotocol/ext-apps): resource uri
  `ui://employed/results-v1`, mimeType `text/html;profile=mcp-app`, tool `_meta.ui.resourceUri`.
  The page talks JSON-RPC over postMessage to its parent: `ui/initialize`, then it receives
  `ui/notifications/tool-result` (a CallToolResult; we read `structuredContent`).
* ChatGPT (Apps SDK): the same HTML under `ui://employed/results-v1-skybridge` with mimeType
  `text/html+skybridge` and the tool's `_meta["openai/outputTemplate"]`. ChatGPT injects
  `window.openai` (toolOutput, theme) and fires `openai:set_globals` when they change.
The script below feeds on whichever source answers; both can be present and it does not matter.

SECURITY
--------
Everything from a tool result is rendered as text nodes, never as markup. Apply links are
only followed for http(s) URLs. The widget makes no network requests at all, so its CSP
declares no domains (`connectDomains` and `resourceDomains` empty): nothing can leave it.
"""
from __future__ import annotations

import os

WIDGET_URI = "ui://employed/results-v1"
WIDGET_URI_SKYBRIDGE = "ui://employed/results-v1-skybridge"
MIME_MCP_APP = "text/html;profile=mcp-app"
MIME_SKYBRIDGE = "text/html+skybridge"

# Tools whose result the widget knows how to draw -> the short status text ChatGPT shows
# while the tool runs ("openai/toolInvocation/invoking") and when it is done ("invoked").
UI_TOOLS = {
    "search_jobs": ("Searching live job postings", "Found job postings"),
    "get_job": ("Opening the job posting", "Opened the job posting"),
    "list_companies": ("Finding hiring employers", "Found hiring employers"),
    "company_profile": ("Reading the employer's hiring profile", "Loaded the hiring profile"),
    "count_jobs": ("Counting matching jobs", "Counted matching jobs"),
    "get_my_feed": ("Ranking your feed", "Loaded your feed"),
    "list_my_applications": ("Opening your tracker", "Loaded your tracker"),
}

# Tools the widget itself calls (next page, employer profile, Save). An MCP Apps host only
# proxies a view's tools/call for a tool whose `_meta.ui.visibility` includes "app", and
# ChatGPT only for one with `openai/widgetAccessible`. Hosts with neither (Cursor, VS Code,
# Cline per MCPJam) get no such buttons rather than ones that do nothing.
APP_CALLABLE_TOOLS = frozenset({"search_jobs", "company_profile", "get_my_feed", "track_job"})

# Descriptive only. An earlier wording told the model "do not repeat the list"; Claude
# read that instruction in tool-adjacent metadata as a prompt injection and said so to
# the user, which is exactly what a marketplace review flags. State what the user sees,
# never what the model should do.
WIDGET_DESCRIPTION = (
    "Shows job posting cards (title, employer, location, seniority, how long ago it was "
    "posted, visa signal), each with an Apply link to the employer's own application page, "
    "or an employer hiring profile. These cards are visible to the user.")


def widget_domain() -> str:
    """Optional dedicated sandbox origin (`MCP_WIDGET_DOMAIN`, e.g. https://jobs.guaqai.me).
    Unset by default: hosts then use their own generated origin, which needs no verification."""
    return os.getenv("MCP_WIDGET_DOMAIN", "").strip()


def resource_meta(skybridge: bool) -> dict:
    """`_meta` of the resource itself: CSP (no external domains), description, border."""
    meta: dict = {
        "ui": {"csp": {"connectDomains": [], "resourceDomains": []}, "prefersBorder": True},
    }
    if skybridge:
        meta["openai/widgetDescription"] = WIDGET_DESCRIPTION
        meta["openai/widgetPrefersBorder"] = True
        meta["openai/widgetCSP"] = {"connect_domains": [], "resource_domains": []}
    dom = widget_domain()
    if dom:
        meta["ui"]["domain"] = dom
        if skybridge:
            meta["openai/widgetDomain"] = dom
    return meta


def list_resources() -> list:
    return [
        {"uri": WIDGET_URI, "name": "employed-results", "title": "Employed results view",
         "description": "Job cards and employer hiring profile for Employed tool results.",
         "mimeType": MIME_MCP_APP, "_meta": resource_meta(False)},
        {"uri": WIDGET_URI_SKYBRIDGE, "name": "employed-results-chatgpt",
         "title": "Employed results view (ChatGPT)",
         "description": "Same view, delivered with the ChatGPT Apps SDK content type.",
         "mimeType": MIME_SKYBRIDGE, "_meta": resource_meta(True)},
    ]


def read_resource(uri: str):
    """The resources/read result for a widget uri, or None if the uri is not ours."""
    if uri == WIDGET_URI:
        return {"contents": [{"uri": uri, "mimeType": MIME_MCP_APP, "text": WIDGET_HTML,
                              "_meta": resource_meta(False)}]}
    if uri == WIDGET_URI_SKYBRIDGE:
        return {"contents": [{"uri": uri, "mimeType": MIME_SKYBRIDGE, "text": WIDGET_HTML,
                              "_meta": resource_meta(True)}]}
    return None


def tool_ui_meta(tool_name: str) -> dict:
    """The `_meta` to merge into a tool descriptor so both hosts attach the widget."""
    if tool_name not in UI_TOOLS and tool_name not in APP_CALLABLE_TOOLS:
        return {}
    if tool_name not in UI_TOOLS:
        # Callable from the view but drawing nothing of its own (track_job).
        return {"ui": {"visibility": ["model", "app"]}, "openai/widgetAccessible": True}
    invoking, invoked = UI_TOOLS[tool_name]
    return {
        "ui": {"resourceUri": WIDGET_URI, "visibility": ["model", "app"]},
        "ui/resourceUri": WIDGET_URI,  # deprecated flat key, still read by older hosts
        "openai/outputTemplate": WIDGET_URI_SKYBRIDGE,
        "openai/toolInvocation/invoking": invoking,
        "openai/toolInvocation/invoked": invoked,
        "openai/widgetAccessible": tool_name in APP_CALLABLE_TOOLS,
    }


WIDGET_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>Employed results</title>
<style>
:root{--bg:#FFF9EC;--surface:#fff;--ink:#14110F;--muted:#5d564c;--line:#14110F;--lime:#CCFF33;
  --chip:#f1ead9;--ok:#1f6b2a;--warn:#8a5a00;--bar:#CCFF33;--r:12px}
:root[data-theme=dark]{--bg:#14110F;--surface:#211D19;--ink:#FFF9EC;--muted:#bdb4a6;--line:#FFF9EC;
  --chip:#332d26;--ok:#8be39a;--warn:#f2c46b;--bar:#CCFF33}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#14110F;--surface:#211D19;
  --ink:#FFF9EC;--muted:#bdb4a6;--line:#FFF9EC;--chip:#332d26;--ok:#8be39a;--warn:#f2c46b}}
*{box-sizing:border-box}
html,body{margin:0;background:transparent;color:var(--ink);
  font:14px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
#app{padding:10px;max-width:100%;overflow-wrap:anywhere}
.hd{display:flex;align-items:baseline;justify-content:space-between;gap:8px;flex-wrap:wrap;margin:2px 2px 10px}
.hd h1{font-size:15px;margin:0;font-weight:800}
.hd .sub{color:var(--muted);font-size:12px}
.card{background:var(--surface);border:1.5px solid var(--line);border-radius:var(--r);
  padding:12px 14px;margin:0 0 10px;box-shadow:2px 2px 0 rgba(20,17,15,.14)}
.card .t{font-weight:700;font-size:15px;margin:0 0 2px}
.card .co{color:var(--muted);margin:0 0 8px}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 10px}
.chip{background:var(--chip);border-radius:999px;padding:2px 9px;font-size:12px;white-space:nowrap}
.chip.ok{color:var(--ok);font-weight:600}.chip.warn{color:var(--warn)}
.row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.btn{display:inline-block;border:1.5px solid var(--line);border-radius:8px;padding:6px 12px;font:inherit;
  font-weight:700;font-size:13px;cursor:pointer;text-decoration:none;color:var(--ink);background:transparent}
.btn.primary{background:var(--lime);color:#14110F}
.btn:focus-visible{outline:3px solid var(--ink);outline-offset:2px}
.stat{display:flex;gap:18px;flex-wrap:wrap;margin:0 0 12px}
.stat div b{display:block;font-size:22px;line-height:1.1}.stat div span{color:var(--muted);font-size:12px}
h2{font-size:13px;margin:14px 2px 6px}
.bars{display:grid;gap:5px}
.bar{display:grid;grid-template-columns:minmax(70px,32%) 1fr auto;gap:8px;align-items:center;font-size:12px}
.bar i{display:block;height:9px;border-radius:5px;background:var(--bar);border:1px solid var(--line)}
.bar em{font-style:normal;color:var(--muted)}
.big{font-size:34px;font-weight:800}
.empty{color:var(--muted);padding:14px 4px}
ul.plain{list-style:none;margin:0;padding:0}ul.plain li{padding:4px 0;border-bottom:1px dashed var(--chip)}
@media (max-width:420px){.card{padding:10px}.bar{grid-template-columns:1fr auto}.bar i{grid-column:1/-1;order:3}}
</style>
</head>
<body>
<div id="app" role="region" aria-label="Employed results"><div class="empty">Loading results</div></div>
<script>
(function () {
  "use strict";
  var app = document.getElementById("app");
  var nextId = 1, pending = {}, hostReady = false, hostCaps = {}, lastData = null, backData = null;

  /* ---------- tiny DOM helper: text nodes only, never markup strings ---------- */
  function h(tag, attrs, kids) {
    var el = document.createElement(tag);
    if (attrs) Object.keys(attrs).forEach(function (k) {
      if (k === "class") el.className = attrs[k];
      else if (k === "text") el.textContent = attrs[k];
      else el.setAttribute(k, attrs[k]);
    });
    (kids || []).forEach(function (c) { if (c) el.appendChild(c); });
    return el;
  }
  function txt(s) { return document.createTextNode(String(s)); }

  /* ---------- host bridge (MCP Apps postMessage + ChatGPT window.openai) ---------- */
  function send(msg) { try { window.parent.postMessage(msg, "*"); } catch (e) {} }
  function request(method, params) {
    var id = nextId++;
    return new Promise(function (resolve, reject) {
      pending[id] = { resolve: resolve, reject: reject };
      send({ jsonrpc: "2.0", id: id, method: method, params: params });
      setTimeout(function () { if (pending[id]) { delete pending[id]; reject(new Error("timeout")); } }, 4000);
    });
  }
  function notify(method, params) { send({ jsonrpc: "2.0", method: method, params: params || {} }); }

  function setTheme(t) {
    if (t === "dark" || t === "light") document.documentElement.setAttribute("data-theme", t);
  }

  function openLink(url) {
    if (!/^https?:\/\//i.test(url)) return;
    if (window.openai && typeof window.openai.openExternal === "function") {
      try { window.openai.openExternal({ href: url }); return; } catch (e) {}
    }
    if (hostReady) {
      request("ui/open-link", { url: url }).catch(function () { window.open(url, "_blank", "noopener"); });
      return;
    }
    window.open(url, "_blank", "noopener");
  }
  function canFollowUp() {
    return !!(window.openai && typeof window.openai.sendFollowUpMessage === "function") || hostReady;
  }
  function followUp(prompt) {
    if (window.openai && typeof window.openai.sendFollowUpMessage === "function") {
      try { window.openai.sendFollowUpMessage({ prompt: prompt }); return; } catch (e) {}
    }
    request("ui/message", { role: "user", content: { type: "text", text: prompt } }).catch(function () {});
  }
  /* Calling a tool from the view: ChatGPT's window.openai.callTool, or tools/call proxied by
     an MCP Apps host that declared serverTools. Neither -> the action is not offered. */
  function canCall() {
    return !!(window.openai && typeof window.openai.callTool === "function") ||
      !!(hostReady && hostCaps && hostCaps.serverTools);
  }
  function callTool(name, args) {
    var p = (window.openai && typeof window.openai.callTool === "function")
      ? Promise.resolve(window.openai.callTool(name, args || {}))
      : request("tools/call", { name: name, arguments: args || {} });
    return p.then(function (r) {
      if (r && r.isError) throw new Error(((r.content || [])[0] || {}).text || "failed");
      return (r && (r.structuredContent || parseText(r.content))) || r;
    });
  }
  /* One action, whichever way the host supports it: call the tool and draw the result here,
     else ask the model in a follow-up message. Returns null when neither works. */
  function action(label, tool, args, prompt, onResult) {
    if (!canCall() && !canFollowUp()) return null;
    var b = h("button", { class: "btn", type: "button", text: label });
    b.addEventListener("click", function () {
      if (canCall()) {
        b.disabled = true;
        callTool(tool, args).then(function (d) { b.disabled = false; onResult(d, b); })
          .catch(function () { b.disabled = false; if (canFollowUp()) followUp(prompt); });
      } else followUp(prompt);
    });
    return b;
  }
  function showProfile(d) { backData = lastData; render(d, true); }

  window.addEventListener("message", function (ev) {
    var m = ev.data;
    if (!m || m.jsonrpc !== "2.0") return;
    if (m.id != null && pending[m.id] && (("result" in m) || ("error" in m))) {
      var p = pending[m.id]; delete pending[m.id];
      if (m.error) p.reject(new Error(m.error.message || "error")); else p.resolve(m.result);
      return;
    }
    if (m.method === "ui/notifications/tool-result") {
      var r = m.params || {};
      render(r.structuredContent || parseText(r.content));
    } else if (m.method === "ui/notifications/host-context-changed") {
      applyContext(m.params);
    }
  });
  window.addEventListener("openai:set_globals", function (ev) {
    var g = (ev && ev.detail && ev.detail.globals) || window.openai || {};
    if (g.theme) setTheme(g.theme);
    if (g.toolOutput) render(g.toolOutput);
  });

  function parseText(content) {
    try { return JSON.parse((content || [])[0].text); } catch (e) { return null; }
  }
  function applyContext(ctx) { if (ctx && ctx.theme) setTheme(ctx.theme); }

  function start() {
    if (window.openai) {
      if (window.openai.theme) setTheme(window.openai.theme);
      if (window.openai.toolOutput) render(window.openai.toolOutput);
    }
    request("ui/initialize", {
      protocolVersion: "2026-01-26",
      appInfo: { name: "employed-results", version: "1.0.0" },
      appCapabilities: { availableDisplayModes: ["inline"] }
    }).then(function (res) {
      hostReady = true;
      hostCaps = (res && res.hostCapabilities) || {};
      applyContext(res && res.hostContext);
      if (lastData) render(lastData, true);   // the actions this host supports are known now
      notify("ui/notifications/initialized");
    }).catch(function () { /* not an MCP Apps host (ChatGPT injects window.openai instead) */ });
  }

  /* ---------- formatting ---------- */
  function age(iso) {
    if (!iso) return "";
    var t = Date.parse(iso); if (isNaN(t)) return "";
    var d = Math.floor((Date.now() - t) / 86400000);
    if (d <= 0) return "Posted today";
    if (d === 1) return "Posted yesterday";
    if (d < 60) return "Posted " + d + " days ago";
    return "Posted " + Math.round(d / 30) + " months ago";
  }
  function nice(s) { return String(s || "").replace(/_/g, " "); }
  function visaChip(j) {
    if (j.visa_supported === true) return h("span", { class: "chip ok", text: "Visa sponsorship stated" });
    if (j.visa_supported === false) return h("span", { class: "chip warn", text: "No visa sponsorship" });
    if (typeof j.visa_likelihood === "number" && j.visa_likelihood >= 0.5)
      return h("span", { class: "chip", text: "Visa sponsorship likely (inferred)" });
    return null;
  }

  function jobCard(j, withDetail) {
    var chips = [];
    if (j.location) chips.push(h("span", { class: "chip", text: place(j.location) }));
    var lvl = j.seniority_label || nice(j.role_type);
    if (typeof j.match === "number") chips.push(h("span", { class: "chip ok", text: j.match + "% match" }));
    if (lvl) chips.push(h("span", { class: "chip", text: lvl }));
    if (j.work_arrangement && j.work_arrangement !== "unspecified")
      chips.push(h("span", { class: "chip", text: nice(j.work_arrangement) }));
    if (j.employment_type) chips.push(h("span", { class: "chip", text: nice(j.employment_type) }));
    if (typeof j.yoe_min === "number") chips.push(h("span", { class: "chip", text: j.yoe_min + "+ yrs" }));
    var a = age(j.posted_at); if (a) chips.push(h("span", { class: "chip", text: a }));
    chips.push(visaChip(j));
    var actions = [];
    if (j.url && /^https?:\/\//i.test(j.url)) {
      var apply = h("a", { class: "btn primary", href: j.url, target: "_blank", rel: "noopener noreferrer", text: "Apply" });
      apply.addEventListener("click", function (e) { e.preventDefault(); openLink(j.url); });
      actions.push(apply);
    }
    if (j.id != null && canCall()) {
      var save = h("button", { class: "btn", type: "button", text: j._saved ? "Saved" : "Save" });
      save.addEventListener("click", function () {
        save.disabled = true;
        callTool("track_job", { job_id: j.id, status: "saved" })
          .then(function () { j._saved = true; save.textContent = "Saved"; })
          .catch(function () { save.disabled = false; save.textContent = "Sign in to save"; });
      });
      actions.push(save);
    }
    if (j.company) {
      actions.push(action("Employer profile", "company_profile", { name: j.company },
        "Show the hiring profile of " + j.company + ".", function (d) { showProfile(d); }));
    }
    var kids = [h("div", { class: "t", text: j.title || "Untitled role" }),
                h("div", { class: "co", text: j.company || "" }),
                h("div", { class: "chips" }, chips)];
    if (withDetail && j.tech_stack && j.tech_stack.length)
      kids.push(h("div", { class: "chips" }, j.tech_stack.slice(0, 14).map(function (s) { return h("span", { class: "chip", text: s }); })));
    kids.push(h("div", { class: "row" }, actions));
    return h("div", { class: "card" }, kids);
  }

  function bars(title, obj, limit) {
    var keys = Object.keys(obj || {}).sort(function (a, b) { return obj[b] - obj[a]; }).slice(0, limit || 8);
    if (!keys.length) return null;
    var max = obj[keys[0]] || 1;
    var rows = keys.map(function (k) {
      var w = Math.max(3, Math.round(100 * obj[k] / max));
      var bar = h("i", {}); bar.style.width = w + "%";
      return h("div", { class: "bar" }, [h("span", { text: nice(k) }), bar, h("em", { text: String(obj[k]) })]);
    });
    return h("div", {}, [h("h2", { text: title }), h("div", { class: "bars" }, rows)]);
  }

  /* ---------- views ---------- */
  function view(d) {
    if (!d || typeof d !== "object") return h("div", { class: "empty", text: "Results are shown in the conversation." });
    if (Array.isArray(d.jobs)) {
      if (!d.jobs.length) return h("div", { class: "empty", text: "No live postings matched these filters. Try widening them." });
      var kids = [h("div", { class: "hd" }, [h("h1", { text: d.jobs.length + " live role" + (d.jobs.length === 1 ? "" : "s") }),
                                              h("span", { class: "sub", text: "Apply opens the employer's own page" })])];
      d.jobs.forEach(function (j) { kids.push(jobCard(j, false)); });
      var more = null;
      function append(nd) {
        if (!nd || !Array.isArray(nd.jobs)) return;
        d.jobs = d.jobs.concat(nd.jobs); d.has_more = nd.has_more;
        d.next_cursor = nd.next_cursor; d.next_page = nd.next_page; render(d, true);
      }
      if (d.has_more && d.next_cursor != null)
        more = action("Show more roles", "search_jobs", Object.assign({}, d.filters || {}, { cursor: d.next_cursor }),
          "Show the next page of these results (cursor " + d.next_cursor + ").", append);
      else if (d.has_more && d.next_page != null)
        more = action("Show more roles", "get_my_feed", { page: d.next_page },
          "Show the next page of my feed.", append);
      if (more) kids.push(h("div", { class: "row" }, [more]));
      if (d.note) kids.push(h("div", { class: "empty", text: d.note }));
      return h("div", {}, kids);
    }
    if (d.id != null && d.title) return jobCard(d, true);
    if (Array.isArray(d.companies)) {
      var items = d.companies.slice(0, 40).map(function (c) {
        var b = action("Profile", "company_profile", { name: c.company },
          "Show the hiring profile of " + c.company + ".", function (pd) { showProfile(pd); });
        return h("div", { class: "card" }, [h("div", { class: "row", style: "justify-content:space-between" },
          [h("div", {}, [h("div", { class: "t", text: c.company }), h("div", { class: "co", text: (c.open_roles || 0) + " open roles" })]), b])]);
      });
      return h("div", {}, [h("div", { class: "hd" }, [h("h1", { text: "Employers hiring now" })])].concat(items));
    }
    if (Array.isArray(d.applications)) {
      if (!d.applications.length) return h("div", { class: "empty", text: "Nothing saved yet. Save a role from search results or your feed." });
      var rows = [h("div", { class: "hd" }, [h("h1", { text: d.applications.length + " tracked role" + (d.applications.length === 1 ? "" : "s") })])];
      d.applications.forEach(function (a) {
        var ch = [h("span", { class: "chip ok", text: a.status_label || nice(a.status) })];
        if (a.location) ch.push(h("span", { class: "chip", text: place(a.location) }));
        var up = a.updated_at ? age(a.updated_at).replace("Posted", "Updated") : "";
        if (up) ch.push(h("span", { class: "chip", text: up }));
        var acts = [];
        if (a.url && /^https?:\/\//i.test(a.url)) {
          var open = h("a", { class: "btn", href: a.url, target: "_blank", rel: "noopener noreferrer", text: "Open posting" });
          open.addEventListener("click", function (e) { e.preventDefault(); openLink(a.url); });
          acts.push(open);
        }
        rows.push(h("div", { class: "card" }, [h("div", { class: "t", text: a.title || "Role no longer listed" }),
          h("div", { class: "co", text: a.company || "" }), h("div", { class: "chips" }, ch), h("div", { class: "row" }, acts)]));
      });
      return h("div", {}, rows);
    }
    if (typeof d.count === "number")
      return h("div", { class: "card" }, [h("div", { class: "big", text: d.count.toLocaleString() }), h("div", { class: "co", text: "live postings match" })]);
    if (d.company && (d.seniority_mix || d.function_mix || d.open_roles != null)) {
      var s = [h("div", {}, [h("b", { text: String(d.open_roles != null ? d.open_roles : "-") }), h("span", { text: "open roles" })])];
      if (d.avg_days_open != null) s.push(h("div", {}, [h("b", { text: String(d.avg_days_open) }), h("span", { text: "avg days open" })]));
      if (d.distinct_locations != null) s.push(h("div", {}, [h("b", { text: String(d.distinct_locations) }), h("span", { text: "locations" })]));
      var out = [h("div", { class: "card" }, [h("div", { class: "t", text: d.company }), h("div", { class: "co", text: "Hiring profile from live postings" }), h("div", { class: "stat" }, s),
                 bars("Seniority", d.seniority_mix), bars("Functions", d.function_mix), bars("Top cities", d.top_cities), bars("Technologies", d.tech_stack, 10)])];
      if (d.longest_open_roles && d.longest_open_roles.length) {
        var li = d.longest_open_roles.slice(0, 6).map(function (r) {
          return h("li", { text: (r.title || "") + (r.location ? " (" + place(r.location) + ")" : "") + (r.days_open != null ? " - open " + r.days_open + " days" : "") });
        });
        out.push(h("div", { class: "card" }, [h("h2", { text: "Longest-open roles" }), h("ul", { class: "plain" }, li)]));
      }
      return h("div", {}, out);
    }
    return h("div", { class: "empty", text: "Results are shown in the conversation." });
  }

  var lastHeight = 0;
  function reportSize() {
    var ht = Math.ceil(document.documentElement.getBoundingClientRect().height);
    if (ht === lastHeight) return; lastHeight = ht;
    notify("ui/notifications/size-changed", { width: Math.ceil(document.documentElement.scrollWidth), height: ht });
    if (window.openai && typeof window.openai.notifyIntrinsicHeight === "function") {
      try { window.openai.notifyIntrinsicHeight(ht); } catch (e) {}
    }
  }
  // Some boards send empty address parts ("London, , United Kingdom").
  function place(s) {
    return String(s).split(",").map(function (p) { return p.trim(); }).filter(Boolean).join(", ");
  }
  function render(d, keepBack) {
    if (!d) return;
    if (!keepBack) backData = null;
    lastData = d;
    while (app.firstChild) app.removeChild(app.firstChild);
    if (backData && backData !== d) {
      var prev = backData;
      var back = h("button", { class: "btn", type: "button", text: "Back to results" });
      back.addEventListener("click", function () { backData = null; render(prev, true); });
      app.appendChild(h("div", { class: "row", style: "margin:0 0 10px" }, [back]));
    }
    app.appendChild(view(d));
    reportSize();
  }
  if (window.ResizeObserver) new ResizeObserver(reportSize).observe(document.documentElement);
  start();
})();
</script>
</body>
</html>
"""

"""Body copy of the two public pages marketplaces ask for: the connector documentation
(/connectors) and the support page (/support).

Pure content, no request handling: dashboard.py wraps these in the site shell the legal pages
use. The tool list is generated from the same definitions the MCP server serves, so the page
cannot drift from what a connected client actually sees.
"""
from __future__ import annotations

import html
import json
import re

import guaq_mcp
import public_numbers
import mcp_transport

_BOARDS = public_numbers.boards_phrase()

SUPPORT_EMAIL = "support@guaqai.me"
PRIVACY_EMAIL = "privacy@guaqai.me"
PLUGIN_REPO = "https://github.com/Guaq-AI/employed-plugins"

# Prompts that exercise the connector end to end. Also the review/screenshot script.
EXAMPLE_PROMPTS = [
    "Find entry-level software engineering jobs in Bengaluru that were posted this week.",
    "Which employers are hiring remote data engineers right now, and how many roles does each have?",
    "Show me roles that state visa sponsorship for new graduates in the UK.",
    "Give me the hiring profile of Stripe: which seniority levels and technologies are they hiring for?",
    "How many open kubernetes roles are there in India compared with the US?",
    "Here is my CV. Set up my Employed profile from it, then show my best matches.",
    "Add Berlin and Amsterdam to my cities and say I would need visa sponsorship in Germany.",
    "Save the second role to my tracker, and mark the Stripe one as applied.",
]


def _trial_note() -> str:
    """One sentence about the free-plan trial while it runs (api_keys.FREE_TRIAL_*), else nothing."""
    import api_keys
    if not api_keys.free_trial_active():
        return ""
    import datetime
    last = datetime.date.fromisoformat(api_keys.FREE_TRIAL_ENDS) - datetime.timedelta(days=1)
    return (f" Until {last.day} {last:%B %Y}, free accounts can try it too: "
            f"{api_keys.FREE_TRIAL_CALLS} calls in total, no card needed.")


def _e(s) -> str:
    return html.escape(str(s), quote=True)


def _params_table(schema: dict) -> str:
    props = schema.get("properties") or {}
    if not props:
        return "<p>No parameters.</p>"
    required = set(schema.get("required") or [])
    rows = []
    for name, spec in props.items():
        kind = spec.get("type", "string")
        if spec.get("enum"):
            kind += ": " + ", ".join(spec["enum"])
        rows.append(f"<tr><td><code>{_e(name)}</code>{' (required)' if name in required else ''}</td>"
                    f"<td>{_e(kind)}</td><td>{_e(spec.get('description', ''))}</td></tr>")
    return ('<div class="tbl"><table><thead><tr><th>Parameter</th><th>Type</th><th>Description</th></tr></thead>'
            "<tbody>" + "".join(rows) + "</tbody></table></div>")


def connectors_page(base: str) -> tuple[str, str, str]:
    """(title, meta description, body html) for /connectors."""
    mcp_url = f"{base}/mcp"
    tools = []
    for t in mcp_transport.remote_tools():
        a = t["annotations"]
        notes = ["read-only" if a["readOnlyHint"] else "changes your Employed account",
                 "destructive" if a["destructiveHint"] else "not destructive",
                 "idempotent" if a["idempotentHint"] else "not idempotent",
                 "does not reach the open internet"]
        tools.append(
            f'<h3 id="tool-{_e(t["name"])}"><code>{_e(t["name"])}</code> ({_e(t["title"])})</h3>'
            f"<p>{_e(t['description'])} <em>Annotations: {', '.join(notes)}.</em></p>"
            f"{_params_table(t['inputSchema'])}")
    prompts = "".join(f"<li>{_e(p)}</li>" for p in EXAMPLE_PROMPTS)
    cfg = json.dumps({"mcpServers": {"employed": {"url": mcp_url}}}, indent=2)
    body = f"""
<h1>Employed connector for Claude, ChatGPT and other AI assistants</h1>
<p>Employed by Guaq AI is a job search for people who can actually apply. The connector lets an
AI assistant search the same live index: open roles read straight from employers' own
applicant-tracking systems, {_BOARDS}, filtered by role, seniority, location, work mode, skills and visa
signals, each with a link to the employer's own application page. It also reaches your own
account, so you can do in the chat what the web app's Profile, Feed and Saved tabs do: set up or
edit your profile (paste a CV and let the assistant fill it in), read your ranked feed, save roles
and track their status, and follow employers. The connector tools never apply for you (the optional auto-apply skill does that in your own browser, with your approval), and it cannot delete your
account, see your API keys or touch billing.</p>

<h2>Connect</h2>
<p>Server URL: <code>{_e(mcp_url)}</code> (Streamable HTTP, JSON-RPC 2.0). Sign in with your
Employed account when the assistant asks; no API key is needed. OAuth 2.1 with PKCE and dynamic client
registration is supported, with discovery at
<a href="{_e(base)}/.well-known/oauth-protected-resource">/.well-known/oauth-protected-resource</a> and
<a href="{_e(base)}/.well-known/oauth-authorization-server">/.well-known/oauth-authorization-server</a>.</p>
<ul>
<li><strong>Claude</strong> (claude.ai, Desktop, mobile): Settings, Connectors, Add custom connector, paste the server URL, then Connect.</li>
<li><strong>ChatGPT</strong>: Settings, Apps and Connectors, add the Employed app or a custom connector with the server URL, then sign in.</li>
<li><strong>Claude Code</strong>: <code>claude mcp add --transport http employed {_e(mcp_url)}</code></li>
<li><strong>Cursor, VS Code and other MCP clients</strong>: add this to the MCP configuration, or use the stdio package <code>npx -y employed-mcp</code>:</li>
</ul>
<pre><code>{_e(cfg)}</code></pre>
<p>Programmatic access without a browser: send an API key from your profile page as
<code>Authorization: Bearer guaq_sk_...</code>.</p>

<h2 id="apply-pipeline">Tailor a resume and apply, end to end</h2>
<p>The published plugin bundles two skills that turn discovery into applications, with you in control:</p>
<ol>
<li><strong>Discover</strong> with the connector: <code>job-search-from-resume</code> saves your profile and ranks live roles from <code>get_my_feed</code> and <code>search_jobs</code>.</li>
<li><strong>Tailor</strong> with <code>resume-tailor</code>: maps each requirement to a fact you gave, drafts a one-page resume and a short cover note, and never adds skills or numbers you did not state.</li>
<li><strong>Apply</strong> with <code>auto-apply</code>: drives your own signed-in browser (Claude's browser, Chrome extension, Playwright MCP or the agent's built-in browser) to fill the employer's own form from an answers sheet you approve once. It pauses for your approval before every submit, stops at CAPTCHAs, logins and questions it cannot answer truthfully, and keeps to a daily cap you set.</li>
<li><strong>Track</strong> with <code>track_job</code>: each role is recorded as applied, or not applied with the reason, so the Tracker tab matches what was sent.</li>
</ol>
<p>Install the plugin: in Claude Code run <code>/plugin marketplace add Guaq-AI/employed-plugins</code>, then <code>/plugin install employed</code>; ChatGPT, Cursor, Copilot, Kiro and the other agents install it from the same repository at
<a href="https://github.com/Guaq-AI/employed-plugins">github.com/Guaq-AI/employed-plugins</a>, or add the server URL above as a connector with no skills.
The connector tools themselves never apply for you; only the browser step does, and only with your approval.</p>

<h2>What you can ask</h2>
<ul>{prompts}</ul>

<h2>Tools</h2>
<p>Every tool returns both readable text and structured data. The search, market and
<code>get_my_*</code> tools only read. <code>follow_company</code> adds to your own account;
<code>update_my_profile</code>, <code>track_job</code> and <code>set_email_alerts</code> overwrite
what it holds, and <code>untrack_job</code> and <code>unfollow_company</code> remove something
from it, so those are marked destructive and assistants ask you before running them. Results render as job cards with Apply and Save buttons in
assistants that support interactive apps; other assistants show the same information as text.</p>
{"".join(tools)}

<h2>Plans, quota and rate limits</h2>
<p>The connector uses your Employed account's API allowance: it needs a plan that includes
API access (Pro, Ultimate, or an organisation seat). Daily call quotas depend on the plan and
reset at 00:00 UTC.{_trial_note()} Each search or market tool call counts as one call; a search returns at most 50 postings.
Your own profile, feed, tracker and alerts are free on every plan and never count. The
<code>api_meta</code> tool reports your plan and remaining quota. Plans and prices are on the
<a href="{_e(base)}/">home page</a>. Market signals are available to organisation accounts only.</p>

<h2>Data handling</h2>
<ul>
<li>The connector reads job postings that employers have published on their own career pages.</li>
<li>Search filters you ask for are sent to our server to run the search. We keep the usual request
logs and per-day call counts for quota and abuse control. We do not store the text of your
conversation with the assistant and we never receive it.</li>
<li>Profile edits and tracker changes you ask the assistant for are saved to your Employed
account, exactly as if you had made them on the web; each change is recorded with its time.</li>
<li>The access token lets the assistant call the tools above and nothing else. Disconnect the connector in the
assistant's settings to stop access; tokens expire on their own after 30 days, and
<a href="mailto:{SUPPORT_EMAIL}">{SUPPORT_EMAIL}</a> can revoke them on request.</li>
<li>Visa sponsorship marked "likely" is an inference from the employer's history, not a promise. Always confirm on the employer's page.</li>
<li>See the <a href="{_e(base)}/privacy-policy">Privacy Policy</a> and
<a href="{_e(base)}/terms-of-service">Terms of Service</a>.</li>
</ul>

<h2>Support</h2>
<p>Email <a href="mailto:{SUPPORT_EMAIL}">{SUPPORT_EMAIL}</a> or see the <a href="{_e(base)}/support">support page</a>.
Plugin packages and source: <a href="{_e(PLUGIN_REPO)}">{_e(PLUGIN_REPO)}</a>.</p>
"""
    return ("Employed connector documentation",
            "How to connect Employed to Claude, ChatGPT and other AI assistants: server URL, sign-in, "
            "every tool and its parameters, example prompts and limits.",
            body)


def support_page(base: str) -> tuple[str, str, str]:
    body = f"""
<h1>Support</h1>
<p>We answer every message. Email <a href="mailto:{SUPPORT_EMAIL}">{SUPPORT_EMAIL}</a>
(privacy and data requests: <a href="mailto:{PRIVACY_EMAIL}">{PRIVACY_EMAIL}</a>). Signed-in users can also
open a ticket from the app's feedback screen.</p>

<h2>Connector and plugin questions</h2>
<h3>The assistant says it cannot connect</h3>
<p>Remove the connector, add it again with the server URL <code>{_e(base)}/mcp</code>, and sign in when the
window opens. If the window is blocked, allow pop-ups for the assistant's site.</p>
<h3>The tools answer "your plan does not include the API"</h3>
<p>The connector uses the API allowance of your account, which needs a Pro or Ultimate plan or an
organisation seat.{_trial_note()} See the plans on the <a href="{_e(base)}/">home page</a>.</p>
<h3>"Daily quota exhausted"</h3>
<p>Quotas reset at 00:00 UTC. Narrowing a search with filters costs fewer calls than paging.</p>
<h3>A result looks wrong or the job is closed</h3>
<p>Postings are re-checked against the employer's system regularly, but an employer can close a role at any moment.
Send us the posting link and we will fix the record.</p>
<h3>How do I disconnect?</h3>
<p>Remove the connector in the assistant's settings. Access tokens also expire on their own after 30 days; email us to revoke them sooner.</p>

<h2>Documentation and source</h2>
<ul>
<li><a href="{_e(base)}/connectors">Connector documentation</a>: every tool, parameters, example prompts and limits</li>
<li><a href="{_e(base)}/docs">API and user guide</a></li>
<li><a href="{_e(PLUGIN_REPO)}/issues">Report an issue on GitHub</a> (plugin packages for Claude, ChatGPT, Cursor and others)</li>
<li><a href="{_e(base)}/privacy-policy">Privacy Policy</a> and <a href="{_e(base)}/terms-of-service">Terms of Service</a></li>
</ul>
"""
    return ("Support",
            "How to get help with Employed by Guaq AI and its AI assistant connector: contact, common "
            "questions, documentation and issue tracker.",
            body)


def _text(fragment: str) -> str:
    """Visible text of an HTML fragment, whitespace collapsed."""
    text = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())
    return re.sub(r" ([,.;:)])", r"\1", text)


def jsonld(which: str, base: str, body: str) -> list:
    """schema.org blocks for /connectors and /support, so answer engines can quote the
    page: the connector as a SoftwareApplication, the support questions as an FAQPage
    (built from the page's own h3/p pairs, so it cannot say something the page does not)."""
    crumbs = {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "Employed", "item": base + "/"},
        {"@type": "ListItem", "position": 2,
         "name": "Connector documentation" if which == "connectors" else "Support",
         "item": f"{base}/{which}"}]}
    if which == "connectors":
        app = {"@context": "https://schema.org", "@type": "SoftwareApplication",
               "name": "Employed MCP connector",
               "applicationCategory": "BusinessApplication",
               "operatingSystem": "Any (remote MCP server)",
               "url": f"{base}/connectors",
               "installUrl": f"{base}/mcp",
               "description": "Search live job postings from employers' own career pages "
                              "inside Claude, ChatGPT and other MCP clients.",
               "publisher": {"@type": "Organization", "name": "Guaq AI", "url": "https://guaqai.me"},
               "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD",
                          "description": "Included with Pro and Ultimate plans"}}
        return [app, dict(crumbs, **{"@context": "https://schema.org"})]
    pairs = re.findall(r"<h3>(.*?)</h3>\s*<p>(.*?)</p>", body, re.S)
    faq = {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": _text(q),
         "acceptedAnswer": {"@type": "Answer", "text": _text(a)}} for q, a in pairs]}
    return [faq, dict(crumbs, **{"@context": "https://schema.org"})]

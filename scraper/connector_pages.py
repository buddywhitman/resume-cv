"""Body copy of the two public pages marketplaces ask for: the connector documentation
(/connectors) and the support page (/support).

Pure content, no request handling: dashboard.py wraps these in the site shell the legal pages
use. The tool list is generated from the same definitions the MCP server serves, so the page
cannot drift from what a connected client actually sees.
"""
from __future__ import annotations

import html
import json

import guaq_mcp
import mcp_transport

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
]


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
        ro = "read-only" if t["annotations"]["readOnlyHint"] else "writes data"
        tools.append(
            f'<h3 id="tool-{_e(t["name"])}"><code>{_e(t["name"])}</code> ({_e(t["title"])})</h3>'
            f"<p>{_e(t['description'])} <em>Annotations: {ro}, not destructive, idempotent, "
            f"does not reach the open internet.</em></p>{_params_table(t['inputSchema'])}")
    prompts = "".join(f"<li>{_e(p)}</li>" for p in EXAMPLE_PROMPTS)
    cfg = json.dumps({"mcpServers": {"employed": {"url": mcp_url}}}, indent=2)
    body = f"""
<h1>Employed connector for Claude, ChatGPT and other AI assistants</h1>
<p>Employed by Guaq AI is a job search for people who can actually apply. The connector lets an
AI assistant search the same live index: open roles read straight from about 5,000 employers' own
applicant-tracking systems, filtered by role, seniority, location, work mode, skills and visa
signals, each with a link to the employer's own application page. It is read-only: it never
applies for you and never changes your account.</p>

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

<h2>What you can ask</h2>
<ul>{prompts}</ul>

<h2>Tools</h2>
<p>Every tool is read-only and returns both readable text and structured data. Search results
render as job cards with an Apply button in assistants that support interactive apps; other
assistants show the same information as text.</p>
{"".join(tools)}

<h2>Plans, quota and rate limits</h2>
<p>The connector uses your Employed account's API allowance: it needs a plan that includes
API access (Pro, Ultimate, or an organisation seat). Daily call quotas depend on the plan and
reset at 00:00 UTC. Each tool call counts as one call; a search returns at most 50 postings. The
<code>api_meta</code> tool reports your plan and remaining quota. Plans and prices are on the
<a href="{_e(base)}/">home page</a>. Market signals are available to organisation accounts only.</p>

<h2>Data handling</h2>
<ul>
<li>The connector reads job postings that employers have published on their own career pages.</li>
<li>Search filters you ask for are sent to our server to run the search. We keep the usual request
logs and per-day call counts for quota and abuse control. We do not store the text of your
conversation with the assistant and we never receive it.</li>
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
            "every tool and its parameters, example prompts, limits and data handling.",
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
organisation seat. See the plans on the <a href="{_e(base)}/">home page</a>.</p>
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

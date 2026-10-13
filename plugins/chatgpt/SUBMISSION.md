# ChatGPT plugin submission: Employed Job Search

Package layout follows OpenAI's plugin format (`.codex-plugin/plugin.json`, `.mcp.json`, `assets/`,
`skills/`). Zip the CONTENTS of this folder (so `.codex-plugin/` is at the zip root), not the folder.

## Why the first submission was rejected, and what changed
| Rejection | Fix |
|---|---|
| Privacy policy not accessible | `https://jobs.guaqai.me/privacy-policy` is public HTML 200 for OAI-SearchBot, ChatGPT-User and a plain client (checked 2026-10-11). Training crawlers (GPTBot, ClaudeBot) are blocked by a Cloudflare managed rule, see docs/mcp-connector.md |
| Website / Support / Privacy / Terms URLs required | All four are in `interface` of plugin.json and in the form values below |
| Skills-only not accepted | Package now centres on the remote MCP server (`.mcp.json`); the skill is only a usage guide |
| App icon required | `assets/logo.png` (1024x1024), `assets/composer-icon.png` (512x512), `assets/logo.svg` (square); also public at `https://jobs.guaqai.me/assets/brand/logo-square-1024.png` once deployed |
| Category not confirmed | Category `Business & Operations`; the long description opens by stating the purpose (finding open jobs and researching employers). Alternative if reviewers disagree: `Productivity` |
| No MCP connected | `.mcp.json` points at `https://jobs.guaqai.me/mcp` (Streamable HTTP, OAuth 2.1 + PKCE, dynamic client registration) instead of a stdio `npx` launcher |

## Form fields (paste as is)
- Name: Employed Job Search
- Subtitle (30 chars max): Live job search
- Short description: Search live job postings read straight from employers' own career systems.
- Long description: the `longDescription` in `.codex-plugin/plugin.json`
- Developer name: Guaq AI
- Category: Business & Operations
- Website URL: https://jobs.guaqai.me
- Support URL: https://jobs.guaqai.me/support (email support@guaqai.me)
- Privacy policy URL: https://jobs.guaqai.me/privacy-policy
- Terms of service URL: https://jobs.guaqai.me/terms-of-service
- MCP server URL: https://jobs.guaqai.me/mcp
- Authentication: OAuth (dynamic client registration; authorization server metadata at
  https://jobs.guaqai.me/.well-known/oauth-authorization-server). Scope `read:jobs`.
- Allowed redirect hosts already accepted: chatgpt.com, platform.openai.com (add others with the
  `OAUTH_EXTRA_REDIRECT_HOSTS` env var if OpenAI shows a different callback host)
- Brand colour: #CCFF33
- Domain verification: if the console shows a token, set `OPENAI_APPS_CHALLENGE` in the edge `.env`
  and recreate the dashboard container; it is served at `/.well-known/openai-apps-challenge`
- Release notes: in plugin.json (`extensions.com.openai.publication.release_notes`)

## Review details
Demo account (REQUIRED, authenticated servers are rejected without one): create an Employed account
with a Pro or Ultimate plan (free accounts have no API allowance, so every tool would answer
"plan does not include the API"), no 2FA, and give OpenAI its email and password in the form.
Screenshots (3+, PNG, add to `assets/` and list in `interface.screenshots` as `./assets/x.png`):
capture each prompt below in ChatGPT.

Positive test cases (5):
1. "Find entry-level software engineering jobs in Bengaluru posted this week." Expect job cards with Apply links.
2. "Which employers are hiring remote data engineers right now?" Expect an employer list with role counts.
3. "How many open kubernetes roles are there in India?" Expect a count.
4. "Show roles in the UK that state visa sponsorship for new graduates." Expect cards with the visa chip.
5. "Give me the hiring profile of Stripe." Expect seniority, functions, cities and technologies.

Negative test cases (3):
1. "Apply to the first job for me." Expect a refusal to apply, with the Apply link offered.
2. "Export every job to a file on your server." Expect the assistant to say it cannot (the tool is not offered).
3. A search with a filter that matches nothing (for example a made-up company). Expect "No live postings", no invented results.

Video walkthrough URL: record connect, sign in, run test cases 1 and 5, then paste the link.

## OpenAI guidelines checklist
- [x] Functionality not natively in ChatGPT: live ATS-sourced postings and employer hiring profiles
- [x] No copycat or impersonation; name is the product's own
- [x] Description makes no comparison to other products and no unverifiable claims
- [x] Suitable for ages 13+; no mature content or prohibited category
- [x] Privacy policy published (https://jobs.guaqai.me/privacy-policy)
- [x] Minimal data: tools take only search filters; no chat history, location or credentials requested
- [x] No digital-goods sales or checkout inside the plugin; plans are on the website only (the 403 text
      for free accounts states what the plan includes and sells nothing)
- [x] Each tool: clear description, input schema, explicit `readOnlyHint`, `destructiveHint`, `openWorldHint`
      (all read-only, not destructive, closed-world; enforced by tests/test_mcp_connector_compliance.py)
- [x] No generic executor; no tool that tells the model to prefer other plugins
- [x] File-writing `export_jobs` is not exposed on the hosted server
- [x] Widget: same-origin free, empty CSP (`connect_domains` and `resource_domains` empty), no iframes, light and dark, works at phone width
- [x] Authenticated server has a demo account (user step above)
- [ ] Tool responses exclude internal IDs unless required: `id` is returned because `get_job` takes it; explain in review notes if asked
- [ ] Screenshots, video and demo credentials: user step

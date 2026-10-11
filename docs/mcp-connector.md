# Hosted MCP connector (jobs.guaqai.me/mcp)

Remote MCP server for Claude, ChatGPT, Cursor and any MCP client. Code: `scraper/mcp_transport.py`
(Streamable HTTP + legacy SSE), `scraper/guaq_mcp.py` (tool definitions shared with the stdio
server), `scraper/oauth_flow.py` (authorization server), `scraper/mcp_widget.py` (result UI),
`scraper/connector_pages.py` (/connectors and /support copy). Routes live in `dashboard.py`.
Tests: `tests/test_mcp_connector_compliance.py` (pure), `tests/test_mcp_connector_routes.py`
(spawns the server; CI integration step), `tests/test_remote_mcp_and_oauth_e2e.py`.

## Rules a marketplace review enforces (keep true)
- Every tool has `title`, a "use this when" description, an `inputSchema`, an `outputSchema`, and
  all four boolean annotations. Results carry text AND `structuredContent`. A test fails otherwise.
- `export_jobs` writes to a caller-named path, so it exists only on the stdio server;
  `REMOTE_HIDDEN_TOOLS` removes it from the hosted one. Never add a tool that touches our disk.
- Unauthenticated `POST /mcp` answers 401 with `WWW-Authenticate: Bearer resource_metadata=...`
  (RFC 9728); that header is how Claude/ChatGPT discover they must sign in. An expired OAuth token
  is a 401 `invalid_token`, not a tool error, so clients refresh.
- Notifications get `202` with no body; GET `/mcp` is 405 (no server-initiated stream).
- `initialize` echoes a supported client `protocolVersion` (see `SUPPORTED_PROTOCOL_VERSIONS`).

## OAuth
Authorization code + PKCE S256, RFC 7591 registration (`/oauth/register`), refresh tokens,
`/oauth/revoke`; discovery at `/.well-known/oauth-protected-resource[/mcp]` and
`/.well-known/oauth-authorization-server`. Tokens and client ids are HMAC-signed (stateless), so a
deploy does not disconnect users; only 5-minute auth codes and the revocation list are in memory.
Secret: `OAUTH_SIGNING_SECRET` (falls back to `ADMIN_PASSWORD`; changing it revokes everything).
The consent page signs the user in with Clerk in the browser and POSTs the Clerk session token;
the server never trusts a cookie or claimed id (the old flow called `resolve_clerk_id()` without
its argument and issued tokens to a fake user). Registered clients may only redirect to their own
URIs; unregistered ones to loopback or claude.ai, claude.com, chatgpt.com, platform.openai.com
(`OAUTH_EXTRA_REDIRECT_HOSTS` adds hosts). Free accounts have no API allowance, so the tools answer
"plan does not include the API": a reviewer demo account must be Pro/Ultimate.

## Result widget
One HTML document, no network, text-node rendering only. Served as `ui://employed/results-v1`
(`text/html;profile=mcp-app`, MCP Apps) and `ui://employed/results-v1-skybridge`
(`text/html+skybridge`, ChatGPT). Tools link both via `_meta` (`ui.resourceUri`,
`openai/outputTemplate`). Breaking widget changes need a new URI (hosts cache by URI).

## Public pages and files
`/connectors` (alias `/docs/mcp`), `/support`, `/privacy-policy`, `/terms-of-service`;
brand marks under `/assets/brand/` (square: `logo-square.svg`, `logo-square-512.png`,
`logo-square-1024.png`; tile: `icon.svg`, `icon-512.png`). New asset files must be in `deploy.ps1`
and the CI `FILES=` list or they 404 in production. `/.well-known/`: `microsoft-identity-association.json`
(fixed), `openai-apps-challenge` (env `OPENAI_APPS_CHALLENGE`), `mcp-registry-auth` (env
`MCP_REGISTRY_AUTH`), `security.txt`. Env vars must also be in `deployment/docker-compose.yml`'s
environment list (see observability.md).

## Cloudflare
Cloudflare's AI-bot managed rule 403s ClaudeBot and GPTBot (training crawlers) on every path;
OAI-SearchBot, ChatGPT-User, Claude-User and Claude-SearchBot pass (checked 2026-10-11). Review
fetchers are the passing ones; to also admit the others on public pages add a WAF custom rule,
action Skip (managed rules / bot fight), expression
`(http.request.uri.path in {"/privacy-policy" "/terms-of-service" "/support" "/connectors"} and http.user_agent contains "ClaudeBot")`.

## Test with the official Inspector
`npx @modelcontextprotocol/inspector --cli http://localhost:8050/mcp --transport http --header "Authorization: Bearer <token>" --method tools/list`

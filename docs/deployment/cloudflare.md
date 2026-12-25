# Cloudflare: what is configured outside this repository

Zones `guaqai.me` and `getemployed.me` (Free plan). Changes here are made through the API or
dashboard, so this page is the record. Last checked 24 December 2026.

## Routing

The tunnel `guaqai` (configured in Cloudflare, not in a file) sends `jobs.guaqai.me`,
`getemployed.me` and `www.getemployed.me` to the dashboard on port 8050. `getemployed.me` exists for
a domain with "employed" in it; its pages declare `jobs.guaqai.me` as canonical and its sign-in
buttons open `jobs.guaqai.me`, the only domain Clerk is set up for.

## WAF custom rules (order matters; the Free plan allows five)

1. Skip bot protections for Bing from Microsoft's network.
2. Skip bot protections and rate limiting for Cloudflare's verified bots (`cf.client.bot`) and named
   search, AI-assistant and link-preview user agents.
3. Skip bot protections for `/mcp`, `/oauth/` and `/.well-known/`.
4. Block scraping tools (python-requests, Scrapy, curl, headless Chrome, SEO-tool bots, empty user
   agent) on `/`, `/jobs`, `/map` and `/index` only. The API, MCP, webhooks and blogs stay open.

A new search or AI crawler that is not a verified bot belongs in rule 2.

## Other

- Cache rules for `/jobs`, `/map`, `/index`, `llms*`, the sitemap and `/blogs`.
- Response header transforms: `Permissions-Policy` everywhere; `Link` (RFC 8288) on the `guaqai.me`
  home page.
- Worker `guaq-agent-discovery`, routed on the discovery paths of `guaqai.me` (API catalog, MCP
  server card, `auth.md`, redirects to the OAuth metadata). Its documents mirror
  `oauth_flow.api_catalog`, `server_card` and `auth_md`: change both together.
- DNSSEC is enabled on both zones; it takes effect once the DS record is added at each registrar.
- Rocket Loader is off (it rewrote every script).

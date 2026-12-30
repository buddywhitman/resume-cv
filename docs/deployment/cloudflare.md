# Cloudflare: what is configured outside this repository

Zones `guaqai.me` and `getemployed.me` (Free plan). Changes here are made through the API or
dashboard, so this page is the record. Last checked 30 December 2026.

## Routing

The tunnel `guaqai` (configured in Cloudflare, not in a file) sends `jobs.guaqai.me`,
`getemployed.me` and `www.getemployed.me` to the dashboard on port 8050. `getemployed.me` exists for
a domain with "employed" in it; its pages declare `jobs.guaqai.me` as canonical and its sign-in
buttons open `jobs.guaqai.me`, the only domain Clerk is set up for.

### The front on getemployed.me (since 30 December 2026)

`getemployed.me` tries out the front from `Guaq-AI/employed`, `web/`, at no cost. The Free plan runs a Worker 100,000 times a day and the site
answers more than twice that, nearly all of it crawlers reading public pages. So the two jobs are split:

- **Cloudflare's cache**, which has no request limit, keeps `/jobs`, `/map`, `/index`, `/blogs`, the sitemap and `/static`. The zone has the same
  three cache rules as `guaqai.me`.
- **The Worker `employed-front`** runs only on the app's own screens (`/`, `/feed*`, `/saved*`, `/referrals*`, `/notifications*`, `/profile*`,
  `/settings*`, `/onboarding/*`), under 2,000 visits a day by people. Its routes fail open: over the limit, visitors go straight to the server.

Tested on the live zone with a server that does not exist: `/feed` answered 200 from the kept copy in 0.3 s. To move it to `jobs.guaqai.me`, add
the same routes there; the cache rules exist already. To undo it, delete the routes.

**No other free plan carries this load** (checked December 2026, 9 million requests a month needed): Vercel Hobby 1 million and no commercial use,
Deno Deploy 1 million, Cloud Run 2 million, CloudFront 1 million, Netlify about 1.5 million before anything else is counted, GitHub Pages no
commercial sites, Render and Railway free services sleep or run out.

## Bots (both zones have the same rules since 30 December 2026)

Custom rules, in order (the Free plan allows five):

1. Skip bot protections for Bing from Microsoft's network.
2. Skip bot protections and rate limiting for Cloudflare's verified bots (`cf.client.bot`) and named search, AI-assistant and link-preview agents.
3. Skip bot protections for `/mcp`, `/oauth/` and `/.well-known/`.
4. Block scraping tools (python-requests, Scrapy, curl, headless Chrome, SEO-tool bots, empty user agent) on `/`, `/jobs`, `/map` and `/index`
   only. The API, MCP, webhooks and blogs stay open.
5. **Check pretenders** (managed challenge) on the public pages: a crawler name that Cloudflare can verify (Googlebot, bingbot, GPTBot, ClaudeBot,
   OAI-SearchBot, Applebot, YandexBot, Amazonbot, DuckDuckBot) from someone it cannot verify, or "Chrome" without the `Sec-Fetch-Mode` header
   every real Chrome sends. In the 23 hours before it went live no request made the first claim falsely, so it costs no real crawler.
   PerplexityBot and Claude-User are not verified by Cloudflare: do not add them.

Rate limiting (one rule on the Free plan): 100 public pages in 10 seconds per address, verified bots excepted. Behind these, the app has its own
limits per address and account (`is_rate_limited`, `risk_engine.py`, crawler slots) and locks admin sign-in after five failures.

**JavaScript Detections and Precursor are off**, on purpose. Precursor is the newer name of the same thing and Cloudflare had switched it on by itself.
They add a script to every page and cost every repeat visit a full download. The app also sends `no-transform` on its pages, so Cloudflare leaves
them alone and keeps their ETag. A check by hand needs a browser's headers: `curl -A "...Chrome/..." -H "Sec-Fetch-Mode: navigate"`.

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

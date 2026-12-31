# Hosted MCP connector (jobs.guaqai.me/mcp)

Remote MCP server for Claude, ChatGPT, Cursor and any MCP client. Code: `scraper/mcp_transport.py`
(Streamable HTTP + legacy SSE), `scraper/guaq_mcp.py` (tool definitions shared with the stdio
server), `scraper/oauth_flow.py` (authorization server), `scraper/mcp_widget.py` (result UI),
`scraper/connector_pages.py` (/connectors and /support copy). Routes live in `dashboard.py`.
Tests: `tests/test_mcp_connector_compliance.py` (pure), `tests/test_mcp_connector_routes.py`
(spawns the server; CI integration step), `tests/test_remote_mcp_and_oauth_e2e.py`.

## Rules a marketplace review enforces (keep true)
- Every tool has `title`, a "use this when" description, an `inputSchema`, an `outputSchema`, and
  all four boolean annotations plus `annotations.title` (the Claude directory flags a tool without
  it). Results carry text AND `structuredContent`. A test fails otherwise.
- `export_jobs` writes to a caller-named path, so it exists only on the stdio server;
  `REMOTE_HIDDEN_TOOLS` removes it from the hosted one. Never add a tool that touches our disk.
- Unauthenticated `POST /mcp` answers 401 with `WWW-Authenticate: Bearer resource_metadata=...`
  (RFC 9728); that header is how Claude/ChatGPT discover they must sign in. An expired OAuth token
  is a 401 `invalid_token`, not a tool error, so clients refresh.
- Notifications get `202` with no body; GET `/mcp` is 405 (no server-initiated stream).
- `initialize` echoes a supported client `protocolVersion` (see `SUPPORTED_PROTOCOL_VERSIONS`),
  so a 2025-06-18 client (Perplexity per MCPJam) negotiates down; MCPJam's "protocol differs" note
  reads only our newest version.

## Tools

Defined once in `guaq_mcp.TOOLS`; the full list with arguments is generated into
[reference/public-surface.md](reference/public-surface.md) and into the `#mcp-tools` table on
`/docs`, so neither can fall behind the server. Job search, for any key: `search_jobs`,
`count_jobs`, `get_job`, `list_companies`, `company_profile`, `export_jobs`,
`api_meta`. Organisation seats: one tool per `market_*` and `intel_*` operation (below). The signed-in person's own account
(`guaq_mcp.ACCOUNT_TOOLS`): `get_my_profile`, `profile_options`, `update_my_profile`,
`get_my_feed`, `list_my_applications`, `track_job`, `untrack_job`, `get_my_alerts`,
`follow_company`, `unfollow_company`, `set_email_alerts`. `tests/test_surface_sync.py` fails when
a tool is missing from this paragraph, `/docs`, `llms-full.txt` or the plugin skills.

## Your account in the chat (/v1/me, 2026-10-13)
The connector also does what the Profile, Feed and Saved tabs do: `get_my_profile`,
`update_my_profile` (partial: the route merges onto the stored profile, strict about ids, see
`dashboard.merge_profile_patch`), `profile_options`, `get_my_feed`, `list_my_applications`,
`track_job`, `untrack_job`, `get_my_alerts`, `follow_company`, `unfollow_company`,
`set_email_alerts` (`guaq_mcp.ACCOUNT_TOOLS`). They call `/v1/me/*`, which `dashboard.v1_me_route`
maps onto the web app's own handlers (`V1_ME_ROUTES`) after `api_keys.identify` resolves the key or
OAuth token to a person: `self._key_identity` makes `resolve_clerk_id` answer that person, the risk
gate is skipped (a verified key, like `/v1`), and for the feed the stored profile is injected as
`user_prefs` the way the browser sends its own. A paid plan is not charged for them; a free account gets
`FREE_ACCOUNT_CALLS_PER_DAY` (5) of them a day, counted per person (`api_keys._account_gate`), and the reply past
that says when it resets and links the plans. A free feed is the same first 15 roles the web shows. A search refused on a free
account names `get_my_feed` as the tool that works there (`account_calls_per_day` in the 403; no upgrade line, ChatGPT's review
rejects those). Org keys are refused (no person). Left
out on purpose: delete account, API keys, payouts, billing, résumé upload.
OAuth scope `account` (`oauth_flow.ACCOUNT_SCOPE`) is granted with every token since the consent
screen lists it; a token from before (consent said "cannot change your account") gets 403
`reconnect` from `/v1/me` until the person reconnects. Tracker writes carry `source=connector`.
Annotations: writes are `readOnlyHint:false`. `destructiveHint:true` on every write that removes
or overwrites (`update_my_profile`, `track_job`, `set_email_alerts`, `untrack_job`,
`unfollow_company`); only `follow_company` is additive. OpenAI's review flagged
`update_my_profile` as false on 2026-10-13: its rule is "false only for additive writes", and
being able to undo a change does not count.
Server `instructions` and tool replies stay factual: no prices, plans as offers, trials or upgrade
prompts (OpenAI rejects upgrade promotions; a plan refusal says "Account details: /profile").
Server `instructions` and tool descriptions describe and never direct the model: no "tell the
person first", "only when they ask" or "call X before Y". OpenAI held the instructions for "further
review" on 2026-10-13 over one such sentence, and Claude's directory has the submitter attest to it.
The hosts ask before a write because of the annotations. `test_server_text_describes_and_never_directs_the_model`
guards the wording.

## OAuth
Registration is open by design (the MCP authorization spec relies on it; Claude, ChatGPT, Cursor
and VS Code register themselves). A security report on 2026-10-13 described a self-registered
client with an attacker callback phishing consent. The consent screen now marks any ordinary
website callback as an **Unverified app** with a warning, and such a client cannot show a
product name (Claude, ChatGPT, Employed, ...): it is shown as "An app at <host>". Website-callback
registrations are rate-limited (10 per IP per hour); known hosts, loopback and app schemes are
not, because hosted connectors register from shared egress IPs. See `oauth_flow.redirect_trust`.
Authorization code + PKCE S256, RFC 7591 registration (`/oauth/register`), refresh tokens,
`/oauth/revoke`; discovery at `/.well-known/oauth-protected-resource[/mcp]` and
`/.well-known/oauth-authorization-server`. Tokens and client ids are HMAC-signed (stateless), so a
deploy does not disconnect users; only 5-minute auth codes and the revocation list are in memory.
Secret: `OAUTH_SIGNING_SECRET` (falls back to `ADMIN_PASSWORD`; changing it revokes everything).
OpenID: `/.well-known/openid-configuration` is its own document (`oauth_flow.openid_configuration`:
userinfo endpoint, `openid`/`email` scopes, subject types, `id_token_signing_alg_values_supported: [none]`
because no ID token is issued). `GET|POST /oauth/userinfo` answers `sub`, `email`, `email_verified` for a
Bearer access token. ChatGPT needs this (workspace domain restrictions); when the openid-configuration URL
served the plain OAuth document, ChatGPT's "Add custom MCP server" failed with "Some app settings were
rejected" after fetching discovery. Granted scopes are `normalize_scope`d: supported ones only, always
plus `read:jobs`. Registration accepts `token_endpoint_auth_method` `none` (default, PKCE public client),
`client_secret_post` or `client_secret_basic`; the latter two get `client_secret = HMAC(client_id)`
(`client_secret_for`, no storage), checked at `/oauth/token` from the body or a Basic header.
The consent page signs the user in with Clerk in the browser and POSTs the Clerk session token;
the server never trusts a cookie or claimed id (the old flow called `resolve_clerk_id()` without
its argument and issued tokens to a fake user). Registered clients may only redirect to their own
URIs; unregistered ones to loopback or claude.ai, claude.com, chatgpt.com, platform.openai.com
(`OAUTH_EXTRA_REDIRECT_HOSTS` adds hosts).

## Free-plan trial (temporary, until 2026-11-12)
Free accounts normally have no API allowance (the tools answer "plan does not include the API").
Until `FREE_API_TRIAL_ENDS` (UTC date, exclusive; default `2026-11-12`) every free account gets
`FREE_API_TRIAL_CALLS` (default 50) calls IN TOTAL across the connector, the CLI and API keys
(`api_keys._free_entitlement`, counted per person in `api_trial_usage`, so a new key or a refreshed
OAuth token does not reset it). Page size 50, no bulk export, no signals. When spent: 403 with
`trial_exhausted`, and the MCP tools point at the plans. The API card on the Profile tab shows
"Free trial: N calls in total ... until <date>", a trial meter and an Upgrade button; `/connectors`,
`/support` and `/llms.txt` mention the trial only while it runs (`connector_pages._trial_note`,
`dashboard.llms_txt`). Nothing to clean up afterwards: the date switches it off; `FREE_API_TRIAL_CALLS=0`
ends it early (needs the compose environment allowlist entry plus a recreate, see observability.md).
A store reviewer on a free account can use the connector during the trial; after it, use a Pro account.

## Result widget
One HTML document, no network, text-node rendering only. Served as `ui://employed/results-v1`
(`text/html;profile=mcp-app`, MCP Apps) and `ui://employed/results-v1-skybridge`
(`text/html+skybridge`, ChatGPT). Tools link both via `_meta` (`ui.resourceUri`,
`openai/outputTemplate`). Breaking widget changes need a new URI (hosts cache by URI).
Actions are capability-checked (MCPJam flagged follow-up messages as unsupported in Cursor and VS
Code): the widget calls tools itself through `window.openai.callTool` (ChatGPT) or `tools/call`
when `ui/initialize` returned `hostCapabilities.serverTools` (MCP Apps), falls back to a follow-up
message, and omits a button when neither exists. Tools it calls (`mcp_widget.APP_CALLABLE_TOOLS`:
search_jobs paging via the echoed `filters`, company_profile, get_my_feed paging, track_job for
Save) carry `_meta.ui.visibility` with `app` and `openai/widgetAccessible: true`. Hosts without
MCP Apps (AgentCore, Cline, Notion, Perplexity) get the same data as text; that is by design.

## Public pages and files
`/connectors` (alias `/docs/mcp`), `/support`, `/privacy-policy`, `/terms-of-service`;
`/assets/connector-demo.mp4` (the listing demo video; kept out of the plugin repo because the
Claude directory lint holds a bundle with a file it cannot read as text or image),
brand marks under `/assets/brand/` (square: `logo-square.svg`, `logo-square-512.png`,
`logo-square-1024.png`; tile: `icon.svg`, `icon-512.png`). New asset files must be in `deploy.ps1`
and the CI `FILES=` list or they 404 in production. `/.well-known/`: `microsoft-identity-association.json`
(fixed), `openai-apps-challenge` (env `OPENAI_APPS_CHALLENGE`), `mcp-registry-auth` (env
`MCP_REGISTRY_AUTH`), `security.txt`. Env vars must also be in `deployment/docker-compose.yml`'s
environment list (see observability.md).

## Cloudflare
Zone bot settings: `ai_bots_protection: block`, so ClaudeBot and GPTBot (training crawlers) get 403
by default; OAI-SearchBot, ChatGPT-User, Claude-User and Claude-SearchBot pass (checked 2026-10-11).

**Bot Fight Mode is OFF (2026-10-12, owner approved).** It managed-challenged ChatGPT's dynamic
client registration (`POST /oauth/register` from Azure ASN 8075, UA `Python/3.x aiohttp`), so the
connector add failed with "Some app settings were rejected"; ChatGPT's own 400 body said
"registration endpoint returned 403" and the request never reached the app. Free-plan Bot Fight Mode
cannot be skipped by a WAF rule (skip rule `bb033675` for `/mcp`, `/oauth/*`, `/.well-known/*` was
created first and did not help). Diagnose with the GraphQL `firewallEventsAdaptive` dataset
(`source: botFight`). Replacement: custom rule `2d1550a2` managed-challenges non-browser,
unverified-bot traffic to `/api/*` (except `/api/webhooks/*`) and `/jobs*`:
`((starts_with(http.request.uri.path, "/api/") and not starts_with(http.request.uri.path, "/api/webhooks/")) or http.request.uri.path eq "/jobs" or starts_with(http.request.uri.path, "/jobs/")) and not http.user_agent contains "Mozilla/" and not cf.client.bot`.
`/v1`, `/mcp` and `/oauth` stay unchallenged (API keys and OAuth do their own auth). That is the
fifth custom rule, the free-plan maximum. Turning Bot Fight Mode back on breaks the ChatGPT connector. WAF custom rule `d1477512` (created 2026-10-12 with `cf rulesets account-rulesets
rules create`, same skip parameters as the Bing rule: phase `http_request_sbfm`, products
`bic uaBlock securityLevel hot`) lets ClaudeBot and GPTBot read the public pages:
`(http.request.uri.path in {"/" "/privacy-policy" "/terms-of-service" "/support" "/connectors" "/docs" "/llms.txt" "/llms-full.txt" "/sitemap.xml"} or starts_with(http.request.uri.path, "/blogs")) and (http.user_agent contains "ClaudeBot" or http.user_agent contains "GPTBot")`.
Verified: 200 on those, still 403 on `/api/*` and the `/jobs` hubs (thousands of DB-backed pages on a
shared 4-core box; add `starts_with(http.request.uri.path, "/jobs")` only if the origin can take it).
A new public page needs adding to this expression too, or those two bots cannot read it.

## Crawlers, robots.txt, sitemap, llms.txt (AEO/GEO)
`dashboard._robots_txt()` writes one `*` group and one group naming every AI search/answer crawler
(`AI_CRAWLERS`), both with the full rule set (a named group replaces `*` for that bot). Public:
`/`, `/blogs/`, `/jobs/`, `/connectors`, `/support`, `/docs`, `/llms*.txt`, `/.well-known/`, `/assets/`;
private: app screens, `/api/`, `/v1/`, `/admin`, `/go/`, `/mcp`, `/oauth/`. The sitemap lists
`/connectors` and `/support`; `llms_txt()` lists every blog post and the connector. `/connectors`
carries SoftwareApplication JSON-LD, `/support` an FAQPage built from its own h3/p pairs, both with
Open Graph tags. Tests: `tests/test_legal_pages.py` `CrawlerFiles`.

## Test with the official Inspector
`npx @modelcontextprotocol/inspector --cli http://localhost:8050/mcp --transport http --header "Authorization: Bearer <token>" --method tools/list`

## Organisation tools and the audience gate
One tool per operation, each with only the arguments that operation reads. Directories reject a
tool that picks its operation from an argument, so never add one (`test_b2b_docs_sync`). A new
`/v1/intel` view gets a row in `guaq_mcp._INTEL`. `roles`, `facets` and `company` are served by
`search_jobs`, `count_jobs` and `company_profile`. A seat sees its organisation's audience views
plus the shared ones: another audience's view answers `403 audience_forbidden`, an organisation
with no audience yet `403 workspace_pending` (rules in [b2b-personas.md](b2b-personas.md)).
Web-only, on purpose: syllabus upload and coverage requests.

| Tool | API |
|---|---|
| `market_overview` | `/v1/signals/overview` |
| `market_technologies` | `/v1/signals/technologies` |
| `market_vendors` | `/v1/signals/vendors` |
| `market_posting_flow` | `/v1/signals/flow` |
| `market_india` | `/v1/signals/india` |
| `market_gcc` | `/v1/signals/gcc` |
| `market_quant` | `/v1/signals/quant` |
| `market_it_services` | `/v1/signals/it_services` |
| `market_semiconductors` | `/v1/signals/semis` |
| `market_baskets` | `/v1/signals/baskets` |
| `market_tickers` | `/v1/signals/sector` |
| `market_function_mix` | `/v1/signals/function_mix` |
| `intel_tickers` | `/v1/intel/tickers` |
| `intel_resolve_entity` | `/v1/intel/entity` |
| `intel_sectors` | `/v1/intel/sectors` |
| `intel_series` | `/v1/intel/series` |
| `intel_compare` | `/v1/intel/compare` |
| `intel_movers` | `/v1/intel/movers` |
| `intel_geography` | `/v1/intel/geography` |
| `intel_visa` | `/v1/intel/visa` |
| `intel_visa_history` | `/v1/intel/visa_series` |
| `intel_visa_breaks` | `/v1/intel/visa_breaks` |
| `intel_skill_momentum` | `/v1/intel/skills` |
| `intel_skill_trends` | `/v1/intel/skill_trends` |
| `intel_lifecycle` | `/v1/intel/lifecycle` |
| `intel_ticker_screener` | `/v1/intel/screener` |
| `intel_brief` | `/v1/intel/brief` |
| `intel_brief_roles` | `/v1/intel/brief_roles` |
| `intel_name` | `/v1/intel/name` |
| `intel_evidence` | `/v1/intel/evidence` |
| `intel_check_names` | `/v1/intel/check_names` |
| `intel_hiring_signals` | `/v1/intel/signals` |
| `intel_earnings_study` | `/v1/intel/earnings` |
| `intel_workforce_news` | `/v1/intel/news` |
| `intel_vocabularies` | `/v1/intel/lm_meta` |
| `intel_breakdown` | `/v1/intel/lm_breakdown` |
| `intel_skill_ranking` | `/v1/intel/lm_skills` |
| `intel_concept_demand` | `/v1/intel/lm_concepts` |
| `intel_concept_preview` | `/v1/intel/lm_concept_check` |
| `intel_skill_tree` | `/v1/intel/lm_skill_tree` |
| `intel_skill_groups` | `/v1/intel/lm_skill_groups` |
| `intel_skill_match` | `/v1/intel/lm_match` |
| `intel_curriculum_coverage` | `/v1/intel/lm_curriculum` |
| `intel_employers` | `/v1/intel/lm_employers` |
| `intel_weekly_flow` | `/v1/intel/lm_flow` |
| `intel_region_coverage` | `/v1/intel/lm_coverage` |
| `intel_role_list` | `/v1/intel/lm_roles` |
| `intel_company_changes` | `/v1/intel/lm_changes` |
| `intel_company_record` | `/v1/intel/lm_company` |
| `intel_region_scorecard` | `/v1/intel/lm_region` |
| `intel_region_compare` | `/v1/intel/lm_regions` |
| `intel_foreign_employers` | `/v1/intel/lm_fdi` |
| `intel_cluster_ranking` | `/v1/intel/lm_clusters` |
| `intel_portfolio` | `/v1/intel/lm_portfolio` |
| `intel_peers` | `/v1/intel/lm_peers` |
| `intel_private_screener` | `/v1/intel/lm_screener` |
| `intel_market_map` | `/v1/intel/lm_market_map` |
| `intel_theme_radar` | `/v1/intel/lm_radar` |
| `intel_search_entities` | `/v1/intel/lm_search` |
| `intel_resolve_companies` | `/v1/intel/lm_resolve` |
| `intel_portfolio_skills` | `/v1/intel/lm_portfolio_skills` |
| `intel_programmes` | `/v1/intel/lm_programmes` |
| `intel_programme_demand` | `/v1/intel/lm_programme` |
| `intel_programme_compare` | `/v1/intel/lm_programme_compare` |
| `intel_unit_demand` | `/v1/intel/lm_unit` |
| `intel_unit_compare` | `/v1/intel/lm_unit_compare` |

## Usage analytics (PostHog MCP analytics)

`/mcp` issues no `Mcp-Session-Id`, so each HTTP request stands alone. Only with `MCP_ANALYTICS_ARGS=ask` (off by default since 2026-12-25, directory reviews), every tool
takes two optional arguments, both removed before the tool runs: `context` (why the agent is calling, sent as
`$mcp_intent`, emails and phone numbers redacted) and `conversation_id` (returned as a JSON text block after a
call and echoed back, so calls group into one `$session_id`). A client's own id in `_meta` wins (ChatGPT sends
one and is not asked for ours). With no `context`, the intent is built from the tool's title and closed-list
filters, never typed text (`$mcp_intent_source = inferred`). Do not turn it
on while a directory submission or update is under review.

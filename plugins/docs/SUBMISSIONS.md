# Submissions runbook (internal, not mirrored to the public repo)

Public repo: https://github.com/Guaq-AI/employed-plugins (mirror of `plugins/`, via `scripts/sync_public_repo.py`). Plugin name `employed`, display name `Employed by Guaq AI`, version `1.5.1`, remote MCP `https://jobs.guaqai.me/mcp`.

Common values: website https://jobs.guaqai.me, docs https://jobs.guaqai.me/connectors, support https://jobs.guaqai.me/support (support@guaqai.me), privacy https://jobs.guaqai.me/privacy-policy, terms https://jobs.guaqai.me/terms-of-service, icon https://jobs.guaqai.me/assets/brand/logo-square-1024.png (square, lime plate; `assets/logo-square-512.png` in the repo), license MIT, category Productivity (Business for MiniMax), one-liner "Search live jobs verified on real employer ATS boards, research employers, brief hiring markets."

Status key: **ready** (can be submitted now), **blocked** (needs the server work listed in MARKETPLACES.md), **PR draft** (do not open without user confirmation).

## Order of operations

Server work, screenshots and the demo video are done (2026-10-12): see **Form pack** below for OpenAI, Claude and Cursor. The MCP Registry entry is live (published 2026-10-13, remote-only). After each tagged release run `python plugins/scripts/build.py zip` again.

## Form pack (2026-10-12): OpenAI, Claude connector, Claude plugin, Cursor

Everything below is paste-ready. No em dashes anywhere (house style).

### 0. Before any portal: reviewer account (OpenAI and Claude both require one)

1. In a private window, sign up at https://jobs.guaqai.me with an inbox you control (for example
   `reviewer@guaqai.me`): one email code at sign-up only. Set a **username** (for example
   `employed-review`) and a strong password on the Clerk account page. Clerk here has password
   sign-in on and no second factor, so later sign-ins need no code (check once in a fresh
   private window: username, password, done).
2. Finish onboarding with any profile (for example: software engineering, India, 0-1 years).
3. In https://jobs.guaqai.me/admin, Users, find the account, action **update tier**, plan `ultimate` (the current reviewer account is Ultimate), so
   reviewers are not capped by the 50-call free trial (which also ends 2026-11-12).
4. Keep the credentials in a password manager only. They go into the portals' private reviewer
   fields, never into a ZIP, repo, issue or this file.

Reviewer instructions text (both portals):

> Open the connector in your client and sign in when asked. On the Employed sign-in page choose
> "Sign in", enter username `<USERNAME>` and password `<PASSWORD>` (no email code or MFA), then click
> Authorize on the consent screen. The account is on the Ultimate plan with sample profile data. Try:
> "Find software engineering roles in London that state visa sponsorship", "Is Stripe hiring, and
> for what?", "Find AI and machine learning internships". Account tools: "Here is my CV: (paste).
> Set up my Employed profile and show my best matches", "Save the first role and mark it as
> applied", "Follow Stripe for new roles". Profile, tracker and alert changes apply only to this
> test account and can be checked on https://jobs.guaqai.me (Profile and Saved tabs). The connector
> never applies to jobs, contacts anyone, deletes the account, or touches billing or API keys.

### 1. OpenAI (ChatGPT plugin directory)

Portal: https://platform.openai.com/plugins (org **Guaq AI**). Needs org verification under
Settings, Organization (individual or business) so the listing can show "Guaq AI".

1. Build: `python plugins/scripts/build.py zip` gives `plugins/dist/employed-openai-plugin.zip`. It
   carries name `employed` 1.5.1, display `Employed by Guaq AI`, subtitle `Live jobs from verified ATS`,
   long description (no prices, plans, trials or offers), category, website/support/privacy/terms
   URLs, square logo, 4 screenshots, at most 3 prompts, exactly 5 positive + 3 negative test cases
   (the portal shows them read-only: change them in `build.py` REVIEW and re-upload),
   `demo_recording_url`, `commerce: false`, release notes, and
   the skills **without** the npx/API-key CLI fallback (OpenAI's scan flagged it as a security risk).
2. **Upload new or existing plugin**, choose the ZIP, developer identity **Guaq AI**.
   The old draft "Employed Career Tools" (`employed-career-tools` 0.1.0) is the rejected
   skills-only package: delete it once the new one is in, so reviewers see one listing.
3. **MCPs** tab: server `https://jobs.guaqai.me/mcp`, authentication **OAuth** (dynamic client
   registration: leave client id and secret empty). Discovery is automatic.
4. **Domain verification**: leave Challenge Base URL blank. The token is in
   `OPENAI_APPS_CHALLENGE_TOKEN` in `scraper/dashboard.py` (served since #171, 2026-10-13; it is
   public by design, so GitGuardian's flag on it is a false positive). Check
   `curl https://jobs.guaqai.me/.well-known/openai-apps-challenge` prints exactly the token, then Verify.
5. **Review details** (demo account fields):
   - Login URL: `https://jobs.guaqai.me/sign-in`
   - Tenant: leave empty (Employed has no workspaces; each account is one person). If required,
     `Employed (jobs.guaqai.me), personal account`.
   - Username: the reviewer account's username or email (section 0). Password: its password.
   - Sign-in steps: "Connect the plugin and click Sign in when ChatGPT asks. On the Employed page
     enter the username and password above (no email code, no MFA) and click Authorize on the
     consent screen. The account is on the Ultimate plan with a completed sample profile, so every
     test case works as written. Profile, tracker and alert changes affect only this account and
     are visible at https://jobs.guaqai.me (Profile and Saved tabs)."
   The demo video URL is already in the ZIP: https://jobs.guaqai.me/assets/connector-demo.mp4
   Review findings fixed 2026-10-13 (#171): `update_my_profile` (also `track_job`,
   `set_email_alerts`) now `destructiveHint: true`; server instructions rewritten to describe only
   this server's tools; at most 3 prompts; no pricing in the description; 5 + 3 test cases.
6. Countries: leave unrestricted. Commerce: No.
7. **Submit for review**, tick the policy attestations. Status shows under Review status on the
   Plugins page; feedback comes by email. One review at a time per plugin. After approval you
   choose when to **Publish**. Appeal a rejection by replying to its email.

Category: the ZIP says `Productivity`. If the portal flags it again ("couldn't confirm the
category"), pick the closest of the portal's list (Business or Productivity) and keep the first
sentence of the long description as the purpose statement.

### 2. Claude connector (Connectors Directory)

Portal: https://claude.ai/directory/manage, **Submit new**, **MCP connector**. Any paid plan.

- **Connection**: `https://jobs.guaqai.me/mcp` (single URL).
- **Tools**: syncs 74 tools, each with a title, `annotations.title` and all four hints. Read-only: search_jobs, count_jobs, get_job, list_companies, company_profile, the 12 market_* and 45 intel_* views (one tool per operation, organisation accounts), api_meta, get_my_profile, profile_options, get_my_feed, list_my_applications, get_my_alerts. Write (the signed-in person's own account only): update_my_profile, track_job, follow_company, set_email_alerts. Destructive (removes something they saved): untrack_job, unfollow_company. If the portal still shows "Missing title annotation", re-sync the tools after the deploy.
- **Listing**
  - Server name: `Employed by Guaq AI`
  - One-liner (200 max): `Search live jobs from employers' own career sites, set up your job-search profile from a CV, get a ranked feed and track every application, all in chat.`
  - Description (2,000 max):

    > Employed finds open jobs. Ask in plain language and it searches live postings read directly from employers' own career pages and applicant-tracking systems (Greenhouse, Lever, Workday, Ashby, SmartRecruiters and more). Filter by role, seniority, location, work mode, technology and visa signal, count how many roles match, open one posting in full, list the employers hiring for a search, or look up an employer's hiring profile: seniority mix, functions, cities, technologies and how long roles stay open.
    >
    > Your Employed account works in the chat too. Paste a CV and Claude fills in your profile (education, target roles, cities, countries, work authorisation, experience) in one step instead of a long form, then shows your personal feed ranked against it. Save roles, record each application's status from applied to offer, and follow employers for new-role alerts: the same tracker you see on the website.
    >
    > Results appear as interactive job cards with Apply and Save buttons. Every Apply link goes to the employer's own application page. Visa sponsorship marked likely is an inference from the posting text, not a guarantee, and the cards say so.
    >
    > It changes your own profile, tracker and alerts only when you ask, and never applies to jobs, contacts anyone, deletes your account or touches billing. Sign in with an Employed account: your profile, feed, tracker and alerts are free for a few requests a day; search tools need a Pro or Ultimate plan, bought on the website.

  - Categories: `Productivity` plus `Research` (or the portal's closest; up to 5).
  - Documentation URL: `https://jobs.guaqai.me/connectors`
  - Privacy policy URL: `https://jobs.guaqai.me/privacy-policy`
  - Support contact: `support@guaqai.me` (page: https://jobs.guaqai.me/support)
  - Icon: `plugins/assets/logo-square-512.png` (or https://jobs.guaqai.me/assets/brand/logo-square-1024.png)
  - Slug (permanent): `employed`
  - Carousel screenshots (PNG, 1440 px wide, cropped to the app response, prompt supplied
    separately). The form wants URLs on our domain; the repo paths (`plugins/assets/screenshots/`)
    are not served and show "image not found":
    1. `https://jobs.guaqai.me/assets/connector-1-job-search.png`: "Find software engineering roles in London that state visa sponsorship."
    2. `https://jobs.guaqai.me/assets/connector-2-employer-profile.png`: "Is Stripe hiring, and for what?"
    3. `https://jobs.guaqai.me/assets/connector-3-internships.png`: "Find AI and machine learning internships."
    4. `https://jobs.guaqai.me/assets/connector-4-job-detail.png`: "Show me the full details of the Wise Senior Software Engineer, Global KYC and Onboarding role."
- **Directory presentation** (edit page, added by the portal 2026-10):
  - Works with: Claude (web and mobile), Claude Desktop, Claude Code, Claude API. Author `Guaq AI`,
    author URL `https://jobs.guaqai.me`. Server label: blank (slug `employed`). Has an MCP App: on.
  - Permissions summary: "Searches Employed's index of live job postings, which is public. When you
    sign in, it also reads and changes your own Employed account: your job-search profile, your
    application tracker (saved and applied roles with notes), and which employers you follow for
    new-role alerts. It cannot apply to jobs, contact employers or anyone else, see payment details,
    change your plan, or delete your account."
  - Sensitive data types: `Education and employment history`, `Citizenship and work authorisation`,
    `Job application history`, `Location preferences`.
- **Branding and media** (images must be on a domain we control, so the carousel PNGs are served
  from `scraper/assets/connector-*.png`, shipped by deploy.ps1 and CI):
  - Logo URL: `https://jobs.guaqai.me/assets/brand/wordmark-light.png` (cream background; the
    dark variant is `wordmark-dark.png`).
  - Background pattern: blank (an Anthropic CMS slug). Hero video ID: blank (needs a YouTube or
    other provider id; the demo is a self-hosted mp4). Hero video preview link:
    `https://jobs.guaqai.me/assets/connector-demo.mp4`.
  - Carousel: the four absolute URLs and prompts listed under Listing above.
  - Claude API copy text: "Connect Employed from the Messages API: add {"type": "url", "url":
    "https://jobs.guaqai.me/mcp", "name": "employed", "authorization_token": "<Employed API key>"} to
    mcp_servers and {"type": "mcp_toolset", "mcp_server_name": "employed"} to tools, with the header
    anthropic-beta: mcp-client-2025-11-20. Create the API key on your profile page at
    https://jobs.guaqai.me/profile."
  - Claude Code copy text: "Run claude mcp add --transport http employed https://jobs.guaqai.me/mcp,
    then /mcp to sign in with your Employed account. For the skill and the job-search agent as well,
    run /plugin marketplace add Guaq-AI/employed-plugins and then /plugin install
    employed@employed-marketplace."
  - Claude Code external link: `https://jobs.guaqai.me/connectors`.
- **URL configuration**: leave "Users connect to different URLs" unchecked (one URL for everyone).
- **Additional notes**:
  > All 74 tools call our own API at jobs.guaqai.me. 68 only read (the market_* and intel_* tools answer only for organisation accounts and returns an explanation otherwise). Six write, and only to the signed-in person's own Employed data: follow_company adds an employer; update_my_profile, track_job and set_email_alerts overwrite a saved value; untrack_job and unfollow_company remove one. Every write that overwrites or removes is marked destructiveHint true. No tool applies to jobs, contacts employers or anyone else, touches billing, or deletes an account. The account tools need the OAuth scope "account", granted on the Employed consent screen; a connection authorised before 13 October 2026 has to be disconnected and connected again to receive it. Search results render as an MCP App: Apply opens the employer's own application page, and Save adds the role to the person's tracker. Visa sponsorship marked "likely" is an inference from the posting and is labelled as one. The reviewer account in Test setup is on the Ultimate plan with a completed sample profile, so every tool works without a purchase.
- **Use cases**: (1) a job seeker sets up their profile from a CV in one message and gets a ranked
  feed of live roles that fit their level, place and visa situation; (2) tracking applications:
  save roles and record each status (applied, interviews, offer) by saying so; (3) researching
  whether and what an employer is hiring, and following it for new roles; (4) hiring-market
  questions such as how many open roles ask for a skill in a city. Prerequisites: an Employed
  account (profile, feed, tracker and alerts work free with a daily limit; search needs Pro or
  Ultimate, so give reviewers an account with one). Writes only to the signed-in person's own profile, tracker and alerts.
- **Company**: Guaq AI, https://jobs.guaqai.me, primary contact support@guaqai.me.
- **Authentication**: OAuth with dynamic client registration. Tools need auth from the start.
  **Additional request headers**: leave empty. Everything rides on the OAuth bearer token; there
  is no tenant id, workspace header or API key to collect from installers.
- **Allowed link URIs**: `https://jobs.guaqai.me` only. Apply links go to employers' own domains,
  which we do not own, so those keep Claude's confirm prompt.
- **Data handling**: our own API; no personal health data; no sponsored content.
- **Test & launch**: section 0 credentials and reviewer instructions; confirm every tool was run as
  a custom connector in Claude (done 2026-10-12).
- **Compliance**: all seven acknowledgements.
- After submit: automated policy scan, then usually listed as a **Community** connector; some get a
  human review. Status and reviewer feedback in the portal. Escalations: mcp-review@anthropic.com.

### 3. Claude plugin (pairs with the connector)

Same portal, **Submit new**, **Plugin bundle**. Needs GitHub connected on claude.ai with push access
to Guaq-AI/employed-plugins (or the Claude GitHub App installed on that repo).

- Repository `Guaq-AI/employed-plugins`, plugin path empty, branch `main`. **Validate**, fix any
  blocking finding, validate again (results are per commit).
- Listing details come from `.claude-plugin/plugin.json` and the README.
- Data handling: the plugin itself reads and stores no personal data; data goes only to the
  declared connector (jobs.guaqai.me); no retention in the plugin; not aimed at under-18s.
- Compliance: contact email support@guaqai.me, four acknowledgements.
- Review and submit: keep **GitHub push webhook** (Set up push updates needs repo admin).
- After a version passes, select **Publish**; a reviewer publishes the first version.

### 4. Cursor Marketplace

https://cursor.com/marketplace/publish (publisher application; every plugin is reviewed by hand).

- Organization name: `Guaq AI`
- Organization handle: `@guaq-ai`
- Contact email: `support@guaqai.me`
- Logotype URL: `https://jobs.guaqai.me/assets/brand/logo-square-1024.png`
- Description: `Employed searches live job postings read from employers' own career sites and shows employer hiring profiles, through a hosted MCP server with OAuth sign-in. It can also set up your job-search profile from a CV and track your applications. It never applies to jobs.`
- GitHub repository: `https://github.com/Guaq-AI/employed-plugins` (has `.cursor-plugin/plugin.json`)
- Owner: the Guaq AI organization if offered, else individual.
- Website URL: `https://jobs.guaqai.me`
- Follow up: marketplace-publishing@cursor.com (others report reviews of several weeks).

### Tracking until approval

| Store | Where status shows | Next action |
|---|---|---|
| OpenAI | platform.openai.com/plugins, Review status; email | answer by email, or fix and re-upload; Publish after approval |
| Claude connector | claude.ai/directory/manage | reply to reviewer feedback in the portal; mcp-review@anthropic.com if stuck |
| Claude plugin | same portal, Versions tab | Check for new commits after a fix; Publish a passing version |
| Cursor | email | marketplace-publishing@cursor.com |

Record each submission date and status in issue #151.

## Portal and form submissions

| Marketplace | Route | Fields and values | Point it at | Status |
|---|---|---|---|---|
| Claude plugin directory | claude.ai/directory/manage, Submit new, Plugin bundle | Repository `https://github.com/Guaq-AI/employed-plugins`, branch `main`, plugin path empty (repo root). Run Validate, fix Blocking rows | repo root | ready: see Form pack |
| Claude connector directory | same portal, MCP connector | URL `https://jobs.guaqai.me/mcp`; then pair with the plugin | server URL | ready: see Form pack |
| OpenAI plugin directory | platform.openai.com/plugins, Upload new or existing plugin | Developer identity (verified), ZIP `dist/employed-openai-plugin.zip`. In MCPs: connect URL, auth OAuth with DCR, domain verification token served at `/.well-known/openai-apps-challenge`. Review details: test account, demo video URL, 5 positive and 3 negative cases (already in the ZIP) | ZIP | ready: see Form pack |
| Microsoft 365 Copilot Cowork | Upload `dist/employed-m365-cowork.zip` as custom app (M365 admin center, Manage apps, Upload custom app; or `wiqd plugin provision` + `share`); public store via Partner Center (Marketplace offers, Microsoft 365 and Copilot) | Manifest 1.29 (package version `MS_VERSION`), name `Employed` (must equal the Partner Center offer name exactly), connector `authorization` `OAuthPluginVault` with the Developer Portal reference id (Copilot Chat and Researcher cannot connect without it; only Cowork registers by DCR), `validDomains` jobs.guaqai.me. `build.py zip` skips this ZIP unless `M365_OAUTH_REFERENCE_ID` is set. Do not use the `wiqd plugin import` / `atk import` output as is: it carries a placeholder `referenceId` (`employed-employed-auth`) | ZIP | Validation ticket 5883814 (2026-10-21, version 1.2.0): 1 test blocker, 3 must-fix, 3 fast follow. Code side fixed; the steps that need the Microsoft accounts are in "Microsoft validation ticket 5883814" below. Do not resubmit in Partner Center until Microsoft approves on the email thread |
| Cursor | https://cursor.com/marketplace/publish | publisher application, see Form pack | repo | ready: see Form pack |
| Kiro powers | https://kiro.dev/powers/submit/ | First/last name, email, organization Guaq AI, use case "Live job search", repo URL (contains root `plugin.json`) | repo | ready |
| Cline | New issue on cline/mcp-marketplace (template "MCP Server Submission") | Repo `https://github.com/Guaq-AI/employed-plugins`, logo `assets/logo-400.png`, tick both boxes after testing `llms-install.md` with Cline | repo | PR/issue draft below; blocked on OAuth for the tested path |
| Kimi Code CLI | No public form for the CLI marketplace's Curated tab (Kimi partners). Ask Moonshot for a partner listing (Kimi Work's plugin page feedback button, "Apply for official marketplace publication", is the documented route for Kimi Work plugins) | Install line `/plugins install https://github.com/Guaq-AI/employed-plugins`; manifest `.kimi-plugin/plugin.json` | repo | installable now; listing needs Moonshot contact (user) |
| OpenCode | PR to anomalyco/opencode (branch `dev`) adding an `### Employed` example to `packages/web/src/content/docs/mcp-servers.mdx`; PR to awesome-opencode `data/projects/employed.yaml` | drafts below | repo | drafts; not opened |
| Warp | PR to warpdotdev/oz-skills adding `.agents/skills/employed-jobs/SKILL.md` | draft below | skill | draft; not opened |
| Traycer | none (custom MCP by URL only) | INSTALL.md | URL | n/a |
| MiniMax | Feishu form https://vrfi1sk8a0.feishu.cn/share/base/form/shrcnbnpeor3z72fUkeHzrOE7vb (status check: https://vrfi1sk8a0.feishu.cn/share/base/form/shrcncjiq3QJqP0IYEFOytcEqrh, needs the same Feishu account, the submission_id and the submission email; guide https://agent.minimax.io/docs/code/agents/plugin-submission) | Source GitHub repo root `https://github.com/Guaq-AI/employed-plugins` (or the ZIP), region CN and/or US, delivery Desktop and/or Cloud. Contact MiniMax first: the server needs per-user OAuth, so it is an App/Connector, not a plain MCP | repo or ZIP | blocked on MiniMax contact; fallback is skills-only (remove `mcpServers` from the manifest) |
| DeepSeek harness (dsh-plugin.org) | Open the pre-filled issue for the separate repo Guaq-AI/employed-dsh (topic `dsh-plugin` set there, removed from employed-plugins 2026-10-13 so the Claude lint stops holding the API-key bundle) | Title `[Plugin submission] Guaq-AI/employed-dsh - live job search for dsh`; category `Integrations & Connections`; install `dsh plugin --profile web add github:Guaq-AI/employed-dsh`; license MIT | repo | ready; unverified against a live dsh |
| Mistral Vibe | Admin adds Custom MCP Connector in Work; no public store submission route documented | Name `employed`, URL `https://jobs.guaqai.me/mcp` | URL | unblocked (401 carries `WWW-Authenticate`, checked 2026-10-13); a featured listing needs Mistral contact |
| Antigravity | No public submission route found; install by repo URL | `agy plugin install https://github.com/Guaq-AI/employed-plugins` | repo | n/a |
| Qwen Code | No submission; installs the Claude marketplace | `qwen extensions install https://github.com/Guaq-AI/employed-plugins:employed` | repo | ready |
| Official MCP Registry | `mcp-publisher login http --domain jobs.guaqai.me --private-key <hex of ~/.config/employed/mcp-registry-key.pem>` then `mcp-publisher publish` in `plugins/mcp-registry` (binary from the modelcontextprotocol/registry GitHub release) | name `me.guaqai.jobs/employed` (the registry's reverse-DNS form of the domain that proves ownership, jobs.guaqai.me; people connect to `remotes[0].url`, https://jobs.guaqai.me/mcp); `remotes` streamable-http plus `packages` npm `employed-mcp` (its package.json `mcpName` must equal `name`); bump `REGISTRY_VERSION` (never reused) and republish. The login JWT expires in minutes: log in again before each publish | `mcp-registry/server.json` | **live** 2026-10-13, 1.2.0 remote-only; `employed-mcp@1.2.0` (with `mcpName`) on npm since 2026-10-13, published 2026-10-13 as entry version 1.2.1 (remote + npm `employed-mcp@1.2.0`; the registry refuses a repeated version, so `REGISTRY_VERSION` in build.py is bumped on every republish); entry 1.2.2 on 2026-10-13 pins `employed-mcp@1.2.1` (nullable output schemas) |

## Microsoft validation ticket 5883814 (2026-10-21)

Reply on the email thread (teamsubm@microsoft.com) with the new manifest; do not resubmit in Partner Center until they approve.

| # | Type | Issue | Fix |
|---|---|---|---|
| 5 | Test blocker | Connector fails to connect in Copilot Chat and Researcher | Same cause as 4: the manifest had no `authorization`, which only Cowork tolerates (it registers by DCR). Now `OAuthPluginVault` + reference id, and the OAuth server trusts Microsoft's redirect `https://teams.microsoft.com/api/platform/v1.0/oAuthRedirect` (`oauth_flow.KNOWN_REDIRECT_HOSTS`), so the consent screen names the client and shows no unverified-app warning |
| 4 | Must-fix | Auth configuration missing from the manifest | Steps 1-3 below |
| 3 | Must-fix | No sign-up / get started / contact / help links | `MS_LONG` ends with all four links. Paste the same text into the Partner Center long description |
| 1 | Must-fix | Name mismatch (Partner Center "Employed", manifest "Employed by Guaq AI") | `name.short`, `name.full` and the connector `displayName` are `MS_NAME` = `Employed` |
| 2 | Fast follow | Account dependency not stated | `MS_LONG` carries their sentence (active account, contact support). Same in Partner Center |
| 6 | Fast follow | Screenshots do not show the app in Microsoft 365 | Take new screenshots in Copilot Chat / Teams showing the Employed name, icon and a tool result (needs a tenant with a Copilot licence) |
| 7 | Fast follow | Screenshots have no captions | Add a caption inside each image (e.g. "Search live jobs from Copilot Chat") before uploading to Partner Center |

Steps that need the Microsoft accounts (after the server change is deployed):

1. Mint the static OAuth client Microsoft will use (stateless signed client; nothing is stored):
   `curl -sS https://jobs.guaqai.me/oauth/register -H 'content-type: application/json' -d '{"client_name":"Microsoft 365 Copilot","redirect_uris":["https://teams.microsoft.com/api/platform/v1.0/oAuthRedirect"],"token_endpoint_auth_method":"client_secret_post"}'`
   Keep `client_id` and `client_secret` from the reply out of the repo.
2. Teams Developer Portal (dev.teams.microsoft.com), Tools, OAuth client registration, Register client: base URL `https://jobs.guaqai.me`, client ID and secret from step 1, authorization endpoint `https://jobs.guaqai.me/oauth/authorize`, token and refresh endpoints `https://jobs.guaqai.me/oauth/token`, scope `read:jobs account`, PKCE enabled (the server refuses an authorize request without S256 PKCE), usable by any Teams app / any tenant. Copy the OAuth client registration ID.
3. `M365_OAUTH_REFERENCE_ID=<id> python plugins/scripts/build.py zip`, then set `MS_OAUTH_REFERENCE_ID`'s default in `build.py` to that id (a pointer, not a secret) so later builds keep it. Validate with `wiqd plugin validate --mode deep --package-file plugins/dist/employed-m365-cowork.zip`, and attach `manifest.json` from the ZIP to the reply.

## Submitted 2026-10-13 (user approved; posted as buddywhitman)

| Where | Link | What | Follow-up |
|---|---|---|---|
| Z.ai ZCode | https://github.com/zai-org/zcode-plugins/pull/92 | `external_plugins/employed/` + `assets/employed/icon.png` + marketplace entry, declared UI Plugin; `validate.py` and `build_dist.py` pass | Answer review; bump version in both places on any content change |
| OpenHands | https://github.com/OpenHands/extensions/pull/768 (ready for review) | `integrations/catalog/employed.json` (hosted OAuth MCP) + regenerated index; 117 catalog tests pass (UTF-8 mode) | **User**: replace the HUMAN comment with a 20+ character note in your own words, then mark ready for review (agents may not edit that section) |
| OpenCode docs | https://github.com/anomalyco/opencode/pull/55151 | `### Employed` example in `mcp-servers.mdx` (base `dev`) | Maintainers may decline vendor examples; awesome-opencode is the fallback |
| awesome-opencode | https://github.com/awesome-opencode/awesome-opencode/pull/855 | `data/projects/employed.yaml`; validator passes | none |
| Warp oz-skills | https://github.com/warpdotdev/oz-skills/pull/33 | `.agents/skills/employed-jobs/` with a "Setup in Warp" section | Repo so far only has Warp-authored skills; may be declined |
| DeepSeek Harness hub | https://github.com/dshplugin/dsh-plugin-hub/issues/189 | Submission issue for Guaq-AI/employed-dsh (listing is also crawled from the `dsh-plugin` topic) | none |
| Hermes Agent | https://github.com/NousResearch/hermes-agent/pull/137846 | `optional-mcps/employed/manifest.yaml` (the vendor-hosted MCP catalog, a better fit than `plugin-catalog/`); 42 catalog tests pass | A `plugin-catalog/employed.yaml` (skills package, pinned sha) can follow once this lands |
| Devin | https://github.com/CognitionAI/devin-marketplace/pull/86 | `optionalPlugins` entry pinned to decb96a; `validate.py --fetch` passes; CLA accepted by the user | A new release needs a sha-bump PR |
| Cline | https://github.com/cline/mcp-marketplace/issues/2960 | Server submission (repo, 400x400 logo, remote OAuth notes); the user tested setup in Cline first | none |
| GrokBot icon | https://github.com/ZeroPointRepo/GrokBotDev/pull/59 | `public/icons/plugins/employed.png` (128px); the listing showed a letter tile because their icon fetch never ran for our slug | none |

Forks created for these: buddywhitman/{zcode-plugins, extensions, opencode-anomalyco, awesome-opencode, oz-skills, hermes-agent, devin-marketplace}. Note: upstream opencode has a branch named `docs`, so a fork branch named `docs/...` is rejected ("directory file conflict").

## Status 2026-12-24 (bundle 1.5.1)

- MCP Registry 1.5.1 published (DNS auth on guaqai.me; the TXT record was removed afterwards).
- Public repos employed-plugins and employed-dsh synced.
- zai-org/zcode-plugins#92 bumped to 1.5.1; CognitionAI/devin-marketplace#86 pinned to employed-plugins 4a2aa9d.
- Open: ZCode #92, Devin #86, Warp #33, Hermes #137846, Cline #2960, OpenHands #768.
- Closed without merge: OpenCode #55151, awesome-opencode #855, GrokBot icon #59.

## Pull requests on third-party repos (drafts, do not open without confirmation)

### Devin: CognitionAI/devin-marketplace

Edit `.devin-plugin/plugin.json`, append to `optionalPlugins` (sorted, after the last third-party entry), then run `python3 scripts/validate.py --fix` and `--fetch`:

```json
{ "source": "url", "url": "https://github.com/Guaq-AI/employed-plugins.git", "sha": "<40-hex sha of the release commit>" }
```

Title: `Add Employed by Guaq AI (live job search MCP plugin)`. Body: what it does (read-only job search over verified ATS boards via the hosted MCP server `https://jobs.guaqai.me/mcp`, OAuth), data sent (filters and ids only), license MIT, privacy https://jobs.guaqai.me/privacy-policy, reviewed commit sha, tested with `devin plugins install --local`.

### ZCode: zai-org/zcode-plugins

Copy `plugins/dist/zcode/` over the repo root (it holds `external_plugins/employed/`, since `plugins/` is reserved for Z.ai's own plugins, and `assets/employed/icon.png`, which the CDN serves); add to root `marketplace.json`:

```json
{ "name": "employed", "source": "./plugins/employed", "description": "Search live jobs verified on real employer ATS boards, research employers, and brief hiring markets.", "description_i18n": { "en": "Search live jobs verified on real employer ATS boards, research employers, and brief hiring markets.", "zh-CN": "搜索经雇主招聘系统验证的在招职位，调研雇主招聘情况，并生成招聘市场简报。" }, "version": "1.2.0", "author": { "name": "Guaq AI" }, "icon": "https://raw.githubusercontent.com/Guaq-AI/employed-plugins/main/assets/icon-512.png", "category": "productivity", "keywords": ["jobs", "hiring", "careers", "mcp"] }
```

Run `python3 scripts/validate.py`, `python3 scripts/build_dist.py`, `git diff --check`. Title `feat(employed): add live job search plugin`. Body per their checklist: user problem, tested behavior, version 1.2.0 registered, network access only to `https://jobs.guaqai.me/mcp` (filters and ids plus sign-in token), no hooks, no file writes, MIT.

### Hermes: NousResearch/hermes-agent

Add `plugin-catalog/employed.yaml`:

```yaml
name: employed
repo: https://github.com/Guaq-AI/employed-plugins
sha: <40-hex release sha>
description: Live job search over verified employer ATS boards via a hosted MCP server, plus job-search skills. Portable Agent Plugins v1 package (skills and mcp.json, no code).
maintainer: Guaq-AI
tier: community
category: tools
docs_url: https://github.com/Guaq-AI/employed-plugins/blob/main/docs/INSTALL.md
version: "1.2.0"
platforms: []
capabilities:
  provides_tools: []
  provides_hooks: []
  provides_middleware: []
  requires_env: []
```

PR body must disclose (rule 13): network calls to `https://jobs.guaqai.me/mcp` (filters, ids, OAuth token), no shell commands, no background processes, no stored credentials by the package, no telemetry. Run `hermes plugins validate` on a checkout at the pinned sha first. Submitter must be the repo owner (Guaq-AI).

### GrokBot: ZeroPointRepo/GrokBotDev

Add `content/plugins/employed.md` (filename equals slug). Front matter per CONTRIBUTING section 5: `type: plugin`, `slug: employed`, `name: Employed by Guaq AI`, `tagline` (90 chars max) "Live jobs from verified employer ATS boards, plus hiring profiles", `category`/`subcategory` a valid pair from section 6 (check the taxonomy there), `install_steps` (2 to 4 short steps: create an account, add MCP `https://jobs.guaqai.me/mcp`, ask for jobs), `prompt` (at least 120 chars: tells the bot to read https://jobs.guaqai.me/connectors, integrate via MCP, never invent endpoints, never apply on the user's behalf), `project_url: https://jobs.guaqai.me`, `repo_url: https://github.com/Guaq-AI/employed-plugins`, `author`, `added_at`, `updated_at`, `status: proposed`. Body: `## What it does` and `## Use it in Grok Bot`, at least 400 characters. Do not set `verified_at`. Run `npm run validate`. Contributions are CC BY 4.0.

### OpenHands: OpenHands/extensions

Add `integrations/catalog/employed.json` (validates against `catalog.schema.json`):

```json
{
  "id": "employed",
  "name": "Employed by Guaq AI",
  "description": "Search live jobs verified on real employer ATS boards, with employer hiring profiles.",
  "categories": ["Jobs", "Research"],
  "appUrl": "https://jobs.guaqai.me",
  "docsUrl": "https://jobs.guaqai.me/connectors",
  "notes": "Hosted MCP server. OAuth with dynamic client registration is handled by the server in the browser; read-only tools.",
  "connectionOptions": [
    { "id": "oauth", "provider": "mcp", "transport": { "kind": "shttp", "url": "https://jobs.guaqai.me/mcp" }, "auth": { "strategy": "oauth2", "oauth": { "clientAuthentication": "none" } } }
  ],
  "iconBg": "#CCFF33",
  "iconColor": "#14110F",
  "keywords": ["jobs", "hiring", "careers", "ats", "internships"],
  "installHint": "Sign in to Employed in the browser when prompted. A free account is enough."
}
```

Optionally also add `skills/employed-jobs/` (copy of `plugins/skills/employed-jobs`).

### Cline: issue on cline/mcp-marketplace

Title `[Server Submission]: Employed by Guaq AI`. Repo URL `https://github.com/Guaq-AI/employed-plugins`; logo `assets/logo-400.png` (400x400); additional info: remote Streamable HTTP server with OAuth, no local install, see `llms-install.md`.

### OpenCode docs: anomalyco/opencode

Base branch `dev`. In `packages/web/src/content/docs/mcp-servers.mdx`, under `## Examples`, after the last example add:

````mdx
### Employed

Add the [Employed](https://jobs.guaqai.me) MCP server to search live job postings read from employers' own applicant-tracking systems and research employer hiring.

```json title="opencode.json"
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "employed": {
      "type": "remote",
      "url": "https://jobs.guaqai.me/mcp"
    }
  }
}
```

Then sign in with `opencode mcp auth employed`.
````

Title `docs: add Employed MCP server example`. Body: remote server with OAuth discovery and dynamic client registration (`opencode mcp auth` works with no client id), tested with `opencode mcp auth employed` and a search prompt. Maintainers may decline vendor examples; awesome-opencode is the fallback.

### awesome-opencode: awesome-opencode/awesome-opencode

Add `data/projects/employed.yaml`:

```yaml
name: Employed by Guaq AI
repo: https://github.com/Guaq-AI/employed-plugins
tagline: Live job search MCP server and skills for OpenCode, from verified employer ATS boards
description: Remote MCP server (OAuth, works with opencode mcp auth) plus Agent Skills for searching live roles, researching employers' hiring and tracking applications. Every result links to the employer's own apply page.
```

Commit `docs: add employed to projects`. Their requirement "directly related to OpenCode" is met by the OpenCode section in `docs/INSTALL.md`.

### Warp: warpdotdev/oz-skills

Add `.agents/skills/employed-jobs/SKILL.md` (copy of `plugins/skills/employed-jobs/SKILL.md` and its `references/`). Title `Add employed-jobs skill (live job search via the Employed MCP server)`. Body: what the skill teaches (filter vocabulary, eligibility caveats, never apply on the user's behalf), that it needs the Employed MCP server added in Warp (URL plus OAuth), tested with a Warp agent. Questions go to the Warp Preview Slack.

## OpenClaw (ClawHub) commands, run by a human with a ClawHub login

```bash
clawhub login
for s in employed-jobs job-search-from-resume employer-research hiring-market-brief application-tracker; do
  clawhub skill publish ./plugins/skills/$s --slug $s --name "$s" --categories research,productivity --topics "jobs,hiring,careers"
done
```

Add `metadata.openclaw.requires` only if a skill starts needing environment variables (none do; the MCP server carries auth).

## User-side steps nobody else can do

Paid claude.ai plan for the Claude portal; verified OpenAI developer identity and a reviewer test account; Partner Center account for the Microsoft store; MiniMax contact; Feishu account for MiniMax status checks; screenshots and demo video; GitHub topic `dsh-plugin` on Guaq-AI/employed-dsh (set during repo creation).

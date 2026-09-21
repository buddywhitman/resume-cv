> Part of scraper/ architecture. Index: [CLAUDE.md](../CLAUDE.md) · pipeline overview: [docs/ARCHITECTURE.md](ARCHITECTURE.md).

# Observability and payments configuration
- **`telemetry.py` (Sentry)** and **PostHog** are both no-ops unless their key is set, so
  local dev, CI and the Playwright suites ship no third-party script and send no events.
  PostHog's key is substituted into the template at serve time (`get_dashboard_html`);
  the literal `__POSTHOG_KEY__` placeholder is what the page's `PH_ON` check tests for.
- **Sentry init is version-tolerant on purpose.** The container had sentry-sdk 2.20, which
  rejects `enable_logs` and fails the *entire* init over one unknown keyword — losing all
  error reporting. It now drops an unsupported option and retries. `_scrub` removes
  credentials and `resume_text` before any event leaves the process.
- **`scraper/deployment/docker-compose.yml`'s `environment:` block is an allowlist, not a
  pass-through.** A variable not named there never reaches the process however it is set
  in `.env`. Compose also reads `.env` from the *compose file's* directory, so the edge
  node needs `docker compose --env-file ../.env up -d --force-recreate` — without the
  flag every `${VAR:-default}` silently takes its default. Both of these cost an afternoon:
  POSTHOG_KEY and SENTRY_DSN were in `.env` and still unset inside the container, and the
  deployed compose file was additionally stale, still pinning the `SCRAPE_ROLE_TYPE=both`
  coverage ceiling because `deploy.ps1` does not ship `deployment/`.
- **Dodo's API is behind Cloudflare, which rejects urllib's default agent** with "Error
  1010: Access denied — blocked based on your browser's signature". Not auth, not rate
  limiting: the request never reaches Dodo. `dodo_payments._api` sends a browser UA. Same
  class of trap as the Darwinbox WAF.
- Verified against the live test account that the price band is decided by **billing
  country**, not by our IP guess: an Indian billing address resolves to the ₹199 localized
  price, a US one to $19, and a US address sending an INR currency hint still charges the
  US amount. INR is not enabled as a billing currency on the account, so checkout presents
  the low band as its USD equivalent ($2.09) — the amount is right, the symbol is not, and
  `pricing_table()`'s note says so rather than letting the page overstate it.


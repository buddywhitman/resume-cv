---
type: note
title: "company and team research"
---

# Tailscale: Software Engineer, Strategic Projects (Remote)

Prepared 2026-12-05. Nothing sent. Apply: https://job-boards.greenhouse.io/tailscale/jobs/4721714005

## Company and role
- Fully remote company; the team reports to an engineering manager and ultimately to the co-founder and Chief Strategy Officer. The listing says "Remote (United States)" but the tracker finds no residency or authorisation requirement: apply as a contractor through your Indian company if hiring from India is not possible. Ask in the first note. Funding stage: not verified this run (Tailscale is a venture-backed company with several rounds; confirm before sending).
- AI-native team: heavy daily use of coding agents, owning the production bar on agent-generated prototypes (MCP gateways, LLM proxies, sandboxes), hardening, observability, reference-customer integrations. Light travel under 10%, mostly North America.
- No years of experience are stated.

## Fit (career-kb only)
- MCP and OAuth: shipped a remote MCP server with OAuth 2.1, PKCE, dynamic client registration and OpenID discovery for Claude and ChatGPT; closed a reported consent-phishing vector in that authorization server (callback labelling, spoof blocking, rate limits). This maps to the identity and MCP-gateway lines.
- Prototype to production: 94% of a 615-commit codebase authored, 2,690 automated tests, 30 ADRs, a parallel CI DAG with secret scanning.
- Distribution: MCP server and npm CLI across 10+ agent marketplaces.

## Gaps, state plainly
- Go is a stated must: none on file. Python and TypeScript are the strong languages; networking is basic.
- No production on-call or incident-response experience at a company; no SAML, SCIM or IdP-sync work on file.
- Graduating July 2027; US-listed role, so employment from India needs a contractor arrangement or global hiring.

## people_todo
- LinkedIn: "Tailscale strategic projects", "Tailscale engineer MCP". Engineer first (referral), then the engineering manager. Do not guess names.

## Named contacts (public sources, found 2026-12-06; verify the name and title on LinkedIn before sending)
- Remy Guercio: Aperture Product Lead at Tailscale and author of the Aperture posts (private alpha 2026-01-27, GA 2026-08-26): https://tailscale.com/blog/aperture-private-alpha and https://tailscale.com/blog/aperture-ga. The posting for this team names Aperture, the identity-aware LLM gateway, as one of its initiatives, so he is adjacent to the team, not necessarily its hiring manager.
- The team's Engineering Manager and the co-founder it reports to are not named in any public source I found; do not guess them. A one-line question to Remy can ask who is hiring.

## Named contacts added 2026-12-14 (public sources; verify name, title and team on LinkedIn before sending)
- **James Tucker**: Tailscale engineer; 9 commits in wgengine and 35 in ssh (netstack, UDP read feedback, ssh teardown). Source: github.com/tailscale/tailscale commits
- **Mike Shaver**: author of Tailscale's Oct 2026 'Tailscale SSH: findings and fixes' post. Source: tailscale.com/blog/tailscale-ssh-findings-fixes

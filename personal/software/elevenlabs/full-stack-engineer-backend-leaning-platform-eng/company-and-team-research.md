---
type: note
title: "company and team research"
---

# ElevenLabs · Full-Stack Engineer (Backend Leaning) - Platform Engineering · research (2026-11-15)

Company facts (stage, India office, remote policy) are in `applications/9f7ae8eda3/research.md`. Eligibility: ok (remote, no country restriction).

## What the team ships
Core Platform: users, workspaces and permissions across every ElevenLabs product. Two focus areas: Workspaces & User Management (API keys, login, analytics, admin tooling,
workspace security for enterprise customers) and Permissions & Resources (generic resource and permission services; e.g. a customer with a million agents managing access).

## KB items that map
1. exp-guaq.09 / exp-guaq.10: OAuth 2.1 authorisation server (PKCE, dynamic client registration, stateless HMAC tokens, OpenID discovery) distributed to five agent clients; closed a consent-phishing vector (unverified-callback labelling, product-name spoofing blocked, per-IP registration limits).
2. exp-guaq.23: multi-tenant ticketing platform (NestJS API, Next.js web, Expo scanner; Prisma/Postgres, 65 models; 471 API tests).
3. exp-guaq.12: plan changes only through the payment webhook (correctness on the request path).

## Gaps
- No RBAC/ABAC policy engine at enterprise scale; no SSO/SAML/SCIM in the KB.

## People (ElevenLabs total: at most 3 people across the three ElevenLabs packets, one per day)
people_todo: LinkedIn people search: company "ElevenLabs", keywords "platform" OR "identity" OR "permissions" OR "workspaces", title engineer.
Order across ElevenLabs: the Studio or Platform engineer first (whichever role the owner applies to first), then the shared alumni note.

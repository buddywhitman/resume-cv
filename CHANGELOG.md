# Changelog

Every production release, newest first. Generated from each promotion pull request (docs/releasing.md); edit the PR body, not this file.

## [1.1.0] - 2026-12-10

**Roles at the office they belong to**

The map now places roles at real company offices, opens where you are, and asks before using your location.

### Features

- **Real office pins** — companies' actual buildings from OpenStreetMap, in 27 cities, each one a pin. A role that only names a city shows at every office the company has there.
- **Opens near you** — the map starts on the densest nearby area, using your approximate location, or your exact one if you allow it. Near me asks first.
- **Use with AI** — connect Claude, ChatGPT, Codex, GitHub Copilot or Cursor to your profile, with logos and marketplace links.
- **Free plan counts every role you view** — the 10 free roles are counted across the feed, map and swipe; when they are used up, a sign-in or upgrade prompt slides up.

### Bug fixes

- **Doubled counts on the map** — buildings with the same name were counted as one pin, so a company showed ten times its roles.
- **Cookie banner buttons** — Decline and Accept now sit together on phones instead of wrapping.
- **Map fits the screen** — the map card is sized to your viewport on phones, tablets and desktops.

## [1.0.0] - 2026-12-09

**Where the changelog begins**

Employed by Guaq AI is live at jobs.guaqai.me. Releases before this one were not itemised; from here every production release is listed, newest first.

### Features

- **Live roles from employers' own boards** — every role is read from the employer's applicant-tracking system and removed when the employer takes it down.
- **Feed, filters and profile matching** — your profile decides what you see; filters narrow it for one visit.
- **Job map** — roles by city and company, with clustering.

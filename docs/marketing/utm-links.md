---
type: note
title: "utm links"
---

# Campaign and persona links (D3, #445)

Every link we put in a reel, a DM, a story, a bio, a creator brief, an ad, a WhatsApp or Telegram
post, an email or a QR code is built with one tool:

```bash
cd scraper
python scripts/marketing/utm_link.py --source sp_auto_dm --medium dm --campaign l2_batch_2612 \
    --content R001-s1 --term batch --place india --city bengaluru --level entry --view map \
    --check --register --owner <who>
```

It prints one URL. Do not type or edit links by hand: the tool checks the naming convention, refuses
personal data, picks the most specific page that is live today, and records the link.

## What a link carries

**UTM** (master plan 11.5): lower case, no spaces, never personal data.

| Parameter | Values |
| --- | --- |
| `utm_source` | `sp_auto_dm` (every DM link), `ig_bio`, `ig_story`, `cr` (creator), `amb` (ambassador), `wa`, `tg`, `blog`, `email`, `qr`, `ph`, `hn`, `rd` (Reddit ad), `meta` (Meta ad), `isa` (US student groups), `seo` |
| `utm_medium` | `reel`, `story`, `dm`, `bio`, `post`, `channel`, `qr`, `ad`, `email` |
| `utm_campaign` | `{lane}_{pillar}_{yymm}`, e.g. `l2_batch_2612`, `l1_opt_2701` |
| `utm_content` | reel `R###` plus segment `-s1`/`-s2`/`-s3`; creator asset `CR-###-A##`; ambassador `AM-###`; college session `CL-###`; partner `PT-###` |
| `utm_term` | the comment keyword: `batch`, `check`, `plan`, `opt`, `sponsor`, `campus` |

**Intent**: what the person in the reel is looking for. Use the same slugs as the public pages
(`/jobs/...`, `/map/...`).

| Flag | Meaning | Example |
| --- | --- | --- |
| `--place` | country slug | `india`, `united-states`, `united-kingdom` |
| `--city` | city slug | `bengaluru`, `pune`, `new-york` |
| `--field` | field slug from the hub URLs | `software-engineering`, `data-ai-research` |
| `--level` | `internship`, `entry` (new grad), `experienced` | `entry` |
| `--visa` | only roles whose posting states visa sponsorship | |
| `--company` | an employer the hook names | `nvidia` |
| `--q` | a search term | `embedded` |
| `--view` | `cards`, `table`, `map`, `swipe` | `map` |
| `--surface` | `auto` (map page if `--view map`, else jobs page), `home` (the landing page), `campus` (placement teams) | |

## What happens when someone taps it

1. **Before sign-up** they land on the public page for that persona: for example
   `/map/india/bengaluru/entry-level` or `/jobs/visa-sponsorship/united-states`. Those pages are live
   counts from the index, not a mock-up.
2. The page's "Find roles for you" and "See only the roles you're eligible for" links pass the link's
   UTM and intent on (`links.carry`). The page's own place, field and level are already in them.
3. **The app keeps the intent for 14 days** (`guaq.intent` in the browser) and PostHog keeps first-touch
   `utm_source` and `utm_content` on the person.
4. **The first feed after sign-up** opens on that intent, once: city or country, level, field, stated
   sponsorship, company or search, and the view. A part the person's profile does not reach is skipped
   (never an empty feed), and a banner says what was applied with "Show my whole feed".
5. **Reel, story, DM and bio traffic to the home page** (`--surface home`) sees the live map of the
   place instead of the product video (decision D3, option b). Organic and search visitors keep the
   quiet hero.

## Measuring it

Events: `reel_hero_shown`, `landing_intent_applied` (`applied`, `missed`, `utm_content`),
`landing_intent_cleared`, `hub_view` (server, with `utm_source`). Funnel by reel: master plan 11.6,
breakdown by `utm_content`. `missed` shows which promises the feed could not keep for those people:
a hook whose `missed` share is high is promising roles we do not have for them.

## Checking a link someone else made

```bash
python scripts/marketing/utm_link.py --parse "https://jobs.guaqai.me/map/india?utm_source=..."
```

prints the path, UTM, intent, whether it counts as reel traffic, and any problem.

## The registry

`docs/marketing/utm-registry.csv`: one row per `utm_content`, written by `--register`. An id is never
reused for a different link.

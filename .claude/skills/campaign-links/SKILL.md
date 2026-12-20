---
name: campaign-links
description: Build every link for a reel, DM, story, bio, creator brief, ad, WhatsApp/Telegram post, email or QR code with UTM codes and persona deep-link parameters, so each viewer lands on the exact roles and view the hook promised. Use whenever writing reel scripts, DM flows, campaigns or any outbound link to jobs.guaqai.me.
---

# Campaign links

Never type a jobs.guaqai.me link by hand for marketing. Build it:

```bash
cd scraper
python scripts/marketing/utm_link.py --source <src> --medium <medium> --campaign <lane_pillar_yymm> \
    --content <R###-s#|CR-###-A##|AM-###|CL-###|PT-###> [--term <keyword>] \
    [--place <country-slug>] [--city <city-slug>] [--field <field-slug>] [--level internship|entry|experienced] \
    [--visa] [--company <name>] [--q <term>] [--view cards|table|map|swipe] [--surface auto|home|campus] \
    --check --register --owner <who>
```

1. Read `docs/marketing/utm-links.md` for the value lists (sources, mediums, content ids, keywords).
2. Give each hook its persona: who it speaks to (place, city, level, field, visa, company) and the
   view that sells it (map for "where are the jobs", cards for "what can I apply to").
3. One `utm_content` per reel segment or asset. Check `docs/marketing/utm-registry.csv` first; never
   reuse an id.
4. Always `--check` (keeps the most specific page that is live today) and `--register`.
5. No personal data in any parameter: no names, emails, phone numbers or handles.
6. Put the printed URL, unchanged, in the script, the DM flow or the brief. To audit a link, use
   `--parse "<url>"`.

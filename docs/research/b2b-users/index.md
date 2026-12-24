# B2B user research: index

Who uses the hiring-intelligence workspace, what each of them needs to decide, and the screens that answer it. Written 14 December 2026 from the product knowledge base, the design brief, primary regulatory sources and a visual QA of the demo videos.

Read the file for the audience you are working on:

| File | Covers |
| --- | --- |
| [universities.md](universities.md) | Education groups, registrars, IQAC, deans, heads of department, academic directors, professors, placement and careers, international offices, admissions, buyers; the wider segment (colleges, polytechnics, business and medical schools, bootcamps, edtech, schools). Stories U1 to U33. |
| [compliance.md](compliance.md) | Accreditation and regulation by country (India, UK, US, Australia, Canada, cross-border, alternative-data due diligence): what each asks, what Employed can evidence, what it never can. |
| [government.md](government.md) | Investment promotion, skills missions, workforce boards, LSIPs, SEZs, planners, researchers. Stories G1 to G12. |
| [private-markets.md](private-markets.md) | VC associates, partners, platform heads, PE deal teams and operating partners, corporate development, venture debt, LPs. Stories P1 to P12. |
| [public-markets.md](public-markets.md) | Analysts, PMs, quants, data strategists, compliance, credit, IR, ESG, Indian PMS. Stories M1 to M10. |

## Rules every screen and demo follows

1. Market-side only: what employers post. Never an institution's outcomes, never official statistics.
2. Stated and inferred are never mixed; inferred is labelled.
3. Coverage and history are said in words: about 80 to 95 days of daily panel today.
4. Every figure has an as-of date and a method link.
5. No customer or prospect names in demos. Roles are named ("for a registrar"), people are not.

## Build backlog (in order)

| # | Item | Stories | Status |
| --- | --- | --- | --- |
| 1 | Phone header: logo, account, menu; audience and workspace in the drawer | all | PR #691 |
| 2 | Country names, seeded pickers, thesis list under five points, folded saved views | P2, U15, M1 | PR #691 |
| 3 | Curriculum check defaults to the programme's field | U7, U16 | PR #691 |
| 4 | Growth tiles hidden or labelled before the panel covers the window; visa chart marks tagging changes | P3, G8, U28 | PR #691 |
| 5 | Entry-level sentiment line on the education snapshot | U2, U27 | PR #691 |
| 6 | Cite this on figures | U32, G5 | PR #691 |
| 7 | Report templates per regime with regime and slot columns | U8, U10 | later |
| 8 | Field by place matrix with growth; specialisation ranking; elective planner; course view | U1, U13, U17, U22 | later |
| 9 | Region-scoped watch and alerts for government seats | G2 | later |
| 10 | Provenance and DDQ pack, after the compliance gaps close | M6, U9 | later |

## Demo coverage

Each video is organised by role, one chapter per role, and each chapter walks that role's flow. The chapter list and the story ids it covers live in docs/demos/scenes_<audience>.py (`chapter=` and `stories=` on each step); docs/demos/<audience>/features.md is generated from them.

<!-- ssot-okf:begin -->
5 documents.

## Documents

- [compliance](./compliance.md)
- [government](./government.md)
- [private markets](./private-markets.md)
- [public markets](./public-markets.md)
- [universities](./universities.md)
<!-- ssot-okf:end -->

# 0020 · 2026-11-24 · profile PDF becomes authoritative; Google cover letter; Canonical swap

Previous: [0019](0019-2026-11-24-scout-pm.md)
Where: cloud session `session_01HrSrR4w19v4x7kUJBZ5URU`. Gmail still has only `delete_draft`.

## Owner instructions (2026-11-24) and what was done
- **Canonical swap: yes.** `3442bef92d` (Graduate Software Engineer, Open Source and Linux) is `tailored`; `59489850b8` is `overflow`.
- **LinkedIn `Profile.pdf` is authoritative** for titles, dates, employers and role attribution (PR #299, merged). Ledger `entries` now: Fettle Founding Engineer Jan-Jun 2026; Guaq CTO Jul 2026-; SolarMobil Systems Head; DCPR Forward Deployed Engineer; Teachafy ML Engineer; Krop, Symbionic, CoreEL, Kraftr, fATE, Foodswipe, SP Robotic Works titles/dates; two research-assistant entries (MIT Jun 2025-; MAHE/DGIR Dec 2024-Apr 2025); education dates; honours; 4 publications; `titles.yaml` official titles; profile dossier timeline.
- **Attribution changed:** OCR pipeline (50TB+, K8s, PyPI) and the fashion-house design tool are Teachafy work; RAG, the n8n rewrite (6.5x), Frappe/WhatsApp HR agent and the CLIP fix are DCPR work (bullet `entry` fields moved, ids kept).
- **Certifications:** the PDF lists names only (SSCP, Snowflake Certified Data Engineer, AWS Cloud Solutions Architect, Claude Certified Architect (CCAR-F), Microsoft Certified Power BI Architect): still NO dates, credential ids or links on file. Names recorded exactly; the "trailing line only" rule stands.
- **Metrics:** the PDF's Guaq figures (700K+ postings, 30K+ boards, 620 npm downloads, ...) differ from the measured ledger values (616K, 14,395 boards): recorded as owner-stated; measured values stay canonical until re-measured.
- **Packets rebuilt with the new dates:** 138 ready packets (all 10 deep-prepared and Google included). 26 could not be rebuilt (posting closed 404, rate-limited, or unreadable page) so they are now `held` with a reason: do not apply those until re-checked (they carry the old dates).
- **Google Student Researcher (`2adc290756`):** the packet had no cover letter. `cover-letter.txt` (403 words) and `cover-letter-notes.md` (what I changed and why, from the old letter and the 2026 résumé) are in the packet.

## Next
- Owner: apply (Google first, due 2026-12-04); first "I applied" click tests the repo-backed flow; Matrice/Finn/Collabora; Rox contacts; certification dates and ids if they are to be used.
- Held packets: re-check, then `tracker.py packet <id>`.
- Cosmetic: Wellfound intake parser; Gem slug names.

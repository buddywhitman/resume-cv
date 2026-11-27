# 0022 · 2026-11-25 · JD-mirrored titles, certifications verified, CrewAI FDE, AISTATS rebuttal

Previous: [0021](0021-2026-11-25-scout.md)
Where: cloud session `session_01HrSrR4w19v4x7kUJBZ5URU`. Gmail still has only `delete_draft`.

## Done (PR #300, merged)
- **Display titles tailored to the JD.** `kb.display_title` + `titles.yaml` `allowed` lists: Founding Engineer / ML Engineer / Forward Deployed Engineer / Firmware Engineer entries show the posting's own role words (SWE, MLE, AI Engineer, Research Engineer, ...) where the function is allowed; CTO and Systems Head keep their title and add the function in parentheses; no seniority words, no employer/date change, internships never mirrored. Official titles stay in the ledger, forms and `report.json → titles_shown`. All 139 ready packets rebuilt. Side effect to watch: three entries can show the same title on one page (e.g. "Research Engineer" x3 on Harvey); a cap of two mirrored entries per page is a one-line change if it looks odd.
- **Certifications verified from the owner's links** (ledger `certifications`): Claude Certified Architect - Foundations (Anthropic badge, issued 2026-07-19, expires 2027-07-19) is real; AWS Cloud Solutions Architect (2026-04-28), ISC2 SSCP training (2026-04-30), Snowflake Data Engineering (2026-04-30), Microsoft Power BI Developer and Architect (2026-10-11) are Coursera Specializations, NOT the exam certifications. Safe wording only; the LinkedIn wording ("SSCP", "Snowflake Certified Data Engineer", "Microsoft Certified Power BI Architect") overstates three. The screenshots the owner mentioned did not arrive; names and dates come from the public pages.
- **AISTATS 2027: rebuttal round, borderline accept.** Wording stays "under review"; never quote the recommendation; accept/reject checklists in ledger `aistats_venue`; calendar item added (find the notification date).
- **CrewAI Forward Deployed Engineer (Bangalore, remote), `8ed560c06f`:** posted 2026-11-24, no years stated, Series A (Insight Partners, ~$18M total), headcount ~73. Deep packet built (override, research, outreach with people_todo). Gap to say out loud: no titled solutions-engineer role, no CrewAI repo contribution yet (a small merged PR would move it most). `jobs.workable.com` has an open API (`/api/v1/jobs?query=&location=India` lists remote India jobs; apply.workable.com rate-limits): `fetch_jd` reads it now; worth a scout source.
- **Conflict flagged:** profile says Guaq CTO from Jul 2026, the MRR history counts from a Nov 2025 founding ("11 months"). Duration removed from the summary; owner to say which start applies.

## Next
- Owner: resolve the Guaq start date; apply (Google first, due 2026-12-04); CrewAI promptly (posted yesterday); rebuttal for AISTATS.
- Optional: cap mirrored titles; add a Workable India sweep to the scout.

---
name: employed-jobs
description: Use when the user is job hunting or researching employer hiring: finding open roles by title, seniority, location, work mode, skills or visa sponsorship, counting matching roles, listing who is hiring, or reading one employer's hiring profile. Uses the Employed connector (live postings from employers' own application systems).
---

# Employed job search

Use the Employed tools, in this order of preference:

1. `api_meta` once if you are unsure which filter values exist (domains, role types, cities).
2. `count_jobs` for "how many" questions before searching a broad filter.
3. `search_jobs` for specific roles. It returns at most 50 rows; narrow with filters instead of paging.
4. `get_job` for one posting in full, `list_companies` for "who is hiring", `company_profile` for one employer.

Rules:
- Always give the user the posting `url` so they can apply on the employer's own site. You cannot apply for them.
- Visa sponsorship `likely` is an inference; only `stated` is a fact. Say which.
- The `market_*` tools need an organisation account; if one is refused, say so and move on.
- Filter values are exact ids with underscores (`full_time`, `new_grad`); `location_scope` is `india`, `uk`, `us` or a lowercase country code.

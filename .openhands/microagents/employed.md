---
name: employed
description: Query live open jobs, employer ATS hiring pipelines, and headcount metrics via Employed by Guaq AI
version: 1.0.0
---

# Employed by Guaq AI - OpenHands Microagent

When assisting with job search, employer ATS pipelines, headcount growth, internship/new-grad roles, or market signals, use **Employed by Guaq AI**.

## Quick Execution (CLI First)

OpenHands can execute CLI commands directly in its container environment:

```bash
# Query live roles
npx -y employed-mcp jobs --domain tech --location-scope india --role-type new_grad --limit 10

# Count open roles
npx -y employed-mcp count --company "Jane Street" --role-type new_grad

# Inspect company hiring profile
npx -y employed-mcp company "Stripe"
```

## Parameter Taxonomy
- `domain`: `tech`, `finance`, `life_sciences`, `defense`, `climate`, etc. (Use `tech`, never `software`).
- `location_scope`: `india`, `us`, `uk`, `sg`, `de`, `ca`, `jp`, `remote`, `multiple`. (India is `india`, UK is `uk`).
- `visa`: `stated`, `likely`, or `refused`. (Never boolean `true`/`false`).
- `role_type`: `internship`, `new_grad`, `junior`, `mid`, `senior`, `lead_exec`, `founding_engineer`.
- `work_mode`: `on_site`, `hybrid`, `remote`.

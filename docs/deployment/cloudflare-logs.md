---
type: note
title: "cloudflare logs"
---

# Cloudflare request logs for auditing

**State (2026-12-11):** the `cloudflare-logpush` dataset in Axiom has one field (`_time`) and no rows in the
last hour. The Logpush job that feeds it is unmapped or failing, so there is no durable edge-side request
record today. The app's own logs (Axiom `guaq` datasets) cover only requests that reach the container.

**Fix:** push to an R2 bucket (raw JSON lines, 400-day lifecycle, no egress fee).

```bash
export CF_API_TOKEN=... CF_ACCOUNT_ID=... CF_ZONE_ID=... R2_ACCESS_KEY_ID=... R2_SECRET_ACCESS_KEY=...
scripts/ops/cloudflare_logpush.sh            # dry run
scripts/ops/cloudflare_logpush.sh --apply    # bucket + lifecycle + Logpush job
```

Fields: time, method, host, URI, user agent, client IP/country/ASN, edge and origin status, origin latency,
cache status, Ray ID, security action/rule, WAF attack score, bot score, colo. No bodies or cookies.
IP addresses are personal data: they fall under the 400-day retention in `docs/compliance/` (PII inventory);
say so in the privacy policy before enabling.

Run it from a laptop. Nothing here touches the edge node. To fix the Axiom path instead, check the job's
`error_message` in Cloudflare > Analytics > Logs > Logpush and map the fields in Axiom's HTTP ingest.

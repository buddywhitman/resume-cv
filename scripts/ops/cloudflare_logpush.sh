#!/usr/bin/env bash
# Persist Cloudflare HTTP request logs for auditing: Logpush -> an R2 bucket, kept 400 days.
#
# Why R2 and not Axiom: the `cloudflare-logpush` Axiom dataset holds only `_time` and has had no
# rows for the last hour (2026-12-11), i.e. the job there is unmapped or failing. R2 keeps the raw
# JSON lines (no field mapping to get wrong), costs cents, has no egress fee, and Axiom can still
# read it later. Runs from a laptop, never the edge node. Dry-run unless --apply.
#
#   CF_API_TOKEN   token with Zone > Logs > Edit, Account > Workers R2 Storage > Edit
#   CF_ACCOUNT_ID  account id          CF_ZONE_ID  zone id of guaqai.me
#   R2_BUCKET      bucket name (default guaq-cf-logs)
#   R2_ACCESS_KEY_ID / R2_SECRET_ACCESS_KEY   an R2 API token scoped to that bucket
set -euo pipefail
: "${CF_API_TOKEN:?}" "${CF_ACCOUNT_ID:?}" "${CF_ZONE_ID:?}" "${R2_ACCESS_KEY_ID:?}" "${R2_SECRET_ACCESS_KEY:?}"
BUCKET="${R2_BUCKET:-guaq-cf-logs}"
APPLY=0; [ "${1:-}" = "--apply" ] && APPLY=1
API="https://api.cloudflare.com/client/v4"
# The audit set: who asked for what, from where, what the edge decided. No bodies, no cookies.
FIELDS="EdgeStartTimestamp,ClientRequestMethod,ClientRequestHost,ClientRequestURI,ClientRequestUserAgent,ClientIP,ClientCountry,ClientASN,EdgeResponseStatus,EdgeResponseBytes,OriginResponseStatus,OriginResponseDurationMs,CacheCacheStatus,RayID,SecurityAction,SecurityRuleID,WAFAttackScore,BotScore,EdgeColoCode"
DEST="r2://${BUCKET}/http_requests/{DATE}?account-id=${CF_ACCOUNT_ID}&access-key-id=${R2_ACCESS_KEY_ID}&secret-access-key=${R2_SECRET_ACCESS_KEY}"
body=$(python3 - <<PY
import json
print(json.dumps({"name":"audit-http-requests-r2","dataset":"http_requests","enabled":True,
 "destination_conf":"""${DEST}""","output_options":{"field_names":"${FIELDS}".split(","),"timestamp_format":"rfc3339","sample_rate":1.0},
 "frequency":"low"}))
PY
)
echo "bucket: $BUCKET  fields: $(echo "$FIELDS" | tr ',' '\n' | wc -l)"
if [ "$APPLY" = 0 ]; then echo "dry run; re-run with --apply to create the bucket, the 400-day lifecycle rule and the job"; exit 0; fi
curl -fsS -X POST -H "Authorization: Bearer $CF_API_TOKEN" -H "Content-Type: application/json" \
  "$API/accounts/$CF_ACCOUNT_ID/r2/buckets" -d "{\"name\":\"$BUCKET\"}" >/dev/null || echo "bucket exists"
curl -fsS -X PUT -H "Authorization: Bearer $CF_API_TOKEN" -H "Content-Type: application/json" \
  "$API/accounts/$CF_ACCOUNT_ID/r2/buckets/$BUCKET/lifecycle" \
  -d '{"rules":[{"id":"expire-400d","enabled":true,"conditions":{"prefix":"http_requests/"},"deleteObjectsTransition":{"condition":{"type":"Age","maxAge":34560000}}}]}' >/dev/null
curl -fsS -X POST -H "Authorization: Bearer $CF_API_TOKEN" -H "Content-Type: application/json" \
  "$API/zones/$CF_ZONE_ID/logpush/jobs" -d "$body" | python3 -c "import sys,json;d=json.load(sys.stdin);print('job',d['result']['id'] if d.get('success') else d)"

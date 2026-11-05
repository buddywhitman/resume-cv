#!/usr/bin/env bash
# Shared alert sink for the edge node's cron scripts (watchdog.sh, maintenance.sh).
#
#   source /home/buddywhitman/ops/bin/notify.sh
#   notify "Employed: problem detected" "$MSG" high
#
# Email through Resend to ADMIN_EMAIL is the channel that actually reaches a person. It
# exists because the old sink, ntfy on localhost:8087, was removed from the guaq-ai
# compose file in a cleanup and nothing noticed: on 2026-11-05 the watchdog detected
# "cannot query Postgres" at 11:00 IST and pushed it, every 30 minutes for six hours,
# into a port nothing was listening on. ntfy is still tried, best-effort, in case it
# comes back.
#
# Reads RESEND_API_KEY, ADMIN_EMAIL and ALERTS_FROM from the app's .env (the single
# source of truth - no second copy of a secret here). Never fails the caller.

NOTIFY_ENV_FILE="${NOTIFY_ENV_FILE:-/home/buddywhitman/guaq-ai/employed/scraper/.env}"
NOTIFY_NTFY="${NOTIFY_NTFY:-http://localhost:8087/guaq-alerts}"
NOTIFY_LOG="${NOTIFY_LOG:-/home/buddywhitman/ops/logs/notify.log}"

_notify_env() { grep -m1 "^$1=" "$NOTIFY_ENV_FILE" 2>/dev/null | cut -d= -f2- | tr -d '\r'; }

notify() {
  local title="$1" body="$2" priority="${3:-default}" sent=""
  local key to from
  key="$(_notify_env RESEND_API_KEY)"
  to="$(_notify_env ADMIN_EMAIL)"
  from="$(_notify_env ALERTS_FROM)"
  from="${from:-Employed by Guaq AI <alerts@guaqai.me>}"
  if [ -n "$key" ] && [ -n "$to" ]; then
    local payload code
    payload="$(TITLE="$title" BODY="$body" TO="$to" FROM="$from" python3 -c '
import json, os
print(json.dumps({"from": os.environ["FROM"], "to": [os.environ["TO"]],
                  "subject": os.environ["TITLE"],
                  "text": os.environ["BODY"] + "\n\nhost: edge-node"}))')"
    # The key goes in on stdin (-H @-), never argv: argv is readable by every user on
    # this shared host through ps. The payload is not secret.
    code="$(printf 'Authorization: Bearer %s\n' "$key" | \
            curl -s -o /dev/null -w '%{http_code}' --max-time 15 \
              -H @- -H "Content-Type: application/json" \
              -d "$payload" https://api.resend.com/emails)"
    case "$code" in 2*) sent="email" ;; esac
    echo "$(date -Is) email $code: $title" >> "$NOTIFY_LOG"
  fi
  if curl -s -o /dev/null --max-time 5 -H "Title: $title" -H "Priority: $priority" \
       -d "$body" "$NOTIFY_NTFY"; then
    sent="${sent:+$sent+}ntfy"
  fi
  [ -n "$sent" ] || echo "$(date -Is) UNDELIVERED: $title - $body" >> "$NOTIFY_LOG"
  return 0
}

#!/usr/bin/env bash
# Fail if the TRACKED tree contains a credential-shaped string.
#
# Two live LLM API keys were once committed in scraper/hybrid_parameterizer.py. This does not
# clean history: a key that was ever pushed must be rotated, not just deleted. Publishable keys
# (pk_live_) are public by design and deliberately not matched.
#
# Run by scraper-ci.yml's unit-tests job (gates the deploy) and by secret-scan.yml on every
# push to main (edge runner, no hosted minutes; not PRs, it is the production box). Locally: bash scripts/secret_scan.sh
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
PATTERN='gsk_[A-Za-z0-9]{20,}|sk-or-v1-[A-Za-z0-9]{20,}|sk_live_[A-Za-z0-9]{10,}|sk-ant-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{36}|whsec_[A-Za-z0-9+/=]{24,}|guaq_sk_[A-Za-z0-9_-]{30,}'
if git grep -nIE "$PATTERN" -- . ':!*.pdf'; then
  echo "::error::Credential-shaped string(s) committed (above). Remove them AND rotate the key."
  exit 1
fi
echo "No committed secrets found."

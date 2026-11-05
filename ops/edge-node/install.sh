#!/usr/bin/env bash
# Install ops/edge-node onto the edge node: scripts into ~/ops/bin, the crontab from this
# directory. Idempotent; the live crontab is saved to ~/ops/state/ before it is replaced.
#
#   From a laptop:   scp -r ops/edge-node buddywhitman@192.168.1.200:/tmp/ && \
#                    ssh buddywhitman@192.168.1.200 bash /tmp/edge-node/install.sh
#   On the box:      bash ops/edge-node/install.sh   (from any checkout)
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"
OPS=/home/buddywhitman/ops

mkdir -p "$OPS/bin" "$OPS/logs" "$OPS/state"
install -m 0755 "$SRC"/bin/*.sh "$OPS/bin/"
install -m 0644 "$SRC/README.md" "$OPS/README.md"
install -m 0644 "$SRC/crontab" "$OPS/crontab"

# Validate before swapping: every script the crontab names must exist and be executable.
missing=0
for s in $(grep -oE '/home/buddywhitman/ops/bin/[A-Za-z0-9_.-]+' "$OPS/crontab" | sort -u); do
  [ -x "$s" ] || { echo "missing or not executable: $s" >&2; missing=1; }
done
[ "$missing" = 0 ] || { echo "crontab NOT installed" >&2; exit 1; }

stamp="$(date +%Y%m%d-%H%M%S)"
crontab -l > "$OPS/state/crontab.bak-$stamp" 2>/dev/null || true
crontab "$OPS/crontab"
echo "installed $(ls "$OPS/bin" | wc -l) scripts; crontab replaced (previous: $OPS/state/crontab.bak-$stamp)"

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

# Validate the SOURCE before touching anything installed: a half-install (new scripts, old
# crontab) is what a failed validation used to leave behind.
missing=0
for s in $(grep -oE '/home/buddywhitman/ops/bin/[A-Za-z0-9_.-]+' "$SRC/crontab" | sort -u); do
  [ -f "$SRC/bin/$(basename "$s")" ] || { echo "crontab names a script not in bin/: $s" >&2; missing=1; }
done
[ "$missing" = 0 ] || { echo "nothing installed" >&2; exit 1; }

mkdir -p "$OPS/bin" "$OPS/logs" "$OPS/state"
install -m 0755 "$SRC"/bin/*.sh "$OPS/bin/"
install -m 0644 "$SRC/README.md" "$OPS/README.md"
install -m 0644 "$SRC/crontab" "$OPS/crontab"
# A copy made from a Windows checkout can carry CRLF: cron rejects it ("bad minute") and bash
# fails with "command not found" on every line. Strip it on the box, whatever the source was.
for f in "$OPS"/bin/*.sh "$OPS/README.md" "$OPS/crontab"; do
  tr -d '\015' < "$f" > "$f.tmp" && cat "$f.tmp" > "$f" && rm -f "$f.tmp"
done

stamp="$(date +%Y%m%d-%H%M%S)"
crontab -l > "$OPS/state/crontab.bak-$stamp" 2>/dev/null || true
crontab "$OPS/crontab"
echo "installed $(ls "$OPS/bin" | wc -l) scripts; crontab replaced (previous: $OPS/state/crontab.bak-$stamp)"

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
# A copy made from a Windows checkout can carry CRLF: cron rejects it ("bad minute") and bash
# fails with "command not found" on every line, so it is stripped. Each file is replaced by a
# rename: bash reads a script as it runs, and writing over maintenance.sh during its run would
# make it continue in the middle of the new text.
put() {   # put <source> <destination> <mode>
  tr -d '\015' < "$1" > "$2.tmp" && chmod "$3" "$2.tmp" && mv -f "$2.tmp" "$2"
}
for f in "$SRC"/bin/*.sh; do put "$f" "$OPS/bin/$(basename "$f")" 0755; done
put "$SRC/README.md" "$OPS/README.md" 0644
put "$SRC/crontab" "$OPS/crontab" 0644

# Wi-Fi failover (wifi/): root-owned files, so only where sudo needs no password.
if command -v nmcli >/dev/null && sudo -n true 2>/dev/null; then
  root_put() {   # root_put <source> <destination> <mode>
    tr -d '\015' < "$1" | sudo -n tee "$2.tmp" >/dev/null && sudo -n chmod "$3" "$2.tmp" && sudo -n mv -f "$2.tmp" "$2"
  }
  root_put "$SRC/wifi/90-wifi-failover" /etc/NetworkManager/dispatcher.d/90-wifi-failover 0755
  root_put "$SRC/wifi/wifi-failover.service" /etc/systemd/system/wifi-failover.service 0644
  root_put "$SRC/wifi/wifi-failover.timer" /etc/systemd/system/wifi-failover.timer 0644
  sudo -n systemctl daemon-reload && sudo -n systemctl enable --now wifi-failover.timer >/dev/null
else
  echo "wifi failover not installed (needs nmcli and passwordless sudo)"
fi

stamp="$(date +%Y%m%d-%H%M%S)"
crontab -l > "$OPS/state/crontab.bak-$stamp" 2>/dev/null || true
crontab "$OPS/crontab"
echo "installed $(ls "$OPS/bin" | wc -l) scripts; crontab replaced (previous: $OPS/state/crontab.bak-$stamp)"

#!/usr/bin/env bash
# CPU budget helpers for batch work on the edge host. Source this file; do not run it.
#
# The host has 4 cores and runs live traffic (the dashboard) beside batch work (the scrape,
# the refresh pass, nightly maintenance, beta). Batch work is designed to go as fast as it
# is allowed to, and Linux hands any idle core to whatever is runnable, so without limits
# the batch side fills the whole machine and a traffic spike finds no room.
# The budget has three layers, documented in docs/deployment/edge_node.md ("CPU budget"):
#   1. cgroup weights (cpu_shares) so traffic wins any contention at once,
#   2. hard caps (cpus) on the batch containers and on Postgres,
#   3. this file: batch steps wait for headroom before they start.
#
# host_busy_pct   -> prints whole-host CPU busy % over a 2 s sample (niced work counts).
# wait_for_headroom [max_pct] [max_wait_s]
#                 -> returns once host busy % is below max_pct (default CPU_BUDGET_PCT or 75),
#                    or after max_wait_s (default 600) so batch work is delayed, never starved.

host_busy_pct() {
  local _c u n s i w q sq st t1 i1 t2 i2
  read -r _c u n s i w q sq st _ < /proc/stat
  t1=$((u + n + s + i + w + q + sq + st)); i1=$((i + w))
  sleep 2
  read -r _c u n s i w q sq st _ < /proc/stat
  t2=$((u + n + s + i + w + q + sq + st)); i2=$((i + w))
  local dt=$((t2 - t1))
  [ "$dt" -gt 0 ] || { echo 0; return; }
  echo $(( 100 * (dt - (i2 - i1)) / dt ))
}

wait_for_headroom() {
  local max_pct="${1:-${CPU_BUDGET_PCT:-75}}" max_wait="${2:-600}" waited=0 busy
  while :; do
    busy=$(host_busy_pct)
    [ "$busy" -lt "$max_pct" ] && return 0
    [ "$waited" -ge "$max_wait" ] && return 0
    sleep 28; waited=$((waited + 30))
  done
}

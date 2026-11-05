#!/usr/bin/env bash
# The GitHub Actions runner is not installed as a systemd service on this box (no root
# available to the deploy account), and it has already died once while the machine stayed
# up - taking every deploy with it silently, for over a day, with main green the whole
# time. This is the cheapest thing that notices.
#
# It now covers TWO failure modes, because only checking the first missed a real 40-minute
# outage:
#
#   1. Runner.Listener is gone.        -> pgrep finds nothing.
#   2. Runner.Listener is ALIVE but no longer accepting work. Observed 2026-09-08: the
#      broker long-poll connection dropped ("BrokerServer System.Net.Sockets.
#      SocketException (125): Operation canceled ... Back off N seconds"), the listener
#      stopped polling, and GitHub still reported the runner online and idle while a
#      queued `deploy` job sat unclaimed for 40 minutes. pgrep cannot see this, and the
#      GitHub API cannot either - it says "online". The only local symptom is that the
#      runner stops writing its diag log.
#
# A healthy runner writes to _diag on every poll cycle, so a log that has not advanced in
# STALE_MINUTES while the process lives means it has stopped talking to GitHub. Restarting
# an idle runner is cheap (~15s) and harmless, so a false positive costs nothing - but a
# restart *during a job* would kill that job, hence the Runner.Worker guard below.
set -u
RUNNER_DIR="/home/buddywhitman/actions-runner"
STALE_MINUTES=20

log() { echo "$(date -Is) $*" >> "$RUNNER_DIR/watchdog.log"; }

restart() {
  log "$1 - restarting"
  cd "$RUNNER_DIR" || exit 1
  setsid nohup ./run.sh > "$RUNNER_DIR/nohup-run.log" 2>&1 < /dev/null &
  exit 0
}

if ! pgrep -f "Runner.Listener" > /dev/null 2>&1; then
  restart "Runner.Listener not running"
fi

# A job is in flight - never restart, that would kill the deploy we exist to protect.
if pgrep -f "Runner.Worker" > /dev/null 2>&1; then
  exit 0
fi

newest_diag=$(ls -t "$RUNNER_DIR"/_diag/Runner_*.log 2>/dev/null | head -1)
if [ -n "$newest_diag" ] && [ -z "$(find "$newest_diag" -mmin -$STALE_MINUTES 2>/dev/null)" ]; then
  restart "listener alive but _diag silent for ${STALE_MINUTES}m (stuck broker connection)"
fi

exit 0

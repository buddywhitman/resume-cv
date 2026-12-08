# tailscale/tailscale ssh
From public commit history, 2026-12-08. A person's recent commit subjects are the line of work to open a message with.

- **James Tucker · tailscale.com**: 35 commits here, last 2026-12-03 · james@tailscale.com
  - ssh/tailssh: add OpenSSH ssh-mldsa44-ed25519 composite host key support
  - ssh/tailssh: add pure ML-DSA-44 host key support
  - ssh/tailssh: stop killing session processes on graceful disconnects
  - ssh/tailssh: bound session teardown so shutdown can't wedge on it
- **Brad Fitzpatrick · tailscale.com**: 19 commits here, last 2026-12-08 · bradfitz@tailscale.com
  - ssh/tailssh: report early session exits on OpenBSD, test on the BSDs
  - ssh/tailssh: set close-on-exec on OpenBSD PTY descriptors
  - ssh/tailssh: report terminated session exit before the SIGKILL grace ends
  - cmd/tsvet: add MainWith, skip cgo-generated files, add jsonduration
- **Kristoffer Dalby · tailscale.com**: 5 commits here, last 2026-07-27 · kristoffer@tailscale.com
  - ssh/tailssh: hold CHANNEL_EOF until both output streams drain
  - ssh/tailssh: test exit-status frame ordering and stderr drain
  - ssh/tailssh: add exit-status test harness
  - ssh: replace tempfork with tailscale/gliderssh
- **Patrick O'Doherty · tailscale.com**: 3 commits here, last 2026-09-23 · patrick@tailscale.com
  - ssh/tailssh: record stderr on non-PTY sessions
  - ssh/tailssh: keep acceptEnv values and names out of the incubator cmdline
  - ssh/tailssh: reject dangerous LD_/DYLD_ env vars in acceptEnv filtering
- **Simon Law · tailscale.com**: 3 commits here, last 2026-10-21 · sfllaw@tailscale.com
  - format using `go fmt` version 1.27.2
  - tailcfg,tailcfg/{nodecap,selfcap}: split capability constants to their own packages
  - cmd/tailscale/cli: fix time in `tailscale routecheck`
- **Mario Minardi · tailscale.com**: 2 commits here, last 2026-07-24 · mario@tailscale.com
  - ssh/tailssh: check if user matching autogroup:nonroot is root
  - ssh/tailssh: dissallow purely numeric usernames for SSH

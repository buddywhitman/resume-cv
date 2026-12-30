---
type: note
title: "github actions runner setup"
---

# Registering the self-hosted GitHub Actions runner (one-time)

The `deploy` job in `.github/workflows/scraper-ci.yml` runs on a self-hosted runner
labeled `edge-node`, registered directly on the edge node (`192.168.1.200`) - so
"deploy" is just a local `cp` + `docker cp` + `docker restart`, no SSH keys or LAN
access needed as GitHub secrets. This is a one-time setup step; the runner then
polls GitHub over an outbound connection, so no inbound firewall/port-forward is
needed either.

Run this **on 192.168.1.200** (SSH in as `buddywhitman`, same account that already
runs `job-scraper-dashboard` and has docker group membership):

```bash
mkdir -p ~/actions-runner && cd ~/actions-runner

# Get a fresh registration token (expires in ~1 hour) - run this from a machine with
# `gh` authenticated with repo admin access, then paste the token below. Or use the
# web UI instead: repo → Settings → Actions → Runners → New self-hosted runner, which
# shows the exact commands (including the current runner version) pre-filled for you.
TOKEN=$(gh api repos/buddywhitman/resume-cv/actions/runners/registration-token -X POST --jq .token)

# Check https://github.com/actions/runner/releases for the current version and swap
# it into the URL/filename below if it's moved on from what's here.
curl -o actions-runner-linux-x64.tar.gz -L \
  https://github.com/actions/runner/releases/latest/download/actions-runner-linux-x64-2.321.0.tar.gz
tar xzf actions-runner-linux-x64.tar.gz

./config.sh --url https://github.com/buddywhitman/resume-cv \
  --token "$TOKEN" \
  --labels edge-node \
  --name edge-node-192-168-1-200 \
  --unattended

sudo ./svc.sh install
sudo ./svc.sh start
```

Verify it registered: repo → Settings → Actions → Runners should show
`edge-node-192-168-1-200` as Idle. From then on, every push to `main` that touches
`scraper/**` runs the test job on GitHub's hosted runner, and - only if that
passes - the deploy job on this runner.

To remove it later: `sudo ./svc.sh stop && sudo ./svc.sh uninstall`, then
`./config.sh remove --token <a fresh removal token, same registration-token API>`.

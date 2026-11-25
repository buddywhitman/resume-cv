# 0018 · 2026-11-23/24 · Finn, Matrice AI, repo-backed "I applied", scout

Previous: [0017](0017-2026-11-23-scout-pm.md)
Where: cloud session `session_01HrSrR4w19v4x7kUJBZ5URU`. Gmail still has only `delete_draft`.

## Done (owner requests, 2026-11-23)
- **Finn** Forward Deployed Engineer (`36790d443e`): re-added by hand (the Wellfound page had been mis-parsed as company "Wellfound"); gate `ok`, packet built. The Wellfound parser itself is NOT fixed.
- **Matrice AI** (seed, raise undisclosed, India-remote, "all levels"): 3 roles added (`8db09e8c88` ML Engineer CV, `ec06591123` Full-Stack, `de7e5f1e08` Go). Owner rule: seed companies are fine if they pay (~15 LPA+). New `tracker.py stage "<Co>" --pay_lpa N --source "owner: ..."` (PR #298); Matrice recorded at 15 LPA (hearsay, not in the posting: confirm at the first call). All 3 packeted.
- **"I applied" on the artifact now writes repo state** (PR #297): `applied-inbox/*.json` on `jobhunt-state` via the viewer's GitHub connector, processed by `jobhunt/applied_sync.py` (status=applied, gmail_tracking, referral_outreach), roles move to "Following up". Untested end to end (needs the owner's first click and GitHub-connector consent).
- Scout 2026-11-24: 0 new eligible from the script; searches found Collabora Embedded Linux Consultant (remote anywhere; recorded as established, ~150 engineers, founded 2005; packet `be53a8b95a`). Vajrorap Full-Stack Engineer I (Keka, 1-2 yrs) unreadable.

## Next
- Owner: apply to Finn, the Matrice roles, Collabora; Google due 2026-12-04; Canonical swap; certifications; Rox contacts.
- Code: fix Wellfound intake (company/location from the page title); strip `-com`/`-io` from Gem slugs.
- First "I applied" click: check `.jobhunt-state/applied-inbox/` appears and the next scout moves the role.

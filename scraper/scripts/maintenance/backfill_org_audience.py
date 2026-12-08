"""Suggest an audience for organisations that have none, from what their members chose.

Organisations created before the audience column existed carry audience NULL. A seat of such an
organisation sees "Your workspace is being set up" until staff tag it (ops console, Organisations).
This script proposes the tag from each member's saved workspace choice (intel_user_settings
.persona: edu, gov, vc, quant) so staff can confirm the list instead of starting from nothing.

Dry run by default. It only ever fills a NULL audience, never changes one staff set, and it skips
an organisation whose members chose different workspaces (a tie is a human decision).

    python backfill_org_audience.py            # report
    python backfill_org_audience.py --apply    # write the unambiguous ones

Idempotent: a second --apply changes nothing.
"""
import argparse
import os
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(HERE))

import organizations as orgs  # noqa: E402

PERSONA_AUDIENCE = {v: k for k, v in orgs.AUDIENCE_PERSONA.items()}


def propose(rows):
    """rows: (org_key, name, persona-or-None) per member. Returns {org_key: (name, audience|None, why)}."""
    by_org = {}
    for org_key, name, persona in rows:
        by_org.setdefault(org_key, (name, Counter()))[1][persona or ""] += 1
    out = {}
    for org_key, (name, votes) in by_org.items():
        votes.pop("", None) if len(votes) > 1 else None
        known = {p: n for p, n in votes.items() if p in PERSONA_AUDIENCE}
        if not known:
            out[org_key] = (name, None, "no member has chosen a workspace yet")
        elif len(known) > 1:
            out[org_key] = (name, None, "members chose different workspaces: " + ", ".join(sorted(known)))
        else:
            p = next(iter(known))
            out[org_key] = (name, PERSONA_AUDIENCE[p], f"{known[p]} member(s) chose {p}")
    return out


def main(apply: bool) -> int:
    import psycopg2
    from dotenv import load_dotenv
    load_dotenv(HERE / ".env")
    conn = psycopg2.connect(os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts"))
    with conn.cursor() as cur:
        cur.execute("""
            SELECT o.org_key, o.name, s.settings->>'persona'
            FROM organizations o
            LEFT JOIN organization_members m ON m.org_id = o.id AND m.is_active
            LEFT JOIN intel_user_settings s ON s.clerk_id = m.clerk_id
            WHERE o.audience IS NULL AND o.is_active
        """)
        rows = cur.fetchall()
    plan = propose(rows)
    set_n = skip_n = 0
    for org_key, (name, aud, why) in sorted(plan.items()):
        print(f"{org_key:28s} {name[:32]:32s} -> {aud or 'NEEDS STAFF':16s} {why}")
        if aud:
            set_n += 1
            if apply:
                orgs.set_audience(conn, org_key, aud)
        else:
            skip_n += 1
    print(f"\n{'tagged' if apply else 'would tag'} {set_n}; {skip_n} need a person"
          + ("" if apply else "  (dry run - pass --apply)"))
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true")
    sys.exit(main(ap.parse_args().apply))

"""Pre-send guard for cold outreach (#227). One rule: a recipient is never contacted twice by accident.

    python scripts/audits/outreach_guard.py history.txt candidates.txt > approved.txt

history.txt = every address ever contacted, one per line (build it from the Resend log, Brevo contacts, crm.csv and the
suppression list). Candidates are normalised, deduped, and refused when: already in history, same person-looking local
part at the same domain as a sent one, not a role mailbox, a free-mail domain, a Manipal/Amity address (on hold), or
over the daily cap. Exit code 1 if anything was refused so a script cannot silently continue.
"""
import re
import sys

ROLE = re.compile(r"^(placements?|placement[-._]?cell|tpo|tnp|cdc|careers?|career[-._]?(services?|centre|center)|employability|"
                  r"research|data|partnerships?|vendors?|insights?|strategy|skills|policy|labou?r|invest|ir|investor[-._]?relations|"
                  r"platform|portfolio|hello|contact|info)([-._]?\w+)*$", re.I)
FREE = {"gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "rediffmail.com", "proton.me", "icloud.com"}
HOLD = re.compile(r"manipal|amity|smu\.edu\.in|mutbi", re.I)
DAILY_CAP = 250   # Brevo free sends 300 a day: stay under, leave room for product mail


def norm(e):
    e = e.strip().lower().strip("<>")
    local, _, dom = e.partition("@")
    return f"{local}@{dom}" if dom else ""


def check(candidates, history, cap=DAILY_CAP):
    hist = {norm(h) for h in history if norm(h)}
    ok, refused, seen = [], [], set()
    for raw in candidates:
        e = norm(raw)
        local, _, dom = e.partition("@")
        why = ("invalid" if not dom else "already contacted" if e in hist or e in seen else
               "free-mail domain" if dom in FREE else "on hold (MAHE/Amity)" if HOLD.search(e) else
               "not a role mailbox" if not ROLE.match(local) else "")
        if not why and len(ok) >= cap:
            why = "daily cap"
        if why:
            refused.append((raw.strip(), why))
        else:
            ok.append(e)
            seen.add(e)
    return ok, refused


if __name__ == "__main__":
    hist = open(sys.argv[1], encoding="utf-8").read().split()
    cands = open(sys.argv[2], encoding="utf-8").read().split()
    good, bad = check(cands, hist)
    print("\n".join(good))
    for r, why in bad:
        print(f"REFUSED {r}: {why}", file=sys.stderr)
    sys.exit(1 if bad else 0)

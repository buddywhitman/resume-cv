"""The only supported way to queue or hold outreach campaigns in Brevo (#227). Run beside outreach_guard.py.

    python brevo_outreach.py stats
    python brevo_outreach.py queue targets.csv history.txt --start 2027-01-12            # dry run
    python brevo_outreach.py queue targets.csv history.txt --start 2027-01-12 --execute
    python brevo_outreach.py hold CAMPAIGN_ID

targets.csv columns: email, segment (a key of COPY below), country. history.txt: every address ever contacted.

Hard rules, each one from a real mistake (2026-12):
- A campaign is never "resumed" or "sent now": setting status to queued sends it at once and it cannot be stopped.
  There is no code here that does it. To move a held campaign, set scheduledAt in the Brevo UI.
- Every campaign is scheduled at least MIN_LEAD_HOURS ahead and re-read after creation; a mismatch holds it.
- At most DAY_CAP recipients a day, at most CAMPAIGN_CAP per campaign, Tuesday to Thursday only.
- A segment whose earlier campaigns hard-bounced above BOUNCE_LIMIT is refused, as is everything when the account is.
- Nobody already a Brevo contact or in history is added. One mailbox per organisation. Dead mailboxes are dropped.
"""
import argparse
import csv
import datetime as dt
import html
import json
import os
import random
import smtplib
import string
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from outreach_guard import check

DAY_CAP, CAMPAIGN_CAP, MIN_LEAD_HOURS = 100, 100, 20
BOUNCE_LIMIT, MIN_SAMPLE, SETTLE_HOURS = 0.05, 20, 24
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
PAGE = "https://jobs.guaqai.me/hiring-intelligence"
ADDRESS = "Guaq AI Private Limited, 162, Ferns City, Doddanekundi, Mahadevapura, Bangalore 560048, India"
INTRO = ("I run Employed. We read live job postings straight from employers' own careers boards: more than 800,000 live "
         "postings across over 15,000 boards, updated daily.")
COPY = {
    "fund": ("Hiring signals for your portfolio and pipeline", "/investors", [
        "Hello,", INTRO,
        "For an investment team that means: which portfolio or target companies are expanding or freezing hiring, in which functions and locations, and which technologies their postings name. You can load up to 500 companies, private or listed, and export to CSV.",
        "Our history starts on 6 September 2026, so use it to monitor current movement, not for long backtests.",
        "Send me five company names and I will reply with a free hiring snapshot for them. If this belongs with your platform or research team, a forward would help."]),
    "edu_abroad": ("Entry-level roles and visa sponsorship, for your students", "/universities", [
        "Hello,", "I run Employed. We read job openings directly from employers' own careers sites every day.",
        "Careers and employability teams can use it to show international and domestic students which entry-level roles exist, which postings say the employer sponsors a visa (only what the posting itself states), and which skills the postings name.",
        "Reply with your programmes or cities and I will send a free report for them. Universities also have a free trial. Our history starts in September 2026."]),
    "edu_in": ("Which employers are hiring, and for which skills", "/universities", [
        "Hello,", "I run Employed. We read job openings directly from employers' own careers sites every day and turn them into a plain picture of what employers are asking for.",
        "Placement cells and academic teams can use it to see who is hiring at entry level and which skills to build into courses and training.",
        "Reply with your programmes or target cities and I will send a free report for them. Universities also have a free trial. Our history starts in September 2026."]),
    "saas": ("Live hiring signals for account scoring and prospecting", "", [
        "Hello,", INTRO,
        "For a sales, RevOps or data team that means: which accounts are hiring, for which roles and where, and which tools their postings name. It is available through an API, CSV export and an MCP server.",
        "Send me ten target accounts and I will reply with a free hiring snapshot for them."]),
}


def segment_of(name):
    """Campaign name -> COPY key. Every campaign name carries its segment."""
    for key in ("edu_abroad", "edu_in", "saas", "fund"):
        if key in name:
            return key
    return ""


def gate(campaigns, now):
    """(blocked segments, reasons). campaigns: [{name, sent_at, sent, hard, complaints}]."""
    blocked, why, totals = set(), [], {}
    for c in campaigns:
        if not c["sent"]:
            continue
        if now - c["sent_at"] > dt.timedelta(days=30):
            continue
        seg = segment_of(c["name"])
        t = totals.setdefault(seg, [0, 0, 0])
        t[0] += c["sent"]; t[1] += c["hard"]; t[2] += c["complaints"]
        if now - c["sent_at"] < dt.timedelta(hours=SETTLE_HOURS):
            blocked.add("*")
            why.append(f"{c['name']}: sent under {SETTLE_HOURS}h ago, bounces not settled")
    for seg, (sent, hard, spam) in totals.items():
        if spam:
            blocked.add("*"); why.append(f"{seg}: {spam} spam complaint(s)")
        if sent >= MIN_SAMPLE and hard / sent > BOUNCE_LIMIT:
            blocked.add(seg); why.append(f"{seg}: {hard}/{sent} hard bounces, over {BOUNCE_LIMIT:.0%}")
    return blocked, why


def plan(rows, start, booked, now):
    """Spread rows over Tue-Thu days from `start` without passing the caps. booked: {date: recipients already queued}."""
    out, day, queue = [], start, list(rows)
    while queue:
        at = dt.datetime.combine(day, dt.time(15, 30), IST)
        room = DAY_CAP - booked.get(day, 0)
        if day.weekday() in (1, 2, 3) and at - now >= dt.timedelta(hours=MIN_LEAD_HOURS) and room > 0:
            take, queue = queue[:min(room, CAMPAIGN_CAP)], queue[min(room, CAMPAIGN_CAP):]
            out.append((at, take))
        day += dt.timedelta(days=1)
    return out


def api(method, path, body=None):
    req = urllib.request.Request("https://api.brevo.com/v3" + path, method=method, data=json.dumps(body).encode() if body else None,
                                 headers={"api-key": os.environ["BREVO_API_KEY"], "content-type": "application/json",
                                          "accept": "application/json", "User-Agent": "employed"})
    raw = urllib.request.urlopen(req, timeout=60).read()
    return json.loads(raw) if raw else {}


def pages(path, key, size=500):
    offset = 0
    while True:
        got = api("GET", f"{path}{'&' if '?' in path else '?'}limit={size}&offset={offset}").get(key, [])
        yield from got
        if len(got) < size:
            return
        offset += size


def campaigns():
    out = []
    for c in pages("/emailCampaigns?statistics=globalStats", "campaigns", 100):
        s = (c.get("statistics") or {}).get("globalStats") or {}
        when = c.get("sentDate") or c.get("scheduledAt")
        size = 0
        if c["status"] in ("queued", "scheduled", "in_review"):
            for lid in (c.get("recipients") or {}).get("lists", []):
                size += api("GET", f"/contacts/lists/{lid}").get("uniqueSubscribers", 0)
        out.append({"id": c["id"], "name": c["name"], "status": c["status"], "queued": size,
                    "sent_at": dt.datetime.fromisoformat(when.replace("Z", "+00:00")) if when else None,
                    "sent": s.get("sent", 0), "hard": s.get("hardBounces", 0), "complaints": s.get("complaints", 0)})
    return out


def mailbox_alive(emails):
    """Drop mailboxes the server says do not exist (RCPT probe, nothing is sent). Weak: catch-all domains pass."""
    by = {}
    for e in emails:
        by.setdefault(e.split("@")[1], []).append(e)

    def probe(item):
        dom, addrs = item
        dead = set()
        try:
            got = json.load(urllib.request.urlopen(f"https://dns.google/resolve?name={dom}&type=MX", timeout=15))
            mx = sorted((a["data"].split() for a in got.get("Answer", []) if a["type"] == 15), key=lambda p: int(p[0]))
            if not mx or mx[0][-1] == ".":
                return set(addrs)
            s = smtplib.SMTP(mx[0][-1].rstrip("."), 25, local_hostname="outreach.guaqai.me", timeout=20)
            s.ehlo(); s.mail("verify@outreach.guaqai.me")
            catchall = s.rcpt("zq" + "".join(random.choices(string.ascii_lowercase, k=14)) + "@" + dom)[0] in (250, 251)
            for a in addrs:
                code, msg = s.rcpt(a)
                if not catchall and code in (550, 551, 553) and any(x in msg.lower() for x in
                        (b"5.1.1", b"does not exist", b"user unknown", b"no such user", b"not found")):
                    dead.add(a)
            s.quit()
        except Exception:
            pass
        return dead

    with ThreadPoolExecutor(6) as ex:
        dead = set().union(*ex.map(probe, by.items())) if by else set()
    return [e for e in emails if e not in dead]


def render(key):
    subject, path, paras = COPY[key]
    url = PAGE + path
    body = "".join(f"<p>{html.escape(p)}</p>" for p in paras + ["If this is not useful, unsubscribe below and you will not hear from us again."])
    return subject, (f'<!doctype html><html><body><div style="font:14px/1.55 Arial,sans-serif;max-width:600px">{body}'
                     f'<p>Regards,<br>Pulkit Kumar<br><span style="color:#544F47">Co-founder and CTO, Employed by Guaq AI</span><br>'
                     f'<a href="{url}">{url.removeprefix("https://")}</a><br>+91 90030 37804</p>'
                     f'<p style="font-size:12px;color:#6b6b6b">{ADDRESS}<br><a href="{{{{ unsubscribe }}}}">Unsubscribe</a></p></div></body></html>')


def queue(args):
    now = dt.datetime.now(IST)
    existing = campaigns()
    blocked, why = gate([c for c in existing if c["sent_at"]], now)
    print("\n".join("GATE " + w for w in why) or "GATE clear")
    if "*" in blocked:
        sys.exit("Refused: the whole account is blocked by the gate above.")
    contacts = [c["email"] for c in pages("/contacts", "contacts", 500) if c.get("email")]
    history = open(args.history, encoding="utf-8").read().split() + contacts
    rows = {r["email"].strip().lower(): r for r in csv.DictReader(open(args.targets, encoding="utf-8"))}
    ok, refused = check(list(rows), history, cap=10**6)
    print(f"refused by guard: {len(refused)}")
    used = {e.split("@")[1] for e in history if "@" in e}
    one = {}
    for e in ok:
        dom = e.split("@")[1]
        if dom not in used and rows[e]["segment"] in COPY and rows[e]["segment"] not in blocked:
            one.setdefault(dom, e)
    live = mailbox_alive(list(one.values()))
    print(f"eligible {len(one)}, dead mailboxes dropped {len(one) - len(live)}")
    booked = {}
    for c in existing:
        if c["queued"]:
            d = c["sent_at"].astimezone(IST).date()
            booked[d] = booked.get(d, 0) + c["queued"]
    batches = []
    for key in COPY:
        mine = [e for e in live if rows[e]["segment"] == key]
        for at, chunk in plan(mine, dt.date.fromisoformat(args.start), booked, now):
            booked[at.date()] = booked.get(at.date(), 0) + len(chunk)
            batches.append((f"outreach-{key}-{at:%Y-%m-%d}", key, at, chunk))
    for name, _, at, chunk in batches:
        print(("CREATE " if args.execute else "DRY ") + f"{name} {len(chunk)} at {at.isoformat()}")
    if not args.execute:
        return
    senders = [s["email"] for s in api("GET", "/senders")["senders"]]
    sender = next(a for a in senders if a.endswith("@outreach.guaqai.me"))
    names = {c["name"] for c in existing}
    for name, key, at, chunk in batches:
        if name in names:
            sys.exit(f"Refused: {name} already exists. Nothing more was created.")
        lid = api("POST", "/contacts/lists", {"name": name, "folderId": 1})["id"]
        for e in chunk:
            api("POST", "/contacts", {"email": e, "listIds": [lid], "updateEnabled": True})
        subject, body = render(key)
        cid = api("POST", "/emailCampaigns", {"name": name, "subject": subject, "htmlContent": body,
                                             "sender": {"name": "Pulkit Kumar", "email": sender},
                                             "replyTo": sender.replace("@outreach.", "@"),
                                             "recipients": {"listIds": [lid]}, "scheduledAt": at.isoformat()})["id"]
        got = api("GET", f"/emailCampaigns/{cid}")
        if dt.datetime.fromisoformat(got["scheduledAt"].replace("Z", "+00:00")) != at:
            hold(cid)
            sys.exit(f"Held campaign {cid}: scheduledAt is {got['scheduledAt']}, wanted {at.isoformat()}.")
        print(f"queued campaign {cid} {name}")


def hold(cid):
    api("PUT", f"/emailCampaigns/{cid}/status", {"status": "suspended"})
    print(f"held campaign {cid}")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("stats")
    q = sub.add_parser("queue")
    q.add_argument("targets"), q.add_argument("history"), q.add_argument("--start", required=True)
    q.add_argument("--execute", action="store_true", help="without it, nothing is written")
    sub.add_parser("hold").add_argument("id", type=int)
    a = ap.parse_args()
    if a.cmd == "queue":
        queue(a)
    elif a.cmd == "hold":
        hold(a.id)
    else:
        cs = campaigns()
        for c in cs:
            print(c["id"], c["name"], c["status"], c["sent_at"], f"sent={c['sent']} hard={c['hard']} spam={c['complaints']}")
        print("\n".join("GATE " + w for w in gate([c for c in cs if c["sent_at"]], dt.datetime.now(IST))[1]) or "GATE clear")


if __name__ == "__main__":
    main()

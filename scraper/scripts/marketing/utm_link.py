"""Build, check and record campaign links (D3, #445). The only way agents and people should make
a reel, DM, creator, ad or campus link: it follows the UTM convention (master plan 11.5), lands on
the most specific public page for the persona, and carries the persona into the app.

    # A reel for entry-level software roles in Bengaluru, opened on the map
    python scripts/marketing/utm_link.py --source sp_auto_dm --medium dm --campaign l2_batch_2612 \\
        --content R001-s1 --term batch --place india --city bengaluru --level entry --view map --check

    # US students who need sponsorship, list view
    python scripts/marketing/utm_link.py --source isa --medium post --campaign l3_opt_2701 \\
        --content PT-004 --place united-states --visa --level entry --check --register --owner founder

    # Read a link back (detection): path, UTM, intent, whether it counts as reel traffic, problems
    python scripts/marketing/utm_link.py --parse "https://jobs.guaqai.me/map/india?utm_source=..."

--check asks the live site for each candidate page, most specific first, and keeps the first that
answers 200 (a hub exists only while it has enough live roles). --register appends the link to
the CSV named by UTM_REGISTRY (one row per utm_content). The registry lives in the private
business repository, not in this public one.
"""
import argparse
import csv
import datetime
import json
import os
import sys
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

import links  # noqa: E402

REGISTRY = os.environ.get("UTM_REGISTRY", "")
FIELDS = ["utm_content", "date", "owner", "lane", "utm_source", "utm_medium", "utm_campaign", "utm_term",
          "intent", "url"]


def _status(url: str) -> int:
    req = urllib.request.Request(url, method="GET", headers={"User-Agent": "employed-link-check/1"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return 0


def register(url: str, utm: dict, intent: dict, owner: str, path: str = REGISTRY) -> None:
    if not path:
        raise SystemExit("set UTM_REGISTRY to the registry CSV (it lives in the private business repository)")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    rows = []
    if os.path.exists(path):
        with open(path, newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
    cid = utm.get("utm_content", "")
    if cid and any(r.get("utm_content") == cid and r.get("url") != url for r in rows):
        raise SystemExit(f"utm_content {cid} is already registered for another link; use a new id")
    if any(r.get("url") == url for r in rows):
        return
    rows.append({"utm_content": cid, "date": datetime.date.today().isoformat(), "owner": owner,
                 "lane": (utm.get("utm_campaign") or "").split("_")[0], "utm_source": utm.get("utm_source", ""),
                 "utm_medium": utm.get("utm_medium", ""), "utm_campaign": utm.get("utm_campaign", ""),
                 "utm_term": utm.get("utm_term", ""), "intent": links.query(None, intent), "url": url})
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--parse", help="read a link back instead of building one")
    for k in ("source", "medium", "campaign", "content", "term"):
        ap.add_argument("--" + k)
    for k in ("place", "city", "field", "company", "q"):
        ap.add_argument("--" + k)
    ap.add_argument("--level", choices=links.LEVELS)
    ap.add_argument("--view", choices=links.VIEWS)
    ap.add_argument("--visa", action="store_true", help="roles whose posting states visa sponsorship")
    ap.add_argument("--surface", default="auto", choices=links.SURFACES,
                    help="auto: map hub if --view map, else jobs hub; home: the landing page (map-first "
                         "hero for reel traffic); campus: the placement-team demo")
    ap.add_argument("--base", default=links.BASE)
    ap.add_argument("--check", action="store_true", help="keep the most specific page that is live")
    ap.add_argument("--register", action="store_true", help="append to the CSV named by UTM_REGISTRY")
    ap.add_argument("--owner", default="")
    a = ap.parse_args(argv)

    if a.parse:
        print(json.dumps(links.parse(a.parse), indent=2))
        return 0

    utm = {f"utm_{k}": getattr(a, k) for k in ("source", "medium", "campaign", "content", "term") if getattr(a, k)}
    intent = {k: getattr(a, k).lower() for k in ("place", "city", "field", "company", "q") if getattr(a, k)}
    if a.level:
        intent["level"] = a.level
    if a.view:
        intent["view"] = a.view
    if a.visa:
        intent["visa"] = "1"
    errs = links.validate(utm, intent)
    if errs:
        print("Not a valid link:\n  - " + "\n  - ".join(errs), file=sys.stderr)
        return 2
    path = None
    if a.check:
        tried = []
        for p in links.candidates(intent, a.surface):
            code = _status(a.base.rstrip("/") + p)
            tried.append((p, code))
            if code == 200:
                path = p
                break
        for p, code in tried:
            print(f"  {code or 'no answer'}  {p}", file=sys.stderr)
        if not path:
            print("No candidate page answered 200.", file=sys.stderr)
            return 3
    url = links.build(utm, intent, a.surface, a.base, path)
    if a.register:
        if not utm.get("utm_content"):
            print("--register needs --content (the registry is keyed by utm_content)", file=sys.stderr)
            return 2
        register(url, utm, intent, a.owner)
    print(url)
    return 0


if __name__ == "__main__":
    sys.exit(main())

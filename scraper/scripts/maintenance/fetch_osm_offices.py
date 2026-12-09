"""Collect employer offices from OpenStreetMap into a CSV for import_offices.py.

Run it where outbound HTTPS to Overpass is allowed (the laptop, or a hosted runner), never on the
edge node: it is polite but slow (one request every few seconds) and the edge node does not do bulk work.

  python scripts/maintenance/fetch_osm_offices.py --top 200 --out offices_osm.csv      # companies from the DB
  python scripts/maintenance/fetch_osm_offices.py --companies "Microsoft,Google" --out o.csv
  python scripts/maintenance/import_offices.py offices_osm.csv --apply

For each company it asks Overpass for objects tagged office=* (or building=office) whose name starts with
the company, keeps the ones with a usable point, and labels each with the OSM name plus street (so
"Microsoft Research" on Lavelle Road becomes its own pin). Every row carries source=osm (ODbL: attribute
OpenStreetMap contributors). Resumable: companies already in --out are skipped.
"""
import argparse
import csv
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

OVERPASS = os.environ.get("OVERPASS_URL", "https://overpass-api.de/api/interpreter")
UA = "employed-office-import/1.0 (contact via jobs.guaqai.me/support)"
FIELDS = ["company", "label", "lat", "lng", "address", "city", "country", "source"]


def query_for(company: str) -> str:
    name = re.sub(r'(["\\])', r"\\\1", company.strip())
    return ('[out:json][timeout:60];('
            f'nwr["office"]["name"~"^{name}",i];'
            f'nwr["building"="office"]["name"~"^{name}",i];'
            ');out center 400;')


def parse_elements(company: str, data: dict) -> list:
    """Overpass JSON -> import rows. Pure; one row per distinct label."""
    out, seen = [], set()
    for el in (data or {}).get("elements", []):
        tags = el.get("tags") or {}
        lat = el.get("lat", (el.get("center") or {}).get("lat"))
        lng = el.get("lon", (el.get("center") or {}).get("lon"))
        name = (tags.get("name") or "").strip()
        if lat is None or lng is None or not name:
            continue
        street = " ".join(x for x in (tags.get("addr:housenumber"), tags.get("addr:street")) if x)
        label = f"{name}, {street}" if street and street.lower() not in name.lower() else name
        if label.lower() in seen:
            continue
        seen.add(label.lower())
        out.append({"company": company, "label": label[:160], "lat": round(float(lat), 6), "lng": round(float(lng), 6),
                    "address": street or tags.get("addr:full", ""), "city": tags.get("addr:city", ""),
                    "country": (tags.get("addr:country") or "").upper(), "source": "osm"})
    return out


def fetch(company: str) -> dict:
    req = urllib.request.Request(OVERPASS, data=urllib.parse.urlencode({"data": query_for(company)}).encode(),
                                 headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def top_companies(n: int) -> list:
    import psycopg2
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    with conn, conn.cursor() as cur:
        cur.execute("SELECT company FROM jobs WHERE is_active IS NOT FALSE AND company <> '' "
                    "GROUP BY 1 ORDER BY COUNT(*) DESC LIMIT %s;", (n,))
        return [r[0] for r in cur.fetchall()]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--top", type=int, default=0, help="the N employers with the most live roles (needs DATABASE_URL)")
    ap.add_argument("--companies", default="", help="comma-separated names instead of --top")
    ap.add_argument("--out", required=True)
    ap.add_argument("--delay", type=float, default=6.0, help="seconds between Overpass requests")
    a = ap.parse_args(argv)
    names = [c.strip() for c in a.companies.split(",") if c.strip()] or (top_companies(a.top) if a.top else [])
    if not names:
        ap.error("give --top N or --companies")
    done = set()
    if os.path.exists(a.out):
        with open(a.out, encoding="utf-8", newline="") as f:
            done = {r["company"] for r in csv.DictReader(f)}
    new_file = not os.path.exists(a.out)
    with open(a.out, "a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        if new_file:
            w.writeheader()
        for c in names:
            if c in done:
                continue
            try:
                rows = parse_elements(c, fetch(c))
            except Exception as e:  # one slow or refused company must not end the run
                print(f"{c}: {e}", file=sys.stderr)
                time.sleep(a.delay * 3)
                continue
            w.writerows(rows)
            f.flush()
            print(f"{c}: {len(rows)} offices")
            time.sleep(a.delay)
    return 0


if __name__ == "__main__":
    sys.exit(main())

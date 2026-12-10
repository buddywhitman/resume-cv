"""Bulk-load employer offices for the job map (table company_offices).

Why: a pin is "an employer in a city" until the employer has named offices. A posting whose
location text contains an office's label ("Lavelle Road", "Microsoft Research") is placed at that
office, so one employer's campuses become separate pins.

Input: a CSV or JSON file of rows  company,label,lat,lng[,address,city,country,source].
  python scripts/maintenance/import_offices.py offices.csv            # dry run: counts only
  python scripts/maintenance/import_offices.py offices.csv --apply
Sources that scale: an employer's own "locations" page, OpenStreetMap/Overpass `office=*` nodes,
or a Google Maps Places export. Rows without a lat/lng are skipped (geocode them first; this
script never calls a geocoder, so it cannot spend money or leak the list). Re-running updates in
place (company + label is the key). The map picks changes up at its next index build (6 hours).
"""
import csv
import json
import os
import sys

import psycopg2


def load(path):
    if path.endswith(".json"):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    rows, good, skipped = load(argv[1]), [], 0
    for r in rows:
        try:
            good.append((r["company"].strip(), r["label"].strip(), float(r["lat"]), float(r["lng"]),
                         r.get("address"), r.get("city"), r.get("country"), r.get("source") or "import"))
        except (KeyError, TypeError, ValueError, AttributeError):
            skipped += 1
    print(f"{len(good)} usable rows, {skipped} skipped (missing company, label, lat or lng)")
    if "--apply" not in argv:
        print("dry run; pass --apply to write")
        return 0
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    with conn, conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO company_offices (company,label,lat,lng,address,city,country,source) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (company,label) DO UPDATE SET "
            "lat=EXCLUDED.lat,lng=EXCLUDED.lng,address=EXCLUDED.address,city=EXCLUDED.city,"
            "country=EXCLUDED.country,source=EXCLUDED.source", good)
    print("written")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

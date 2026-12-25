"""Make a read-only demo link (demo_links.py). Run inside the beta container:

    docker exec job-scraper-beta python scripts/maintenance/demo_link.py \\
        --label "Example University" --audience university --start "#intel/edu_home?f.region=country:my"

A region is written kind:value (country:my, state:..., city:Bengaluru), with the values the region picker uses.
Audiences: university, government, private_markets, public_markets, or all.
Prints the link. The token is shown once: only its hash is stored.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import psycopg2  # noqa: E402

import demo_links  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--label", required=True)
    ap.add_argument("--audience", default="all")
    ap.add_argument("--start", default="", help="#intel/<tab>?f.region=... the link opens on")
    ap.add_argument("--settings", default="{}", help="workspace settings as JSON, e.g. a portfolio")
    ap.add_argument("--days", type=int, default=30)
    a = ap.parse_args(argv)
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        token = demo_links.create(conn, a.label, a.audience, a.start, json.loads(a.settings), a.days)
    finally:
        conn.close()
    base = (os.getenv("PUBLIC_BASE_URL") or "https://jobs-beta.guaqai.me").rstrip("/")
    print(f"{base}/demo/{token}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

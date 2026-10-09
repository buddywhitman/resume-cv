#!/usr/bin/env python3
"""Submit instant indexing ping to IndexNow (Bing, Yandex, Seznam, Naver).

Notifies search engines of published or updated blog posts and routes immediately
upon deployment.

Usage:
    python scraper/scripts/maintenance/ping_indexnow.py
    python scraper/scripts/maintenance/ping_indexnow.py --dry-run
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
SCRAPER_DIR = REPO_ROOT / "scraper"
if str(SCRAPER_DIR) not in sys.path:
    sys.path.insert(0, str(SCRAPER_DIR))

try:
    from blog_data import BLOG_SLUGS
except ImportError:
    from scraper.blog_data import BLOG_SLUGS

PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "https://jobs.guaqai.me").rstrip("/")
INDEXNOW_KEY = os.getenv("INDEXNOW_KEY", "employed_indexnow_4a8b792c68f1418e9508bf0304d44549")
INDEXNOW_ENDPOINT = "https://api.indexnow.org/indexnow"


def build_url_list() -> list[str]:
    urls = [
        f"{PUBLIC_BASE_URL}/blogs",
    ]
    for slug in BLOG_SLUGS:
        urls.append(f"{PUBLIC_BASE_URL}/blogs/{slug}")
    return urls


def ping_indexnow(dry_run: bool = False) -> bool:
    urls = build_url_list()
    payload = {
        "host": "jobs.guaqai.me",
        "key": INDEXNOW_KEY,
        "keyLocation": f"{PUBLIC_BASE_URL}/{INDEXNOW_KEY}.txt",
        "urlList": urls,
    }

    payload_bytes = json.dumps(payload, indent=2).encode("utf-8")

    if dry_run:
        print("[DRY-RUN] IndexNow payload:")
        print(json.dumps(payload, indent=2))
        return True

    req = urllib.request.Request(
        INDEXNOW_ENDPOINT,
        data=payload_bytes,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            print(f"[IndexNow] Successfully submitted {len(urls)} URLs (HTTP {resp.status})")
            return True
    except urllib.error.HTTPError as e:
        # IndexNow returns 200, 202 on success; handle errors gracefully
        print(f"[IndexNow] HTTP Error {e.code}: {e.read().decode('utf-8', 'ignore')}", file=sys.stderr)
        return False
    except Exception as e:
        print(f"[IndexNow] Network Error: {e}", file=sys.stderr)
        return False


def main():
    parser = argparse.ArgumentParser(description="Ping IndexNow with blog URLs")
    parser.add_argument("--dry-run", action="store_true", help="Print payload without sending")
    args = parser.parse_args()

    success = ping_indexnow(dry_run=args.dry_run)
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()

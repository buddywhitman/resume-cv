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


def sitemap_urls(sitemap_url: str) -> list[str]:
    """Every <loc> in a live sitemap: the job hubs are generated from the index, so the
    deployed sitemap, not this file, knows which of them exist today."""
    import re
    with urllib.request.urlopen(urllib.request.Request(sitemap_url, headers={"User-Agent": "indexnow-ping"}),
                                timeout=60) as r:
        return re.findall(r"<loc>([^<]+)</loc>", r.read().decode("utf-8"))


def ping_indexnow(dry_run: bool = False, urls: list | None = None) -> bool:
    urls = urls or build_url_list()
    # IndexNow accepts up to 10,000 URLs per request.
    if len(urls) > 10000:
        return all([ping_indexnow(dry_run, urls[i:i + 10000]) for i in range(0, len(urls), 10000)])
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
    parser = argparse.ArgumentParser(description="Ping IndexNow with blog URLs or a whole sitemap")
    parser.add_argument("--dry-run", action="store_true", help="Print payload without sending")
    parser.add_argument("--sitemap", help="submit every URL in this live sitemap (e.g. "
                                          "https://jobs.guaqai.me/sitemap.xml) instead of the blog list")
    args = parser.parse_args()

    urls = sitemap_urls(args.sitemap) if args.sitemap else None
    if urls is not None and args.dry_run:
        print(f"[DRY-RUN] {len(urls)} URLs from {args.sitemap}; first: {urls[:3]}")
        sys.exit(0)
    success = ping_indexnow(dry_run=args.dry_run, urls=urls)
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()

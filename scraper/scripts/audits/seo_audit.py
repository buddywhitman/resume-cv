"""On-page SEO audit of every public page, the checks Bing Webmaster's Site Scan and Google
Search Console flag: one <h1>, a <title> of 10-60 characters, a meta description of 25-160
characters, a self canonical, no noindex, alt text on images, HTTP 200.

Reads the live sitemap, so run it against production after a deploy:

    python scripts/audits/seo_audit.py                      # every non-hub page + 80 hubs
    python scripts/audits/seo_audit.py --hubs 0 --base http://127.0.0.1:8050
    python scripts/audits/seo_audit.py --all                # all ~3,700 sitemap URLs

Stdlib only. Exit code 1 when any page has a finding, so it can gate a release.
"""
from __future__ import annotations
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..")); from crawl_policy import BOT_UA  # noqa: E402,E401

import argparse
import concurrent.futures as cf
import html
import random
import re
import sys
import urllib.parse
import urllib.request

UA = BOT_UA
TITLE_MIN, TITLE_MAX = 10, 60
DESC_MIN, DESC_MAX = 25, 160


def fetch(url: str) -> tuple[int, str]:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception as e:  # noqa: BLE001 - an audit reports, it does not crash
        return 0, str(e)


def _strip(s: str) -> str:
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", s))).strip()


def audit_page(url: str, body: str) -> list[str]:
    out = []
    head = body.split("</head>", 1)[0]
    # Inline <script>/<style> bodies and HTML comments can contain "<h1" or "<img>" as text;
    # count real elements only.
    visible = re.sub(r"<(script|style|template)\b.*?</\1>|<!--.*?-->", "", body, flags=re.S | re.I)
    h1 = len(re.findall(r"<h1[\s>]", visible, re.I))
    if h1 != 1:
        out.append(f"{h1} <h1> tags")
    m = re.search(r"<title[^>]*>(.*?)</title>", head, re.S | re.I)
    title = _strip(m.group(1)) if m else ""
    if not (TITLE_MIN <= len(title) <= TITLE_MAX):
        out.append(f"title {len(title)} chars: {title[:90]!r}")
    m = re.search(r'<meta\s+name=["\']description["\']\s+content=["\'](.*?)["\']', head, re.S | re.I)
    desc = html.unescape(m.group(1)).strip() if m else ""
    if not (DESC_MIN <= len(desc) <= DESC_MAX):
        out.append(f"meta description {len(desc)} chars")
    m = re.search(r'<link\s+rel=["\']canonical["\']\s+href=["\'](.*?)["\']', head, re.I)
    if not m:
        out.append("no canonical")
    # Paths only: a local run (--base http://127.0.0.1:...) still canonicalises to production.
    elif urllib.parse.urlparse(m.group(1)).path.rstrip("/") != urllib.parse.urlparse(url).path.rstrip("/"):
        out.append(f"canonical points elsewhere: {m.group(1)}")
    if re.search(r'<meta\s+name=["\']robots["\'][^>]*noindex', head, re.I):
        out.append("noindex")
    if not re.search(r"<html[^>]*\slang=", body[:2000], re.I):
        out.append("no <html lang>")
    no_alt = [i for i in re.findall(r"<img\b[^>]*>", visible, re.I) if not re.search(r"\salt=", i, re.I)]
    if no_alt:
        out.append(f"{len(no_alt)} <img> without alt")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--base", default="https://jobs.guaqai.me")
    ap.add_argument("--hubs", type=int, default=80, help="random /jobs/ hub pages to include")
    ap.add_argument("--all", action="store_true", help="every sitemap URL")
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()

    status, sm = fetch(a.base + "/sitemap.xml")
    if status != 200:
        print(f"sitemap.xml: HTTP {status}")
        return 1
    urls = re.findall(r"<loc>([^<]+)</loc>", sm)
    if a.base != "https://jobs.guaqai.me":
        urls = [u.replace("https://jobs.guaqai.me", a.base) for u in urls]
    hubs = [u for u in urls if "/jobs/" in u]
    pages = [u for u in urls if "/jobs/" not in u]
    if not a.all:
        random.seed(7)
        pages += random.sample(hubs, min(a.hubs, len(hubs)))
    else:
        pages = urls
    print(f"auditing {len(pages)} of {len(urls)} sitemap URLs (sitemap has "
          f"{sm.count('<lastmod>')} lastmod entries)")

    bad = 0
    with cf.ThreadPoolExecutor(a.workers) as ex:
        for url, (code, body) in zip(pages, ex.map(fetch, pages)):
            problems = [f"HTTP {code}"] if code != 200 else audit_page(url, body)
            if problems:
                bad += 1
                print(f"{url}\n  - " + "\n  - ".join(problems))
    print(f"{bad} of {len(pages)} pages with findings")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

"""Generic, respectful reader for career sites that sit on no ATS ("custom" sites).

Order of preference for one site (the target's `site.kind`):
  1. a public JSON endpoint the site itself uses  -> `json_feed` (scraper.JsonFeedScraper)
  2. `sitemap`: the sitemap's job URLs, then schema.org JobPosting JSON-LD on each detail page
  3. `listing`: schema.org JobPosting JSON-LD (and job links) on listing pages
  4. `rss`:     an RSS/Atom feed

"Single fetch indexing": a run makes ONE conditional GET for the sitemap / feed / listing
(ETag / Last-Modified validators are stored; a 304 costs no body). Detail pages are fetched
only for URLs that are new or whose sitemap `lastmod` moved, at most `max_details` per run,
and each cached record is re-emitted on later runs so the posting stays "seen" without a fetch.

Conduct (docs/ingestion.md "Crawl conduct"; the crawl_policy hook on the shared client does
robots.txt + Crawl-delay): one request at a time per host with a minimum gap, Retry-After
honoured, and a 403/429 stops the site for the run and backs it off (state `blocked_until`,
doubling up to 7 days). No stealth: the shared client carries the EmployedBot User-Agent.

This module is pure (no import of scraper.py); scraper.CustomSiteScraper turns the records it
returns into JobPosting, which is where the data-quality choke point and eligibility apply.
No field is ever invented: a detail page with no JobPosting markup yields no record.
"""
import asyncio
import json
import logging
import os
import re
import time
import urllib.parse
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from html import unescape
from pathlib import Path
from typing import Optional

import httpx

log = logging.getLogger("job_scraper.custom_site")

STATE_DIR = Path(os.getenv("CUSTOM_SITE_STATE_DIR", str(Path(__file__).parent / "custom_site_state")))
MIN_HOST_GAP = float(os.getenv("CUSTOM_SITE_MIN_GAP", "2.0"))   # seconds between requests to one host
DEFAULT_MAX_DETAILS = 40          # detail fetches per run per site; the rest wait for the next run
TIME_BUDGET = float(os.getenv("CUSTOM_SITE_TIME_BUDGET", "200"))   # s of detail fetching per run; the target limit is 300 s
RECHECK_DAYS = 7                  # a cached record without a sitemap lastmod is re-fetched after this
MAX_BACKOFF_HOURS = 168
MAX_RETRY_AFTER = 120.0           # never sleep longer than this inside a run; stop instead
BODY_LIMIT = 4_000_000

_host_locks: dict[str, asyncio.Lock] = {}
_host_last: dict[str, float] = {}


def _origin_key(url: str):
    p = urllib.parse.urlsplit(url)
    return (p.scheme, (p.hostname or "").lower(), p.port or (443 if p.scheme == "https" else 80))


def same_site(url: str, site: dict) -> bool:
    """Only http(s) URLs on the configured site's own host and port (or `site.hosts`, any
    port 80/443) are ever fetched: sitemap children, detail URLs, listing links and redirect
    targets come from third-party content and must not steer this reader at another host
    (SSRF, private addresses, a different employer)."""
    scheme, host, port = _origin_key(url)
    if scheme not in ("http", "https") or not host:
        return False
    own = {_origin_key(u)[1:] for u in ([site.get("url")] + list(site.get("urls") or [])) if u}
    if (host, port) in own:
        return True
    return host in {h.lower() for h in site.get("hosts", [])} and port in (80, 443)


class SiteBlocked(Exception):
    """403 or 429: stop reading this site for the run and back off."""


# --------------------------------------------------------------------------- state

def _state_path(target_id: str) -> Path:
    return STATE_DIR / (re.sub(r"[^a-z0-9_.-]", "_", target_id.lower()) + ".json")


def load_state(target_id: str) -> dict:
    try:
        return json.loads(_state_path(target_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(target_id: str, state: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = _state_path(target_id).with_suffix(".tmp")
    tmp.write_text(json.dumps(state, separators=(",", ":")), encoding="utf-8")
    tmp.replace(_state_path(target_id))


def blocked_until(state: dict, now: Optional[float] = None) -> float:
    return max(0.0, float(state.get("blocked_until", 0)) - (now if now is not None else time.time()))


def mark_blocked(state: dict, status: int, now: Optional[float] = None) -> None:
    """Double the back-off each consecutive block (24 h, 48 h ... 7 d)."""
    strikes = int(state.get("block_strikes", 0)) + 1
    hours = min(24 * 2 ** (strikes - 1), MAX_BACKOFF_HOURS)
    state.update(block_strikes=strikes, blocked_until=(now if now is not None else time.time()) + hours * 3600,
                 blocked_status=status)


# --------------------------------------------------------------------------- polite fetch

def retry_after_seconds(value: Optional[str]) -> float:
    if not value:
        return 0.0
    if value.strip().isdigit():
        return float(value)
    try:
        return max(0.0, parsedate_to_datetime(value).timestamp() - time.time())
    except (TypeError, ValueError):
        return 0.0


MAX_REDIRECTS = 3


async def _get_spaced(client, url, host, headers, timeout, site=None):
    """One GET, host-spaced. Redirects are followed by hand (each hop must stay on the site),
    the body is read raw (Accept-Encoding: identity, no decompression amplification) in chunks
    and cut at BODY_LIMIT. Returns (response, text)."""
    headers = {**headers, "Accept-Encoding": "identity"}
    for _ in range(MAX_REDIRECTS + 1):
        gap = MIN_HOST_GAP - (time.monotonic() - _host_last.get(host, 0.0))
        if gap > 0:
            await asyncio.sleep(gap)
        async with client.stream("GET", url, headers=headers, timeout=timeout, follow_redirects=False) as r:
            _host_last[host] = time.monotonic()
            if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                url = urllib.parse.urljoin(url, r.headers["location"])
                if site is not None and not same_site(url, site):
                    raise SiteBlocked(f"000 off-site redirect to {url}")
                host = urllib.parse.urlsplit(url).netloc.lower()
                continue
            body = bytearray()
            if r.status_code == 200 and r.headers.get("content-encoding", "identity") == "identity"                     and int(r.headers.get("content-length") or 0) <= BODY_LIMIT * 4:
                try:
                    async for chunk in r.aiter_raw():
                        body += chunk
                        if len(body) >= BODY_LIMIT:
                            break
                except httpx.StreamConsumed:   # in-memory transport (tests): body already read
                    body = bytearray(r.content)
            return r, bytes(body[:BODY_LIMIT]).decode(r.encoding or "utf-8", "replace")
    raise SiteBlocked("000 too many redirects")


# Headers a caller may not set through polite_get's `headers`: the client's EmployedBot User-Agent stays, and
# the transport owns the rest.
_RESERVED_HEADERS = {"user-agent", "host", "accept-encoding", "content-length", "connection", "cookie", "authorization"}


async def polite_get(client: httpx.AsyncClient, url: str, validators: Optional[dict] = None,
                     accept: str = "*/*", timeout: float = 20.0, site: Optional[dict] = None,
                     headers: Optional[dict] = None):
    """One conditional GET: serialised per host, MIN_HOST_GAP apart. Returns
    (status, text, validators). 304 -> (304, None, validators). 403/429 raise SiteBlocked
    (a 429 with a short Retry-After is waited out once). Other 4xx/5xx raise httpx.HTTPStatusError.
    `headers`: extra request headers a feed needs (e.g. HiBob's `companyIdentifier` tenant selector);
    an "Accept" there replaces `accept`; User-Agent and the other _RESERVED_HEADERS are ignored."""
    host = urllib.parse.urlsplit(url).netloc.lower()
    lock = _host_locks.setdefault(host, asyncio.Lock())
    extra = {k: str(v) for k, v in (headers or {}).items() if str(k).lower() not in _RESERVED_HEADERS}
    if any(k.lower() == "accept" for k in extra):
        accept = next(v for k, v in extra.items() if k.lower() == "accept")
        extra = {k: v for k, v in extra.items() if k.lower() != "accept"}
    headers = {"Accept": accept, **extra}
    if validators:
        if validators.get("etag"):
            headers["If-None-Match"] = validators["etag"]
        if validators.get("last_modified"):
            headers["If-Modified-Since"] = validators["last_modified"]
    async with lock:
        r, text = await _get_spaced(client, url, host, headers, timeout, site)
        wait = retry_after_seconds(r.headers.get("retry-after")) if r.status_code == 429 else 0.0
        if 0 < wait <= MAX_RETRY_AFTER:   # a short 429 is waited out once
            await asyncio.sleep(wait)
            r, text = await _get_spaced(client, url, host, headers, timeout, site)
    if r.status_code in (403, 429):
        raise SiteBlocked(f"{r.status_code} from {host}")
    if r.status_code == 304:
        return 304, None, validators or {}
    if r.status_code >= 400:
        raise httpx.HTTPStatusError(f"{r.status_code} for {url}", request=r.request, response=r)
    new = {"etag": r.headers.get("etag", ""), "last_modified": r.headers.get("last-modified", "")}
    return r.status_code, text, new


# --------------------------------------------------------------------------- parsers

def _parse_xml(text: str):
    """ElementTree on third-party XML: refuse any DTD/entity declaration (billion-laughs, XXE)."""
    text = text.lstrip("\ufeff").strip()
    if re.search(r"<!(DOCTYPE|ENTITY)", text, re.I):
        raise ET.ParseError("DTD not allowed")
    return ET.fromstring(text)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def parse_sitemap(xml_text: str) -> tuple[list[tuple[str, str]], list[str]]:
    """(urls with lastmod, child sitemap urls) from a urlset or a sitemapindex."""
    try:
        root = _parse_xml(xml_text)
    except ET.ParseError:
        return [], []
    urls, children = [], []
    for el in root:
        kind = _local(el.tag)
        loc = lastmod = ""
        for c in el:
            if _local(c.tag) == "loc":
                loc = (c.text or "").strip()
            elif _local(c.tag) == "lastmod":
                lastmod = (c.text or "").strip()
        if loc:
            (urls if kind == "url" else children if kind == "sitemap" else []).append(
                (loc, lastmod) if kind == "url" else loc)
    return urls, children


def parse_feed(xml_text: str) -> list[dict]:
    """Items of an RSS 2.0 or Atom feed as records (title, url, posted_at, description, location)."""
    try:
        root = _parse_xml(xml_text)
    except ET.ParseError:
        return []
    out = []
    for item in root.iter():
        if _local(item.tag) not in ("item", "entry"):
            continue
        rec = {"title": "", "url": "", "posted_at": "", "description": "", "location": "", "job_id": ""}
        for c in item:
            name = _local(c.tag)
            text = (c.text or "").strip()
            if name == "title":
                rec["title"] = " ".join(unescape(text).split())
            elif name == "link":
                rec["url"] = text or c.get("href", "")
            elif name in ("pubDate", "published", "updated") and not rec["posted_at"]:
                rec["posted_at"] = text
            elif name in ("description", "summary", "content"):
                rec["description"] = unescape(text)
            elif name in ("location", "city"):
                rec["location"] = text
            elif name in ("guid", "id"):
                rec["job_id"] = text
        if rec["title"] and rec["url"]:
            out.append(rec)
    return out


_JSONLD = re.compile(r"<script[^>]+type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>", re.I | re.S)
_HREF = re.compile(r"""<a\s[^>]*href=["']([^"'#]+)["']""", re.I)


def extract_jsonld(html: str) -> list:
    blobs = []
    for raw in _JSONLD.findall(html or ""):
        try:
            blobs.append(json.loads(raw.strip()))
        except ValueError:
            continue
    return blobs


def extract_links(html: str, base: str, pattern: re.Pattern) -> list[str]:
    seen, out = set(), []
    for h in _HREF.findall(html or ""):
        url = urllib.parse.urljoin(base, unescape(h)).split("#")[0]
        if pattern.search(url) and url not in seen:
            seen.add(url)
            out.append(url)
    return out


def remote_places(jp: dict) -> list[str]:
    """["Remote (Philippines)"] for a remote posting whose markup names whose residents may apply, else [].

    Google asks for `applicantLocationRequirements` on every remote role, and the page beside it often says
    only "Remote". Codes and names both occur ("PH", "Philippines"). A name we cannot place, or a list long
    enough to mean "nearly anywhere", says nothing."""
    from sector_adapters import classify_market_location_scope
    from taxonomy import COUNTRY_TO_SCOPE, country_names
    if str(jp.get("jobLocationType") or "").upper() != "TELECOMMUTE":
        return []
    need = jp.get("applicantLocationRequirements") or []
    out = []
    for place in need if isinstance(need, list) else [need]:
        name = str((place.get("name") if isinstance(place, dict) else place) or "").strip()
        code = {"GB": "uk"}.get(name.upper(), name.lower())
        if len(name) == 2 and code in COUNTRY_TO_SCOPE:
            text, scope = f"Remote ({country_names()[code]})", COUNTRY_TO_SCOPE[code]
        else:
            text, scope = f"Remote ({name})", None
        got = classify_market_location_scope(text) if name else ""
        if got not in ("", "remote", "unspecified", "multiple") and scope in (None, got):
            out.append(text)
    return list(dict.fromkeys(out)) if len(out) <= 8 else []


def jsonld_location(jp: dict) -> str:
    if str(jp.get("jobLocationType") or "").upper() == "TELECOMMUTE":
        return "; ".join(remote_places(jp)) or "Remote"
    locs = jp.get("jobLocation") or []
    out = []
    for loc in locs if isinstance(locs, list) else [locs]:
        addr = loc.get("address") if isinstance(loc, dict) else None
        if isinstance(addr, str):
            out.append(addr)
        elif isinstance(addr, dict):
            country = addr.get("addressCountry")
            if isinstance(country, dict):
                country = country.get("name")
            parts = [addr.get("addressLocality"), addr.get("addressRegion"), country]
            out.append(", ".join(str(p) for p in parts if p))
    return "; ".join(p for p in out if p)


def jsonld_records(blobs: list, page_url: str, allow_self: bool = False) -> list[dict]:
    """JobPosting nodes (however nested: @graph, ItemList, bare list) as records. A posting
    with no URL of its own, or whose URL is the page itself, is skipped (not an apply link)."""
    stack, found = list(blobs), []
    while stack:
        node = stack.pop()
        if isinstance(node, list):
            stack.extend(node)
        elif isinstance(node, dict):
            t = node.get("@type")
            if t == "JobPosting" or (isinstance(t, list) and "JobPosting" in t):
                found.append(node)
            for k in ("@graph", "itemListElement", "item", "mainEntity"):
                if k in node:
                    stack.append(node[k])
    out, seen = [], set()
    for jp in found:
        title = " ".join(str(jp.get("title") or "").split())
        url = urllib.parse.urljoin(page_url, str(jp.get("url") or jp.get("sameAs") or ""))
        if not title or not url or (url.rstrip("/") == page_url.rstrip("/") and not allow_self) or url in seen:
            continue
        org, ident = jp.get("hiringOrganization"), jp.get("identifier")
        seen.add(url)
        out.append({
            "title": title, "url": url, "location": jsonld_location(jp),
            "posted_at": str(jp.get("datePosted") or ""),
            "job_id": str(ident.get("value") if isinstance(ident, dict) else ident or ""),
            "description": str(jp.get("description") or ""),
            "company": org.get("name") if isinstance(org, dict) and org.get("name") else "",
        })
    return out


def detail_records(html: str, page_url: str) -> list[dict]:
    """Records from a detail page's own JobPosting markup. A posting that declares no URL is
    the page's own posting, so the page URL is its apply link. No markup, no record."""
    blobs = [_with_url(b, page_url) for b in extract_jsonld(html)]
    return jsonld_records(blobs, page_url, allow_self=True)


def _with_url(node, url):
    """Give a URL-less JobPosting node the page URL (only meaningful on a detail page)."""
    if isinstance(node, list):
        return [_with_url(n, url) for n in node]
    if isinstance(node, dict):
        node = dict(node)
        t = node.get("@type")
        if (t == "JobPosting" or (isinstance(t, list) and "JobPosting" in t)) and not (node.get("url") or node.get("sameAs")):
            node["url"] = url
        if "@graph" in node:
            node["@graph"] = _with_url(node["@graph"], url)
    return node

# --------------------------------------------------------------------------- the reader

class CustomSiteReader:
    """Reads one custom site into records (dicts). Holds no knowledge of JobPosting."""

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def read(self, target: dict) -> Optional[list[dict]]:
        """Records for the site, or None when it is backed off / blocked this run (the caller
        must treat that as a failed read, never as "no openings")."""
        site = target["site"]
        tid = target["id"]
        state = load_state(tid)
        state["_id"] = tid
        if blocked_until(state) > 0:
            log.info("[%s] backed off for %.1f h more", tid, blocked_until(state) / 3600)
            return None
        try:
            if site["kind"] == "rss":
                records = await self._feed(site, state)
            elif site["kind"] == "listing":
                records = await self._listing(site, state)
            elif site["kind"] == "sitemap":
                records = await self._sitemap(site, state)
            else:
                raise ValueError(f"unknown custom site kind {site['kind']!r}")
        except SiteBlocked as e:
            state.pop("_id", None)
            mark_blocked(state, int(str(e)[:3] or 0))
            save_state(tid, state)
            log.warning("[%s] %s; stopped, backing off", tid, e)
            return None
        state.pop("_id", None)
        state.pop("block_strikes", None)
        state.pop("blocked_until", None)
        save_state(tid, state)
        return records

    async def _page(self, url: str, slot: dict, site: dict, accept: str = "*/*"):
        status, text, val = await polite_get(self.client, url, slot.get("val"), accept, site=site)
        if status != 304:
            slot["val"] = val
        return status, text

    async def _feed(self, site: dict, state: dict) -> list[dict]:
        slot = state.setdefault("feed", {})
        status, text = await self._page(site["url"], slot, site, "application/rss+xml, application/atom+xml, */*")
        if status != 304:
            slot["records"] = parse_feed(text or "")
        return slot.get("records", [])

    async def _listing(self, site: dict, state: dict) -> list[dict]:
        out, pages = [], state.setdefault("pages", {})
        link_re = re.compile(site["job_url"]) if site.get("job_url") else None
        for url in site["urls"]:
            slot = pages.setdefault(url, {})
            status, text = await self._page(url, slot, site, "text/html")
            if status != 304:
                recs = jsonld_records(extract_jsonld(text or ""), url)
                if not recs and link_re:  # listing carries no markup: the links are leads, details come from each page
                    slot["links"] = [u for u in extract_links(text or "", url, link_re) if same_site(u, site)]
                slot["records"] = recs
            out += slot.get("records", [])
            if link_re and not slot.get("records"):
                out += await self._details([(u, "") for u in slot.get("links", [])], site, state)
        return out

    async def _sitemap(self, site: dict, state: dict) -> list[dict]:
        pattern = re.compile(site["job_url"])
        slot = state.setdefault("sitemaps", {})
        entries: list[tuple[str, str]] = []
        queue, seen_maps = [site["url"]], set()
        while queue and len(seen_maps) < int(site.get("max_sitemaps", 10)):
            sm = queue.pop(0)
            if sm in seen_maps:
                continue
            seen_maps.add(sm)
            s = slot.setdefault(sm, {})
            status, text = await self._page(sm, s, site, "application/xml, text/xml, */*")
            if status != 304:
                s["urls"], s["children"] = parse_sitemap(text or "")
            entries += [(u, lm) for u, lm in s.get("urls", []) if pattern.search(u) and same_site(u, site)]
            queue += [c for c in s.get("children", []) if same_site(c, site)]
        return await self._details(entries, site, state)

    async def _details(self, entries: list[tuple[str, str]], site: dict, state: dict) -> list[dict]:
        """Cached record for every known URL; fetch only new / changed ones, up to max_details."""
        cache = state.setdefault("details", {})
        budget = int(site.get("max_details", DEFAULT_MAX_DETAILS))
        now = time.time()
        deadline = time.monotonic() + float(site.get("time_budget", TIME_BUDGET))
        fetched = 0
        out, live = [], set()
        for url, lastmod in entries:
            if not same_site(url, site):   # cached/third-party URLs never skip the check
                continue
            live.add(url)
            c = cache.get(url)
            fresh = c and (c["lastmod"] == lastmod if lastmod else now - c["fetched"] < RECHECK_DAYS * 86400)
            if fresh:
                out += c["records"]
                continue
            if budget <= 0 or time.monotonic() > deadline:
                out += c["records"] if c else []   # stale beats gone; refreshed on a later run
                continue
            budget -= 1
            try:
                status, text, val = await polite_get(self.client, url, c.get("val") if c else None, "text/html", site=site)
            except httpx.HTTPStatusError as e:
                if e.response.status_code in (404, 410):   # the employer took it down
                    cache.pop(url, None)
                    live.discard(url)
                    continue
                raise
            if status == 304:
                c.update(lastmod=lastmod, fetched=now)
                out += c["records"]
                continue
            recs = detail_records(text or "", url)
            cache[url] = {"lastmod": lastmod, "fetched": now, "val": val, "records": recs}
            out += recs
            fetched += 1
            if fetched % 10 == 0:   # progress survives a target timeout
                save_state(state["_id"], state)
        for url in set(cache) - live:   # dropped from the sitemap: gone
            cache.pop(url)
        return out

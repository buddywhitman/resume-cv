"""Crawl conduct: one identifying User-Agent, robots.txt, Crawl-delay.

Every outbound ingestion request funnels through here so the public claims on /bot hold:
  * we identify as EmployedBot with a contact URL (BOT_UA), never as a browser;
  * we fetch each host's robots.txt (cached 24h) and skip disallowed paths, logging the skip;
  * we honor Crawl-delay per host (capped at MAX_CRAWL_DELAY);
  * hosts in ROBOTS_ALLOWLIST have written permission from the vendor and skip the disallow
    check (Crawl-delay is still honored).

Wiring: scraper.py installs `request_hook` on the shared httpx client, wraps Playwright
navigation in `goto`, and calls `check_sync` before urllib requests. Docs: docs/compliance/.
"""
import asyncio
import logging
import os
import threading
import time
import urllib.request
from urllib.parse import unquote, urlsplit
from urllib.robotparser import RobotFileParser

import httpx

log = logging.getLogger("job_scraper.crawl_policy")

BOT_NAME = "EmployedBot"
BOT_UA = f"{BOT_NAME}/1.0 (+https://jobs.guaqai.me/bot; support@guaqai.me)"

# Hosts where the vendor gave written permission to read data despite a blanket robots
# Disallow. Add a host only with a dated record in docs/compliance/.
#   api.smartrecruiters.com: approved by SmartRecruiters 2026-11-16 (founder-reported;
#   attach the written confirmation to docs/compliance before relying on it).
#   data.usajobs.gov: OPM's documented keyed Search API (developer.usajobs.gov); its robots.txt
#   disallows /api for anonymous crawlers, but the registered Authorization-Key plus the
#   published API terms are the grant for this endpoint. Recorded 2026-12-11.
ROBOTS_ALLOWLIST = {"api.smartrecruiters.com", "data.usajobs.gov"} | {
    h.strip().lower() for h in os.getenv("ROBOTS_ALLOWLIST_HOSTS", "").split(",") if h.strip()}

# Max in-flight requests to one host from this process (12 targets can share a vendor host).
HOST_CONCURRENCY = int(os.getenv("HOST_CONCURRENCY", "4"))
ROBOTS_TTL = 24 * 3600
MAX_CRAWL_DELAY = 60.0
_TIMEOUT = 8

_cache: dict[str, tuple[float, RobotFileParser | None]] = {}
_lock = threading.Lock()
_next_slot: dict[str, float] = {}
_host_sems: dict[str, asyncio.Semaphore] = {}


class RobotsDisallowed(httpx.HTTPError):
    """Raised instead of sending a request robots.txt forbids."""


def _pattern_matches(pattern: str, path: str) -> bool:
    """robots.txt path pattern: a prefix match where `*` spans anything and a trailing `$`
    pins the end. Segment search, not a regex: the pattern is third-party input."""
    anchored = pattern.endswith("$")
    first, *rest = (pattern[:-1] if anchored else pattern).split("*")
    if not path.startswith(first):
        return False
    if not rest:
        return not anchored or path == first
    pos = len(first)
    for part in rest[:-1]:
        at = path.find(part, pos)
        if at < 0:
            return False
        pos = at + len(part)
    if anchored:
        return path.endswith(rest[-1]) and len(path) - len(rest[-1]) >= pos
    return path.find(rest[-1], pos) >= 0


class Robots9309(RobotFileParser):
    """RobotFileParser with RFC 9309 matching. The standard library applies the first line
    that matches, so `Disallow: /` followed by `Allow: /careers` forbade the whole site.
    The longest matching rule wins; Allow wins a tie. Crawl-delay stays the library's."""

    def parse(self, lines):
        lines = list(lines)
        super().parse(lines)
        self._groups: list[tuple[set, list]] = []
        agents, rules, in_rules = set(), [], False
        for line in lines:
            key, sep, value = line.split("#", 1)[0].partition(":")
            key, value = key.strip().lower(), value.strip()
            if not sep:
                continue
            if key == "user-agent":
                if in_rules:
                    self._groups.append((agents, rules))
                    agents, rules, in_rules = set(), [], False
                agents.add(value.lower())
            elif key in ("allow", "disallow") and agents:
                in_rules = True
                if value:
                    rules.append((unquote(value), key == "allow"))
        if agents:
            self._groups.append((agents, rules))

    def can_fetch(self, useragent, url):
        p = urlsplit(url)
        path = unquote((p.path or "/") + (f"?{p.query}" if p.query else ""))
        token = useragent.split("/")[0].lower()
        mine = [r for a, r in self._groups if token in a] or [r for a, r in self._groups if "*" in a]
        hits = [(len(pat), allow) for rules in mine for pat, allow in rules
                if _pattern_matches(pat, path)]
        return max(hits)[1] if hits else True


def _origin(url: str) -> tuple[str, str, str]:
    p = urlsplit(url)
    return p.scheme, p.netloc.lower(), p.path or "/"


def _parser_for(scheme: str, netloc: str) -> RobotFileParser | None:
    """Parsed robots.txt for the origin, or None when there is none or it can't be read.

    ponytail: 4xx, 5xx and network errors all mean "no rules" (RFC 9309 says 5xx should
    mean disallow-all; we fail open so one flaky robots fetch does not blank a vendor).
    """
    key = f"{scheme}://{netloc}"
    now = time.monotonic()
    with _lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < ROBOTS_TTL:
            return hit[1]
    rp: RobotFileParser | None = None
    try:
        req = urllib.request.Request(f"{key}/robots.txt", headers={"User-Agent": BOT_UA})
        with urllib.request.urlopen(req, timeout=_TIMEOUT) as r:
            body = r.read(512_000).decode("utf-8", "replace")
        rp = Robots9309()
        rp.parse(body.splitlines())
    except Exception as e:  # 404 is the common case; anything else is logged once per TTL
        code = getattr(e, "code", None)
        if code is None or code >= 500:
            log.info("robots.txt unavailable for %s (%s); treating as no rules", netloc, e)
    with _lock:
        _cache[key] = (now, rp)
    return rp


def is_allowed(url: str) -> bool:
    scheme, netloc, path = _origin(url)
    if scheme not in ("http", "https") or not netloc or path == "/robots.txt":
        return True
    host = netloc.split(":")[0]
    if host in ROBOTS_ALLOWLIST:
        return True
    rp = _parser_for(scheme, netloc)
    return True if rp is None else rp.can_fetch(BOT_NAME, url)


def crawl_delay(url: str) -> float:
    scheme, netloc, _ = _origin(url)
    if scheme not in ("http", "https") or not netloc:
        return 0.0
    rp = _parser_for(scheme, netloc)
    d = rp.crawl_delay(BOT_NAME) if rp else None
    return min(float(d), MAX_CRAWL_DELAY) if d else 0.0


_warned_hosts: set = set()


def _note_disallowed(url: str) -> None:
    """One info line per host per process, then debug: a skip is the rule working, not a fault. A board whose
    robots.txt shuts us out (LinkedIn, Y Combinator, Microsoft apply links) used to be the
    largest steady source of warnings after rate limits, and buried the ones that matter."""
    host = _origin(url)[1]
    if host in _warned_hosts:
        log.debug("robots.txt disallows %s; skipped", url)
        return
    _warned_hosts.add(host)
    log.info("robots.txt disallows %s; skipped (further skips on %s are logged at debug)", url, host)


def check_sync(url: str) -> None:
    """Blocking check for urllib callers. Raises RobotsDisallowed; sleeps for Crawl-delay."""
    if not is_allowed(url):
        _note_disallowed(url)
        raise RobotsDisallowed(f"robots.txt disallows {url}")
    wait = _reserve(url)
    if wait:
        time.sleep(wait)


def _reserve(url: str) -> float:
    """Seconds to wait before hitting this host so requests are >= Crawl-delay apart."""
    delay = crawl_delay(url)
    if not delay:
        return 0.0
    host = _origin(url)[1]
    now = time.monotonic()
    with _lock:
        slot = max(now, _next_slot.get(host, 0.0))
        _next_slot[host] = slot + delay
    return slot - now


async def check(url: str) -> None:
    # robots fetch is blocking urllib; run it off the loop (cache hits return immediately)
    if not await asyncio.to_thread(is_allowed, url):
        _note_disallowed(url)
        raise RobotsDisallowed(f"robots.txt disallows {url}")
    wait = await asyncio.to_thread(_reserve, url)
    if wait:
        await asyncio.sleep(wait)


async def request_hook(request: httpx.Request) -> None:
    """httpx `event_hooks={"request": [request_hook]}`."""
    await check(str(request.url))


async def goto(page, url: str, **kw):
    """`page.goto` behind the robots check."""
    await check(url)
    return await page.goto(url, **kw)


class PoliteTransport(httpx.AsyncHTTPTransport):
    """AsyncHTTPTransport that caps concurrent requests per host at HOST_CONCURRENCY.

    ponytail: the slot is held until response headers arrive, not until the body is read,
    so a slow body can briefly exceed the cap. Fine for JSON APIs; wrap the stream if not.
    """

    async def handle_async_request(self, request):
        host = request.url.host
        sem = _host_sems.setdefault(host, asyncio.Semaphore(HOST_CONCURRENCY))
        async with sem:
            return await super().handle_async_request(request)

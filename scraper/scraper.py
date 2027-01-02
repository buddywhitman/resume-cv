"""
job_scraper/scraper.py

Pulkit's job alert system. Runs every morning via cron/systemd.
Scrapes all target careers pages, regex-filters for eligible roles,
deduplicates against Postgres, saves new matches for morning review.

NO LLMs. Pure Playwright + regex + JSON APIs.

Setup:
    pip install playwright psycopg2-binary httpx python-dotenv
    playwright install chromium
    createdb job_alerts
    psql job_alerts < schema.sql

Run:
    python scraper.py              # full scrape
    python scraper.py --dry-run    # print matches, don't save
    python scraper.py --target nvidia  # single target
"""

from crawl_policy import BOT_UA
import asyncio
import base64
import hashlib
import functools
import html
import itertools
import json
import logging
import logging.handlers
import os
import random
import re
import sys
import contextvars
import time
import urllib.parse
import uuid
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timezone, date
from pathlib import Path
from typing import Optional

import httpx
import psycopg2
import psycopg2.extras
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from playwright.async_api import async_playwright, Page, Browser
from target_resolver import sync_targets
from hierarchical_tagger import tag_job_hierarchical, reconcile_domain, with_workplace
import place_resolver
from sector_adapters import classify_market_location_scope, is_location_placeholder, location_scopes
try:
    from skill_syncer import note_description, watch_custom_skills
except Exception:  # rapidfuzz missing, scorer import broken - never fail a scrape over it
    def note_description(_text, _title="", _company=""): pass
    def watch_custom_skills(_conn): return []
import taxonomy
import inference
import shift_tags
from evidence import VERSION as EVIDENCE_VERSION, reconcile as evidence_reconcile
from evidence import variants as evidence_variants
from evidence import boilerplate as evidence_boilerplate
from evidence import confidence as evidence_confidence
from evidence import epistemic as evidence_epistemic
from evidence.reconcile import boilerplate_pass as evidence_boilerplate_pass
import description_store
import compensation
import telemetry
import analytics

from playwright_stealth import Stealth
import crawl_policy
import custom_site as custom_site_reader
import niche_ats

# Same ordering rule as dashboard.py, and it was wrong here in the same two ways:
# logging must be configured before anything logs, and .env must be loaded before
# anything reads a credential out of the environment. init_sentry did both backwards.
load_dotenv()
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(),
        # Bounded: the cron's stdout already lands in ~/ops/logs (rotated by
        # housekeeping.sh), and this file inside the container grew without limit.
        logging.handlers.RotatingFileHandler("scraper.log", maxBytes=20 * 1024 * 1024,
                                             backupCount=2, encoding="utf-8"),
    ],
)
# Every scrape run ships its logs to Axiom when AXIOM_TOKEN is set. Installed after basicConfig,
# which is a no-op once the root logger has handlers.
import axiom_sink  # noqa: E402
axiom_sink.install()
log = logging.getLogger("job_scraper")

# A scrape runs unattended on a cron for hours. Every per-target failure is caught and
# logged so one broken source cannot stop the other ~4,900 - which also means a whole
# class of real failure has never been visible anywhere but scraper.log.
# Dry runs are probes (CI, local checks); they must not report to Sentry.
if "--dry-run" not in sys.argv:
    telemetry.init_sentry("scraper")
analytics.init("scraper")


# ---------------------------------------------------------------------------
# CONFIG
# ---------------------------------------------------------------------------

TARGETS_FILE = Path(__file__).parent / "targets.json"
DB_DSN = os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts")
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "")
REDDIT_CLIENT_ID = os.getenv("REDDIT_CLIENT_ID", "")
REDDIT_CLIENT_SECRET = os.getenv("REDDIT_CLIENT_SECRET", "")
# USAJOBS requires both a per-app Authorization-Key and a User-Agent identifying the
# caller (their own convention is the registered contact email) -- neither is safe to
# hardcode, same as every other credential in this file.
USAJOBS_API_KEY = os.getenv("USAJOBS_API_KEY", "")
USAJOBS_USER_AGENT = os.getenv("USAJOBS_USER_AGENT", "")
REQUEST_TIMEOUT = 20  # seconds

# How many roles to pull from a single target before moving on. Only relevant to the
# paginating API scrapers, and only really binding in "all" mode - a large Workday tenant
# can list tens of thousands of roles, and one target must not be able to monopolise a
# scrape run (or the 45s per-target timeout) at the expense of the other ~4,900.
# The platform's goal is every live role, not a sample of each employer, so this bound
# exists only to stop one enormous tenant monopolising a run - not to shape the index.
# At 1200 it was doing the latter: ~20 of the largest employers sat exactly at the cap,
# and CVS Health alone lists 18,605 roles, so the feed showed 6% of them. Raised to 5000
# with the per-target timeout raised alongside it, because a cap the scraper cannot reach
# inside its deadline is the timeout bug in a different costume.
MAX_JOBS_PER_TARGET = int(os.getenv("MAX_JOBS_PER_TARGET", "5000"))

# Hard per-target wall clock. Was a literal 45s, which was fine when the API scrapers only
# asked for a handful of early-career keywords and got one short page back. Under "all"
# mode they paginate properly, and a paginating source cannot finish a deep fetch in 45s
# - the entire Workday integration started timing out with zero rows. Raised, and made
# configurable so a slow run can be tuned without a code change. It still bounds one
# target's share of a run: with ~4,960 targets this is the difference between a scrape
# that finishes and one that doesn't.
TARGET_TIMEOUT_SECONDS = float(os.getenv("TARGET_TIMEOUT_SECONDS", "300"))
# How many targets to scrape at once. Sequential scraping took ~7h for a full pass against
# an 8-hour cron, so runs routinely failed to finish and `last_seen_at` never advanced for
# whatever they didn't reach. Different targets are different hosts, so this is not a
# politeness problem; the cap exists to bound sockets and concurrent Chromium pages.
SCRAPE_CONCURRENCY = int(os.getenv("SCRAPE_CONCURRENCY", "12"))
# How many targets may be driving a Chromium page at once, counted separately from
# SCRAPE_CONCURRENCY. A browser target costs orders of magnitude more CPU than an API
# call, and letting twelve of them run together starves the event loop so badly that
# *unrelated* API targets miss the per-target deadline: Spotify's Lever board takes 3.2s
# on its own and was timing out at 90s inside a full run, a 28x slowdown caused entirely
# by contention. Bounding the browsers keeps the cheap targets cheap.
PLAYWRIGHT_CONCURRENCY = int(os.getenv("PLAYWRIGHT_CONCURRENCY", "4"))

# Fetching the job description for sources whose list endpoint doesn't include one.
# The description is where nearly every eligibility signal is actually stated - visa
# sponsorship, clearance, degree, real years of experience, skills - so a source without
# one can only ever be tagged from its title. That was 57% of the index, Workday alone
# being 43%, and it capped how many of a seeker's filters could mean anything.
#
# Bounded on purpose. This is one extra request per *new* posting, never per posting per
# run: anything already in Postgres keeps the tags it was ingested with, so after the
# first pass the ongoing cost is only genuinely new listings.
FETCH_DESCRIPTIONS = os.getenv("FETCH_DESCRIPTIONS", "true").lower() not in ("0", "false", "no")
MAX_DESCRIPTION_FETCHES_PER_TARGET = int(os.getenv("MAX_DESCRIPTION_FETCHES_PER_TARGET", "400"))
# scrape_methods whose targets were acquired in bulk from one vendor, where the per-target
# description cap is meaningless because the *number of targets* is the large number. Their
# descriptions come from `backfill_descriptions.py` out of band. See backfill_descriptions().
BULK_VENDOR_METHODS = {"jazzhr_api", "hiringthing_html"}
BULK_REMOTE_READS = 10
# Retiring a listing because a successful scrape stopped returning it. ON by default,
# validated on production - but the flag stays as a kill switch, because this is the one
# mechanism here that removes rows from the feed.
STALE_PURGE_ENABLED = os.getenv("ENABLE_STALE_PURGE", "true").lower() in ("1", "true", "yes")
DESCRIPTION_FETCH_CONCURRENCY = int(os.getenv("DESCRIPTION_FETCH_CONCURRENCY", "6"))
DESCRIPTION_FETCH_TIMEOUT = float(os.getenv("DESCRIPTION_FETCH_TIMEOUT", "12"))
# Courtesy delay between pages of a paginated ATS API.
WORKDAY_PAGE_DELAY = float(os.getenv("WORKDAY_PAGE_DELAY", "0.4"))
# JazzHR is the first vendor where one ATS backs thousands of separate targets (its own
# published directory lists 7,600 tenants), so politeness has to be enforced per *vendor*
# across targets rather than per target. See JazzHRScraper._vendor_gate.
#
# It defaults to SCRAPE_CONCURRENCY rather than something smaller, and that is deliberate:
# the per-target task acquires the GLOBAL semaphore first and the vendor gate second, so a
# gate narrower than the global limit does not slow the vendor down - it parks the
# difference *holding global slots*, starving every other target behind it. With ~70% of
# the catalogue on this one vendor that would throttle the entire run to gate width. The
# real rate limiter here is JAZZHR_DELAY (held across the gate), which puts the sustained
# vendor rate at roughly SCRAPE_CONCURRENCY / (request + delay) ≈ 9 req/s. The gate stays
# as the ceiling that bites if someone raises SCRAPE_CONCURRENCY sharply.
JAZZHR_CONCURRENCY = int(os.getenv("JAZZHR_CONCURRENCY", str(SCRAPE_CONCURRENCY)))
JAZZHR_DELAY = float(os.getenv("JAZZHR_DELAY", "0.3"))
# HiringThing is the same shape and needs the same treatment: thousands of small tenants,
# one origin behind hundreds of reseller hostnames. See HiringThingScraper.
HIRINGTHING_CONCURRENCY = int(os.getenv("HIRINGTHING_CONCURRENCY", str(SCRAPE_CONCURRENCY)))
HIRINGTHING_DELAY = float(os.getenv("HIRINGTHING_DELAY", "0.3"))
# One shared browser User-Agent instead of the same literal repeated at a dozen call
# sites. Several vendors here fingerprint the client rather than the headers (Darwinbox's
# WAF, Dodo's Cloudflare rule), so this is a real dependency, not cosmetics.
BROWSER_UA = BOT_UA
# Taleo and BrassRing are single-tenant-per-target, so unlike JazzHR these throttle
# within one employer's board rather than across a vendor.
TALEO_DELAY = float(os.getenv("TALEO_DELAY", "0.25"))
BRASSRING_DELAY = float(os.getenv("BRASSRING_DELAY", "0.25"))
# BrassRing's lastupdated is MM/DD/YYYY (US product, verified on Home Depot);
# Taleo tenants emit either a textual month or the same US numeric order.
BRASSRING_DAYFIRST = os.getenv("BRASSRING_DAYFIRST", "false").lower() in ("1","true","yes")
# How many pages of one Workday tenant to fetch at once. Workday caps a page at 20 rows,
# so a 1,200-role tenant is 60 requests - sequentially that exceeds the per-target budget
# on its own. Pages are independent offsets, so they parallelise; the bound stops a single
# large tenant opening sixty sockets at once.
WORKDAY_PAGE_CONCURRENCY = int(os.getenv("WORKDAY_PAGE_CONCURRENCY", "8"))
# Across all tenants in one process. Every tenant is its own host but one vendor behind one
# IP: six targets x 8 pages drew 429s that left ~190 boards partly read.
# 2026-12-09: 12 still drew 429 on 195 boards (a single request from the same IP got 429 while
# a laptop on another IP got 200 for the same tenants), so the whole vendor is throttled per
# IP. Fewer in flight and a longer shared pause after a 429 trade run time for complete reads.
WORKDAY_GLOBAL_CONCURRENCY = int(os.getenv("WORKDAY_GLOBAL_CONCURRENCY", "4"))
_workday_gates: dict = {}


def workday_gate() -> asyncio.Semaphore:
    return _workday_gates.setdefault(asyncio.get_running_loop(),
                                     asyncio.Semaphore(WORKDAY_GLOBAL_CONCURRENCY))


class AdaptivePacer:
    """Adaptive (AIMD) spacing between request STARTS to one throttled vendor.

    Vendors such as Workday, Workable and Oracle throttle per IP, so the sustainable rate is
    whatever the IP tolerates right now, not a constant. Each 429 widens the gap by half and
    each success narrows it by 2%, so the rate settles just under the limit instead of
    swinging between a burst and a long pause. One instance per vendor, shared by every
    tenant on it."""

    def __init__(self, floor: float, start: float = 0.5, ceiling: float = 8.0, cool_max: float = 15.0):
        self.floor, self.ceiling, self.cool_max = floor, ceiling, cool_max
        self.interval, self.next_at, self.cool_until = max(start, floor), 0.0, 0.0

    def cool_down(self, seconds: float) -> None:
        self.cool_until = max(self.cool_until, time.monotonic() + min(seconds, self.cool_max))

    # A caller with a deadline takes a slot at most this many gaps ahead and otherwise waits outside.
    AHEAD = 4

    async def wait(self, deadline: Optional[float] = None, first: bool = False) -> bool:
        """Wait for a slot. With a `deadline` (time.monotonic()), False as soon as no slot can come
        before it, and nothing is reserved: the line for a slowed-down vendor can be longer than the
        caller has left. `first` goes ahead of callers still waiting outside the line."""
        left = self.cool_until - time.monotonic()
        if left > 0:
            await asyncio.sleep(left)
        while True:
            # Reserve the next slot synchronously (no await between read and write) so
            # concurrent callers queue one `interval` apart.
            now = time.monotonic()
            slot = max(now, self.next_at)
            if deadline is not None:
                if slot >= deadline:
                    return False
                early = slot - now - self.AHEAD * self.interval
                if early > 0 and not first:
                    await asyncio.sleep(min(early + 0.01, deadline - now))
                    continue
            self.next_at = slot + self.interval
            if slot > now:
                await asyncio.sleep(slot - now)
            return True

    def feedback(self, throttled: bool) -> None:
        self.interval = (min(self.interval * 1.5, self.ceiling) if throttled
                         else max(self.interval * 0.98, self.floor))


def retry_wait(headers, base: float, cap: float) -> float:
    """Seconds to wait after a 429/403: the server's Retry-After (seconds or a date) when it is longer
    than `base`, plus up to a quarter at random so boards refused together do not all return together."""
    wait = max(base, custom_site_reader.retry_after_seconds(headers.get("Retry-After")))
    return min(wait * (1 + random.random() / 4), cap)


async def paced_send(pacer: AdaptivePacer, send, retries: int = 3):
    """`send()` -> httpx.Response, spaced by `pacer`; a 429 is retried with Retry-After (or
    2/6/14s growing waits, capped at 20s) and returned as-is once the retries are spent."""
    for attempt in range(retries + 1):
        await pacer.wait()
        r = await send()
        pacer.feedback(r.status_code == 429)
        if r.status_code != 429 or attempt == retries:
            return r
        await asyncio.sleep(retry_wait(r.headers, 2.0 * (2 ** attempt) + 2.0 * attempt, 20.0))


WORKDAY_MIN_INTERVAL = float(os.getenv("WORKDAY_MIN_INTERVAL", "0.25"))
WORKDAY_BUDGET_SPENT = "workday time budget spent"
# How long a 429 from any tenant pauses the others.
WORKDAY_SHARED_COOLDOWN_MAX = 15.0
WORKDAY_PACER = AdaptivePacer(WORKDAY_MIN_INTERVAL, cool_max=WORKDAY_SHARED_COOLDOWN_MAX)
WORKABLE_PACER = AdaptivePacer(float(os.getenv("WORKABLE_MIN_INTERVAL", "0.5")), start=1.0)
ORACLE_PACER = AdaptivePacer(float(os.getenv("ORACLE_MIN_INTERVAL", "0.5")), start=1.0)


def workday_cool_down(seconds: float) -> None:
    WORKDAY_PACER.cool_down(seconds)


async def workday_pace(deadline: Optional[float] = None, first: bool = False) -> bool:
    return await WORKDAY_PACER.wait(deadline, first)


def workday_feedback(throttled: bool) -> None:
    WORKDAY_PACER.feedback(throttled)


# Where warning lines go for the target currently being scraped. A ContextVar rather
# than an attribute because targets are scraped concurrently: asyncio gives each task its
# own copy of the context, so every target collects only its own warnings. Attributing a
# neighbour's failure to the wrong target would be worse than not tracking it at all -
# `target_health` is meant to say which source is broken.
def _sink_var(logger: logging.Logger) -> contextvars.ContextVar:
    """The sink ContextVar, stored on the logger rather than at module scope.

    scraper.py gets exec'd more than once in the same process (retag_jobs.py loads it by
    path, as do the tests), and each exec would otherwise create its own ContextVar *and*
    attach its own handler to the same shared logger - so a single warning landed in every
    instance's sink and got counted repeatedly. Hanging the var off the logger object means
    every instance routes through one mechanism.
    """
    var = getattr(logger, "_scrape_warning_sink_var", None)
    if var is None:
        var = contextvars.ContextVar("scrape_warning_sink", default=None)
        logger._scrape_warning_sink_var = var
    return var


class _WarningRouter(logging.Handler):
    """Attached to the scraper logger once; routes each record to the current task's sink."""

    def emit(self, record: logging.LogRecord) -> None:
        sink = _sink_var(record_logger := logging.getLogger(record.name)).get()
        if sink is None and record_logger is not logging.getLogger("job_scraper"):
            sink = _sink_var(logging.getLogger("job_scraper")).get()
        if sink is None:
            return
        try:
            sink.append(record.getMessage())
        except Exception:
            pass


class ScrapeWarningCapture:
    """Records WARNING/ERROR lines emitted while one target is being scraped.

    Most scrapers here catch their own HTTP/parse failures, log a warning and return an
    empty list, so from the caller's point of view a hard failure and a genuinely-empty
    careers page are indistinguishable - both are `[]`. That's what made
    `target_health.status` report broken sources as "empty", and what stopped the
    Playwright fallback firing for scrapers that don't use the `None` convention. Rather
    than thread an error channel through ~25 independent scraper classes (and rely on
    every future one remembering to use it), watch what they already log.
    """

    def __init__(self, logger: logging.Logger):
        self._logger = logger
        self._var = _sink_var(logger)
        self.messages: list[str] = []
        self._token = None
        # Idempotent by handler class *name*, not identity: a second exec of this module
        # defines a different _WarningRouter class object for the same logger.
        if not any(type(h).__name__ == "_WarningRouter" for h in logger.handlers):
            logger.addHandler(_WarningRouter(level=logging.WARNING))

    def __enter__(self) -> "ScrapeWarningCapture":
        self.messages = []
        self._token = self._var.set(self.messages)
        return self

    def __exit__(self, *exc) -> None:
        if self._token is not None:
            self._var.reset(self._token)
            self._token = None

    @property
    def first(self) -> str:
        return self.messages[0] if self.messages else ""


WORKDAY_429_RETRIES = 3


# Longest a reachable board may go unread. The 2026-12-06 audit found 79% of targets (JazzHR
# and HiringThing boards) read every 49h at the median and only 14-22% inside any 24h window,
# because quiet_interval_hours() said 48h and backoff_hours() said weekly for a board with no
# openings right now. A board with no openings is a live board that can post tomorrow.
MAX_READ_INTERVAL_HOURS = float(os.getenv("MAX_READ_INTERVAL_HOURS", "24"))
# A run stops starting new targets after this many hours so it frees the lock before the
# next 8-hourly slot. 0 disables.
RUN_DEADLINE_HOURS = float(os.getenv("RUN_DEADLINE_HOURS", "7.5"))


def backoff_hours(consecutive_failures: int, status: Optional[str] = None) -> float:
    """How long to leave a repeatedly-failing target alone before trying it again.

    `target_health` recorded failures but nothing ever acted on them, so a target that had
    been broken for a month was retried every 8 hours forever - spending the scrape budget
    on sources that cannot work while healthy targets wait behind them.

    This is a backoff, never a disable: even the worst offender is retried roughly daily,
    so a source that comes back (an ATS outage ending, a careers page returning, a domain
    being registered) heals itself with no intervention. `record_target_health` resets the
    counter to 0 on any success, so recovery is immediate and permanent.
    """
    if consecutive_failures < 3:
        return 0.0        # transient - keep trying every run
    if status in ("empty", "timeout"):
        # Reached the board, it answered, it just has no openings: not a dead source, and
        # not something to leave alone for a week (a new posting would sit unread).
        # A timeout is our own limit, not the board's answer: in December 133 live Workday boards
        # ran out of time 12 times over and then sat unread for a week after the cause was fixed.
        return MAX_READ_INTERVAL_HOURS
    if consecutive_failures < 6:
        return 16.0       # skip roughly every other run
    if consecutive_failures < 12:
        return 48.0
    return 168.0          # weekly, for the long-term dead


# Below this, a target that once produced meaningfully more is treated as degraded, not
# ok. 40% catches a vendor migration mid-cutover (Microsoft's Eightfold move dropped
# ~2,050 real roles to a single stray URL - a 99.9% drop, but a target going from 800 to
# 300 because a source paginates differently now is the same class of problem) while
# not flagging the ordinary week-to-week noise of a hiring freeze or a slow news week.
DEGRADED_JOB_COUNT_RATIO = 0.40
# A target is degraded on host drift only past this floor. A target with 3 historical
# jobs changing host isn't a vendor migration worth flagging - it's too little history
# to tell a migration from one job posted on a partner's board.
DEGRADED_HOST_DRIFT_MIN_JOBS = 10
# The same floor for a count collapse. A board that peaked at 3-9 roles going to 1 is the
# ordinary rhythm of a small employer's hiring, not a source that stopped meaning what it
# used to: on 2026-10-15 that alone was ~1,200 of 2,236 `degraded` rows, which buried the
# 85 real collapses.
# Raised 10 -> 50 on 2026-11-11: 229 rows were degraded, ~150 of them JazzHR/HiringThing boards
# whose peak (never decays) was 15-40 roles and whose live count fell with the hiring cycle.
# A vendor migration or broken pagination shows on boards big enough to have history.
DEGRADED_COUNT_MIN_HISTORY = 50


_SECOND_LEVEL = {"co", "com", "org", "net", "gov", "ac", "edu"}


def _registrable(host: str) -> str:
    """eTLD+1 by a deliberately small rule (no public-suffix list): the last two labels,
    or three under a two-letter country code with a generic second level (acme.co.uk)."""
    parts = [p for p in (host or "").lower().split(".") if p]
    if len(parts) >= 3 and len(parts[-1]) == 2 and parts[-2] in _SECOND_LEVEL:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


SETTLED_MIN_JOBS = 10


def classify_health_status(target_status: str, jobs_found: int, jobs_kept: int,
                           jobs_found_max: int, apply_host: str, prev_apply_host: str
                           ) -> tuple[str, str]:
    """Turn a scrape's raw outcome into a status that reflects whether the source still
    means what it used to, not just whether the scraper avoided throwing.

    `status = ok` used to be "the scraper returned without an exception" - which is
    exactly what a target still does after it starts feeding through a redirector, or
    starts returning a landing page it thinks is a job list. Two independent drift
    signals catch that: a job-count collapse relative to history, and the apply-link
    host changing out from under a target that was already established.

    Pure and side-effect-free so it's directly testable; `record_target_health` is the
    only caller and supplies the DB-backed history.
    """
    if target_status != "ok":
        return target_status, ""

    if (jobs_found_max >= DEGRADED_HOST_DRIFT_MIN_JOBS and apply_host and prev_apply_host
            and _registrable(apply_host) != _registrable(prev_apply_host)):
        return "degraded", f"apply host changed from {prev_apply_host} to {apply_host}"

    if (jobs_found_max >= DEGRADED_COUNT_MIN_HISTORY
            and jobs_kept < jobs_found_max * DEGRADED_JOB_COUNT_RATIO):
        return "degraded", (f"jobs_kept {jobs_kept} is under {int(DEGRADED_JOB_COUNT_RATIO*100)}% "
                            f"of historical max {jobs_found_max}")

    return "ok", ""


# Failures that are a fact about the employer's server, not about our code.
#
# Chromium's net:: codes, TLS handshake rejections and DNS misses all mean the same
# thing: we could not reach them. There is no stack worth reading - the traceback ends
# in Playwright every time - and `target_health` plus classify_health_status already
# record which target failed and decide when a run of failures matters. Reporting them
# filed one Sentry issue per broken careers page (ERR_CONNECTION_RESET at bhpgroup,
# ERR_SSL_UNRECOGNIZED_NAME_ALERT at norsk-hydro, ERR_CERT_COMMON_NAME_INVALID at
# sona-blw - one event each, none actionable), which buries the failures that are ours.
_REMOTE_UNREACHABLE_RE = re.compile(
    r"net::ERR_|ERR_SSL_|SSL: |CERTIFICATE_VERIFY_FAILED|certificate verify failed"
    r"|Name or service not known|Temporary failure in name resolution"
    r"|\[Errno -?[23]\]|Connection reset by peer|Connection refused|getaddrinfo",
    re.I)


_local_dns_probe = {"at": 0.0, "ok": True}


def local_dns_down() -> bool:
    """True when this machine cannot resolve a name that always exists: a failed lookup of an
    employer's host then says nothing about the employer. 1,770 targets were marked `error`
    in 24 minutes (2026-12-05) while the edge node's resolver was down. Cached for 30s."""
    import socket
    import time as _t
    if _t.monotonic() - _local_dns_probe["at"] < 30:
        return not _local_dns_probe["ok"]
    try:
        socket.gethostbyname("cloudflare.com")
        ok = True
    except socket.gaierror:
        ok = False
    except Exception:
        ok = True
    _local_dns_probe.update(at=_t.monotonic(), ok=ok)
    return not ok


def is_remote_unreachable(err: BaseException) -> bool:
    """Whether this failure is the target's server being unreachable or misconfigured.

    Deliberately matched on the message rather than the exception type: Playwright wraps
    every one of these in its own generic Error, so the type says nothing. Anything not
    matched here is still reported - a parser crash or an ATS changing its schema is
    exactly the class this must not swallow.
    """
    return bool(_REMOTE_UNREACHABLE_RE.search(str(err)))


_HTML_TAG_RE = re.compile(r"<(script|style)[^>]*>.*?</\1>|<[^>]+>", re.S | re.I)
_WS_RE = re.compile(r"[ \t\r\f\v]*\n\s*|\s{2,}")


def html_to_text(raw: str) -> str:
    """Strip markup so the tagger sees words rather than tags.

    Deliberately not a parser dependency: job descriptions are the only HTML this touches
    and the tagger just needs the text content. Script/style bodies are removed whole,
    because their contents are not prose and can contain anything.
    """
    if not raw:
        return ""
    text = _HTML_TAG_RE.sub(" ", raw)
    text = html.unescape(text)
    return _WS_RE.sub(" ", text).strip()


def workday_detail_url(job_url: str, scrape_url: str) -> str:
    """Workday's CXS JSON for one posting.

    The public job link is `https://<host>/en-US/<site>/job/<path>` and carries no tenant,
    so the CXS base has to come from the target's own configured endpoint
    (`https://<host>/wday/cxs/<tenant>/<site>/jobs`). Appending the job path to that base
    returns `jobPostingInfo.jobDescription` - one request, no HTML parsing, for the single
    largest source in the index.
    """
    m = re.match(r"(https://[^/]+/wday/cxs/[^/]+/[^/]+)/jobs/?$", scrape_url or "")
    if not m:
        return ""
    jm = re.search(r"(/job/.+)$", job_url or "")
    return f"{m.group(1)}{jm.group(1)}" if jm else ""


_LD_JSON_RE = re.compile(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", re.S | re.I)


def page_remote_places(page: str) -> list:
    """The countries a remote posting's own page says may apply (custom_site.remote_places)."""
    for block in _LD_JSON_RE.findall(page) if "applicantLocationRequirements" in page else ():
        try:
            node = json.loads(block, strict=False)
        except ValueError:
            continue
        for jp in node if isinstance(node, list) else [node]:
            if isinstance(jp, dict) and jp.get("@type") == "JobPosting":
                return custom_site_reader.remote_places(jp)
    return []


async def fetch_posting(client: httpx.AsyncClient, job: "JobPosting",
                        target: dict = None) -> tuple[str, list]:
    """Best-effort (description, locations) for one posting. Never raises.

    `locations` is every place the posting lists, when the source says (Workday's detail
    JSON: the primary location plus `additionalLocations`). Its list page only says
    "5 Locations", which is how 29,354 rows came to name no place at all."""
    url = job.url or ""
    if not url.startswith("http"):
        return "", []

    def _status(code, resp=None):
        # The HTTP status (0: no response) and the server's Retry-After, for callers that
        # retry throttling (on the server's own schedule) but not a 404.
        try:
            job.fetch_status = code
            job.retry_after = (resp.headers.get("Retry-After") if resp is not None else None)
        except Exception:
            pass
    try:
        wd = workday_detail_url(url, (target or {}).get("scrape_url", ""))
        if wd:
            r = await client.get(wd, timeout=DESCRIPTION_FETCH_TIMEOUT,
                                 headers={"Accept": "application/json"})
            _status(r.status_code, r)
            if r.status_code == 200:
                info = (r.json() or {}).get("jobPostingInfo") or {}
                places = [info.get("location")] + list(info.get("additionalLocations") or [])
                places = [str(p).strip() for p in places if p and str(p).strip()]
                return html_to_text(info.get("jobDescription") or ""), list(dict.fromkeys(places))
            return "", []
        # Generic: the posting's own page. Most ATS job pages are server-rendered, so the
        # requirements text is in the HTML without needing a browser.
        r = await client.get(url, timeout=DESCRIPTION_FETCH_TIMEOUT)
        _status(r.status_code, r)
        if r.status_code == 200 and "html" in r.headers.get("content-type", "").lower():
            return html_to_text(r.text)[:60000], page_remote_places(r.text)
    except Exception:
        _status(0)
        return "", []
    return "", []


def join_places(places: list, remote: bool = False, limit: int = 500) -> str:
    """Every place a posting names as one text, "San Francisco; New York City", the board's main place first.

    The first place is the one the daily city counts use and the one a card shows, so its order matters.
    `location_scopes` reads the rest, which is how a role in San Francisco and Bengaluru reaches people in both.
    `remote` marks the main place, unless the board's own text says it already. Whole places only within `limit`."""
    names = list(dict.fromkeys(" ".join(str(p).split()) for p in places if p and str(p).strip()))
    if remote and not (names and "remote" in names[0].lower()):
        names = [f"{names[0]} (Remote)"] + names[1:] if names else ["Remote"]
    out = ""
    for n in names:
        if out and len(out) + 2 + len(n) > limit:
            break
        out = f"{out}; {n}" if out else n[:limit]
    return out


BARE_REMOTE_RE = re.compile(r"^\W*(?:100%\s*|fully\s+)?remote\W*$", re.I)


def apply_locations(job: "JobPosting", places: list) -> bool:
    """Replace a placeholder location ("5 Locations"), or a "Remote" that names no country, with the
    places the posting lists. A real location is never overwritten; nothing found leaves the row as it was."""
    if not places:
        return False
    where = job.location or ""
    if BARE_REMOTE_RE.match(where):
        if not all(p.startswith("Remote (") for p in places):
            return False
    elif not is_location_placeholder(where) or places[0].startswith("Remote ("):
        return False
    job.location = "; ".join(places)[:500]
    return True


async def fetch_description(client: httpx.AsyncClient, job: "JobPosting",
                            target: dict = None) -> str:
    """Best-effort description for one posting. Never raises."""
    return (await fetch_posting(client, job, target))[0]


async def backfill_descriptions(client: httpx.AsyncClient, jobs: list,
                                existing_fingerprints: set, target: dict) -> int:
    """Fetch descriptions for postings that arrived without one, and re-tag them.

    Only for rows that are *new* to us: a posting already in Postgres keeps the tags it
    was ingested with, so re-fetching it every eight hours would spend thousands of
    requests to learn nothing. That makes the steady-state cost proportional to genuinely
    new listings rather than to catalogue size.
    """
    if not FETCH_DESCRIPTIONS:
        return 0
    # Bulk-acquired vendors are excluded from the *ingest-time* fetch and handed to
    # `backfill_descriptions.py` instead. This is not a downgrade - it is the same
    # treatment Workday (43% of the index) already gets, and the reason is arithmetic:
    # `discover_ats_tenants.py` added 7,073 JazzHR boards holding ~110,000 postings, all
    # of them new to Postgres at once. The per-target cap (400) never binds at ~15 roles
    # per employer, so the first run would fire ~110k description requests at a single
    # vendor, up to DESCRIPTION_FETCH_CONCURRENCY x SCRAPE_CONCURRENCY = 72 at a time. That
    # is both abusive to the vendor and self-defeating: the wait would push targets past
    # TARGET_TIMEOUT_SECONDS and record healthy employers as timeouts. The standalone
    # script is resumable, chunked and rate-controllable, which is what a one-time
    # six-figure backfill actually needs - see CLAUDE.md.
    #
    # Except a new role that says only "Remote": the board does not say which country's residents may
    # apply, and the posting's page does. A few per board.
    bulk = target.get("scrape_method") in BULK_VENDOR_METHODS
    todo = [j for j in jobs
            if not (j.description or "").strip()
            and j.fingerprint not in existing_fingerprints
            and (not bulk or BARE_REMOTE_RE.match(j.location or ""))
            ][:BULK_REMOTE_READS if bulk else MAX_DESCRIPTION_FETCHES_PER_TARGET]
    if not todo:
        return 0

    gate = asyncio.Semaphore(1 if bulk else DESCRIPTION_FETCH_CONCURRENCY)
    filled = 0

    async def one(job):
        nonlocal filled
        async with gate:
            text, places = await fetch_posting(client, job, target)
        moved = apply_locations(job, places)
        if text and len(text) > 200:
            job.description = text
        if moved or (text and len(text) > 200):
            # Re-run the tagger now that there is something to read. enrich() is
            # idempotent and only ever adds signal here.
            try:
                job.enrich()
            except Exception:
                return
            filled += 1

    await asyncio.gather(*(one(j) for j in todo), return_exceptions=True)
    if filled:
        log.info(f"  + [{target.get('id')}] fetched {filled}/{len(todo)} job descriptions")
    return filled


def dominant_apply_host(jobs: list) -> str:
    """The registrable host apply links for this batch mostly point at - one strange
    outlier URL must not read as "the whole target migrated"."""
    from collections import Counter
    hosts = []
    for j in jobs:
        try:
            netloc = urllib.parse.urlparse(getattr(j, "url", "") or "").netloc.lower()
            if netloc.startswith("www."):
                netloc = netloc[4:]
            if netloc:
                hosts.append(netloc)
        except Exception:
            continue
    if not hosts:
        return ""
    return Counter(hosts).most_common(1)[0][0]


_dns_cache: dict[str, bool] = {}


async def host_resolves(target: dict) -> bool:
    """Whether the target's hostname resolves. Cached per run and executed off the event
    loop, since socket resolution is blocking.

    Returns True on anything other than a definitive "no such host" - a resolver timeout
    or a transient failure must not be read as "this employer does not exist". The cost of
    a false negative here is skipping a real company for a whole run; the cost of a false
    positive is one wasted timeout.
    """
    host = None
    for key in ("scrape_url", "careers_url"):
        url = target.get(key) or ""
        if "://" in url:
            host = url.split("/")[2].split(":")[0]
            break
    if not host:
        return True
    if host in _dns_cache:
        return _dns_cache[host]

    import socket

    def _check() -> bool:
        try:
            socket.setdefaulttimeout(5)
            socket.gethostbyname(host)
            return True
        except socket.gaierror as e:
            # Only a definitive "no such host" counts. A temporary resolver failure
            # (EAI_AGAIN) is not evidence the employer's domain is gone.
            return e.args[0] != socket.EAI_NONAME
        except Exception:
            return True

    ok = await asyncio.get_running_loop().run_in_executor(None, _check)
    _dns_cache[host] = ok
    return ok


def role_search_terms(default: str = "all") -> list[str]:
    """Search terms to send to a keyword-driven ATS API, per SCRAPE_ROLE_TYPE.

    The platform's goal is every live role, but every keyword-driven scraper here only
    ever asked upstream for early-career terms ("intern", "graduate", "sde 1", …). That
    is a hard ceiling on coverage, not a filter: a Senior SRE, a staff nurse or a finance
    director at a Workday/Google-hosted employer could never enter the index at all,
    because nothing ever requested them. There was also no setting that meant "all" -
    the widest option, "both", still only unioned intern + new-grad terms.

    "all" (now the default) sends a single empty query, which these APIs treat as
    "everything", and lets the ingest-side classifiers decide what a role is. The
    narrower modes are kept for cheap targeted re-scrapes.
    """
    mode = os.getenv("SCRAPE_ROLE_TYPE", default).lower()
    if mode == "all":
        return [""]
    terms: list[str] = []
    if mode in ("internship", "both"):
        terms.append("intern")
    if mode in ("new_grad", "both", "founding_engineer"):
        terms.extend(["graduate", "grad", "early career", "entry level"])
    return list(dict.fromkeys(terms)) or [""]
PLAYWRIGHT_TIMEOUT = 12_000  # ms


# ---------------------------------------------------------------------------
# REGEX FILTERS - tune these
# ---------------------------------------------------------------------------

# Role must match at least one of these for Internship (case-insensitive)
INTERN_INCLUDE = re.compile(
    r"\b("
    r"intern|internship|co-op|placement|trainee|apprentice"
    r")\b",
    re.IGNORECASE,
)

# Role must match at least one of these for New Grad (case-insensitive)
NEW_GRAD_INCLUDE = re.compile(
    r"\b("
    r"new\s*grad|newgrad|sde\s*1|sde-1|sde\s*i|sdei|swe\s*1|swe-1|swe\s*i|swei|"
    r"associate\s+(?:software\s+engineer|swe|sde|developer|engineer|programmer|analyst)|"
    r"graduate|early\s+career|university\s+graduate|entry\s*level|junior|entry-level|"
    r"university\s+relation|campus\s+recruit|new\s+analyst|new\s+associate|"
    r"graduate\s+analyst|graduate\s+associate|campus\s+analyst|campus\s+associate|"
    r"entry\s*level\s+analyst|entry\s*level\s+associate|university\s+analyst|university\s+associate|"
    r"analyst\s+program|associate\s+program|analyst\s+development|associate\s+development|"
    r"202[5-9]\s+analyst|202[5-9]\s+associate"
    r")\b",
    re.IGNORECASE,
)

# Combined role inclusion check
FOUNDING_INCLUDE = re.compile(
    r"\b("
    r"founding"
    r")\b",
    re.IGNORECASE,
)

ROLE_INCLUDE = re.compile(
    rf"{INTERN_INCLUDE.pattern}|{NEW_GRAD_INCLUDE.pattern}|{FOUNDING_INCLUDE.pattern}",
    re.IGNORECASE,
)

# Role must contain at least one of these professional role nouns to prevent generic portal/landing page matches
ROLE_NOUN_REQUIRED = re.compile(
    r"\b("
    r"engineer|developer|programmer|swe|sde|intern|co-op|placement|trainee|apprentice|"
    r"analyst|associate|scientist|trader|researcher|quant|specialist|fellow|consultant|architect|"
    r"graduate|grad"
    r")\b",
    re.IGNORECASE,
)


# Skip if title matches these (saves you time)
ROLE_EXCLUDE = re.compile(
    r"\b("
    r"senior|staff|principal|lead|director|manager|"
    r"vp|vice\s+president|head\s+of|chief|"
    r"sales|marketing|legal|finance|accounting|"
    r"recruiter|hr|people\s+ops|office\s+manager|"
    r"designer|ux|product\s+manager|pm\b|"
    r"devrel|developer\s+advocate|technical\s+writer|"
    r"10\+?\s*years?|8\+?\s*years?|"
    r"content|video|payroll|growth|writ\w*|copy|mechanical|structures?"
    r")\b",
    re.IGNORECASE,
)

# Location filter: accept remote, India, Singapore or Hong Kong mentions
LOCATION_INCLUDE = re.compile(
    r"\b("
    r"india|bengaluru|bangalore|hyderabad|pune|mumbai|chennai|noida|"
    r"singapore|hong\s*kong|"
    r"remote|worldwide|global|anywhere|distributed"
    r")\b",
    re.IGNORECASE,
)

# Excluded locations requiring foreign work authorization
LOCATION_EXCLUDE = re.compile(
    r"\b("
    r"us|u\.s\.|usa|united\s*states|canada|singapore|tokyo|sydney|australia"
    r")\b",
    re.IGNORECASE,
)

# Locations accepted when relax_location is True (EU, UK, etc.)
LOCATION_RELAXED_INCLUDE = re.compile(
    r"\b("
    r"germany|deutschland|munich|münchen|stuttgart|berlin|hamburg|dresden|frankfurt|paderborn|metzingen|lille|veldhoven|eindhoven|amsterdam|nijmegen|netherlands|holland|sweden|stockholm|gothenburg|france|paris|uk|london|bristol|oxford|cambridge|united\s*kingdom|great\s*britain|gb|england|switzerland|zurich|zürich|denmark|odense|copenhagen|norway|trondheim|oslo|finland|helsinki|europe|eu"
    r")\b",
    re.IGNORECASE,
)

# Skip if description explicitly excludes visa sponsorship or requires citizen clearances / residency
WORK_AUTH_EXCLUDE = re.compile(
    r"\b("
    r"security clearance|active clearance|clearance required|"
    r"us citizens?|u\.s\.\s*citizens?|us citizenship|u\.s\.\s*citizenship|green card required|"
    r"no\s*(visa\s*)?sponsorship|do(es)?\s*not\s*(offer|provide|support)\s*(visa\s*)?sponsorship|"
    r"unable\s*to\s*sponsor|sponsorship\s*is\s*not\s*(available|offered|provided|supported)|"
    r"must\s*be\s*authorized\s*to\s*work\s*in\s*(the\s*)?(us|u\.s\.|united\s*states|canada|uk|united\s*kingdom)|"
    r"must\s*reside\s*in\s*(the\s*)?(us|u\.s\.|united\s*states|canada|uk|united\s*kingdom)|"
    r"require\s*residency\s*in\s*(the\s*)?(us|u\.s\.|united\s*states|canada|uk|united\s*kingdom)|"
    r"no\s*sponsorship\s*available|cannot\s*sponsor\s*visas?"
    r")\b",
    re.IGNORECASE,
)

relax_location_ctx = contextvars.ContextVar("relax_location", default=False)
classified_role_type_ctx = contextvars.ContextVar("classified_role_type", default="internship")

# Why this target's read of its board is NOT the whole board, when it isn't. The stale
# purge retires every row a scan did not see, so it is only safe after a *complete* read -
# and "the scraper returned rows without throwing" is not that. Two measured ways it wasn't:
#   * Postman's Greenhouse board 404'd, the generic Playwright fallback read
#     postman.com/careers and returned nav links ("API designer", "Partner Program") as
#     jobs, the status stayed `ok`, and the purge retired every real Postman row.
#   * WorkdayScraper skipped any page that failed (rate limit, timeout) and returned the
#     rest as if it were the full catalogue, so roles on the missed pages were retired.
# A scraper that knows its read is partial calls `mark_read_incomplete(reason)`; the run
# loop records the target as `degraded` and skips the purge. A mutable list in a
# ContextVar because asyncio.wait_for runs the scrape in a child task with a *copy* of the
# context: the child can append to the list the parent created, it cannot rebind the var.
read_incomplete_ctx = contextvars.ContextVar("read_incomplete", default=None)


# Set by a scraper whose empty answer is definitive, so scrape_target does not paper over it
# with a generic page read.
no_fallback_ctx: contextvars.ContextVar = contextvars.ContextVar("no_fallback", default=False)


def stopped_at_cap(board: str, total=None) -> None:
    """A board larger than the cap was read in part: nothing past the cap may be taken for closed."""
    log.info(f"[{board}] stopping at {MAX_JOBS_PER_TARGET}{f' of {total}' if total else ''} roles (per-target cap)")
    mark_read_incomplete(f"capped at {MAX_JOBS_PER_TARGET}{f' of {total}' if total else ''} roles")


def mark_read_incomplete(reason: str) -> None:
    sink = read_incomplete_ctx.get()
    if sink is not None and reason not in sink:
        sink.append(reason)


# (started, LoopLag.blocked at the start, limit in seconds) of the board being read.
read_clock_ctx: contextvars.ContextVar = contextvars.ContextVar("read_clock", default=None)
READ_TIME_SHARE = 0.85


def read_time_up(board: str) -> bool:
    """True once a board has used 85% of its time limit. A reader that pages asks before the next
    page and returns what it has: at the limit itself the run drops every role already read. Time the
    loop was blocked is not counted, as in wait_for_hard. Marks the read incomplete, so nothing is retired."""
    clock = read_clock_ctx.get()
    if clock is None:
        return False
    started, blocked, limit = clock
    used = time.monotonic() - started - min(LoopLag.blocked - blocked, LAG_CREDIT_MAX)
    if used < limit * READ_TIME_SHARE:
        return False
    mark_read_incomplete(f"{board}: time limit near, the rest of the board was not read")
    return True


# What a read learned about itself, for the read history (target_reads): the total the vendor says
# it has, how many postings were fetched before our own filters, whether we stopped at a cap, and
# the hash of what decided the read. A mutable dict for the same reason as above.
read_meta_ctx: contextvars.ContextVar = contextvars.ContextVar("read_meta", default=None)

# Fingerprints this board already has in Postgres, set by the run loop before a board is read. A
# posting in it is only confirmed as still open: its stored tags are kept and the ones computed here
# would be thrown away. Tagging them anyway held the event loop for up to 6,900 s on one board
# (anduril, 2026-12-30) while every other board in the process ran into its time limit.
known_fingerprints_ctx: contextvars.ContextVar = contextvars.ContextVar("known_fingerprints", default=None)


def note_read(reported: Optional[int] = None, fetched: int = 0, capped: bool = False, reader: str = "") -> None:
    meta = read_meta_ctx.get()
    if meta is None:
        return
    if reported is not None:
        meta["reported_total"] = meta.get("reported_total", 0) + int(reported)
    if fetched:
        meta["fetched"] = meta.get("fetched", 0) + fetched
    if capped:
        meta["capped"] = True
    if reader:
        meta["reader_hash"] = reader


# Facts about the employer or about us, not about how the board is read.
_NOT_READER_CONFIG = {"name", "notes", "note", "tier", "track", "category", "unresolvable_reason", "hq", "comment"}
_READER_CODE: dict = {}


def reader_code(cls) -> str:
    """Hash of a reader class as code: comments, blank lines and docstrings do not move it."""
    if cls not in _READER_CODE:
        import ast
        import inspect
        import textwrap
        try:
            tree = ast.parse(textwrap.dedent(inspect.getsource(cls)))
            for n in ast.walk(tree):
                if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and ast.get_docstring(n, clean=False) is not None:
                    n.body = n.body[1:] or [ast.Pass()]
            src = ast.dump(tree)
        except Exception:       # noqa: BLE001 - a reader without readable source still has its name
            src = getattr(cls, "__name__", str(cls))
        _READER_CODE[cls] = hashlib.sha1(src.encode()).hexdigest()
    return _READER_CODE[cls]


# Their postings always sit on the vendor's own host, so the title rule never touched them.
_VENDOR_HOST_READERS = frozenset({"workday_api", "lever_api", "ashby_api", "smartrecruiters_api", "workable_api", "oracle_api"})


def reader_hash(target: dict, cls) -> str:
    """What decided this read: the board's own config and its reader's code. A raised cap or a
    changed pager shows in it without anybody writing it down. So does the quality gate no longer asking a job system's
    records for a role noun (2 January 2027): about one opening in seven more on those boards is our change, not hiring."""
    method = target.get("scrape_method")
    gate = "gate:records" if reads_records(method) and method not in _VENDOR_HOST_READERS else ""
    cfg = json.dumps({k: v for k, v in target.items() if k not in _NOT_READER_CONFIG}, sort_keys=True, default=str)
    return hashlib.sha1((cfg + reader_code(cls) + gate).encode()).hexdigest()[:16]


# Footer/nav boilerplate that is never a job title.
#
# Every entry here must be unambiguous *as a substring*, because this matches anywhere in
# the title. Six single words were not, and each was silently deleting a whole discipline:
# `navigation` killed every "Guidance, Navigation & Control (GNC) Engineer" (a core
# aerospace role), `media` killed "Sr. Client Partner, Retail Media" and "Engineering
# Manager II, Media Rendering", `privacy` killed "Director of Privacy and Data Governance",
# and `home` killed "Sr. Client Account Manager, Home Retail". Measured against 4,920 real
# postings from ten live Greenhouse boards: 53 genuine roles rejected, 1.08%.
#
# They are now matched only as the nav phrases they were meant to catch. The bare labels
# ("Media", "Navigation", "Privacy") are still dropped downstream - `is_probably_a_job_title`
# requires a role noun on any non-ATS source, and an ATS's own rows do not contain them.
NOISE_NAV_RE = re.compile(
    r"\b(cookie|impressum|contact\s+us|about\s+us|rights\s+reserved|investors|"
    r"who\s+we\s+are|data\s+subject|login|sign\s+in|copyright|disclaimer|site\s+map|"
    r"privacy\s+(policy|notice|statement)|terms\s+(of|and|&)\s|"
    r"cookie\s+settings|social\s+media\s+links|skip\s+navigation|main\s+navigation)\b",
    re.IGNORECASE)

def classify_role(title: str, description: str = "") -> tuple[bool, str]:
    """
    Classifies a role into internship, new_grad, or founding_engineer.
    Rejects generic non-job footer links.
    """
    if not title or len(title.strip()) < 3:
        return False, ""

    if NOISE_NAV_RE.search(title):
        return False, ""

    if "intern" in title.lower() or "trainee" in title.lower() or "co-op" in title.lower():
        return True, "internship"
    if "founding" in title.lower():
        return True, "founding_engineer"
    
    return True, "new_grad"


def is_eligible(title: str, location: str = "", description: str = "") -> bool:
    """Return True for all valid job postings across all domains, levels, and markets."""
    ok, rtype = classify_role(title, description)
    if not ok:
        return False

    classified_role_type_ctx.set(rtype)
    return True


_GENERIC_LANDING_PATH_RE = re.compile(
    r"^/?(careers?|jobs?|job-openings?|open-positions?|join-?us|join|about(-us)?|home|"
    r"opportunities|work-with-us|hiring)?/?$",
    re.IGNORECASE,
)


# Query parameters that name a *specific* posting. When one of these is present the URL
# is per-role however generic its path looks.
#
# This is how Greenhouse works whenever an employer serves its board from their own
# domain, which most large ones do: the path is a plain landing page and the role lives
# entirely in the query - `careers.withwaymo.com/jobs?gh_jid=8049315`,
# `pinterestcareers.com/jobs/?gh_jid=8103612`, `digicert.com/careers/?gh_jid=8235633002`.
_JOB_ID_QUERY_PARAMS = {
    "gh_jid", "jobid", "job_id", "jid", "jvi", "req", "reqid", "req_id",
    "requisitionid", "requisition_id", "career_job_req_id", "jobreqid", "job_req_id",
    "posting", "postingid", "posting_id", "vacancyid", "vacancy_id", "vacancy",
    "pid", "jobcode", "job_code", "jobkey", "job", "id",
}


def _has_job_identifier(query: str) -> bool:
    if not query:
        return False
    for key, values in urllib.parse.parse_qs(query).items():
        if key.strip().lower() not in _JOB_ID_QUERY_PARAMS:
            continue
        # An empty or one-character value is a filter, not an identifier.
        if any(v and len(v.strip()) >= 2 for v in values):
            return True
    return False


def _clean_text(fragment: str) -> str:
    """Strip tags, then unescape entities, then collapse whitespace.

    The order matters and is the reason this is a function rather than three inline calls:
    unescaping first would turn an escaped `&lt;b&gt;` inside the employer's own text into
    a real tag that the strip then eats, silently deleting part of a job title.
    """
    text = re.sub(r"<[^>]+>", " ", fragment or "")
    text = html.unescape(text).replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


_INDIA_MARKERS = ("india", "bengaluru", "bangalore", "hyderabad", "pune", "chennai", "mumbai",
                  "delhi", "gurgaon", "gurugram", "noida", "kolkata")


def is_priority_target(t: dict) -> bool:
    """Boards read first in a run: tier-1/2 employers, anything with Indian offices or an
    Indian market/region tag, and aggregators. Everything is still read; this only decides
    who goes first when a run is cut short (host reboot, deadline), so the high-churn and
    India-heavy boards are never the ones left unread."""
    if t.get("tier") in (1, 2) or t.get("india_offices"):
        return True
    blob = " ".join(str(t.get(k) or "") for k in ("market", "region", "location", "category")).lower()
    return any(m in blob for m in _INDIA_MARKERS)


def interleave_by_priority(targets: list[dict]) -> list[dict]:
    """Priority boards first, each half interleaved across vendors (see interleave_by_method)."""
    first = [t for t in targets if is_priority_target(t)]
    rest = [t for t in targets if not is_priority_target(t)]
    return interleave_by_method(first) + interleave_by_method(rest)


def interleave_by_method(targets: list[dict]) -> list[dict]:
    """Round-robin targets across `scrape_method` so no vendor is ever contiguous.

    Entries land in targets.json in discovery order, so a bulk acquisition appends
    thousands of same-vendor targets in one block - `discover_ats_tenants.py` added 7,073
    JazzHR boards at once, ~70% of the catalogue, consecutively. Every concurrency slot
    would then hold the same vendor for that whole stretch, which is exactly the clustering
    measured to cause timeouts (see the comment beside the scrape loop: ABB, Accenture, BNY
    and Blizzard all completed interleaved and all timed out clustered).

    Deterministic, no RNG - dict insertion order and stable per-method order mean two runs
    schedule identically, so a failure stays reproducible. Every input target appears
    exactly once.
    """
    by_method: dict[str, list] = {}
    for t in targets:
        by_method.setdefault(t.get("scrape_method", "?"), []).append(t)
    if len(by_method) < 2:
        return list(targets)
    out: list[dict] = []
    for row in itertools.zip_longest(*by_method.values()):
        out.extend(t for t in row if t is not None)
    return out


# A link off a generic company page is only a posting if its address says so. The
# role-noun title test cannot decide this alone, because product and programme pages are
# named with role nouns: Postman's careers page yielded "API designer", "Postman MCP
# Server" and "Partner Program", a dealer site "Become Partner Dealer" (/cardealers) -
# "designer", "server" and "partner" are all real job titles elsewhere. Read over the
# whole URL (host included: jobs.apple.com, careers.x.com) and matched as a substring so
# /karriere, /vacancies, /job-details, ?jobId= all count.
_JOB_URL_TOKEN_RE = re.compile(
    r"job|career|position|opening|vacanc|requisition|apply|recruit|hiring|posting|"
    r"opportunit|internship|karriere|stellen|empleo|emploi|vaga|lavora|werken|"
    r"talent|/role|reqid|req_id|gh_jid|lever|ashby|workday", re.I)


def looks_like_a_job_url(url: Optional[str]) -> bool:
    """Generic-page tier only (PlaywrightScraper): does this URL look like a posting?
    An ATS host always does."""
    if not url:
        return False
    return bool(_ATS_HOST_RE.match(url) or _JOB_URL_TOKEN_RE.search(url))


def is_valid_job_url(url: Optional[str]) -> bool:
    """True only for a real, specific job link. Rejects empty/missing urls, JS-handler
    placeholder anchors (e.g. "javascript:;", "#") some playwright_html targets capture
    when a site binds "Apply" to a JS handler instead of a real href, and bare "landing
    page" links (site root, "/careers", "/jobs", ...) that some targets return for every
    posting instead of a per-role URL - those redirect the user to a generic page with no
    way to find the specific role we claimed was open.

    The landing-page test reads the path *and* the query. Judging the path alone discarded
    every posting from an employer whose Greenhouse board is served from its own domain,
    because the path there is always a landing page and the role id is in the query:
    measured, 167 targets found 6,153 roles and inserted none of them - Waymo 367,
    Elastic 241, Pinterest 219 - while `target_health` cheerfully recorded status `ok`.
    `compute_fingerprint` already keeps the query for exactly this reason (ADR 020).
    """
    if not url or not url.strip().lower().startswith(("http://", "https://")):
        return False
    parts = urllib.parse.urlparse(url)
    # A target whose domain lapsed now resolves to whoever squatted it, and the Playwright
    # path scrapes the parking page as if it were a careers page. Found on the live index
    # via the apply-host census: `hugedomains.com` was the apply link for 18 active rows
    # across 2 employers (trydan, waters-corporation), titled "Do you offer payment plans?",
    # "See more testimonials", "How do I transfer to another registrar such as GoDaddy?".
    # That last one is why this belongs on the URL and not on the title: **registrar is a
    # real job** (university registrar, medical registrar), so it clears `_ROLE_NOUN_RE`
    # legitimately, and tightening the role-noun bar to catch it would reject genuine
    # registrar postings. A domain-parking host, by contrast, never serves a job posting
    # under any title, which makes the host the safe place to decide.
    if _PARKED_DOMAIN_HOST_RE.search(parts.netloc or ""):
        return False
    # Whole sections of a corporate site that never contain a posting. A generic careers
    # page links to these alongside its job list, so a playwright_html scrape picks them
    # up as rows: measured on the live index, 367 rows were press releases ("Geopolitics
    # tops the CEO agenda"), analyst reports, executive bios, privacy pages and partner
    # sign-up forms. Checked before the query test, because a marketing page can carry a
    # query string too.
    if _NON_JOB_SECTION_RE.search(parts.path or ""):
        return False
    if _ABOUT_LANDING_PAGE_RE.search(parts.path or ""):
        return False
    if _DIRECTORY_PAGE_RE.search(f"{parts.netloc}{parts.path}"):
        return False
    if _has_job_identifier(parts.query):
        return True
    return not _GENERIC_LANDING_PATH_RE.match(parts.path or "")


# Category listings and help pages ingested as one role each ("Remote data analyst jobs",
# UPS "Ask Our Virtual Assistant").
_DIRECTORY_PAGE_RE = re.compile(
    r"(?:^|\.)wellfound\.com/role/|(?:^|\.)remoterocketship\.com/jobs/|/support/contact-us/?$", re.I)


# Domain marketplaces / parking pages. Matched against the HOST, anchored to the end so a
# real employer whose own domain merely contains one of these strings cannot be caught.
# Kept to hosts whose entire business is selling domains - nothing here ever publishes a
# job, so this cannot cost a real posting.
_PARKED_DOMAIN_HOST_RE = re.compile(
    r"(?:^|\.)(?:hugedomains|afternic|sedo|dan|buydomains|domainmarket|undeveloped|"
    r"namebright|bodis|parkingcrew|sav|squadhelp|brandbucket)\.com$", re.I)


# Job boards and aggregators: sites that RE-LIST somebody else's opening rather than
# being the employer's own board. Not junk - `discover_targets.py` mines exactly these
# rows for the employer boards behind them, and WeWorkRemotely and Hacker News are
# deliberately ingested sources. But they are a different KIND of result: a second
# account to make, a listing that often outlives the original, and no guarantee the
# employer ever sees the application. Reported as "my feed is flooded with unstop slop".
#
# Measured on the live index: 5,055 active rows, 1.3% of the catalogue, but heavily
# concentrated - in.linkedin.com 2,293 across 1,415 employers and unstop.com 2,028
# across 1,175, which is most of what an India-focused feed sees.
#
# Anchored on `(^|\.)…$`, matching a HOST SUFFIX and never a substring. That is not
# defensive styling, it is the same trap this file already documents for parked domains:
# a substring pass over these names matched `rumbleboxinglivingstonnj.applytojob.com`
# and five of its siblings, because "bo-XING-" contains "xing", plus a real JazzHR
# tenant called `linkedin48`. Forty-three legitimate rows from real employers.
_AGGREGATOR_HOST_RE = re.compile(
    r"(?:^|\.)(?:"
    r"unstop\.com|linkedin\.com|indeed\.(?:com|co\.\w+|\w{2})|naukri\.com|"
    r"glassdoor\.(?:com|co\.\w+)|monster\.(?:com|co\.\w+)|ziprecruiter\.com|"
    r"simplyhired\.(?:com|co\.\w+)|dice\.com|internshala\.com|foundit\.(?:in|com)|"
    r"shine\.com|timesjobs\.com|angel\.co|wellfound\.com|weworkremotely\.com|"
    r"remoteok\.(?:com|io)|builtin\.com|jooble\.org|careerjet\.(?:com|co\.\w+)|"
    r"neuvoo\.com|talent\.com|jobstreet\.(?:com|co\.\w+)|seek\.com(?:\.au)?|"
    r"reed\.co\.uk|totaljobs\.com|cv-library\.co\.uk|stepstone\.(?:com|de)|"
    r"xing\.com|upwork\.com|freelancer\.(?:com|in)|reddit\.com|"
    r"ycombinator\.com|hirist\.(?:com|tech)|cutshort\.io|instahyre\.com|"
    r"apna\.co|jobsforher\.com|iimjobs\.com|shine\.com|jobrapido\.com|"
    r"adzuna\.(?:com|co\.\w+)|snagajob\.com|flexjobs\.com|remote\.co|himalayas\.app|"
    r"arbeitnow\.com|remotive\.com"
    r")$", re.I)


def is_aggregator_url(url: str) -> bool:
    """True when the apply link points at a job board rather than the employer.

    Host-suffix only. See _AGGREGATOR_HOST_RE for why a substring test is wrong here.
    """
    if not url:
        return False
    try:
        host = urllib.parse.urlparse(url).netloc.split("@")[-1].split(":")[0]
    except (ValueError, AttributeError):
        return False
    return bool(_AGGREGATOR_HOST_RE.search(host))


# Matched against the URL *path* only. Each segment is anchored so "/contact" is rejected
# while "/contact-center-agent" - a real role - is not.
_NON_JOB_SECTION_RE = re.compile(
    r"/(?:newsroom|press|press-release|press-releases|privacy|cookies?|legal|terms|"
    r"contact|events|webinars?|blog|news-and-trends|investors?|"
    r"analyst-reports?|media-cent(?:er|re))(?:/|$)",
    re.I)

# "about"/"about-us" used to live in the alternation above, with the same "/|$" boundary
# every other entry there uses. That is right for a segment no real job path is ever
# nested under (nobody's careers page lives inside /press/ or /investors/) - but wrong
# for "about": Google's ENTIRE careers site is served from /about/careers/..., so a real,
# specific job URL there - /about/careers/applications/jobs/results/<id>-<slug> - starts
# with exactly the segment this was rejecting, and matched on the FIRST boundary long
# before the job-specific part of the path is even reached. `.search()` doesn't care how
# much real content follows a match, only that "/about/" occurs somewhere.
#
# Anchored to END of path instead, so a genuine "about us" landing page (nothing after
# it) is still rejected, and anything with a further path segment is judged on its own
# terms rather than being written off for merely living inside /about/. Found via
# Google's own DOM extraction switching from anchor-text scraping to real job cards:
# every one of ~300 real postings was silently discarded by this exact line.
_ABOUT_LANDING_PAGE_RE = re.compile(r"/about(?:-us)?/?$", re.I)


# Deliberately narrow: every phrase here has to be one that cannot also occur in a real
# role. "Talent Acquisition Partner" and "Community Manager" are real jobs, so the match
# requires the specific pairing ("talent community", "talent network") rather than either
# word alone.
_NOT_A_POSTING_RE = re.compile(
    r"\btalent\s+(?:community|network|pool|pipeline)\b"
    r"|\bjoin\s+(?:our|the)\s+talent\b"
    r"|\bfuture\s+opportunit(?:y|ies)\b"
    r"|\bregister\s+your\s+interest\b"
    r"|\b(?:general|speculative|spontaneous|open)\s+application\b"
    r"|\bsubmit\s+your\s+(?:cv|r[ée]sum[ée])\b"
    r"|\bcandidate\s+(?:pool|profile)\b"
    r"|\bkeep\s+in\s+touch\b|\bstay\s+connected\b"
    r"|\bdo\s+not\s+sell\b"
    r"|\bexecutive\s+bios\b"
    r"|\bbecome\s+an?\s+(?:partner|reseller|installer)\b"
    r"|^(?:please\s+)?click\s+(?:here|on\b|the\b|below)|^apply\s+(?:here|now|today|online)\b"
    # The same thing in other words and languages, and an employer trying out its own system.
    r"|\binitiativbewerbung(?:en)?\b|\bcandidatura\s+(?:espont[âa]nea|spontanea)\b|\bcandidature\s+spontan[ée]e\b"
    r"|\bspontanans[öo]kan\b|\bopen\s+sollicitatie\b"
    r"|\bdo(?:n['’]?t|\s+not)\s+see\s+(?:your|a|the|what)\b|^(?:general|expressions?\s+of)\s+interest\b|^resume\s+drop\b"
    r"|^test(?:ing)?\s+(?:job|posting|requisition|req)\b|\bdo\s+not\s+apply\b",
    re.I)

_GENERIC_TITLE_BLOCKLIST = {
    "careers", "career", "jobs", "job openings", "open positions", "open roles",
    "about", "about us", "home", "contact", "contact us", "login", "sign in",
    "sign up", "search", "search jobs", "privacy policy", "terms of service",
    "terms & conditions", "cookie policy", "newsletter", "subscribe", "join us",
    "join our team", "work with us", "faq", "help", "support", "menu",
    "skip to content", "skip to main content", "back to top", "learn more",
    "apply now", "view all jobs", "see all jobs",
    # Second wave, measured against 110k real production rows (see the two-tier note
    # below) - every one of these was actually sitting in the live feed as a "job".
    "see more", "view all", "read more", "overview", "solutions", "products",
    "services", "our brands", "vacancy", "vacancies", "more", "details", "apply",
    "register", "download", "share", "print", "next", "previous", "close", "accept",
    "accept all", "reject all", "cookies", "cookie settings", "cookies settings",
    "settings", "language", "sitemap", "legal", "imprint", "press", "news", "events",
    "blog", "investors", "partners", "locations", "find jobs", "browse jobs",
    "all jobs", "view job", "view details", "learn", "explore", "discover",
    "get started", "sign up now", "log in", "website", "email", "phone", "address",
    "use cases", "read now", "find a dealer", "our team", "management team",
}

# Hosts that only ever serve a real, specific job posting - an applicant-tracking
# system's own domain. A row on one of these is a genuine posting by construction, so
# it does NOT need to clear the role-noun bar below (that bar is English-biased and
# would otherwise silently delete every Japanese/Korean/German/Portuguese posting a
# real ATS returns - measured: it rejected ~7% of structured-API rows, almost all of
# them non-English).
_ATS_HOST_RE = re.compile(
    r"^https?://(?:[a-z0-9-]+\.)*("
    r"greenhouse\.io|lever\.co|ashbyhq\.com|myworkdayjobs\.com|myworkdaysite\.com|"
    r"smartrecruiters\.com|icims\.com|taleo\.net|oraclecloud\.com|successfactors\.(?:com|eu)|"
    r"workable\.com|jobvite\.com|bamboohr\.com|breezy\.hr|recruitee\.com|teamtailor\.com|"
    r"personio\.de|join\.com|phenompeople\.com|eightfold\.ai|avature\.net|brassring\.com|"
    r"silkroad\.com|kula\.ai|peoplestrong\.com|keka\.com|zwayam\.com|zappyhire\.com|zohorecruit\.(?:in|com)|[a-z0-9-]+\.jobs"
    r")(/|$)",
    re.IGNORECASE,
)

# Readers that collect links, posts or lists, so a row may be anything the page linked to and its title must name a
# role. Every other reader returns a job system's own records, which are postings by construction on any host: on the
# employer's own domain the role-noun test below refused 53% of Maruti Suzuki's openings, 40% of Outokumpu's, and
# "Front of House Team Member", "Deputy Sheriff", "Painter" and "Electrical Drafter" everywhere (2 January 2027).
LINK_READERS = frozenset({"playwright_html", "custom_site", "reddit_api", "hn_hiring_api", "github_api", "speedyapply_api"})


def reads_records(method: Optional[str]) -> bool:
    return bool(method) and method not in LINK_READERS


# A real job title names a role. This is a positive signal, unlike the blocklist above -
# a blocklist can never enumerate the open-ended junk a generic company page yields
# ("Overview", "Luxembourg", "Neck Creams", "ORA 16,11€ -0,22%", "Follow us on X" were
# all live in the feed). Non-English role nouns are included for the languages actually
# present in the corpus, so a career page in German or Portuguese still works.
# A careers portal's own navigation is mostly *category* links - "Interns", "Students &
# Graduates", "Internship And Early Careers", "Summer Intern Programs". They sail through
# the role-noun test because they literally contain "intern"/"graduate", but each leads to
# a programme landing page, not a posting; all four were sitting in the live feed as jobs.
#
# A real posting always says something beyond the programme's name ("Software Engineer
# Intern", "Internship Programme 2027: Information Security Engineer"), so a title built
# *only* out of programme words and connectors is a category page.
_PROGRAMME_WORD = (
    r"interns?|internships?|graduates?|grads?|students?|early|careers?|programs?|"
    r"programmes?|opportunit(?:y|ies)|summer|winter|spring|fall|campus|entry|level|new|"
    r"apprentices?|apprenticeships?|trainees?|traineeships?|placements?|schemes?|"
    r"hiring|recruitment|recruiting|jobs?|roles?|vacancies|positions?|openings?|"
    r"experienced|professionals?|and|&|amp|for|at|our|the|your|with|to|in|of"
)
_PROGRAMME_ONLY_RE = re.compile(rf"^(?:(?:{_PROGRAMME_WORD})[\s,:/&+·|-]*)+$", re.I)

# ...but only when a plural or explicitly-collective word marks it as a *category* rather
# than one role. Without this, "Graduate Trainee" - a standard, singular, real job title
# in India - is also built entirely from programme words and would be dropped.
_PROGRAMME_CATEGORY_RE = re.compile(
    r"(?<![a-z])(interns|internships?|graduates|grads|students|programs?|programmes?|"
    r"opportunities|careers?|jobs|roles|vacancies|positions|openings|hiring|recruitment|"
    r"recruiting|apprenticeships|traineeships|placements|schemes|professionals)"
    r"(?![a-z])", re.I)

# Marketing calls to action that survive the role-noun test only because they happen to
# contain one: "Partner With Us", "Get Matched with a Financial Advisor", "Search graduate
# and intern roles". The trailing anchor keeps real titles ("Search Engineer", "Apply
# Scientist") out of it - those have no call-to-action object.
_CTA_RE = re.compile(
    r"^(?:search|browse|view|find|explore|discover|see|get|join|connect|work|partner|"
    r"meet|learn|start|register|sign|talk|speak)\b.*"
    r"\b(?:us|jobs?|roles?|opportunities|vacancies|positions?|openings?|team|matched|"
    r"touch|started)\b", re.I)

_ROLE_NOUN_RE = re.compile(
    r"(?<![a-z])("
    r"engineer|developer|programmer|architect|scientist|analyst|manager|director|officer|"
    # "head" is safe here: the trailing (?![a-z]) keeps it from matching headquarters,
    # headphones, header. Measured on live rows, it recovers 150+ real "Head of X" roles
    # at the cost of ~3 junk ones.
    r"president|chief|head|lead|leader|principal|staff|intern|internship|trainee|apprentice|"
    # "student" covers "Working Student"/"PhD Student", standard English-language titles
    # in the German and Nordic markets - only the German "werkstudent" was listed, so
    # they were dropped. The programme filter above catches the category forms
    # ("Students & Graduates"), which is what kept this out before.
    r"graduate|student|fellow|resident|associate|assistant|coordinator|administrator|specialist|"
    r"consultant|advisor|adviser|technician|operator|mechanic|electrician|machinist|welder|"
    r"designer|researcher|writer|editor|producer|accountant|auditor|actuary|underwriter|"
    r"controller|treasurer|attorney|lawyer|counsel|paralegal|nurse|physician|surgeon|"
    r"pharmacist|therapist|clinician|veterinarian|dentist|teacher|professor|lecturer|"
    r"instructor|tutor|recruiter|sourcer|generalist|partner|representative|agent|broker|"
    r"buyer|merchandiser|planner|scheduler|estimator|supervisor|superintendent|foreman|"
    r"chef|cook|driver|pilot|captain|dispatcher|courier|guard|marshal|inspector|"
    r"investigator|examiner|strategist|evangelist|ambassador|craftsman|technologist|"
    r"practitioner|cashier|clerk|receptionist|secretary|steward|attendant|counselor|"
    r"counsellor|psychologist|caregiver|copywriter|marketer|devops|sre|qa|sdet|"
    r"vp|svp|evp|avp|cto|ceo|cfo|coo|cio|ciso|cmo|chro|executive|trader|banker|teller|"
    r"surveyor|geologist|chemist|biologist|physicist|statistician|mathematician|economist|"
    r"linguist|translator|interpreter|curator|librarian|archivist|radiologist|pathologist|"
    r"optometrist|midwife|paramedic|phlebotomist|hygienist|sonographer|dietitian|"
    r"nutritionist|plumber|carpenter|roofer|mason|installer|assembler|fabricator|picker|"
    r"packer|loader|janitor|custodian|housekeeper|groundskeeper|landscaper|firefighter|"
    r"animator|illustrator|photographer|videographer|cinematographer|musician|composer|"
    r"advocate|liaison|facilitator|mediator|negotiator|stylist|barber|trainer|coach|"
    r"farmer|butcher|baker|navigator|registrar|notary|apprenticeship|"
    # Whole occupational families were missing, so every posting in them was dropped from
    # any non-ATS source. Measured against a spread of 59 ordinary real titles, 24 were
    # rejected: care work ("Social Worker", "Support Worker", "Home Health Aide"), the
    # skilled trades ("Millwright", "Boilermaker", "Pipefitter", "Rigger"), hospitality
    # ("Barista", "Server", "Bartender"), allied health ("Radiographer", "Perfusionist")
    # and several standard tech titles ("Scrum Master", "Product Owner", "Penetration
    # Tester"). This platform is meant to serve every job seeker, not only the ones whose
    # job title happened to be listed here.
    r"worker|aide|attendant|orderly|caretaker|"
    r"barista|server|bartender|waiter|waitress|host|hostess|busser|dishwasher|"
    r"millwright|boilermaker|pipefitter|rigger|deckhand|fitter|turner|glazier|"
    r"scaffolder|bricklayer|paver|surveyor|driller|blaster|lineman|linesman|"
    r"radiographer|perfusionist|podiatrist|orthotist|audiologist|chiropractor|"
    r"anesthesiologist|anaesthetist|oncologist|cardiologist|neurologist|"
    r"tester|hunter|master|owner|modeller|modeler|artist|animator|scout|"
    r"handler|dispatcher|expeditor|expediter|checker|sorter|stocker|greeter|"
    # German
    r"ingenieur|entwickler|berater|praktikant|werkstudent|leiter|mitarbeiter|fachkraft|"
    r"referent|techniker|sachbearbeiter|auszubildende|ausbildung|kaufmann|kauffrau|"
    # French
    r"ingénieur|développeur|responsable|chargé|technicien|stagiaire|directeur|"
    # Spanish / Portuguese
    r"ingeniero|desarrollador|gerente|analista|técnico|tecnico|estágio|estagiário|"
    r"estagio|asesor|jefe|especialista|gestor|vendedor|practicante|pasante|becario|"
    r"engenheiro|desenvolvedor|coordenador|assistente|auxiliar"
    r")(s|s'|'s|es|in|innen)?(?![a-z])",
    re.IGNORECASE,
)

# CJK role nouns can't use the (?<![a-z]) word-boundary trick - no spaces between tokens.
_CJK_ROLE_RE = re.compile(
    "エンジニア|マネージャー|デザイナー|"
    "技術者|営業|開発|担当者|"
    "개발자|엔지니어|매니저|담당자|디자이너|"
    "工程师|经理|主管|设计师|分析师|工程師|"
    "經理|總監|顧問"
)


_TITLE_LEADING_DATE_RE = re.compile(r"^\s*\d{4}-\d{2}-\d{2}\s+")
_TITLE_TRAILING_NOISE_RE = re.compile(
    r"\s*(?:[·|•]\s*)?(?:"
    r"\d+\+?\s*(?:second|minute|hour|day|week|month|year)s?\s+ago"
    r"|posted\s+.*"
    r"|\d{1,2}/\d{1,2}/\d{2,4}"
    r")\s*$",
    re.IGNORECASE,
)
_TITLE_FIELD_MARKER_RE = re.compile(
    r"\s*\b(?:location|office|standort|ubicaci[oó]n|salary|pay)\s*:.*$", re.IGNORECASE
)


def clean_job_title(raw: Optional[str]) -> Optional[str]:
    """Strips the location/company/date/salary text that many playwright_html targets
    mash into the title, because they grab a whole job-card's innerText instead of just
    its heading. Users saw titles like "Chief Architect  Location: Bengaluru, Karnataka,
    India  1 day ago" and "2026-08-16   Tooling Engineer   K2 Space Corporation".

    Only ever shortens, and never below 3 chars (falls back to the whitespace-collapsed
    original) - every one of those trailing fields already has its own column, so
    dropping it from the title loses nothing."""
    if not raw:
        return raw
    # HTML entities, decoded once here so every source benefits rather than each scraper
    # remembering to. Measured on the live index: 39 active rows across 12 unrelated
    # targets (airbus, amgen, lg, hn-hiring, remote-ok, rupeek…) were showing users
    # "Software Engineer, Data &amp; ML" and "Sr Manager (Growth &amp; Strategy)". A
    # scraper that has already decoded (JazzHR must, since it strips tags first) passes
    # through untouched, because there is no entity left to decode.
    if "&" in raw:
        raw = html.unescape(raw).replace("\xa0", " ")
    first_line = raw.split("\n")[0]
    collapsed = " ".join(first_line.split())
    t = _TITLE_LEADING_DATE_RE.sub("", first_line)
    # A card's innerText separates fields by a tab or a run of spaces. Only treat those
    # as a field boundary when the first segment actually names a role - otherwise a
    # legitimately-spaced title ("New College Grad   - HBM Analog Verification Engineer")
    # would lose the half that says what the job is.
    segments = [p.strip() for p in re.split(r"\t|   +", t) if p.strip()]
    if len(segments) > 1 and _ROLE_NOUN_RE.search(segments[0]):
        t = segments[0]
    t = " ".join(t.split())
    t = _TITLE_FIELD_MARKER_RE.sub("", t)
    for _ in range(3):  # stacked suffixes, e.g. "... 1 day ago · 8/6/2026"
        stripped = _TITLE_TRAILING_NOISE_RE.sub("", t)
        if stripped == t:
            break
        t = stripped
    t = t.strip(" -–-·|,")
    return (t if len(t) >= 3 else collapsed)[:180]


def drop_reason(title: Optional[str], url: Optional[str], method: Optional[str] = None) -> str:
    """Why the quality gate refuses a row: "link", "talent_pool" or "title"; "" when it is a posting. `method` is the
    board's reader.

    Counted per board (target_reads.dropped) because a refusal leaves no other trace: whole occupations were missing
    from _ROLE_NOUN_RE for months and nothing said so."""
    if not is_valid_job_url(url):
        return "link"
    if is_probably_a_job_title(title, url, reads_records(method)):
        return ""
    return "talent_pool" if _NOT_A_POSTING_RE.search(" ".join((title or "").split())) else "title"


def is_probably_a_job_title(title: Optional[str], url: Optional[str] = None, records: bool = False) -> bool:
    """Rejects titles that are actually nav-menu/boilerplate/marketing text rather than a
    role. Two tiers, because the two kinds of source fail differently:

    * A row whose URL is on an ATS's own host, or that a reader took from a job system's
      records (`records`), is a real posting by construction - only
      the explicit boilerplate blocklist applies. (Requiring an English role noun here
      would delete legitimate non-English postings; measured at ~7% of structured-API
      rows.)
    * Anything else was scraped off a generic company page, where "the link text near the
      job list" is frequently a nav item, a product name, a press release, or a stock
      ticker. Those must positively name a role to count.

    Tuned against all 110k live production rows: drops ~63% of them (verified junk -
    "Neck Creams", "Skip to main content", "1-800-MY-APPLE", "Follow us on X"), while
    dropping only 335 of 22k ATS-hosted rows, every one of which was genuine nav text
    ("Learn More", "Apply now", "Vacancies")."""
    if not title:
        return False
    collapsed = " ".join(title.split())
    if len(collapsed) < 3:
        return False
    if collapsed.lower().rstrip(".!:").strip() in _GENERIC_TITLE_BLOCKLIST:
        return False
    # Applies to BOTH tiers, unlike everything below it. The ATS shortcut exists because a
    # row on an ATS host is a posting by construction - but these are the exception:
    # employers publish them *through* their ATS, so they arrive with a myworkdayjobs.com
    # URL and sail past every other check. Measured on the live index: 303 rows, almost
    # all "Join Our Talent Community" / "Talent Network" / "Future Opportunities". They
    # are not roles; nobody can be eligible for one, and they cost a click to find out.
    if _NOT_A_POSTING_RE.search(collapsed):
        return False
    if records or (url and _ATS_HOST_RE.match(url)):
        return True
    # Non-ATS tier only, like the role-noun test below it: both are English-specific, and
    # a structured API's own rows are real by construction.
    if _CTA_RE.match(collapsed):
        return False
    if _PROGRAMME_ONLY_RE.match(collapsed) and _PROGRAMME_CATEGORY_RE.search(collapsed):
        return False
    return bool(_ROLE_NOUN_RE.search(collapsed) or _CJK_ROLE_RE.search(collapsed))


def parse_posted_date(posted_str: Optional[str], dayfirst: bool = False) -> Optional[str]:
    """Parse a stated posting date into YYYY-MM-DD, or **None** when there isn't one.

    It used to return today's date for a missing or unparseable value, and that single
    default wrote a scrape-clock value into an employer-clock column on 234,628 live rows
    - 47% of the index. Every one then rendered as "POSTED today", because `posted_known`
    is true whenever the column is non-null. A fallback presented as a posting date is the
    same class of error as the fabricated pay and CGPA fields already stripped from the
    cards: nothing downstream could tell it was reporting when WE first saw the row rather
    than when the employer put it up.

    None is what the read path already expects. `dashboard.parse_posted_at` treats null as
    unknown, `mins` falls back to `scraped_at`, and the badge says SEEN instead of POSTED -
    which is true, and is the distinction the age badge was rebuilt around.

    `dayfirst` resolves the one genuine ambiguity in date parsing: "09/10/2026" is Sep 10
    in the US and 10 Sep almost everywhere else, and the string carries no clue. It is a
    parameter rather than a global guess because the caller knows its vendor and this
    function does not - see step 6. Callers that never see slash dates can ignore it.
    """
    from datetime import date, timedelta
    if not posted_str:
        return None
        
    posted_str = str(posted_str).strip()
    if not posted_str:
        return None
        
    # 1. Try ISO date/timestamp formats (e.g. 2026-07-15, 2026-07-15T10:00:00Z)
    try:
        match = re.match(r"^(\d{4})-(\d{2})-(\d{2})", posted_str)
        if match:
            return f"{match.group(1)}-{match.group(2)}-{match.group(3)}"
    except Exception:
        pass

    # 2. Try relative time (e.g. "3 days ago", "1 week ago", "5 hours ago", "yesterday", "today")
    try:
        lower_str = posted_str.lower()
        if "today" in lower_str or "just now" in lower_str:
            return str(date.today())
        if "yesterday" in lower_str:
            return str(date.today() - timedelta(days=1))
            
        match = re.search(r"(\d+)\s*(day|week|month|hour|hr|minute|min)s?\s*ago", lower_str)
        if match:
            num = int(match.group(1))
            unit = match.group(2)
            if unit in ("day", "hour", "hr", "minute", "min"):
                return str(date.today() - timedelta(days=num))
            elif unit == "week":
                return str(date.today() - timedelta(weeks=num))
            elif unit == "month":
                return str(date.today() - timedelta(days=num * 30))
    except Exception:
        pass

    # 3. Try RFC 2822 / RSS pubDate format (e.g. "Wed, 15 Jul 2026 10:00:00 GMT")
    try:
        import email.utils
        parsed = email.utils.parsedate_to_datetime(posted_str)
        if parsed:
            return str(parsed.date())
    except Exception:
        pass

    # 4. Try parsing unix timestamps (seconds or milliseconds)
    try:
        if posted_str.isdigit():
            val = int(posted_str)
            if val > 10**11:  # Milliseconds
                val = val // 1000
            return str(date.fromtimestamp(val))
    except Exception:
        pass

    # 5. Textual month forms - "Sep 10, 2026", "10 Sep 2026", "September 10, 2026".
    # Unambiguous by construction, so these are always safe to read. Taleo emits this
    # shape and it was parsing as nothing at all.
    for fmt in ("%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d %B %Y", "%b %d %Y"):
        try:
            return str(datetime.strptime(posted_str, fmt).date())
        except ValueError:
            continue

    # 6. Numeric slash dates - and the reason this needs a flag rather than a guess.
    #
    # "09/10/2026" is Sep 10 in the US and 10 Sep in most of the rest of the world, and
    # nothing in the string says which. Both BrassRing and Taleo emit it, so the choice
    # decides real posting dates on tens of thousands of rows.
    #
    # Resolved in the only two ways that are honest:
    #   * when one reading is impossible (a "month" above 12), take the other - this
    #     settles roughly 61% of dates outright, whatever the source's locale;
    #   * otherwise use `dayfirst`, which the CALLER sets because the caller knows its
    #     vendor. Guessing here, with no context, is how a date becomes fiction.
    #
    # A future date is refused outright rather than stored. It is a parsing artefact,
    # never a real posting date, and `dashboard.parse_posted_at` already discards them on
    # the read side - better not to write one.
    m = re.match(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})$", posted_str)
    if m:
        a, b, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if a > 12 and b <= 12:
            day, month = a, b            # unambiguous: day-first
        elif b > 12 and a <= 12:
            month, day = a, b            # unambiguous: month-first
        elif dayfirst:
            day, month = a, b
        else:
            month, day = a, b
        try:
            parsed = date(year, month, day)
            if parsed <= date.today():
                return str(parsed)
        except ValueError:
            pass

    return None


# ---------------------------------------------------------------------------
# DATA CLASSES
# ---------------------------------------------------------------------------

@dataclass
class JobPosting:
    target_id: str
    company: str
    title: str
    url: str
    location: str = ""
    posted_at: Optional[str] = None
    job_id: str = ""          # ATS-native job ID if available
    fingerprint: str = ""     # sha1 for dedup
    role_type: str = field(default_factory=lambda: classified_role_type_ctx.get())
    industry_domain: str = "tech"
    yoe_min: int = 0
    grad_year: Optional[int] = None
    tech_stack: list[str] = field(default_factory=list)
    education_req: str = "high_school"
    clearance_req: str = "none"
    citizenship_req: str = "none"      # citizen | resident | none
    shifts: Optional[list] = None      # shift_tags.SHIFTS; None when there was no text to read
    employment_type: str = "full-time"
    certifications: list[str] = field(default_factory=list)
    location_scope: str = "unspecified"
    # Every country the role can be worked from (sector_adapters.location_scopes): a role
    # in "Bengaluru; Singapore" or "Remote - APAC" matches anyone authorised in ANY of them.
    location_scopes: list[str] = field(default_factory=list)
    work_arrangement: str = "unspecified"
    # Optional[bool], not the string annotation "bool | None": dataclasses resolves string
    # annotations through sys.modules[cls.__module__], which is None when this file is
    # loaded under a synthetic module name (retag_jobs and the tests load it by path), and
    # the whole module then fails to import with a bare AttributeError. CI caught this;
    # a local run did not.
    visa_supported: Optional[bool] = None
    # Employer STATES it hires people wherever they live (EOR / contractor / "work
    # from anywhere"). Tri-state like visa_supported; None means the posting was
    # silent, which is not a denial. Backs the feed's BORDERLESS eligibility route.
    hires_globally: Optional[bool] = None
    # Posting requires the candidate to already live somewhere specific. Separate
    # from visa_supported on purpose - see db_schema.py.
    requires_local_residence: Optional[bool] = None
    # Apply link points at a job board rather than the employer's own ATS.
    is_aggregator: bool = False
    relocation_supported: bool = False
    # The nested taxonomy path ("engineering/software/backend"), the employer's own
    # seniority word, IC-vs-manager, employer size and whether this came off a student
    # board. See taxonomy.py - these are the axes the rebuilt onboarding asks about, and
    # a preference nothing reads is worse than no preference at all.
    category_path: str = ""
    seniority_label: str = ""
    leadership: str = ""
    org_type: str = "unspecified"
    is_campus: bool = False
    grad_years: list[int] = field(default_factory=list)
    # What is probably true where the posting says nothing. See inference.py - the index
    # states sponsorship on well under 1% of rows, so a feed built only on the stated
    # value shows a candidate three roles when tens of thousands are open to them.
    visa_likelihood: Optional[float] = None
    visa_basis: str = ""
    inferred_signals: list[str] = field(default_factory=list)
    # Pay the employer STATED in the posting (compensation.py). All four travel together
    # - a figure without its currency and period is not a salary, it is a number.
    salary_min: Optional[float] = None
    salary_max: Optional[float] = None
    salary_currency: str = ""
    salary_period: str = ""
    # 'unpaid' | 'equity_only' | 'commission_only' when the posting SAYS the role pays
    # no salary. Separate from the four above because a blank salary and a stated
    # "this is unpaid" look identical on a feed and are opposite facts.
    pay_kind: str = ""
    # Not persisted - only used to give the tagger more than a title to work with when a
    # source happens to return a description. Most don't.
    description: str = ""
    # Not persisted either. True when `role_type` above is the tagger's "mid" fallback
    # rather than something the text actually said. Only retag_jobs.py reads it, to avoid
    # overwriting a level derived from a real description with a title-only default.
    level_inferred: bool = False
    yoe_stated: bool = True
    # Not a jobs column: the EvidenceRank trace (evidence/), stored beside the description
    # in job_descriptions so every tag can be traced to the atoms that produced it.
    evidence_trace: dict = field(default_factory=dict)
    # Not a jobs column: this posting is already in Postgres, so enrich() was skipped.
    already_held: bool = False

    def __post_init__(self) -> None:
        self.posted_at = parse_posted_date(self.posted_at)
        if self.title:
            self.title = clean_job_title(self.title)
        if self.location:
            self.location = html.unescape(self.location)    # "Western MA &amp; CT"
        if self.location and "," in self.location:      # "San Francisco, California, , United States"
            self.location = re.sub(r"\s*,(?:\s*,)+", ",", self.location).strip(" ,")
        self.company = role_identity.employer_from_link(self.company, self.title, self.url)
        known = known_fingerprints_ctx.get()
        if known:
            self.compute_fingerprint()
            if self.fingerprint in known:
                self.already_held = True
                # Still counted: skill_syncer keeps the best single run over ALL open postings.
                try:
                    note_description(f"{self.title or ''} {self.description or ''}",
                                     self.title or "", self.company or "")
                except Exception as e:
                    log.debug(f"skill count failed for {self.title!r}: {e}")
                return
        if description_store.is_markup(self.description):
            self.description = description_store.plain_text(self.description)
        self.enrich()

    def enrich(self) -> None:
        """Classify domain / seniority / YOE / tech-stack at ingest time.

        This used to happen nowhere. `hierarchical_tagger` existed and worked, but the
        only thing that ever called it was `patch_tagging.py`, a manual whole-table
        re-tagging script someone ran once - so every row scraped after that run went in
        with the dataclass defaults and stayed there. Measured before this fix: of the
        37.7k active rows, the 12.4k scraped in the previous four days were **100%
        `industry_domain='tech'`, 100% `yoe_min=0`, 100% empty `tech_stack`** - a
        registered-nurse posting and a VP role both filed as entry-level software. Since
        eligibility matching reads exactly these columns, a third of the catalogue was
        being matched against the wrong profile, and the share grew with every scrape.

        Enrichment belongs on the ingest path, next to the other data-quality rules, not
        in a script someone has to remember. It's pure regex over text already in hand -
        no I/O, no network - so there's no reason for it to be a separate pass.
        """
        try:
            # The whole description, uncapped. Extracting every signal a posting states is
            # the product - a cap silently decides which of a user's filters can work, and
            # it always chose wrongly for the ones stated as closing boilerplate
            # (sponsorship, clearance, equal-opportunity terms).
            #
            # It is affordable because the tagger no longer sweeps its expensive patterns
            # over everything: domain matching (which was ~200ms of the ~250ms total, and
            # is decided by the title anyway) reads only the opening of the description,
            # and every full-text regex sits behind a substring pre-filter. Measured on a
            # 38KB posting: 353ms before, 43ms now, with strictly more signal extracted.
            desc = self.description or ""
            # Count this posting against the terms users typed that the skill dictionary
            # does not know yet. No-op unless a run armed the watchlist, and this is the
            # only place in the pipeline that holds description text - `jobs` never
            # stores it, so a term's employer-side evidence exists here or nowhere.
            note_description(f"{self.title or ''} {desc}", self.title or "", self.company or "")
            tags = tag_job_hierarchical(self.title or "", self.location or "", desc)
        except Exception as e:  # never let a tagging bug drop an otherwise-good posting
            log.debug(f"tagging failed for {self.title!r}: {e}")
            return

        self.industry_domain = tags.get("primary_domain") or self.industry_domain
        self.level_inferred = bool(tags.get("exp_level_inferred"))
        self.yoe_stated = bool(tags.get("yoe_stated"))
        # The tagger's ladder (internship/junior/mid/senior/lead_exec) is a real seniority
        # signal; the old value was "internship" or a blanket "new_grad" for everything
        # else, which made the role-level filter meaningless above entry level. Keep an
        # explicitly-detected internship even if the ladder disagrees - "intern" in the
        # title is the strongest signal there is, and mis-filing an internship as mid
        # costs a student the roles they're actually looking for.
        # Derived from the title itself, not from `classified_role_type_ctx` - that
        # contextvar defaults to "internship" and is only meaningfully set when the
        # source happened to route through is_eligible(), so reading it here labelled
        # every directly-constructed posting an internship.
        low = (self.title or "").lower()
        exp = tags.get("exp_level")
        if "founding" in low:
            self.role_type = "founding_engineer"
        elif exp and exp != "unspecified":
            # Trust the tagger's ladder, including its internship/new_grad split. This
            # used to short-circuit on a local `\b(intern|...|trainee|...)\b` test that
            # ran *before* the ladder, which (a) duplicated the rule in two places and
            # (b) filed "Graduate Engineer Trainee" and "Management Trainee" - full-time
            # new-grad programmes, especially in India - as internships.
            self.role_type = exp
        # else: leave the existing value rather than inventing a level

        if tags.get("yoe_min") is not None:
            self.yoe_min = tags["yoe_min"]
        if tags.get("grad_year"):
            self.grad_year = tags["grad_year"]
        if tags.get("tech_stack"):
            self.tech_stack = tags["tech_stack"]
        for fld in ("education_req", "clearance_req", "citizenship_req", "employment_type"):
            if tags.get(fld):
                setattr(self, fld, tags[fld])
        if tags.get("certifications"):
            self.certifications = tags["certifications"]
        self.shifts = shift_tags.classify_shifts(self.title, self.description) or ([] if (self.description or "").strip() else None)
        # Persisted so /api/jobs can filter location in SQL instead of in Python after the
        # row LIMIT - see db_schema.py. Derived from the same classifier the dashboard used
        # to call at read time, so the value is identical, just computed once.
        # A blank location whose link names the city ("/job/San-Jose-Senior-Research-Scientist-CA-95101/").
        where = self.location or ""
        if is_location_placeholder(where):
            where = place_resolver.url_place(self.url or "", self.title or "") or where
            if not (self.location or "").strip():
                self.location = where
        try:
            self.location_scope = classify_market_location_scope(where)
            self.location_scopes = location_scopes(where)
        except Exception:
            self.location_scope, self.location_scopes = "unspecified", []
        # A bare "Remote" role whose title names its country, "Business Development Manager
        # (USA)" or "Sales Consultant - (Australia, home based)": the posting is for that
        # country's residents, not for everyone. Without this it ranked in an Indian
        # seeker's remote feed as if it were open to them.
        if self.location_scope == "remote" or (self.location_scope == "unspecified"
                                                and not (self.location or "").strip()):
            hint = title_country_scope(self.title or "") or clearance_country_scope(
                f"{self.title or ''}\n{self.description or ''}")
            if hint:
                self.location_scope, self.location_scopes = hint, [hint]
        # Several countries: no single one describes it; location_scopes holds them all.
        if len(self.location_scopes) > 1:
            self.location_scope = "multiple"
        # Eligibility signals the tagger already produced and nothing ever stored.
        # work_arrangement comes from the tagger (which reads the description) rather than
        # being guessed from the location string, which produced 99.3% "Onsite".
        wa = tags.get("work_arrangement")
        self.work_arrangement = wa if wa in ("remote", "hybrid", "on_site") else "unspecified"
        # Preserve the tri-state (None = the posting never said), so "unknown" is not
        # reported to the user as "does not sponsor".
        self.visa_supported = tags.get("visa_supported")
        self.hires_globally = tags.get("hires_globally")
        self.requires_local_residence = tags.get("requires_local_residence")
        # From the URL, not the description - nothing in the posting text says who is
        # hosting it, and the host is the only reliable evidence.
        self.is_aggregator = is_aggregator_url(self.url)
        self.relocation_supported = bool(tags.get("relocation_supported"))

        # --- taxonomy axes (see taxonomy.py) ------------------------------------------
        # Wrapped separately from the block above so a bug in the newer classifiers can
        # never cost a posting the signals the older ones already extracted.
        try:
            self.category_path = taxonomy.classify_category(self.title or "", desc)
            self.tech_stack = taxonomy.filter_skills(self.tech_stack, self.category_path, self.title or "")
            # A description-only domain claim the category contradicts is footer boilerplate
            # (a Chef filed under law_policy); see hierarchical_tagger.reconcile_domain.
            self.industry_domain = reconcile_domain(
                self.industry_domain, self.title or "", self.category_path)
            label, ladder_hint, lead = taxonomy.classify_seniority(self.title or "")
            self.seniority_label = label
            self.leadership = lead or taxonomy.classify_leadership(self.title or "", desc)
            # The employer's own word only ever *fills a gap*. It never overrides the
            # tagger's ladder, which reads the description as well as the title and
            # carries guards this one doesn't - notably that a campus *recruiting* role
            # is not a campus opening ("Campus Recruiter") and that an explicit seniority
            # word outranks a graduate-programme one ("Senior Graduate Program Manager").
            # An earlier version overrode on internship/new_grad and re-broke both.
            if ladder_hint and (exp or "") in ("", "unspecified"):
                self.role_type = ladder_hint
            # A posting can name several cohorts ("2026/2027 batch"); grad_year keeps the
            # first for backwards compatibility.
            self.grad_years = taxonomy.extract_grad_batches(f"{self.title or ''}\n{desc}")
            if self.grad_years and not self.grad_year:
                self.grad_year = self.grad_years[0]
            self.is_campus = taxonomy.is_campus_url(self.url or "")
            self.org_type = taxonomy.classify_org_type(
                self.title or "", desc, role_type=self.role_type, yoe_min=self.yoe_min or 0)
        except Exception as e:
            log.debug(f"taxonomy tagging failed for {self.title!r}: {e}")

        # --- probabilistic layer (see inference.py) -----------------------------------
        # Runs last and in its own try: it reads everything the extractors produced, and a
        # bug in a *guess* must never cost a posting the facts already established.
        try:
            blob = f"{self.title or ''}\n{self.location or ''}\n{desc}"
            # Work arrangement first: the sponsorship default reads it (a startup hiring
            # remotely needs no visa at all).
            self.work_arrangement, wa_inferred = inference.work_arrangement_default(
                self.work_arrangement, self.category_path, blob)
            self.visa_likelihood, self.visa_basis = inference.sponsorship_likelihood(
                self.visa_supported, self.location_scope, blob,
                role_type=self.role_type, org_type=self.org_type, company=self.company,
                employment_type=self.employment_type,
                work_arrangement="" if wa_inferred else self.work_arrangement,
                hires_globally=self.hires_globally, clearance_req=self.clearance_req, citizenship_req=self.citizenship_req,
                category_path=self.category_path)
            inferred = []
            if wa_inferred:
                inferred.append("work_arrangement")
            if self.visa_supported is None and self.visa_basis not in ("blocked",):
                inferred.append("visa")
            # Education: fill the silence so an education filter has something to rank on,
            # but never overwrite a stated requirement, and never invent one for a field
            # that does not ask ("no degree required" roles are exactly who the filter is
            # for). `education_req` keeps the inferred value; `inferred_signals` is what
            # tells the feed to rank it below a stated one.
            # A field whose qualification is a gate (engineering, nursing, law...) is
            # marked `education_field` rather than `education`: still shown as estimated,
            # but the feed lets it exclude someone below it (see dashboard's education
            # condition), which a plain inferred level never does.
            edu, edu_conf, basis = inference.education_likelihood(
                self.education_req, self.category_path, blob, self.role_type,
                employment_type=self.employment_type)
            if edu_conf < 1.0 and edu != self.education_req:
                self.education_req = edu
                if edu != "unspecified":
                    inferred.append("education_field" if basis == inference.FIELD_GATE_BASIS
                                    else "education")
            if getattr(self, "level_inferred", False):
                inferred.append("seniority")
            # No years in the posting: yoe_min is a placeholder, so it may rank but never exclude.
            if not getattr(self, "yoe_stated", True):
                inferred.append("experience")
            self.inferred_signals = inferred
        except Exception as e:
            log.debug(f"inference failed for {self.title!r}: {e}")

        # --- EvidenceRank layers 1-2 (evidence/) -----------------------------------
        # Reads the description by zone with negation and modality, and corrects only in
        # the direction of not excluding: "degree not required", "3-5 years preferred",
        # "new grads encouraged to apply". Also rescues a title no phrase matched because
        # of a typo. Own try block: a bug here must never cost the facts already found.
        try:
            if not self.category_path:
                self.category_path = evidence_variants.rescue_category(self.title or "", desc) or ""
            if desc:
                ev = evidence_reconcile(self)
                self.evidence_trace = {"v": EVIDENCE_VERSION, **ev.trace(),
                                       "changes": getattr(ev, "changes", []),
                                       "category": evidence_confidence.category_confidence(
                                           self.title or "", desc)}
                self.evidence_trace["epistemic"] = evidence_epistemic.epistemic_types(
                    self, self.evidence_trace.get("category"))
        except Exception as e:
            log.debug(f"evidence pass failed for {self.title!r}: {e}")

        # Employer-stated pay. Deliberately OUTSIDE the inference block above and never
        # added to `inferred_signals`: this is not a deduction, it is a quote from the
        # posting. It only ever populates from text the employer wrote, and returns None
        # for the ~74% of postings that say nothing - which stays blank on the card
        # rather than being filled with a benchmark. See compensation.py for why
        # levels.fyi is not the source.
        try:
            comp = compensation.parse_compensation(self.description or "")
            if comp:
                self.salary_min = comp["min"]
                self.salary_max = comp["max"]
                self.salary_currency = comp["currency"]
                self.salary_period = comp["period"]
            # Also a quote, not a deduction: only set when the posting states the role
            # pays nothing. Never derived from salary_min being absent - two thirds of
            # postings are simply silent, and silence is not "unpaid".
            self.pay_kind = compensation.detect_pay_kind(self.description or "") or ""
        except Exception as e:
            log.debug(f"compensation parse failed for {self.title!r}: {e}")

    def compute_fingerprint(self) -> None:
        """Identity of a posting is its apply URL, and nothing else.

        This used to be sha1(target_id:url:title), which had two consequences:

        * The *same* URL re-scraped with a slightly different title (a card whose
          innerText shifted, a page that renders a different heading) became a second row.
          Measured on the live index: **6,423 duplicate rows** - one Toast error-page URL
          was stored 23 times under 23 different titles.
        * Two targets covering the same employer each got their own copy of every shared
          role, which made adding a second board for a company we already scrape unsafe.
          That blocked target acquisition (ADR 019), where 321 verified boards include
          companies already covered by another ATS.

        Keying on the URL alone means a re-scrape upserts onto the same row and a job seen
        from two sources collapses into one. The query string is preserved deliberately -
        `?gh_jid=` and friends are part of the identity for several ATSs, not tracking.
        """
        raw = (self.url or "").strip().rstrip("/")
        self.fingerprint = hashlib.sha1(raw.encode()).hexdigest()


# ---------------------------------------------------------------------------
# DATABASE
# ---------------------------------------------------------------------------

import ops_progress
import role_identity
from db_schema import apply_jobs_schema

def normalize_company(name: str) -> str:
    name = name.lower()
    for suffix in ["inc", "corp", "llc", "technologies", "technology", "software", "semiconductors", "semiconductor", "india", "europe", "de", "nl", "uk"]:
        name = re.sub(rf"\b{suffix}\b", "", name)
    name = re.sub(r"[^\w]", "", name)
    return name.strip()

def normalize_title(title: str) -> str:
    title = title.lower()
    title = re.sub(r"[^\w]", "", title)
    return title.strip()

def fuzzy_match(c1: str, t1: str, c2: str, t2: str) -> bool:
    nc1 = normalize_company(c1)
    nc2 = normalize_company(c2)
    if not nc1 or not nc2 or nc1 != nc2:
        return False
    
    nt1 = normalize_title(t1)
    nt2 = normalize_title(t2)
    
    def canonical_title(t: str) -> str:
        t = t.replace("engineering", "engineer")
        t = t.replace("developer", "engineer")
        t = t.replace("software", "swe")
        return t
    
    ct1 = canonical_title(nt1)
    ct2 = canonical_title(nt2)
    if ct1 == ct2 or ct1 in ct2 or ct2 in ct1:
        return True
    return False


_TITLE_PAREN_RE = re.compile(r"[(\[]\s*([^()\[\],;/]{2,24})\s*(?:,[^()\[\]]*)?[)\]]")


def title_country_scope(title: str) -> str:
    """The country scope a title's parenthetical names ("(USA)", "[Canada]", "(Australia, home
    based)"), or "" when it names none or more than one. Reuses the location classifier, so a
    parenthetical like "(Python)" or "(Senior)" is never mistaken for a place."""
    found = set()
    for m in _TITLE_PAREN_RE.finditer(title or ""):
        try:
            sc = classify_market_location_scope(m.group(1))
        except Exception:
            continue
        if sc and sc not in ("unspecified", "multiple", "remote"):
            found.add(sc)
    if len(found) == 1:
        return found.pop()
    # "Drug Screening Specialist - Philippines": only a country's own name counts, so that
    # "- Java" and "- Jordan Brand" stay what they are.
    tail = re.split(r"\s[-–—|]\s", title or "")[-1] if not found else ""
    tail = re.sub(r"\bremote\b|[^\w\s.]", " ", tail, flags=re.I).strip()
    if tail and tail != (title or "").strip() and tail.lower() in _country_words():
        got = classify_market_location_scope(tail)
        return got if got not in ("unspecified", "multiple", "remote") else ""
    return ""


@functools.lru_cache(maxsize=1)
def _country_words() -> frozenset:
    return frozenset(n.lower() for n in taxonomy.country_names().values()) | {"usa", "us", "u.s.", "uk", "u.k.", "uae"}


# A security clearance names its own country.
_CLEARANCE_COUNTRY = (
    ("us", re.compile(r"\bskill\s?bridge\b|\bts\s*/\s*sci\b|\btop\s+secret\b|\bpublic\s+trust\b|\bdoe\s+[ql]\b|"
                      r"\b(?:must\s+be|only|requires?)\s+(?:an?\s+)?u\.?s\.?\s+(?:citizens?|persons?)\b|"
                      r"\bu\.?s\.?\s+citizenship\s+(?:is\s+)?required\b", re.I)),
    ("uk", re.compile(r"\b(?:sc|dv)\s+(?:clearance|cleared)\b|\bdeveloped\s+vetting\b", re.I)),
    ("au", re.compile(r"\bnv[12]\b|\bagsva\b", re.I)),
)


def clearance_country_scope(text: str) -> str:
    """The one country a "Remote" role is for when it asks for that country's clearance or citizenship."""
    found = {scope for scope, pat in _CLEARANCE_COUNTRY if pat.search(text or "")}
    return found.pop() if len(found) == 1 else ""


# A row closed because another one stands for the same role stays closed while that one is live, although its own
# board goes on listing it (role_identity.py). `jobs` is the row in question.
STANDS_FOR_ITSELF = """NOT (jobs.closed_reason = 'cleanup:duplicate' AND EXISTS (
                              SELECT 1 FROM job_sources s JOIN jobs k ON k.id = s.job_id AND k.is_active
                              WHERE s.fingerprint = jobs.fingerprint AND k.id <> jobs.id))"""


# What a re-read posting does to the place already stored. Used in both halves of the upsert, what it writes and
# whether anything changed, so a row whose stored place wins is not rewritten on every scrape.
_NO_PLACE = "~* '^[[:space:]]*([0-9]+[[:space:]]+locations?|multiple[[:space:]]+locations|various)'"
# The stored countries stay when the board's text names none and ours came from somewhere better:
#   * a detail fetch ("5 Locations" on the board, real places here);
#   * the posting's own page ("Remote" on the board, "Remote (United States)" here; refresh_postings.py);
#   * a deduction from the employer's other roles, while the text is the same (retag_jobs.infer_locations).
_STORED_PLACE_WINS = f"""(cardinality(COALESCE(jobs.location_scopes, '{{}}')) > 0 AND (
    EXCLUDED.location {_NO_PLACE}
    OR (EXCLUDED.location_scope IN ('remote', 'unspecified') AND (
        (btrim(EXCLUDED.location) ~* '^remote$' AND jobs.location ~* '^remote [(]')
        OR ('location_scope' = ANY(COALESCE(jobs.inferred_signals, '{{}}'))
            AND COALESCE(EXCLUDED.location, '') = COALESCE(jobs.location, ''))))))"""
_BARE_PLACES = "regexp_replace({}.location, ' [(](Remote|Hybrid|On-site)[)]', '', 'g')"
PLACE_SQL = {
    "LOCATION": f"""CASE WHEN jobs.location {_NO_PLACE} AND NOT EXCLUDED.location {_NO_PLACE} THEN EXCLUDED.location
        -- The same main place with more after it, or a blank that now has a place: the card must show the
        -- places the countries beside it were read from. Or the same places with another workplace type beside them,
        -- "Austin, TX (Remote)" that the board now calls "(Hybrid)".
        WHEN COALESCE(jobs.location, '') = '' OR {_BARE_PLACES.format("EXCLUDED")} = {_BARE_PLACES.format("jobs")}
             OR starts_with({_BARE_PLACES.format("EXCLUDED")}, {_BARE_PLACES.format("jobs")} || ';')
        THEN EXCLUDED.location ELSE jobs.location END""",
    "SCOPE": f"CASE WHEN {_STORED_PLACE_WINS} THEN jobs.location_scope ELSE EXCLUDED.location_scope END",
    "SCOPES": f"CASE WHEN {_STORED_PLACE_WINS} THEN jobs.location_scopes ELSE EXCLUDED.location_scopes END",
    "SIGNALS": f"""CASE WHEN {_STORED_PLACE_WINS} AND 'location_scope' = ANY(COALESCE(jobs.inferred_signals, '{{}}'))
        AND NOT 'location_scope' = ANY(COALESCE(EXCLUDED.inferred_signals, '{{}}'))
        THEN COALESCE(EXCLUDED.inferred_signals, '{{}}') || ARRAY['location_scope'] ELSE EXCLUDED.inferred_signals END""",
}


class DB:
    dsn: Optional[str] = None  # unset on test fakes, which skips the liveness check
    refresh_failed = False  # whether the last touch_seen hit a database error
    # Waits between connection attempts: covers a Postgres restart or container recreate.
    RECONNECT_WAITS = (1, 2, 4, 8, 15, 30)

    def __init__(self, dsn: str):
        self.conn = psycopg2.connect(dsn)
        self.conn.autocommit = True
        self.dsn = dsn
        # The same script the dashboard applies (db_schema.py): a second copy here had drifted, and whichever
        # process ran first decided the column types.
        apply_jobs_schema(self.conn, log)

    @property
    def conn(self):
        """The connection, replaced if the server dropped it. A run lasts hours and one
        connection used to last the whole run, so a Postgres restart silently stopped
        every later write. psycopg2 only notices a dead socket when a query fails, hence
        the ping before handing the connection out."""
        if self.dsn:
            try:
                with self._conn.cursor() as cur:
                    cur.execute("SELECT 1")
            except (psycopg2.OperationalError, psycopg2.InterfaceError) as e:
                self._reconnect(e)
        return self._conn

    @conn.setter
    def conn(self, value):
        self._conn = value

    def _reconnect(self, cause: Exception) -> None:
        log.warning(f"database connection lost, reconnecting: {cause}")
        try:
            self._conn.close()
        except Exception:
            pass
        for wait in self.RECONNECT_WAITS:
            # Blocks the event loop on purpose: no target can be stored without the database.
            time.sleep(wait)
            try:
                conn = psycopg2.connect(self.dsn)
                conn.autocommit = True
                self._conn = conn
                log.warning("database reconnected")
                return
            except psycopg2.OperationalError as e:
                cause = e
        log.error(f"database reconnect failed: {cause}")
        raise cause

    def cursor(self):
        """Lets a long-lived holder (ops_progress.RunTracker) take the DB itself and so
        survive a reconnect."""
        return self.conn.cursor()

    def get_existing_fingerprints(self, target_id: str) -> set[str]:
        """Fetch all existing fingerprints for a specific target_id to allow in-memory dedup."""
        try:
            with self.conn.cursor() as cur:
                cur.execute("SELECT fingerprint FROM jobs WHERE target_id = %s;", (target_id,))
                return {row[0] for row in cur.fetchall()}
        except Exception as e:
            log.error(f"Error fetching fingerprints for {target_id}: {e}")
            return set()

    def get_existing_titles_for_company(self, company: str) -> set[str]:
        """Fetch existing titles for a company to allow in-memory fuzzy matching."""
        try:
            with self.conn.cursor() as cur:
                cur.execute("SELECT title FROM jobs WHERE company = %s;", (company,))
                return {row[0].lower() for row in cur.fetchall()}
        except Exception as e:
            log.error(f"Error fetching titles for {company}: {e}")
            return set()

    def drop_known_roles(self, jobs: list[JobPosting]) -> list[JobPosting]:
        """`jobs` without the ones a live row already stands for (role_identity.py). Those are noted in
        job_sources. On any error every job is kept: a role shown twice is better than one missing."""
        keys = {id(j): role_identity.role_key(j.company, j.title) for j in jobs}
        wanted = sorted({k for k in keys.values() if k is not None})
        if not wanted:
            return jobs
        try:
            with self.conn.cursor() as cur:
                cur.execute("SELECT r.role_key, j.id, COALESCE(j.is_aggregator, FALSE), j.location_scope, j.location, j.job_id, "
                            "j.target_id, j.location_scopes FROM job_roles r JOIN jobs j ON j.id = r.job_id "
                            "WHERE r.role_key = ANY(%s) AND j.is_active", (wanted,))
                kept: dict = {}
                for k, jid, agg, scope, loc, ref, tid, scopes in cur.fetchall():
                    kept.setdefault(k, []).append({"id": jid, "is_aggregator": agg, "location_scope": scope, "location": loc,
                                                   "job_id": ref, "target_id": tid, "location_scopes": scopes})
                out, known = [], []
                for j in jobs:
                    jid, kind = role_identity.match(
                        {"is_aggregator": bool(j.is_aggregator), "location_scope": j.location_scope, "location": j.location,
                         "job_id": j.job_id, "target_id": j.target_id, "location_scopes": j.location_scopes}, kept.get(keys[id(j)], []))
                    if jid is None:
                        out.append(j)
                    else:
                        known.append((j.fingerprint, jid, kind, j.target_id, j.url))
                if known:
                    psycopg2.extras.execute_values(
                        cur, "INSERT INTO job_sources (fingerprint, job_id, kind, target_id, url) VALUES %s ON CONFLICT (fingerprint) "
                             "DO UPDATE SET job_id = EXCLUDED.job_id, kind = EXCLUDED.kind WHERE job_sources.job_id <> EXCLUDED.job_id",
                        known)
            return out
        except Exception as e:
            log.warning(f"could not look for known roles: {e}")
            return jobs

    def insert_many(self, jobs: list[JobPosting]) -> int:
        """Batch insert jobs using execute_values."""
        if not jobs:
            return 0
            
        inserted_count = 0
        try:
            with self.conn.cursor() as cur:
                query = """
                    INSERT INTO jobs
                        (fingerprint, target_id, company, title, url, location, job_id, posted_at, role_type, is_active, last_seen_at, industry_domain, yoe_min, grad_year, tech_stack, education_req, clearance_req, citizenship_req, employment_type, certifications, location_scope, work_arrangement, visa_supported, hires_globally, requires_local_residence, is_aggregator, relocation_supported, category_path, seniority_label, leadership, org_type, is_campus, grad_years, visa_likelihood, visa_basis, inferred_signals, salary_min, salary_max, salary_currency, salary_period, pay_kind, location_scopes, shifts)
                    VALUES %s
                    ON CONFLICT (fingerprint) DO UPDATE SET
                        last_seen_at = NOW(), is_active = TRUE, closed_at = NULL, closed_reason = NULL,
                        -- Refresh derived columns on re-scrape too. Without this a row
                        -- inserted before a classifier existed keeps its old value for
                        -- ever, because dedup means it is never re-inserted.
                        -- A placeholder ("5 Locations") never overwrites real places a
                        -- detail fetch already stored for this posting, and real places
                        -- replace a stored placeholder text (491 rows kept "N Locations"
                        -- text beside real countries because location was never updated).
                        location = {LOCATION}, location_scope = {SCOPE}, location_scopes = {SCOPES},
                        work_arrangement = EXCLUDED.work_arrangement,
                        -- A list-only read has no text and must not clear what a full read found.
                        shifts = COALESCE(EXCLUDED.shifts, jobs.shifts),
                        visa_supported = EXCLUDED.visa_supported,
                        hires_globally = EXCLUDED.hires_globally,
                        requires_local_residence = EXCLUDED.requires_local_residence,
                        is_aggregator = EXCLUDED.is_aggregator,
                        relocation_supported = EXCLUDED.relocation_supported,
                        category_path = EXCLUDED.category_path,
                        seniority_label = EXCLUDED.seniority_label,
                        leadership = EXCLUDED.leadership,
                        org_type = EXCLUDED.org_type,
                        is_campus = EXCLUDED.is_campus,
                        grad_years = EXCLUDED.grad_years,
                        visa_likelihood = EXCLUDED.visa_likelihood,
                        visa_basis = EXCLUDED.visa_basis,
                        inferred_signals = {SIGNALS},
                        -- Converge on what the source says NOW. 234,628 existing rows
                        -- carry a fabricated posting date (the old today's-date fallback)
                        -- and, because dedup means a known posting is never re-inserted,
                        -- nothing would ever clear them: they would claim "POSTED <the
                        -- day we first saw it>" for as long as the row lives.
                        --
                        -- Plain assignment, not COALESCE(EXCLUDED.posted_at, posted_at).
                        -- COALESCE would preserve the old value whenever the new one is
                        -- NULL, which is exactly the fabricated case, so the bad dates
                        -- would never clear. The cost is that a source which supplies a
                        -- date once and then stops loses it - rare, and far less harmful
                        -- than half the index misreporting when a job was posted.
                        posted_at = EXCLUDED.posted_at,
                        -- Refreshed on re-scrape like the other derived columns:
                        -- a posting that gains a pay range under a transparency
                        -- law should show it without waiting to be re-inserted,
                        -- and dedup means it never will be.
                        salary_min = EXCLUDED.salary_min,
                        salary_max = EXCLUDED.salary_max,
                        salary_currency = EXCLUDED.salary_currency,
                        salary_period = EXCLUDED.salary_period,
                        pay_kind = EXCLUDED.pay_kind
                    -- Write only what changed: a row already open, stamped lately and tagged the same is left alone.
                    WHERE NOT jobs.is_active OR jobs.last_seen_at IS NULL OR jobs.last_seen_at < NOW() - INTERVAL '10 hours'
                       OR ({LOCATION}, {SCOPE}, {SCOPES}, EXCLUDED.work_arrangement, EXCLUDED.visa_supported, EXCLUDED.hires_globally, EXCLUDED.requires_local_residence, EXCLUDED.is_aggregator, EXCLUDED.relocation_supported,
                           EXCLUDED.category_path, EXCLUDED.seniority_label, EXCLUDED.leadership, EXCLUDED.org_type, EXCLUDED.is_campus, EXCLUDED.grad_years, EXCLUDED.visa_likelihood,
                           EXCLUDED.visa_basis, {SIGNALS}, EXCLUDED.posted_at, EXCLUDED.salary_min, EXCLUDED.salary_max, EXCLUDED.salary_currency, EXCLUDED.salary_period, EXCLUDED.pay_kind, COALESCE(EXCLUDED.shifts, jobs.shifts, '{}'))
                          IS DISTINCT FROM
                          (jobs.location, jobs.location_scope, jobs.location_scopes, jobs.work_arrangement, jobs.visa_supported, jobs.hires_globally, jobs.requires_local_residence, jobs.is_aggregator, jobs.relocation_supported,
                           jobs.category_path, jobs.seniority_label, jobs.leadership, jobs.org_type, jobs.is_campus, jobs.grad_years, jobs.visa_likelihood,
                           jobs.visa_basis, jobs.inferred_signals, jobs.posted_at, jobs.salary_min, jobs.salary_max, jobs.salary_currency, jobs.salary_period, jobs.pay_kind, COALESCE(jobs.shifts, '{}'))
                """
                for name, sql in PLACE_SQL.items():
                    query = query.replace("{" + name + "}", sql)
                values = [
                    (
                        j.fingerprint,
                        j.target_id,
                        j.company,
                        j.title,
                        j.url,
                        j.location,
                        j.job_id,
                        j.posted_at,
                        j.role_type,
                        True,
                        "NOW()",
                        j.industry_domain,
                        j.yoe_min,
                        j.grad_year,
                        j.tech_stack,
                        j.education_req,
                        j.clearance_req,
                        j.citizenship_req,
                        j.employment_type,
                        # `certifications` is a jsonb column (unlike tech_stack, which is
                        # text[]), and psycopg2 adapts a bare Python list to text[] - so a
                        # non-empty value fails the whole batch with "column is of type
                        # jsonb but expression is of type text[]". This was latent until
                        # ingest-time tagging started producing non-empty values: every
                        # row inserted fine while the list was always [].
                        psycopg2.extras.Json(j.certifications or []),
                        j.location_scope,
                        j.work_arrangement,
                        j.visa_supported,
                        j.hires_globally,
                        j.requires_local_residence,
                        j.is_aggregator,
                        j.relocation_supported,
                        # "" is stored as NULL: an empty path is not a category and a
                        # LIKE 'x/%' prefix filter must not have to reason about it.
                        j.category_path or None,
                        j.seniority_label or None,
                        j.leadership or None,
                        j.org_type or None,
                        bool(j.is_campus),
                        # grad_years is INTEGER[] - a bare list, never Json(). Same
                        # distinction as tech_stack (text[]) vs certifications (jsonb);
                        # getting it wrong fails the whole batch with "malformed array
                        # literal", which is how it has bitten twice before.
                        list(j.grad_years or []),
                        j.visa_likelihood,
                        j.visa_basis or None,
                        list(j.inferred_signals or []),
                        # Employer-stated pay. NULL for the ~74% of postings that say
                        # nothing, which is the honest value - the column stays empty
                        # rather than being filled with a benchmark.
                        j.salary_min, j.salary_max,
                        j.salary_currency or None, j.salary_period or None,
                        j.pay_kind or None,
                        list(j.location_scopes or []),
                        j.shifts,
                    ) for j in jobs
                ]
                
                # execute_values doesn't easily return inserted vs updated count directly with ON CONFLICT,
                # so we just return the total processed.
                psycopg2.extras.execute_values(cur, query, values)
                inserted_count = len(jobs)
                keys = [(j.fingerprint, k) for j in jobs if (k := role_identity.role_key(j.company, j.title)) is not None]
                if keys:
                    psycopg2.extras.execute_values(
                        cur, "INSERT INTO job_roles (job_id, role_key) SELECT j.id, v.k FROM (VALUES %s) AS v(fp, k) "
                             "JOIN jobs j ON j.fingerprint = v.fp ON CONFLICT (job_id) DO NOTHING", keys)
        except Exception as e:
            log.error(f"DB batch insert error: {e}")
            return inserted_count
        # Phase 0 of EvidenceRank: keep the description the tags were derived from, so a
        # better tagger can re-read it and PersonaBench can judge it (description_store.py).
        # Separate try: a failure here must never cost the rows just written.
        try:
            with self.conn.cursor() as cur:
                description_store.store(cur, description_store.rows_from_jobs(jobs, "ingest"))
        except Exception as e:
            log.warning(f"description store failed: {e}")
        return inserted_count

    def touch_seen(self, target_id: str, fingerprints) -> int:
        """Mark postings this scan re-confirmed as still on the board.

        Without this, `last_seen_at` is a lie: it means *first* seen, not last seen.
        The ingest loop skips any fingerprint already in Postgres (`existing_fps`) so it
        never reaches `insert_many`, so the upsert's `last_seen_at = NOW()` never fires
        for it. A posting listed on the same board every single run therefore keeps the
        timestamp from the day it was discovered, and ages indefinitely.

        That made every "stale" measurement meaningless and any purge built on it
        actively destructive. Measured before this existed: 117,239 active rows
        "unseen" for 14 days, and a live probe of a 220-row sample of exactly those rows
        found **92% of them still open**. They were never stale - they were never
        re-stamped.

        `is_active = TRUE` is set here too, so a row wrongly retired earlier revives the
        moment its board lists it again. That is the same self-healing property
        `record_target_health` has for a recovering target, and it is what makes the
        purge safe to run at all: it can be wrong without being permanent.

        For a read that stopped early, or whose board may not be purged. A complete read goes
        through confirm_board, which writes one row for the whole board. Rows stamped in the last
        ten hours are left alone: nothing asks for a finer answer, and each write touches a wide
        row and its indexes.
        """
        self.refresh_failed = False
        fps = [f for f in (fingerprints or []) if f]
        if not fps:
            return 0
        touched = 0
        try:
            with self.conn.cursor() as cur:
                # Chunked: a large board returns thousands of fingerprints and a single
                # ANY(%s) with all of them makes a query Postgres has to plan badly.
                for i in range(0, len(fps), 2000):
                    cur.execute(
                        """
                        UPDATE jobs
                        SET last_seen_at = NOW(), is_active = TRUE,
                            closed_at = NULL, closed_reason = NULL
                        WHERE target_id = %s AND fingerprint = ANY(%s)
                          AND (NOT is_active OR last_seen_at IS NULL OR last_seen_at < NOW() - INTERVAL '10 hours')
                          AND (is_active OR """ + STANDS_FOR_ITSELF + ");",
                        (target_id, fps[i:i + 2000]),
                    )
                    touched += cur.rowcount
        except Exception as e:
            log.error(f"Error refreshing last_seen_at for {target_id}: {e}")
            self.refresh_failed = True  # the caller must not purge after this
            return 0
        return touched

    def confirm_board(self, target_id: str, fingerprints, scan_start_time) -> int:
        """The board was read to the end: close what it no longer lists, reopen what it lists again,
        and record that everything else was seen. Returns how many rows closed.

        One transaction, in this order: a closing row takes the previous read as its last sighting
        (the jobs_keep_seen trigger), so board_seen moves last. An unchanged board writes one narrow
        row. If any step fails nothing is written, and refresh_failed tells the caller.

        Rows first seen after `scan_start_time` are never closed: another shard, or this read, has
        just inserted them.
        """
        self.refresh_failed = False
        fps = sorted({f for f in (fingerprints or []) if f})
        if not fps:
            return 0
        conn = self.conn
        was = getattr(conn, "autocommit", False)
        try:
            if was:
                conn.autocommit = False
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE jobs j
                    SET is_active = FALSE, closed_at = NOW(), closed_reason = 'board_diff'
                    WHERE j.target_id = %s AND j.is_active AND j.last_seen_at < %s
                      AND NOT EXISTS (SELECT 1 FROM unnest(%s::text[]) AS f WHERE f = j.fingerprint);
                    """,
                    (target_id, scan_start_time, fps),
                )
                closed = cur.rowcount
                cur.execute(
                    """
                    UPDATE jobs
                    SET last_seen_at = NOW(), is_active = TRUE, closed_at = NULL, closed_reason = NULL
                    WHERE target_id = %s AND NOT is_active AND fingerprint = ANY(%s)
                      AND """ + STANDS_FOR_ITSELF + ";",
                    (target_id, fps),
                )
                cur.execute(
                    "INSERT INTO board_seen (target_id, seen_at, listed) VALUES (%s, NOW(), %s) ON CONFLICT (target_id) "
                    "DO UPDATE SET seen_at = EXCLUDED.seen_at, listed = EXCLUDED.listed", (target_id, len(fps)))
            conn.commit()
            return closed
        except Exception as e:
            log.error(f"Error confirming the board of {target_id}: {e}")
            self.refresh_failed = True
            try:
                conn.rollback()
            except Exception:
                pass
            return 0
        finally:
            if was:
                try:
                    conn.autocommit = True
                except Exception:
                    pass

    def load_target_backoff(self) -> dict:
        """{target_id: (consecutive_failures, hours_since_last_run)} for every tracked
        target. Read once per run so the loop can decide what to skip without a query
        per target."""
        out = {}
        try:
            with self.conn.cursor() as cur:
                cur.execute("SELECT to_regclass('target_health');")
                if cur.fetchone()[0] is None:
                    return out
                cur.execute(
                    """
                    SELECT target_id, COALESCE(consecutive_failures, 0),
                           EXTRACT(EPOCH FROM (NOW() - last_run_at)) / 3600.0
                    FROM target_health;
                    """
                )
                for tid, fails, hours in cur.fetchall():
                    out[tid] = (int(fails or 0), float(hours) if hours is not None else 1e9)
        except Exception as e:
            log.debug(f"could not load target backoff state: {e}")
        return out

    def load_live_but_failing(self) -> dict:
        """{target_id: status} where the last read found no openings ('empty') or ran out of our time
        ('timeout'). backoff_hours() treats neither as a dead source."""
        out: dict = {}
        try:
            with self.conn.cursor() as cur:
                cur.execute("SELECT target_id, status FROM target_health WHERE status IN ('empty', 'timeout');")
                out = dict(cur.fetchall())
        except Exception as e:
            log.debug(f"could not load empty and timed-out targets: {e}")
        return out

    def load_quiet_ages(self) -> dict:
        """{target_id: days since the newest posting we first saw for it} for targets that
        have any. One grouped read per run; a target with no rows is simply absent."""
        out = {}
        try:
            with self.conn.cursor() as cur:
                cur.execute(
                    "SELECT target_id, EXTRACT(EPOCH FROM (NOW() - MAX(scraped_at))) / 86400.0 "
                    "FROM jobs GROUP BY target_id;")
                for tid, days in cur.fetchall():
                    if days is not None:
                        out[tid] = float(days)
        except Exception as e:
            log.debug(f"could not load quiet ages: {e}")
        return out

    def prune_stale_target_health(self, configured_ids: set) -> int:
        """Drop health rows for targets that are no longer configured.

        A pruned or renamed target leaves its row behind for ever otherwise, and it keeps
        being counted as a broken source. See the call site for the measured damage.
        """
        if not configured_ids:
            return 0
        with self.conn.cursor() as cur:
            cur.execute("DELETE FROM target_health WHERE target_id <> ALL(%s);",
                        (sorted(configured_ids),))
            removed = cur.rowcount or 0
        self.conn.commit()
        if removed:
            log.info(f"pruned {removed} target_health rows for targets no longer configured")
        return removed

    def claim_source_window(self, platform: str, run_id: str, hours: float) -> bool:
        """True if this run may scrape `platform`: it already holds the window, or the
        last attempt by any run is at least `hours` old (then this run takes it). One
        statement, so two runs racing for the same window cannot both win. Fails closed:
        if the claim cannot be checked, the platform is not scraped."""
        try:
            with self.conn.cursor() as cur:
                cur.execute(
                    """INSERT INTO source_windows (platform, last_attempt_at, run_id)
                       VALUES (%s, NOW(), %s)
                       ON CONFLICT (platform) DO UPDATE
                         SET last_attempt_at = NOW(), run_id = EXCLUDED.run_id
                         WHERE source_windows.run_id = EXCLUDED.run_id
                            OR source_windows.last_attempt_at
                               <= NOW() - make_interval(secs => %s)
                       RETURNING run_id;""",
                    (platform, run_id, hours * 3600))
                return cur.fetchone() is not None
        except Exception as e:
            log.warning(f"source window check failed for {platform}, skipping it: {e}")
            return False

    def record_target_health(self, target: dict, status: str, jobs_found: int = 0,
                             jobs_inserted: int = 0, error_message: str = "",
                             jobs_kept: Optional[int] = None, apply_host: str = "",
                             read: Optional[dict] = None) -> None:
        """Record how a target's scrape actually went, so a silently-broken source is
        visible as data rather than as a WARNING in a log nobody reads.

        `status` here is the *mechanical* outcome (did the scraper run without throwing
        and return rows) - the same ok/empty/error/timeout the caller always passed. What
        gets stored may be reclassified to `degraded` by `classify_health_status()`: a
        target can run clean and return jobs while quietly meaning something different
        than it used to (Microsoft's Eightfold migration ran clean and returned exactly
        one row, a Bing search URL, for weeks). `consecutive_failures`/`last_ok_at` track
        the mechanical outcome, not the classification - a degraded target is still
        reachable and should keep being scraped at full frequency so a fix (ours or
        upstream's) is picked up next run, not backed off like a dead host.

        `consecutive_failures` is incremented in SQL off the existing row rather than
        computed in Python, so it survives partial runs and `--target` single-target runs.
        Never raises: health bookkeeping must not be able to fail a scrape."""
        jobs_kept = jobs_found if jobs_kept is None else jobs_kept
        # Our resolver is down, not their host: keep the previous health row untouched.
        if status == "error" and "ERR_NAME_NOT_RESOLVED" in (error_message or "") and local_dns_down():
            log.warning(f"[{target.get('id')}] name not resolved while local DNS is down; health not recorded")
            return
        # A caller-declared `degraded` (a partial read - see mark_read_incomplete) reached
        # the board and got real rows, so mechanically it is a success: it must not count
        # toward backoff, which is for sources we cannot reach at all.
        mechanical = "ok" if status == "degraded" else status
        try:
            with self.conn.cursor() as cur:
                cur.execute(
                    "SELECT jobs_found_max, apply_host, jobs_kept, degraded_reason "
                    "FROM target_health WHERE target_id = %s;",
                    (target.get("id"),))
                row = cur.fetchone()
                prev_max, prev_host = (row[0] or 0, row[1] or "") if row else (0, "")
                prev_kept, prev_reason = ((row[2] or 0, row[3] or "") if row and len(row) > 3 else (0, ""))

                final_status, reason = classify_health_status(
                    status, jobs_found, jobs_kept, prev_max, apply_host, prev_host)
                # A board that really shrank (year-end hiring freeze, an employer closing
                # roles: roku 243 -> 88 matches Greenhouse's own API) stays "collapsed"
                # against its all-time peak for ever. Once the count has held steady for
                # two runs at a real list size, that is the new normal: re-baseline.
                # Floor of 10 keeps the case this check exists for (a redirector or landing
                # page returning one row) flagged.
                if (final_status == "degraded" and reason.startswith("jobs_kept ")
                        and jobs_kept >= SETTLED_MIN_JOBS and prev_reason.startswith("jobs_kept ")
                        and abs(jobs_kept - prev_kept) <= max(2, prev_kept * 0.1)):
                    final_status, reason, prev_max = "ok", "", 0
                if status == "degraded" and not reason:
                    reason = error_message or "partial read"

                cur.execute(
                    """
                    INSERT INTO target_health (target_id, name, scrape_method, last_run_at,
                        last_ok_at, status, jobs_found, jobs_inserted, error_message,
                        consecutive_failures, jobs_kept, jobs_found_max, apply_host,
                        prev_apply_host, degraded_reason)
                    VALUES (%s, %s, %s, NOW(),
                        CASE WHEN %s = 'ok' THEN NOW() ELSE NULL END,
                        %s, %s, %s, %s,
                        CASE WHEN %s = 'ok' THEN 0 ELSE 1 END,
                        %s, %s, %s, %s, %s)
                    ON CONFLICT (target_id) DO UPDATE SET
                        name = EXCLUDED.name,
                        scrape_method = EXCLUDED.scrape_method,
                        last_run_at = NOW(),
                        last_ok_at = CASE WHEN %s = 'ok' THEN NOW()
                                          ELSE target_health.last_ok_at END,
                        status = EXCLUDED.status,
                        jobs_found = EXCLUDED.jobs_found,
                        jobs_inserted = EXCLUDED.jobs_inserted,
                        error_message = EXCLUDED.error_message,
                        consecutive_failures = CASE WHEN %s = 'ok' THEN 0
                                                    ELSE target_health.consecutive_failures + 1 END,
                        jobs_kept = EXCLUDED.jobs_kept,
                        jobs_found_max = EXCLUDED.jobs_found_max,
                        apply_host = EXCLUDED.apply_host,
                        prev_apply_host = target_health.apply_host,
                        degraded_reason = EXCLUDED.degraded_reason;
                    """,
                    (target.get("id"), target.get("name"), target.get("scrape_method"),
                     mechanical, final_status, jobs_found, jobs_inserted, (error_message or reason)[:500],
                     # The peak of what cleared the quality gate, the same quantity the
                     # collapse check compares against. Recording the raw count made a
                     # target that always returns 70 links and keeps 2 look "degraded"
                     # for ever once any run had seen more.
                     mechanical, jobs_kept, max(prev_max, jobs_kept), apply_host, prev_host, reason[:500],
                     mechanical, mechanical)
                )
                self.conn.commit()
        except Exception as e:
            log.debug(f"could not record target health for {target.get('id')}: {e}")
            return
        self.record_read(target, final_status, jobs_found, jobs_kept, read or {})

    def record_read(self, target: dict, status: str, found: int, kept: int, read: dict) -> None:
        """One row per read in target_reads, which is never overwritten: target_health answers "how
        is this board now", this answers "was that change the employer or our reader". Never raises."""
        try:
            with self.conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO target_reads (target_id, status, jobs_found, jobs_kept, fetched, reported_total, capped, "
                    "duration_s, source_group, reader_hash, dropped) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
                    (target.get("id"), status, found, kept, read.get("fetched"), read.get("reported_total"),
                     bool(read.get("capped")), read.get("duration_s"), target.get("scrape_method"), read.get("reader_hash"),
                     json.dumps(read["dropped"]) if read.get("dropped") else None))
            self.conn.commit()
        except Exception as e:
            log.debug(f"could not record the read of {target.get('id')}: {e}")

    def today_new_jobs(self) -> list[dict]:
        """Return all new unreviewed jobs from the last 24h."""
        with self.conn.cursor() as cur:
            cur.execute(
                """
                SELECT company, title, url, location, scraped_at
                FROM jobs
                WHERE reviewed = FALSE
                  AND scraped_at > NOW() - INTERVAL '24 hours'
                ORDER BY scraped_at DESC
                """,
            )
            cols = [d[0] for d in cur.description]
            return [dict(zip(cols, row)) for row in cur.fetchall()]

    def close(self):
        self.conn.close()


# ---------------------------------------------------------------------------
# ATS-SPECIFIC SCRAPERS
# ---------------------------------------------------------------------------

class GreenhouseScraper:
    """
    Greenhouse public API - no auth required.
    GET https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true
    Returns: { jobs: [ { id, title, absolute_url, location: {name}, updated_at } ] }
    """
    BASE = "https://boards-api.greenhouse.io/v1/boards"

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def scrape(self, target: dict) -> list[JobPosting]:
        slug = target.get("greenhouse_id", "")
        if not slug and "scrape_url" in target:
            match = re.search(r"boards-api\.greenhouse\.io/v1/boards/([^/]+)", target["scrape_url"]) or re.search(r"boards\.greenhouse\.io/([^/]+)", target["scrape_url"])
            if match:
                slug = match.group(1)
        if not slug:
            slug = target["id"]
        url = f"{self.BASE}/{slug}/jobs?content=true"
        try:
            r = await self.client.get(url, timeout=REQUEST_TIMEOUT)
            r.raise_for_status()
            data = r.json()
        except Exception as e:
            log.warning(f"[greenhouse:{slug}] fetch error: {e}")
            return None

        jobs = []
        for j in data.get("jobs", []):
            await take_turn()
            title = j.get("title", "")
            location = j.get("location", {}).get("name", "")
            description = j.get("content", "")
            if not is_eligible(title, location, description):
                continue
            posting = JobPosting(
                target_id=target["id"],
                company=target["name"],
                title=title,
                url=j.get("absolute_url", ""),
                location=location,
                posted_at=j.get("updated_at", ""),
                job_id=str(j.get("id", "")),
                # Already fetched (?content=true) and already used for eligibility - it
                # just was never handed to the tagger, so tech_stack came back empty for
                # ~99% of rows even though the text naming those skills was right here.
                description=description,
            )
            posting.compute_fingerprint()
            jobs.append(posting)
        return jobs


class LeverScraper:
    """
    Lever public API.
    GET https://api.lever.co/v0/postings/{slug}?mode=json
    Returns: [ { id, text, categories: {location}, hostedUrl } ]
    """
    BASE = "https://api.lever.co/v0/postings"

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def scrape(self, target: dict) -> list[JobPosting]:
        slug = target.get("lever_slug", "")
        if not slug and "scrape_url" in target:
            match = re.search(r"api\.lever\.co/v0/postings/([^/?#]+)", target["scrape_url"]) or re.search(r"jobs\.lever\.co/([^/?#]+)", target["scrape_url"])
            if match:
                slug = match.group(1)
        if not slug:
            slug = target["id"]
        url = f"{self.BASE}/{slug}?mode=json"
        try:
            r = await self.client.get(url, timeout=REQUEST_TIMEOUT)
            r.raise_for_status()
            data = r.json()
        except Exception as e:
            log.warning(f"[lever:{slug}] fetch error: {e}")
            return None

        jobs = []
        for j in data:
            await take_turn()
            if not isinstance(j, dict):
                continue
            title = j.get("text", "")
            cats = j.get("categories", {})
            location = join_places([cats.get("location")] + list(cats.get("allLocations") or [])) if isinstance(cats, dict) else ""
            location = with_workplace(location, j.get("workplaceType"))
            desc_text = j.get("descriptionPlain", "")
            
            lists_text_parts = []
            for list_item in j.get("lists", []):
                if isinstance(list_item, dict):
                    content = list_item.get("content", [])
                    if isinstance(content, list):
                        for item in content:
                            if isinstance(item, dict):
                                lists_text_parts.append(item.get("text", ""))
                            elif isinstance(item, str):
                                lists_text_parts.append(item)
                    elif isinstance(content, str):
                        lists_text_parts.append(content)
            lists_text = " ".join(lists_text_parts)
            
            description = (desc_text or "") + " " + lists_text
            if not is_eligible(title, location, description):
                continue
            posting = JobPosting(
                target_id=target["id"],
                company=target["name"],
                title=title,
                url=j.get("hostedUrl", ""),
                location=location,
                posted_at=str(j.get("createdAt", "")),
                job_id=str(j.get("id", "")),
                description=description,
            )
            posting.compute_fingerprint()
            jobs.append(posting)
        return jobs


class AshbyScraper:
    """
    Ashby public API.
    GET https://api.ashbyhq.com/posting-api/job-board/{slug}
    Returns: { jobPostings: [ { id, title, locationName, jobUrl, publishedAt } ] }
    """
    BASE = "https://api.ashbyhq.com/posting-api/job-board"

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def scrape(self, target: dict) -> list[JobPosting]:
        slug = target.get("ashby_slug", "")
        if not slug and "scrape_url" in target:
            match = re.search(r"posting-api/job-board/([^/?#]+)", target["scrape_url"]) or re.search(r"jobs\.ashbyhq\.com/([^/?#]+)", target["scrape_url"])
            if match:
                slug = match.group(1)
        if not slug:
            slug = target["id"]
        url = f"{self.BASE}/{slug}"
        try:
            r = await self.client.get(url, timeout=REQUEST_TIMEOUT)
            r.raise_for_status()
            data = r.json()
        except Exception as e:
            log.warning(f"[ashby:{slug}] fetch error: {e}")
            return None

        jobs = []
        # Ashby renamed the collection `jobPostings` -> `jobs` and the field
        # `locationName` -> `location`. Reading only the old names meant every Ashby
        # target returned zero rows - silently, and reported as "empty" rather than
        # broken, so the whole integration (0/8 targets, 68 live roles at Clay alone)
        # looked like a set of companies that simply weren't hiring. Accept both shapes:
        # the cost is one `or` and it survives the next rename in either direction.
        postings = data.get("jobs") or data.get("jobPostings") or []
        for j in postings:
            await take_turn()
            title = j.get("title", "")
            location = join_places([j.get("location") or j.get("locationName")] +
                                   [x.get("location") for x in j.get("secondaryLocations") or [] if isinstance(x, dict)])
            # `isRemote` is true on every hybrid role too (1,267 of 1,878 roles on nine boards, 1 January 2027), so it
            # only counts where the board gives no workplace type.
            location = with_workplace(location, j.get("workplaceType") or ("remote" if j.get("isRemote") else ""))
            description = j.get("descriptionPlain") or ""
            # Ashby exposes unlisted/draft postings on the same endpoint; they are not
            # applyable and must not reach the feed.
            if j.get("isListed") is False:
                continue
            if not is_eligible(title, location, description):
                continue
            posting = JobPosting(
                target_id=target["id"],
                company=target["name"],
                title=title,
                url=j.get("jobUrl") or j.get("applyUrl") or "",
                location=location,
                posted_at=j.get("publishedAt", ""),
                job_id=str(j.get("id", "")),
                # Real description text - drives tech_stack/YOE extraction at ingest.
                description=description,
            )
            posting.compute_fingerprint()
            jobs.append(posting)
        return jobs


class AmazonScraper:
    """
    Amazon's own careers search, which is a plain JSON endpoint and always was.
    GET https://www.amazon.jobs/en/search.json?result_limit=100&offset=N&sort=recent
    Returns: { hits: N, jobs: [ { title, job_path, location, posted_date, id_icims,
                                  description, basic_qualifications, ... } ] }

    The target used to be scrape_method `playwright_html` against
    `https://amazon.com/careers` - a marketing redirect with no postings on it, driven by
    a headless browser that then timed out. It reported "degraded", not "wrong", because
    from the pipeline's point of view a page that loads and yields nothing is a quiet
    board. ADR 015's fabricated-entry problem in its exact shape: the URL was plausible
    and never fetched. Measured 2026-09-22: this endpoint reports 10,000 hits against the
    39 active rows the old config had produced.

    `hits` saturates at 10,000 on Amazon's side, so it bounds the walk but must not be
    read as the true total.

    MAX_PAGES exists because the whole board does not fit in TARGET_TIMEOUT_SECONDS (300s)
    and a target that times out contributes NOTHING - that is exactly how `meta` and
    `nvidia` came to sit at 0 rows with six consecutive failures each. Measured
    2026-09-22: the fetch is only ~4.7s per 100-row page, but a full pass was still going
    at offset 1,700 after 280s, because the real cost is per-job enrichment (~0.16s each,
    so ~16s per page of 100). 12 pages is ~200s, which leaves headroom.

    `sort=recent` is what makes that bound honest: it reads the newest 1,200 rather than
    an arbitrary 1,200, runs are every 8 hours, and the upsert accumulates across runs.
    The trade-off is deliberate and worth writing down - roles already sitting deep in the
    board are not backfilled by this, so the number here buys freshness, not completeness.
    A smaller pass that lands beats a complete one that is thrown away.
    """
    BASE = "https://www.amazon.jobs/en/search.json"
    PAGE = 100
    MAX_PAGES = 12

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def scrape(self, target: dict) -> list[JobPosting]:
        jobs: list[JobPosting] = []
        offset, hits = 0, None
        # `search_params` narrows the walk server-side (the `amazon-india` target passes
        # normalized_country_code[]=IND). Without it the newest 1,200 roles worldwide held
        # 3 Bengaluru postings while Amazon lists ~2,000 in India (measured 2026-12-07).
        extra = target.get("search_params") or {}
        max_pages = int(target.get("max_pages") or self.MAX_PAGES)
        while True:
            params = {"result_limit": self.PAGE, "offset": offset, "sort": "recent", **extra}
            try:
                r = await self.client.get(self.BASE, params=params, timeout=REQUEST_TIMEOUT)
                r.raise_for_status()
                data = r.json()
            except Exception as e:
                if not jobs:
                    log.warning(f"[amazon] fetch error at offset {offset}: {e}")
                    return None
                # Pages already read are real roles; a later page failing stops the walk
                # short rather than throwing the board away. Same rule as Workable.
                log.warning(f"[amazon] offset {offset} failed ({e}), keeping "
                            f"{len(jobs)} roles already read")
                break

            page = data.get("jobs") or []
            if hits is None:
                hits = data.get("hits")
            if not page:
                break

            for j in page:
                title = (j.get("title") or "").strip()
                # normalized_location ("Chennai, Tamil Nadu, IND") over location
                # ("IN, TN, Chennai"), which is a code salad the location classifier
                # cannot read.
                location = (j.get("normalized_location") or j.get("location") or "").strip()
                # description_short is a teaser; the qualifications carry the YOE and
                # skill text the tagger actually needs.
                description = " ".join(filter(None, (
                    j.get("description") or "",
                    j.get("basic_qualifications") or "",
                    j.get("preferred_qualifications") or "")))
                if not is_eligible(title, location, description):
                    continue
                path = j.get("job_path") or ""
                if not path:
                    continue
                posting = JobPosting(
                    target_id=target["id"],
                    company=target["name"],
                    title=title,
                    url="https://www.amazon.jobs" + path,
                    location=location,
                    posted_at=j.get("posted_date", ""),
                    job_id=str(j.get("id_icims") or j.get("id") or ""),
                    description=description,
                )
                posting.compute_fingerprint()
                jobs.append(posting)

            offset += self.PAGE
            if len(page) < self.PAGE:
                break
            if isinstance(hits, int) and offset >= hits:
                break
            # A cursor that never ends reads as a working crawl. 10,000 is Amazon's own
            # ceiling on `hits`, so this is the walk's real bound, not a guess.
            if offset >= 10000:
                break
            if offset >= max_pages * self.PAGE:
                log.info(f"[amazon] stopping at {offset} of {hits} (newest first) - "
                         f"see MAX_PAGES")
                break
        return jobs


class WorkdayScraper:
    """
    Workday's hidden internal API. POSTs to /wday/cxs/.../jobs
    Payload: { searchText: "", limit: 20, offset: 0, appliedFacets: {} }
    Returns: { jobPostings: [ { title, locationsText, externalPath, postedOn } ] }
    
    NOTE: Workday rate-limits aggressively. Space requests 2s apart.
    Some orgs have Workday configured to block external crawlers - 
    fall back to Playwright for those.
    """

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def scrape(self, target: dict) -> list[JobPosting]:
        api_url = target.get("scrape_url", "")
        if not api_url:
            return []

        # Workday's CXS endpoint is  https://<host>/wday/cxs/<tenant>/<site>/jobs  and the
        # `externalPath` it returns ("/job/New-York/BDC-Finance-Associate_49973") is
        # relative to the *career-site* root, not the host. Joining it to the bare host
        # yields a 404 on every posting - verified live:
        #   https://blackstone.wd1.myworkdayjobs.com/job/New-York/...                -> 404
        #   https://blackstone.wd1.myworkdayjobs.com/en-US/Blackstone_Careers/job/... -> 200
        # so the <site> segment has to be carried through.
        host = api_url.split("/wday/cxs/")[0]
        base = host
        if "/wday/cxs/" in api_url:
            cxs_parts = [p for p in api_url.split("/wday/cxs/", 1)[1].split("/") if p]
            # cxs_parts == [tenant, site, "jobs"]; older configs omit the trailing "jobs"
            if len(cxs_parts) >= 2:
                tenant, site = cxs_parts[0], cxs_parts[1]
                # Workday serves career sites from two hosts with *different* roots.
                # On `<tenant>.wdN.myworkdayjobs.com` the site root is `/en-US/<site>`,
                # but on the shared `wdN.myworkdaysite.com` it is
                # `/en-US/recruiting/<tenant>/<site>` - the tenant is in the path because
                # the host no longer carries it. Using the first form on the shared host
                # produces apply links that 404, and they look specific enough that
                # `is_valid_job_url` passes them, so the breakage reaches the user.
                if "myworkdaysite.com" in host:
                    base = f"{host}/en-US/recruiting/{tenant}/{site}"
                else:
                    base = f"{host}/en-US/{site}"

        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        # Some Workday tenants require CSRF token - try to fetch it from the tenant page
        csrf_token = None
        try:
            csrf_resp = await self.client.get(
                base,
                headers={
                    "User-Agent": BOT_UA,
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Accept-Language": "en-US,en;q=0.9",
                },
                timeout=10,
                follow_redirects=True,
            )
            # Workday sets CALYPSO_CSRF_TOKEN in cookies
            csrf_token = csrf_resp.cookies.get("CALYPSO_CSRF_TOKEN")
            if csrf_token:
                headers["X-Calypso-CSRF-Token"] = csrf_token
        except Exception:
            pass  # CSRF fetch failed, proceed without it



        search_texts = role_search_terms()

        jobs: list[JobPosting] = []
        seen_fingerprints = set()

        limit = 20

        # Stop before the hard per-target timeout, which would discard every page read. The clock is
        # read again after the wait for a slot: 8 pages x 6 boards at the widest gap is a line of over
        # five minutes, so a page let in at 250 s used to run past 300 s. 167 of 471 boards ended
        # every read that way for weeks, and saved no resume cursor either (2027-01-01).
        deadline = time.monotonic() + target_timeout(target) * 0.85

        async def fetch_page(offset: int, _retried: int = 0, _net_tries: int = 0):
            if time.monotonic() >= deadline:
                mark_read_incomplete(WORKDAY_BUDGET_SPENT)
                return None
            payload = {"searchText": query_text, "limit": limit,
                       "offset": offset, "appliedFacets": {}}
            try:
                if not await workday_pace(deadline, first=offset == 0):
                    mark_read_incomplete(WORKDAY_BUDGET_SPENT)
                    return None
                async with workday_gate():
                    if time.monotonic() >= deadline:
                        mark_read_incomplete(WORKDAY_BUDGET_SPENT)
                        return None
                    r = await self.client.post(
                        api_url, json=payload, headers=headers, timeout=REQUEST_TIMEOUT)
                workday_feedback(r.status_code == 429)
                if r.status_code in (403, 429):
                    if r.status_code == 429:
                        workday_cool_down(5.0 * (_retried + 1))
                    # One retry, honouring Retry-After when the server names a wait -
                    # nvidia.wd5.myworkdayjobs.com in particular is a 2,000+ role board
                    # walked at WORKDAY_PAGE_CONCURRENCY=8 concurrent requests, which is
                    # exactly the shape of traffic a 429 exists to catch. Giving up on
                    # the FIRST 429 threw away real, already-fetched pages for nothing -
                    # a brief backoff is cheap against the 300s per-target budget, and a
                    # page that still fails after it is a real, not transient, block.
                    #
                    # 2026-12-02: ~100 boards went degraded in one run, all "rate limited
                    # at offset 0/20/40": one retry is not enough when many Workday
                    # tenants are walked from one IP in the same minute. Three retries
                    # with growing waits (2s, 6s, 14s) stay well inside the 300s budget.
                    if _retried < WORKDAY_429_RETRIES:
                        # Capped: never eat the whole per-target budget.
                        wait = round(retry_wait(r.headers, 2.0 * (2 ** _retried) + 2.0 * _retried, 20.0), 1)
                        log.warning(f"[workday:{target['id']}] rate limited ({r.status_code}) "
                                    f"at offset {offset}, retry {_retried + 1}/{WORKDAY_429_RETRIES} after {wait}s")
                        await asyncio.sleep(wait)
                        return await fetch_page(offset, _retried=_retried + 1)
                    log.warning(f"[workday:{target['id']}] rate limited ({r.status_code}) "
                                f"at offset {offset} again after backoff - giving up on this page")
                    mark_read_incomplete(f"workday page at offset {offset} rate limited")
                    return None
                r.raise_for_status()
                return r.json()
            except Exception as e:
                # "Server disconnected without response" under load dropped whole pages of
                # 1,000+ role boards (northrop, micron, genpact, ...): retry the transport
                # failure itself twice before calling the read incomplete.
                if isinstance(e, httpx.TransportError) and _net_tries < 2:
                    await asyncio.sleep(1.5 * (_net_tries + 1))
                    return await fetch_page(offset, _retried, _net_tries + 1)
                log.warning(f"[workday:{target['id']}] fetch error at offset {offset}: {e}")
                # The rows on this page are still on the board; we just didn't read them.
                # Keep what the other pages returned, but the read is not the whole board.
                mark_read_incomplete(f"workday page at offset {offset} failed: {e}"[:200])
                return None

        def collect(postings):
            note_read(fetched=len(postings))
            for j in postings:
                title = j.get("title", "")
                location = j.get("locationsText", "")
                if not is_location_placeholder(location):        # "3 Locations" is replaced from the posting later
                    location = with_workplace(location, j.get("remoteType"))
                if not is_eligible(title, location):
                    continue
                path = j.get("externalPath", "")
                job_url = f"{base}{path}" if path else ""
                posting = JobPosting(
                    target_id=target["id"],
                    company=target["name"],
                    title=title,
                    url=job_url,
                    location=location,
                    posted_at=j.get("postedOn", ""),
                    job_id=j.get("bulletFields", [""])[0] if j.get("bulletFields") else "",
                )
                posting.compute_fingerprint()
                if posting.fingerprint not in seen_fingerprints:
                    seen_fingerprints.add(posting.fingerprint)
                    jobs.append(posting)

        for query_text in search_texts:
            # Page one is fetched alone because it is the only one that tells us anything:
            # Workday reports the catalogue size *only* on the first page (every later
            # response carries `total: 0`) and it keeps serving full 20-row pages past the
            # end of the catalogue rather than a short one - measured on CrowdStrike, 440
            # roles, yet offset=440 still returns 20. So "short page" and "empty page"
            # never fire, and since the rows past the end are duplicates that the
            # fingerprint check discards, `len(jobs)` stops growing and
            # MAX_JOBS_PER_TARGET is never reached either. Without `total` the loop cannot
            # terminate at all: it ran to the 90s hard timeout and the target was recorded
            # as a timeout with zero rows.
            first = await fetch_page(0)
            if not first:
                continue
            postings = first.get("jobPostings") or []
            if not postings:
                continue
            collect(postings)

            reported = first.get("total")
            total = reported if isinstance(reported, int) and reported > 0 else None
            if total is not None:
                note_read(reported=total)
            if total is None or len(postings) < limit:
                continue

            # `max_jobs` in targets.json raises the cap for one employer whose catalogue is
            # genuinely larger (CVS Health: 19,807 roles, ~1,000 pages at 20/page).
            cap = int(target.get("max_jobs") or MAX_JOBS_PER_TARGET)
            wanted = min(total, cap)
            if total > cap:
                log.info(f"[workday:{target['id']}] capping at {cap} "
                         f"of {total} roles (per-target cap)")
                # A capped read is a partial read: the roles past the cap are live.
                mark_read_incomplete(f"capped at {cap} of {total} roles")
                note_read(capped=True)
            offsets = list(range(limit, wanted, limit))
            if not offsets:
                continue
            # Resume cursor: pages a previous run could not read (429, time budget) go first.
            # Without it the same tail of a big board lost the race every run and was never
            # read; with it each run advances, so a board too big for one budget converges.
            state_key = f"workday:{target['id']}"
            owed = set(custom_site_reader.load_state(state_key).get("failed", []))
            offsets.sort(key=lambda o: (o not in owed, o))
            failed: set[int] = set()

            # Workday caps `limit` at 20 (50 and 100 return HTTP 400 - measured), so deep
            # coverage is unavoidably many requests: 1,200 roles is 60 of them. Sequentially
            # that is ~90s of round trips plus 24s of courtesy sleep, which does not fit in
            # the 90s per-target budget - Citi and CVS Health timed out with nothing even
            # after the termination fix above. The pages are independent (pure offsets), so
            # they are fetched concurrently instead, bounded so one tenant cannot open
            # sixty sockets at once.
            sem = asyncio.Semaphore(WORKDAY_PAGE_CONCURRENCY)

            async def one(off: int):
                async with sem:
                    page = await fetch_page(off)
                    if not page:
                        failed.add(off)
                    return page

            for page in await asyncio.gather(*(one(o) for o in offsets)):
                if page:
                    collect(page.get("jobPostings") or [])
            try:
                custom_site_reader.save_state(state_key, {"failed": sorted(failed)})
            except OSError:
                pass

        return jobs


class GoogleCareersScraper:
    """
    Google's semi-public careers API.
    GET https://careers.google.com/api/jobs/jobs-v1/search/?q=intern&location=India&num=20&start=0
    Returns: { jobs: [ { title, apply_url, locations, date_added } ] }
    """

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def scrape(self, target: dict) -> list[JobPosting]:
        base = "https://careers.google.com/api/jobs/jobs-v1/search/"
        # Previously also hardcoded "software" into every query, so no non-engineering
        # Google role could ever be indexed regardless of SCRAPE_ROLE_TYPE.
        queries = role_search_terms()

        jobs: list[JobPosting] = []
        seen_fingerprints = set()

        for q in queries:
            start = 0
            num = 20
            while True:
                params = {
                    "q": q,
                    "location": "India",
                    "num": num,
                    "start": start,
                }
                try:
                    r = await self.client.get(base, params=params, timeout=REQUEST_TIMEOUT)
                    r.raise_for_status()
                    data = r.json()
                except Exception as e:
                    log.warning(f"[google_careers] fetch error: {e}")
                    if start == 0:
                        break
                    break

                batch = data.get("jobs", [])
                if not batch:
                    break

                for j in batch:
                    title = j.get("title", "")
                    location = ", ".join(j.get("locations", []))
                    if not is_eligible(title, location):
                        continue
                    posting = JobPosting(
                        target_id=target["id"],
                        company=target["name"],
                        title=title,
                        url=j.get("apply_url", ""),
                        location=location,
                        posted_at=j.get("date_added", ""),
                    )
                    posting.compute_fingerprint()
                    if posting.fingerprint not in seen_fingerprints:
                        seen_fingerprints.add(posting.fingerprint)
                        jobs.append(posting)

                if len(batch) < num:
                    break
                start += num
                await asyncio.sleep(1)

        return jobs


class SmartRecruitersScraper:
    """
    SmartRecruiters public API.
    GET https://api.smartrecruiters.com/v1/companies/{company_id}/postings
    Returns: { content: [ { id, name, company: {identifier}, location: {city, country, fullLocation}, releasedDate } ] }
    """
    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def scrape(self, target: dict) -> list[JobPosting]:
        company_id = target.get("smartrecruiters_id", "")
        if not company_id and "scrape_url" in target:
            match = re.search(r"api\.smartrecruiters\.com/v1/companies/([^/]+)", target["scrape_url"]) or re.search(r"careers\.smartrecruiters\.com/([^/?#]+)", target["scrape_url"])
            if match:
                company_id = match.group(1)
        if not company_id:
            company_id = target["id"]

        # SmartRecruiters caps a page at 100 and this never paginated, so every large
        # employer was silently truncated at exactly 100 roles: ServiceNow 539 -> 100,
        # Arista 225 -> 100, Sodexo 136 -> 100. The tell was that *every* SR target
        # returned precisely 100 while Greenhouse targets returned their true counts.
        base = f"https://api.smartrecruiters.com/v1/companies/{company_id}/postings"
        content = []
        offset, page = 0, 100
        while len(content) < MAX_JOBS_PER_TARGET:
            data, err = None, None
            for attempt in range(3):   # a throttled/dropped page under scrape load is transient (tieto2: 406 -> 32 via fallback)
                try:
                    r = await self.client.get(f"{base}?limit={page}&offset={offset}",
                                              timeout=REQUEST_TIMEOUT)
                    r.raise_for_status()
                    data = r.json()
                    break
                except Exception as e:
                    err = e
                    await asyncio.sleep(2 * (attempt + 1))
            if data is None:
                log.warning(f"[smartrecruiters:{company_id}] fetch error: {err!r}")
                if offset == 0:
                    return None          # nothing fetched at all - a real failure
                mark_read_incomplete(f"smartrecruiters page at offset {offset} failed")
                break                    # keep what we already have
            batch = data.get("content") or []
            content.extend(batch)
            total = data.get("totalFound")
            if len(batch) < page or (total is not None and len(content) >= total):
                break
            if read_time_up("smartrecruiters"):
                break
            if len(content) >= MAX_JOBS_PER_TARGET:
                stopped_at_cap(f"smartrecruiters:{company_id}", total)
                break
            offset += page
            await asyncio.sleep(0.3)

        jobs = []
        foreign = 0
        for j in content:
            title = j.get("name", "")
            loc_data = j.get("location", {})
            # Both flags false is the vendor's default, not a statement that the role is on site.
            location = with_workplace(loc_data.get("fullLocation", loc_data.get("city", "")),
                                      "hybrid" if loc_data.get("hybrid") else "remote" if loc_data.get("remote") else "")

            # A posting that belongs to another SmartRecruiters company is not this
            # employer's role, whichever feed returned it. The API has served other
            # companies' postings under a board (optimus-prime, visteon, segger, prodrive).
            # We filed them under this target's name, discovery turned each foreign URL
            # into a new board under that same wrong name, and the 2026-10-11 scrape put
            # ~40,000 roles from Intermarche, Greene King, JYSK and Inetum under
            # "Optimus Prime" and "Visteon".
            comp_ident = (j.get("company") or {}).get("identifier") or company_id
            if comp_ident.lower() != company_id.lower():
                foreign += 1
                continue

            if not is_eligible(title, location):
                continue

            job_id = str(j.get("id", ""))
            job_url = f"https://jobs.smartrecruiters.com/{comp_ident}/{job_id}"

            posting = JobPosting(
                target_id=target["id"],
                company=target["name"],
                title=title,
                url=job_url,
                location=location,
                posted_at=j.get("releasedDate", ""),
                job_id=job_id,
            )
            posting.compute_fingerprint()
            jobs.append(posting)
        if foreign:
            log.warning(f"[smartrecruiters:{company_id}] dropped {foreign} postings "
                        "that belong to other SmartRecruiters companies")
        return jobs


class EightfoldScraper:
    """
    Eightfold.ai public job board API.
    """
    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def scrape(self, target: dict) -> list[JobPosting]:
        scrape_url = target.get("scrape_url", "")
        if not scrape_url:
            return []
        import urllib.parse
        netloc = urllib.parse.urlparse(scrape_url).netloc
        if not netloc:
            netloc = f"{target['id']}.eightfold.ai"
        
        tenant = netloc.split(".")[0]
        domain = target.get("eightfold_domain") or f"{tenant}.com"

        queries = role_search_terms()

        # Build paths for each query.
        #
        # `domain` is required on BOTH endpoints, not just pcsx. Without it the v2/jobs
        # endpoint ignores `num` and serves its default page of 10 - Netflix's board has
        # 511 roles and returned exactly 10, which reads like a tiny employer rather than
        # a truncated response.
        paths = []
        for q in queries:
            paths.append((f"https://{netloc}/api/apply/v2/jobs", {"domain": domain, "query": q, "num": 100}))
            paths.append((f"https://{netloc}/api/pcsx/search", {"domain": domain, "query": q, "num": 100}))

        jobs = []
        seen_fingerprints = set()
        for base_url, base_params in paths:
            start, num = 0, 100
            jobs_found = []
            api_failed = False
            while True:
                params = base_params.copy()
                params["start"] = start
                try:
                    r = await self.client.get(base_url, params=params, timeout=REQUEST_TIMEOUT)
                    if r.status_code in (403, 429):
                        # Try to add Referer header
                        headers = {"Referer": f"https://{netloc}/careers"}
                        r = await self.client.get(base_url, params=params, headers=headers, timeout=REQUEST_TIMEOUT)
                    
                    if r.status_code in (403, 429):
                        log.warning(f"[eightfold:{netloc}] rate limited/forbidden ({r.status_code}) on {base_url}")
                        api_failed = True
                        if start:
                            mark_read_incomplete(f"eightfold page at offset {start} returned {r.status_code}")
                        break
                    r.raise_for_status()
                    res_json = r.json()
                except Exception as e:
                    api_failed = True
                    if start:
                        mark_read_incomplete(f"eightfold page at offset {start} failed: {type(e).__name__}")
                    break

                if "pcsx/search" in base_url:
                    data = res_json.get("data", {})
                    batch = data.get("positions", [])
                else:
                    batch = res_json.get("positions", [])

                if not batch:
                    break

                for j in batch:
                    title = j.get("name", "")
                    location = j.get("location", "")
                    locs = j.get("locations", [])
                    if locs and isinstance(locs, list):
                        location = ", ".join(locs)
                    location = with_workplace(location, j.get("workLocationOption") or j.get("work_location_option"))
                    if not is_eligible(title, location):
                        continue
                    job_url = j.get("canonicalPositionUrl") or j.get("positionUrl")
                    if job_url and job_url.startswith("/"):
                        job_url = f"https://{netloc}{job_url}"
                    if not job_url:
                        job_url = f"https://{netloc}/careers/job/{j.get('id')}"

                    posted_at = str(j.get("t_create") or j.get("creationTs") or "")
                    posting = JobPosting(
                        target_id=target["id"],
                        company=target["name"],
                        title=title,
                        url=job_url,
                        location=location,
                        posted_at=posted_at,
                        job_id=str(j.get("id", "")),
                    )
                    posting.compute_fingerprint()
                    if posting.fingerprint not in seen_fingerprints:
                        seen_fingerprints.add(posting.fingerprint)
                        jobs_found.append(posting)

                # Advance by what the page actually returned, not by what we asked for.
                # Eightfold caps `v2/jobs` at 10 rows however large `num` is, so asking
                # for 100 and then treating a 10-row page as "the last page" ended the
                # scrape after one request: Netflix reports count=511 and returned
                # exactly 10, which reads like a small employer rather than a truncation.
                total = res_json.get("count") or (res_json.get("data") or {}).get("count")
                start += len(batch)
                if isinstance(total, int) and start >= total:
                    break
                if len(jobs_found) >= MAX_JOBS_PER_TARGET:
                    stopped_at_cap(f"eightfold:{netloc}", total)
                    break
                if read_time_up("eightfold"):
                    break
                await asyncio.sleep(0.4)

            # A later page failing must not discard the pages that succeeded; only a
            # first-page failure means the source is broken.
            if not api_failed or jobs_found:
                jobs.extend(jobs_found)

        return jobs


class JibeScraper:
    """
    Jibe's public JSON API (used by join.atlassian.com).
    GETs to {scrape_url}
    Params: page=N, limit=100
    """
    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def scrape(self, target: dict) -> list[JobPosting]:
        scrape_url = target.get("scrape_url", "")
        if not scrape_url:
            return []

        jobs = []
        seen_fingerprints = set()
        page = 1
        limit = 100
        api_failed = False
        jobs_found = []

        headers = {
            "User-Agent": BOT_UA,
            "Accept": "application/json",
            "Referer": target.get("careers_url") or target["scrape_url"]
        }

        while True:
            params = {"page": page, "limit": limit}
            try:
                r = await self.client.get(scrape_url, params=params, headers=headers, timeout=REQUEST_TIMEOUT)
                if r.status_code in (403, 429):
                    log.warning(f"[jibe:{target['id']}] rate limited/forbidden ({r.status_code}) on {scrape_url}")
                    api_failed = True
                    break
                r.raise_for_status()
                res_json = r.json()
            except Exception as e:
                log.warning(f"[jibe:{target['id']}] request failed: {e}")
                api_failed = True
                break

            batch = res_json.get("jobs", [])
            if not batch:
                break

            for item in batch:
                j = item.get("data", {})
                title = j.get("title", "")
                city = j.get("city", "")
                country = j.get("country", "")
                location = j.get("location_name") or f"{city}, {country}"
                
                desc = j.get("description", "") or j.get("qualifications", "") or j.get("responsibilities", "")

                if not is_eligible(title, location, desc):
                    continue

                job_url = j.get("meta_data", {}).get("canonical_url") or j.get("apply_url")
                if not job_url:
                    job_url = urllib.parse.urljoin(scrape_url, f"/jobs/{j.get('slug')}")     # the employer's own site, never another's

                posted_at = j.get("posted_date") or j.get("create_date")
                posting = JobPosting(
                    target_id=target["id"],
                    company=target["name"],
                    title=title,
                    url=job_url,
                    location=location,
                    posted_at=posted_at,
                    job_id=str(j.get("slug") or j.get("req_id") or ""),
                    description=desc,
                )
                posting.compute_fingerprint()
                if posting.fingerprint not in seen_fingerprints:
                    seen_fingerprints.add(posting.fingerprint)
                    jobs_found.append(posting)

            if len(batch) < limit:
                break
            page += 1
            await asyncio.sleep(0.5)

        if not api_failed:
            jobs.extend(jobs_found)

        return jobs


class TalentBrewScraper:
    """
    Radancy/TalentBrew search results JSON API.
    GETs to {scrape_url}&Keywords=&RecordsPerPage=100
    """
    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def scrape(self, target: dict) -> list[JobPosting]:
        scrape_url = target.get("scrape_url", "")
        if not scrape_url:
            return []

        import urllib.parse
        from bs4 import BeautifulSoup
        import re

        parsed = urllib.parse.urlparse(scrape_url)
        base_url = f"{parsed.scheme}://{parsed.netloc}"

        headers = {
            "User-Agent": BOT_UA,
            "Accept": "application/json",
            "Referer": target.get("careers_url") or f"{parsed.scheme}://{parsed.netloc}/search-jobs"
        }

        jobs: list[JobPosting] = []
        seen_fingerprints = set()

        # TalentBrew serves 100 rows a page and pages with `CurrentPage`. Only the first
        # page was ever fetched, so a large employer was truncated to whatever fitted in
        # it: Intuit and Comcast list thousands of roles and were contributing 81 and 33.
        page = 1
        try:
            while True:
                url = (f"{scrape_url}&Keywords=&RecordsPerPage=100&CurrentPage={page}")
                r = await self.client.get(url, headers=headers, timeout=REQUEST_TIMEOUT)
                if r.status_code != 200:
                    log.warning(f"[talentbrew:{target['id']}] error status {r.status_code} on {url}")
                    return None if page == 1 else jobs
                data = r.json()
                html = data.get("results", "")
                if not html:
                    break

                soup = BeautifulSoup(html, "html.parser")
                before = len(seen_fingerprints)
                for a in soup.find_all("a"):
                    href = a.get("href") or ""
                    if not href.startswith("/job/"):
                        continue
                    title = a.get_text(strip=True)
                    if not title:
                        continue

                    # Find location in parent li elements
                    li = a.find_parent("li")
                    location = ""
                    if li:
                        loc_span = li.find("span", class_=re.compile("location|loc", re.I))
                        if loc_span:
                            location = loc_span.get_text(strip=True)
                        else:
                            loc_span = li.find(class_=re.compile("location|loc", re.I))
                            if loc_span:
                                location = loc_span.get_text(strip=True)

                    full_url = f"{base_url}{href}"
                    job_id = href.split("/")[-1]

                    if not is_eligible(title, location, ""):
                        continue

                    posting = JobPosting(
                        target_id=target["id"],
                        company=target["name"],
                        title=title,
                        url=full_url,
                        location=location,
                        posted_at=date.today(),
                        job_id=job_id,
                    )
                    posting.compute_fingerprint()
                    if posting.fingerprint not in seen_fingerprints:
                        seen_fingerprints.add(posting.fingerprint)
                        jobs.append(posting)

                # A page that adds nothing new means the end (or a tenant that ignores
                # CurrentPage and repeats page one for ever).
                if len(seen_fingerprints) == before:
                    break
                if len(jobs) >= MAX_JOBS_PER_TARGET:
                    stopped_at_cap(f"talentbrew:{target['id']}")
                    break
                page += 1
                await asyncio.sleep(0.3)

        except Exception as e:
            log.warning(f"[talentbrew:{target['id']}] scrape failed: {e}")

        return jobs


class JobsynScraper:
    """
    Jobsyn / DirectEmployers "<employer>.jobs" career sites (Jacobs, and many more).
    The site is a Nuxt shell over a public JSON API that is keyed by the Host header:
    GET https://prod-search-api.jobsyn.org/api/v1/solr/search?q=&offset=N  with
    `x-origin: <host>`. The API serves 10 rows a page whatever `num_items` says.

    target: scrape_url = the site (https://jacobs.jobs/), scrape_method `jobsyn_api`.
    A job's page is {site}/{city-st}/{title_slug}/{guid}/job/. Optional `max_jobs` raises
    MAX_JOBS_PER_TARGET for one large board (pair it with `timeout_seconds`).
    """
    API = "https://prod-search-api.jobsyn.org/api/v1/solr/search"
    PAGE = 10
    # Twenty at once drew thousands of 429s a week, and the three jobsyn targets share an IP.
    BATCH = 4
    RETRIES = 4

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def _page(self, host: str, offset: int):
        for attempt in range(self.RETRIES + 1):
            r = await self.client.get(self.API, params={"q": "", "offset": offset},
                                      headers={"x-origin": host, "Accept": "application/json"},
                                      timeout=REQUEST_TIMEOUT)
            if r.status_code != 429 or attempt == self.RETRIES:
                break
            await asyncio.sleep(retry_wait(r.headers, 2.0 * 2 ** attempt, 30.0))
        r.raise_for_status()
        return r.json()

    async def scrape(self, target: dict) -> list[JobPosting]:
        import urllib.parse
        site = target.get("scrape_url", "")
        host = urllib.parse.urlparse(site).netloc
        if not host:
            return []
        try:
            first = await self._page(host, 0)
        except Exception as e:
            log.warning(f"[jobsyn:{target['id']}] fetch error: {e}")
            return None
        listed = int((first.get("pagination") or {}).get("total") or 0)
        total = min(listed, int(target.get("max_jobs") or MAX_JOBS_PER_TARGET))
        if listed > total:
            mark_read_incomplete(f"jobsyn board lists {listed}, read capped at {total}")
            note_read(capped=True)
        pages = [first] + [None] * (len(range(self.PAGE, total, self.PAGE)))
        offsets = list(range(self.PAGE, total, self.PAGE))
        # Stop before the hard per-target timeout, which would discard every row read.
        deadline = time.monotonic() + target_timeout(target) * 0.85
        for i in range(0, len(offsets), self.BATCH):
            if time.monotonic() >= deadline:
                mark_read_incomplete(f"jobsyn time budget spent, {len(offsets) - i} pages unread")
                break
            chunk = offsets[i:i + self.BATCH]
            res = await asyncio.gather(*[self._page(host, o) for o in chunk], return_exceptions=True)
            for o, d in zip(chunk, res):
                if isinstance(d, Exception):
                    log.warning(f"[jobsyn:{target['id']}] offset {o} failed: {d}")
                    mark_read_incomplete("jobsyn page failed")
                else:
                    pages[o // self.PAGE] = d

        rows = [j for d in pages for j in (d or {}).get("jobs", [])]
        note_read(reported=listed, fetched=len(rows))
        return self.parse(rows, target, host)

    @staticmethod
    def parse(rows: list, target: dict, host: str) -> list[JobPosting]:
        jobs: list[JobPosting] = []
        seen: set[str] = set()
        for j in rows:
            guid = j.get("guid") or ""
            title = (j.get("title_exact") or "").strip()
            if not guid or not title or guid in seen:
                continue
            seen.add(guid)
            location = j.get("location_exact") or ""
            description = j.get("description") or ""
            if not is_eligible(title, location, description):
                continue
            city = re.sub(r"[^a-z0-9]+", "-", f"{j.get('city_exact') or ''}-{j.get('state_short') or ''}".lower()).strip("-") or "jobs"
            posting = JobPosting(
                target_id=target["id"],
                company=target["name"],
                title=title,
                url=f"https://{host}/{city}/{j.get('title_slug') or 'job'}/{guid}/job/",
                location=location,
                posted_at=(j.get("date_new") or j.get("date_added") or "")[:10],
                job_id=str(j.get("reqid") or guid),
                description=description,
            )
            posting.compute_fingerprint()
            jobs.append(posting)
        return jobs


class GreyOrangeScraper:
    """
    GreyOrange's custom WordPress AJAX jobs API.
    POSTs to {scrape_url} with action=go_fetch_jobs&page={page}
    """
    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def scrape(self, target: dict) -> list[JobPosting]:
        scrape_url = target.get("scrape_url", "")
        if not scrape_url:
            return []

        jobs: list[JobPosting] = []
        seen_fingerprints = set()
        page = 1

        headers = {
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
            "User-Agent": BOT_UA,
        }

        while True:
            payload = {
                "action": "go_fetch_jobs",
                "page": page
            }
            try:
                r = await self.client.post(scrape_url, data=payload, headers=headers, timeout=REQUEST_TIMEOUT)
                if r.status_code != 200:
                    log.warning(f"[greyorange:{target['id']}] error status {r.status_code} on {scrape_url}")
                    break
                
                res_json = r.json()
                if not res_json.get("success"):
                    break

                batch = res_json.get("data", {}).get("jobs", [])
                if not batch:
                    break

                for j in batch:
                    title = j.get("jobTitle") or ""
                    loc = j.get("location") or ""
                    url_slug = j.get("jobUrl") or ""
                    job_id = j.get("id") or ""

                    if not title or not url_slug:
                        continue

                    full_url = f"https://careers.greyorange.com/greyorange/jobview/{url_slug}"

                    if not is_eligible(title, loc, ""):
                        continue

                    posted_at_str = j.get("createdDate") or ""
                    posted_at = date.today()
                    if posted_at_str:
                        try:
                            # format: 2025-11-18T18:52:00.000+05:30
                            posted_at = date.fromisoformat(posted_at_str.split("T")[0])
                        except Exception:
                            pass

                    posting = JobPosting(
                        target_id=target["id"],
                        company=target["name"],
                        title=title,
                        url=full_url,
                        location=loc,
                        posted_at=posted_at,
                        job_id=str(job_id),
                    )
                    posting.compute_fingerprint()
                    if posting.fingerprint not in seen_fingerprints:
                        seen_fingerprints.add(posting.fingerprint)
                        jobs.append(posting)

                if len(batch) < res_json.get("data", {}).get("pageSize", 10):
                    break
                page += 1
                await asyncio.sleep(0.5)

            except Exception as e:
                log.warning(f"[greyorange:{target['id']}] scrape failed: {e}")
                break

        return jobs


class CohesityScraper:
    """
    Cohesity's public JSON API.
    GETs to https://www.cohesity.com/bin/cohesity/open-positions/
    """
    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def scrape(self, target: dict) -> list[JobPosting]:
        scrape_url = target.get("scrape_url", "")
        if not scrape_url:
            return []

        try:
            r = await self.client.get(scrape_url, timeout=REQUEST_TIMEOUT)
            r.raise_for_status()
            res_json = r.json()
        except Exception as e:
            log.warning(f"[cohesity] request failed: {e}")
            return []

        job_data = res_json.get("job_data", {})
        jobs = []
        seen_fingerprints = set()

        for dept, list_jobs in job_data.items():
            for j in list_jobs:
                title = j.get("title", "")
                primary_loc = j.get("primaryLocation", "")
                country = j.get("country", "")
                location = primary_loc or country

                if not is_eligible(title, location):
                    continue

                job_url = j.get("jobUrl", "")
                job_id = j.get("req_id") or j.get("JobID", "")

                posting = JobPosting(
                    target_id=target["id"],
                    company=target["name"],
                    title=title,
                    url=job_url,
                    location=location,
                    posted_at=None,
                    job_id=str(job_id),
                )
                posting.compute_fingerprint()
                if posting.fingerprint not in seen_fingerprints:
                    seen_fingerprints.add(posting.fingerprint)
                    jobs.append(posting)

        return jobs


def phenom_job_url(careers_url: str, job_id) -> str:
    """A role's own page on the employer's Phenom site, for the boards that send no applyUrl ("" when it cannot be known).
    It was once built on Cisco's site for every employer: 3,000 roles of five others led to a dead Cisco page."""
    m = re.match(r"(https?://[^/?#]+)((?:/[a-z]+/[a-z]{2}(?=/|$))?)", (careers_url or "").strip())
    return f"{m.group(1)}{m.group(2) or '/global/en'}/job/{job_id}" if m and job_id else ""


class PhenomPeopleScraper:
    """
    Phenom People public widgets API.
    POSTs to {scrape_url}
    """
    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def scrape(self, target: dict) -> list[JobPosting]:
        scrape_url = target.get("scrape_url", "")
        if not scrape_url:
            return []

        ref_num = target.get("ref_num")
        if not ref_num:
            log.warning(f"[phenom:{target['id']}] ref_num missing, falling back to Playwright HTML")
            return None

        jobs = []
        seen_fingerprints = set()
        offset = 0
        limit = 100
        api_failed = False
        jobs_found = []

        headers = {
            "User-Agent": BOT_UA,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Referer": target.get("careers_url") or scrape_url
        }

        while True:
            payload = {
                "sortBy": "",
                "subsearch": "",
                "from": offset,
                "jobs": True,
                "counts": True,
                "all_fields": ["category", "raasJobRequisitionType", "country", "state", "city", "type", "RemoteType"],
                "pageName": "search-results",
                "size": limit,
                "clearAll": False,
                "isSliderEnable": False,
                "pageId": "page4",
                "siteType": "external",
                "keywords": "",
                "global": True,
                "selected_fields": {},
                "lang": "en_global",
                "deviceType": "desktop",
                "country": "global",
                "refNum": ref_num,
                "ddoKey": "refineSearch"
            }

            # Phenom tenants share infrastructure, so several of our targets hitting it at
            # once get throttled - STERIS returns 611 roles alone and 4 alongside its
            # peers. Backing off recovers it; giving up on the first 429 does not.
            res_json = None
            for attempt in range(4):
                try:
                    r = await self.client.post(scrape_url, json=payload, headers=headers,
                                               timeout=REQUEST_TIMEOUT)
                    if r.status_code in (403, 429):
                        if attempt < 3:
                            await asyncio.sleep(2 ** attempt)
                            continue
                        log.warning(f"[phenom:{target['id']}] rate limited/forbidden "
                                    f"({r.status_code}) on {scrape_url} after {attempt + 1} tries")
                        break
                    r.raise_for_status()
                    res_json = r.json()
                    break
                except Exception as e:
                    if attempt < 3:
                        await asyncio.sleep(2 ** attempt)
                        continue
                    log.warning(f"[phenom:{target['id']}] request failed: {e}")
                    break

            if res_json is None:
                # Only a failure on the *first* page is a failed scrape. Throwing away
                # several hundred roles already fetched because page nine was throttled
                # is strictly worse than returning them.
                if offset == 0:
                    api_failed = True
                else:
                    mark_read_incomplete(f"phenom page at offset {offset} failed")
                break

            refine_search = res_json.get("refineSearch", {})
            data = refine_search.get("data", {})
            batch = data.get("jobs", [])
            if not batch:
                break

            for j in batch:
                title = j.get("title", "")
                city = j.get("city", "")
                state = j.get("state", "")
                country = j.get("country", "")
                location = j.get("cityStateCountry") or f"{city}, {state}, {country}"
                
                desc = j.get("descriptionTeaser", "")

                if not is_eligible(title, location, desc):
                    continue

                job_url = j.get("applyUrl") or phenom_job_url(target.get("careers_url") or scrape_url, j.get("jobId") or j.get("jobSeqNo"))
                posted_at = j.get("postedDate") or j.get("dateCreated")
                posting = JobPosting(
                    target_id=target["id"],
                    company=target["name"],
                    title=title,
                    url=job_url,
                    location=location,
                    posted_at=posted_at,
                    job_id=str(j.get("reqId") or j.get("jobId") or j.get("jobSeqNo") or ""),
                    description=desc,
                )
                posting.compute_fingerprint()
                if posting.fingerprint not in seen_fingerprints:
                    seen_fingerprints.add(posting.fingerprint)
                    jobs_found.append(posting)

            total_hits = refine_search.get("totalHits", 0)
            offset += limit
            if offset >= total_hits or len(batch) < limit:
                break
            # Every other paginating source here is bounded; this one was not, so a very
            # large tenant ran until the per-target timeout and lost everything it had
            # already fetched. DHL's DPDHGLOBAL is the case that found it.
            if len(jobs_found) >= MAX_JOBS_PER_TARGET:
                stopped_at_cap(f"phenom:{target['id']}", total_hits)
                break
            if read_time_up("phenom"):
                break

            await asyncio.sleep(0.5)

        if not api_failed:
            jobs.extend(jobs_found)

        return jobs


class ICIMSScraper:
    """iCIMS Career Sites (`careers.<company>.com`, backed by `*.icims.com`).

    iCIMS is one of the most widely deployed ATSs among large employers and had no scraper
    here, so every target on it fell through to the generic Playwright path: AMD, Booking,
    Avalara, Publicis Sapient and Reliance among them.

    The classic `*.icims.com/jobs/search` portal serves an empty shell to a plain fetch,
    which is why this looked unscrapeable. The modern Career Site in front of it exposes a
    clean JSON API on the *company's own* host - `/api/jobs?page=N&limit=100` - carrying
    `totalCount` and a full record per role. `limit` caps at 100 (200 returns HTTP 422).
    """

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    # Path prefix the tenant serves its job pages under. It varies - AMD, Garmin, Avalara
    # and Brother use `/careers-home/jobs/<id>`, Booking uses `/jobs/<id>` - so it is
    # probed once per target rather than assumed.
    JOB_PATH_CANDIDATES = ("careers-home/jobs", "jobs", "careers/jobs")

    @staticmethod
    def _api_base(target: dict) -> str:
        raw = target.get("scrape_url") or target.get("careers_url") or ""
        parts = urllib.parse.urlparse(raw)
        if not parts.netloc:
            return ""
        return f"{parts.scheme}://{parts.netloc}/api/jobs"

    async def _job_path(self, origin: str, sample_id: str, headers: dict) -> str:
        """Which public job-page path this tenant uses.

        The API's own `apply_url` points at `<tenant>.icims.com/jobs/<id>/login` - a login
        wall, not the posting. Sending applicants there is a dead end that still looks
        like a valid per-role link, so the company's own careers-site page is used instead
        and its path is confirmed against a real job id before any URL is built from it.
        """
        for path in self.JOB_PATH_CANDIDATES:
            try:
                r = await self.client.get(f"{origin}/{path}/{sample_id}",
                                          headers=headers, timeout=15,
                                          follow_redirects=True)
                if r.status_code == 200:
                    return path
            except Exception:
                continue
        return ""

    @staticmethod
    def parse_classic(page_html: str, target: dict) -> list[JobPosting]:
        """Rows of a classic `/jobs/search?ss=1&in_iframe=1` page (law firms: Latham, Cravath,
        Milbank, Ropes & Gray). Location is iCIMS's `US-CA-Redwood City` form."""
        out = []
        for row in page_html.split('<div class="col-xs-12 title">')[1:]:
            m = re.search(r'href="(https://[^"]+?/jobs/(\d+)/[^"?]*)[^"]*"[^>]*>.*?<h3[^>]*>\s*(.*?)\s*</h3>', row, re.S)
            if not m:
                continue
            url, jid, title = m.group(1), m.group(2), html.unescape(re.sub(r"<[^>]+>", "", m.group(3))).strip()
            loc = re.search(r"Location[^<]*</span>.*?<dd[^>]*>\s*<span[^>]*>\s*([^<]+?)\s*</span>", row, re.S)
            parts = html.unescape(loc.group(1)).split("-") if loc else []
            location = ", ".join(reversed([p.strip() for p in parts if p.strip()]))
            desc = re.search(r'col-xs-12 description">\s*(.*?)</div>', row, re.S)
            description = html_to_text(desc.group(1)) if desc else ""
            if not title or not is_eligible(title, location, description):
                continue
            jp = JobPosting(target_id=target["id"], company=target["name"], title=title, url=url,
                            location=location, job_id=jid, description=description)
            jp.compute_fingerprint()
            out.append(jp)
        return out

    async def scrape_classic(self, target: dict) -> list[JobPosting]:
        base = target["scrape_url"].split("/jobs/search")[0]
        jobs, seen = [], set()
        for pr in range(30):
            r = await self.client.get(f"{base}/jobs/search?ss=1&in_iframe=1&pr={pr}",
                                      headers={"User-Agent": BOT_UA}, timeout=REQUEST_TIMEOUT,
                                      follow_redirects=True)
            r.raise_for_status()
            new = [j for j in self.parse_classic(r.text, target) if j.url not in seen]
            if not new:
                break
            seen.update(j.url for j in new)
            jobs += new
        return jobs

    async def scrape(self, target: dict) -> list[JobPosting]:
        if target.get("icims_classic"):
            return await self.scrape_classic(target)
        api = self._api_base(target)
        if not api:
            return []
        headers = {
            "User-Agent": (BOT_UA),
            "Accept": "application/json",
        }

        origin = api.rsplit("/api/jobs", 1)[0]
        job_path = None

        jobs: list[JobPosting] = []
        page, limit, total = 1, 100, None
        while True:
            try:
                r = await self.client.get(f"{api}?page={page}&limit={limit}",
                                          headers=headers, timeout=REQUEST_TIMEOUT)
                if r.status_code != 200:
                    log.warning(f"[icims:{target['id']}] HTTP {r.status_code} on {api}")
                    return None if page == 1 else jobs
                data = r.json() or {}
            except Exception as e:
                log.warning(f"[icims:{target['id']}] fetch error on page {page}: {e}")
                return None if page == 1 else jobs

            rows = data.get("jobs") or []
            if not rows:
                break
            if total is None:
                total = data.get("totalCount")

            # Resolve the tenant's public job-page path once, from a real id.
            if job_path is None:
                first = rows[0].get("data") if isinstance(rows[0].get("data"), dict) else rows[0]
                sample = str(first.get("slug") or first.get("req_id") or "")
                job_path = await self._job_path(origin, sample, headers) if sample else ""

            for row in rows:
                # Each entry wraps the record in `data`; older shapes are flat.
                j = row.get("data") if isinstance(row.get("data"), dict) else row
                title = j.get("title") or ""
                loc = (j.get("full_location") or j.get("location_name")
                       or ", ".join(x for x in (j.get("city"), j.get("country")) if x) or "")
                jid = str(j.get("slug") or j.get("req_id") or "")
                # Prefer the company's own posting page; `apply_url` is a login wall.
                url = f"{origin}/{job_path}/{jid}" if (job_path and jid) else (j.get("apply_url") or "")
                if not title or not url:
                    continue
                desc = re.sub(r"<[^>]+>", " ", j.get("description") or "")[:4000]
                if not is_eligible(title, loc, desc):
                    continue
                posting = JobPosting(
                    target_id=target["id"],
                    company=target["name"],
                    title=title,
                    url=url,
                    location=loc,
                    posted_at=parse_posted_date(j.get("create_date")),
                    job_id=str(j.get("req_id") or j.get("slug") or ""),
                    description=desc,
                    employment_type=(j.get("employment_type") or "").lower().replace("_", "-") or "unspecified",
                )
                posting.compute_fingerprint()
                jobs.append(posting)

            if len(rows) < limit:
                break
            if isinstance(total, int) and page * limit >= total:
                break
            if len(jobs) >= MAX_JOBS_PER_TARGET:
                stopped_at_cap(f"icims:{target['id']}", total)
                break
            page += 1
            await asyncio.sleep(0.3)

        return jobs


class TaleoScraper:
    """Oracle Taleo Enterprise career sections (`<tenant>.taleo.net/careersection/...`).

    Taleo is one of the largest remaining ATSs among big employers and had no scraper
    here at all - CLAUDE.md records it twice as a known gap, once for Virtusa and once
    generally. Every Taleo employer was therefore unreachable, not under-covered.

    It looked unscrapeable for a good reason: the career section is a JS shell that
    server-renders no job rows (measured: zero `jobdetail.ftl` links in 53KB of HTML),
    and the obvious REST call answers `500 An Error Occurred in TEE` to a cold client.
    Three things together make it work, and all three are required:

      1. **Load the career section first, keeping cookies.** The REST endpoint is bound
         to the session the page establishes. Without it, 500.
      2. **Send a `Referer` pointing at that page.** Without it, 500.
      3. **Use the tenant's own portal id**, scraped out of that page rather than
         guessed. Portal ids are per-tenant (`101430233` for IEEE, `8140753014` for
         Textron) and a wrong one answers `careerSectionUnAvailable: true` - a 200 with
         no jobs, which is the failure mode that looks like an empty employer.

    Verified live against three tenants before this was written: ieee 43 roles, textron
    718, tas-daimler 482.

    The response packs the visible fields into a positional `column` array whose contents
    are configured per tenant - usually [title, locations, date] but not guaranteed - so
    the title is taken from the first entry and the location from the index the response
    itself names in `locationsColumns`, never from a fixed offset.
    """

    PAGE_SIZE = 25          # Taleo's own default; the API ignores larger requests.
    MAX_PAGES = 60          # 1,500 roles per tenant, well past the largest observed.

    _PORTAL_RE = re.compile(r'"portal"\s*:\s*"?(\d{6,})|portal=(\d{6,})', re.I)

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    @staticmethod
    def _parts(target: dict):
        """(tenant, section) from the configured URL.

        Accepts either the human career-section URL or a bare tenant, because
        targets.json has been hand-edited for years and both shapes exist.
        """
        raw = target.get("scrape_url") or target.get("careers_url") or ""
        m = re.search(r"https?://([^./]+)\.taleo\.net/careersection/([^/?#]+)", raw, re.I)
        if m:
            return m.group(1), m.group(2)
        m = re.search(r"https?://([^./]+)\.taleo\.net", raw, re.I)
        if m:
            # No section named. "careers" is the most common default; a wrong guess
            # yields a 404 on the page fetch, which is recorded honestly as an error
            # rather than as an empty board.
            return m.group(1), "careers"
        return "", ""

    async def _portal(self, tenant: str, section: str) -> tuple[str, str]:
        """(portal_id, page_url). Reads the id out of the tenant's own page - never a
        guess, for the same reason discover_ats_tenants reads a board's own JSON-LD
        rather than prettifying its slug."""
        page = f"https://{tenant}.taleo.net/careersection/{section}/jobsearch.ftl"
        r = await self.client.get(page, headers={
            "User-Agent": BROWSER_UA,
            "Accept": "text/html,application/xhtml+xml",
        }, follow_redirects=True)
        if r.status_code != 200:
            log.warning("[taleo:%s] career section returned %s", tenant, r.status_code)
            return "", page
        m = self._PORTAL_RE.search(r.text)
        if not m:
            log.warning("[taleo:%s] no portal id in the career section page", tenant)
            return "", page
        return (m.group(1) or m.group(2)), page

    async def scrape(self, target: dict) -> list[JobPosting]:
        tenant, section = self._parts(target)
        if not tenant:
            log.warning("[taleo:%s] scrape_url is not a taleo.net career section",
                        target.get("id"))
            return None

        portal, page_url = await self._portal(tenant, section)
        if not portal:
            return None

        headers = {
            "User-Agent": BROWSER_UA,
            "Content-Type": "application/json",
            "Accept": "application/json",
            # All three are load-bearing: the endpoint answers `500 An Error Occurred in
            # TEE` without them, which reads as a broken employer rather than a missing
            # header. `tz` in particular is easy to lose - the exploratory request that
            # first made this work happened to carry it, the first implementation did
            # not, and the only visible difference was three tenants going from 1,243
            # roles to zero.
            "Referer": page_url,
            "X-Requested-With": "XMLHttpRequest",
            "tz": "GMT+00:00",
        }
        api = (f"https://{tenant}.taleo.net/careersection/rest/jobboard/searchjobs"
               f"?lang=en&portal={portal}")

        jobs: list[JobPosting] = []
        seen_ids = set()
        for page_no in range(1, self.MAX_PAGES + 1):
            body = {
                "multilineEnabled": False,
                "sortingSelection": {"sortBySelectionParam": "3",
                                     "ascendingSortingOrder": "false"},
                "fieldData": {"fields": {"KEYWORD": "", "LOCATION": ""}, "valid": True},
                "filterSelectionParam": {"searchFilterSelections": []},
                "advancedSearchFiltersSelectionParam": {"searchFilterSelections": []},
                "pageNo": page_no,
            }
            try:
                r = await self.client.post(api, json=body, headers=headers)
            except Exception as e:
                log.warning("[taleo:%s] page %s failed: %s", tenant, page_no, e)
                break
            if r.status_code != 200:
                log.warning("[taleo:%s] page %s -> HTTP %s", tenant, page_no, r.status_code)
                break
            try:
                data = r.json()
            except Exception:
                log.warning("[taleo:%s] page %s was not JSON", tenant, page_no)
                break

            if data.get("careerSectionUnAvailable"):
                # A 200 that means "wrong portal". Warned rather than returned as empty,
                # so ScrapeWarningCapture records `error` and not `empty` - the exact
                # distinction target_health exists to draw.
                log.warning("[taleo:%s] career section unavailable for portal %s",
                            tenant, portal)
                break

            rows = data.get("requisitionList") or []
            if not rows:
                break

            for row in rows:
                cols = row.get("column") or []
                if not cols:
                    continue
                title = str(cols[0] or "").strip()
                # The location column index is named by the response, because tenants
                # configure which columns their board shows. Assuming index 1 puts the
                # posting date in the location field on any tenant that reorders them.
                loc = ""
                for idx in (row.get("locationsColumns") or [1]):
                    if isinstance(idx, int) and 0 <= idx < len(cols):
                        loc = str(cols[idx] or "")
                        break
                # Locations arrive as a JSON-encoded list inside the column.
                if loc.startswith("["):
                    try:
                        parsed = json.loads(loc)
                        loc = ", ".join(str(x) for x in parsed) if isinstance(parsed, list) else loc
                    except (ValueError, TypeError):
                        pass
                posted = cols[2] if len(cols) > 2 else None

                # contestNo is the requisition number the detail page keys on; jobId is
                # internal. Falling back matters - some tenants leave contestNo empty.
                ref = str(row.get("contestNo") or row.get("jobId") or "").strip()
                if not ref or ref in seen_ids:
                    continue
                seen_ids.add(ref)
                jobs.append(JobPosting(
                    target_id=target["id"],
                    company=target.get("name") or target["id"],
                    title=title,
                    url=(f"https://{tenant}.taleo.net/careersection/{section}"
                         f"/jobdetail.ftl?job={urllib.parse.quote(ref)}"),
                    location=loc,
                    job_id=ref,
                    posted_at=parse_posted_date(posted),
                ))

            paging = data.get("pagingData") or {}
            total = paging.get("totalCount")
            if isinstance(total, int) and len(seen_ids) >= total:
                break
            if len(rows) < self.PAGE_SIZE:
                break
            await asyncio.sleep(TALEO_DELAY)

        return jobs


class BrassRingScraper:
    """IBM Kenexa BrassRing (`sjobs.brassring.com/TGnewUI/...`).

    Named in CLAUDE.md as a measured gap - `discover_ats_tenants --vendor-gaps` found
    2,164 live rows on brassring.com with no scraper - and the reason it stayed a gap is
    that the search page is an AngularJS shell whose obvious XHR answers 200 with zero
    jobs to anything but the real page.

    The missing piece is `encryptedSessionValue`, which the app reads from a hidden
    `#CookieValue` input on the search page and posts back with every query. Without it
    the endpoint returns a well-formed, empty, completely convincing result - which is
    why endpoint sniffing kept "working" and finding nothing. Found by reading the
    vendor's own `search.min.js` rather than by guessing payloads.

    A tenant is a (partnerid, siteid) pair, both in the careers URL. Verified live
    against Home Depot (25526/5032): 23,981 roles, 50 per page, pagination confirmed by
    distinct requisition ids on page 2.

    Fields live in a per-tenant `Questions[]` array of {QuestionName, Value} rather than
    fixed keys, so they are read by name with fallbacks - a tenant that calls its title
    field something else degrades to skipping that row, never to storing a wrong one.
    """

    AJAX = "https://sjobs.brassring.com/TgNewUI/Search/Ajax/ProcessSortAndShowMoreJobs"
    PAGE_SIZE = 50
    MAX_PAGES = 100         # 5,000 roles; MAX_JOBS_PER_TARGET bounds it again upstream.

    _TITLE_KEYS = ("jobtitle", "title", "job_title")
    _LOC_KEYS = ("location", "joblocation", "city", "formtext1")

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    @staticmethod
    def _ids(target: dict) -> tuple[str, str]:
        raw = target.get("scrape_url") or target.get("careers_url") or ""
        q = urllib.parse.parse_qs(urllib.parse.urlparse(raw).query)
        # Case varies in the wild: `partnerid` on the home URL, `partnerId` elsewhere.
        low = {k.lower(): v for k, v in q.items()}
        return (low.get("partnerid", [""])[0], low.get("siteid", [""])[0])

    @staticmethod
    def _hidden(html: str, field: str) -> str:
        """Value of a hidden input, matched with the id on either side of the value -
        BrassRing emits both orders in the same document."""
        quoted = r"""["']"""
        m = (re.search("id=" + quoted + field + quoted + r"[^>]*value=" + quoted
                       + r"([^\"']*)" + quoted, html)
             or re.search("value=" + quoted + r"([^\"']*)" + quoted + r"[^>]*id="
                          + quoted + field + quoted, html))
        return m.group(1) if m else ""

    async def scrape(self, target: dict) -> list[JobPosting]:
        partner_id, site_id = self._ids(target)
        if not partner_id or not site_id:
            log.warning("[brassring:%s] scrape_url has no partnerid/siteid",
                        target.get("id"))
            return None

        home = ("https://sjobs.brassring.com/TGnewUI/Search/Home/Home"
                f"?partnerid={partner_id}&siteid={site_id}")
        try:
            # Establishes tg_session_* and yields the session token. Cookies persist on
            # the shared client for the POSTs below.
            page = await self.client.get(home, headers={
                "User-Agent": BROWSER_UA,
                "Accept": "text/html,application/xhtml+xml",
            }, follow_redirects=True)
        except Exception as e:
            log.warning("[brassring:%s] search page failed: %s", target.get("id"), e)
            return None
        if page.status_code != 200:
            log.warning("[brassring:%s] search page -> HTTP %s",
                        target.get("id"), page.status_code)
            return None

        html = page.text
        session_value = self._hidden(html, "CookieValue")
        if not session_value:
            # Without this the endpoint answers 200 with an empty job list, which would
            # be recorded as a healthy-but-empty board. Refuse loudly instead.
            log.warning("[brassring:%s] no #CookieValue on the search page - the job "
                        "query would return an empty result that looks legitimate",
                        target.get("id"))
            return None

        payload_base = {
            "partnerId": partner_id,
            "siteId": site_id,
            "keyword": "",
            "location": "",
            "keywordCustomSolrFields": self._hidden(html, "keywordCustomSolrFields"),
            "locationCustomSolrFields": self._hidden(html, "locationCustomSolrFields"),
            "linkId": self._hidden(html, "linkId"),
            "Latitude": 0,
            "Longitude": 0,
            "facetfilterfields": {"Facet": []},
            "powersearchoptions": {"PowerSearchOption": []},
            "SortType": "LastUpdated",
            "encryptedSessionValue": session_value,
        }
        headers = {
            "User-Agent": BROWSER_UA,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Referer": home,
            "Origin": "https://sjobs.brassring.com",
            "X-Requested-With": "XMLHttpRequest",
        }

        jobs: list[JobPosting] = []
        seen = set()
        for page_no in range(1, self.MAX_PAGES + 1):
            body = dict(payload_base, pageNumber=page_no)
            try:
                r = await self.client.post(self.AJAX, json=body, headers=headers)
            except Exception as e:
                log.warning("[brassring:%s] page %s failed: %s",
                            target.get("id"), page_no, e)
                break
            if r.status_code != 200:
                log.warning("[brassring:%s] page %s -> HTTP %s",
                            target.get("id"), page_no, r.status_code)
                break
            try:
                data = r.json()
            except Exception:
                log.warning("[brassring:%s] page %s was not JSON", target.get("id"), page_no)
                break

            rows = ((data.get("Jobs") or {}).get("Job")) or []
            if not rows:
                if page_no == 1:
                    # Distinguishes "this tenant has no openings" from "we were refused
                    # in a way that looks like none" - the same reason JazzHR detects an
                    # inactive career page explicitly.
                    log.warning("[brassring:%s] first page returned no jobs "
                                "(JobsCount=%s)", target.get("id"), data.get("JobsCount"))
                break

            for row in rows:
                q = {str(x.get("QuestionName") or "").lower(): x.get("Value")
                     for x in (row.get("Questions") or [])}
                req_id = str(q.get("reqid") or "").strip()
                title = next((str(q[k]).strip() for k in self._TITLE_KEYS
                              if q.get(k)), "")
                if not req_id or not title or req_id in seen:
                    continue
                seen.add(req_id)
                loc = next((str(q[k]).strip() for k in self._LOC_KEYS if q.get(k)), "")
                url = row.get("Link") or (
                    "https://sjobs.brassring.com/TGnewUI/Search/home/HomeWithPreLoad"
                    f"?partnerid={partner_id}&siteid={site_id}"
                    f"&PageType=JobDetails&jobid={req_id}")
                jobs.append(JobPosting(
                    target_id=target["id"],
                    company=target.get("name") or target["id"],
                    title=title,
                    url=url,
                    location=loc,
                    job_id=req_id,
                    posted_at=parse_posted_date(q.get("lastupdated"),
                                                dayfirst=BRASSRING_DAYFIRST),
                    # formtext5 holds the posting body on the tenants that publish it;
                    # free description text means the tagger can read sponsorship,
                    # education and residency signals off the list endpoint alone.
                    description=str(q.get("formtext5") or "")[:60000],
                ))

            total = data.get("JobsCount")
            if isinstance(total, int) and total and len(seen) >= total:
                break
            if len(rows) < self.PAGE_SIZE:
                break
            await asyncio.sleep(BRASSRING_DELAY)

        return jobs

class DarwinboxScraper:
    """Darwinbox career sites (`<tenant>.darwinbox.in`).

    Widely deployed across large Indian employers, which matters disproportionately here -
    a big share of this platform's audience is job-hunting in India. Found by watching
    Airtel's careers page fetch its own job list rather than by recognising the vendor:
    the page posts to `/ms/candidateapi/job/alljobs` and gets clean JSON back.

    Two things make it refuse a normal request, and both are why this looked unscrapeable:
    it wants the `Origin`/`Referer` of the careers site it belongs to, and its WAF
    fingerprints the HTTP client itself. Identical headers get 200 from urllib and 403
    from httpx every time, so this one source goes through the stdlib client on a worker
    thread rather than the shared async one.
    """

    def __init__(self, client: httpx.AsyncClient):
        self.client = client        # unused here; kept so construction matches its peers

    @staticmethod
    def _post_json(url: str, payload: dict, headers: dict, timeout: int):
        body = json.dumps(payload).encode()
        req = urllib.request.Request(url, data=body, headers=headers)
        crawl_policy.check_sync(url)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode("utf-8", "replace"))

    async def scrape(self, target: dict) -> list[JobPosting]:
        raw = target.get("scrape_url") or target.get("careers_url") or ""
        if not raw:
            return []
        parts = urllib.parse.urlparse(raw)
        origin = f"{parts.scheme}://{parts.netloc}"
        company_id = target.get("darwinbox_company_id", "main")
        api = f"{origin}/ms/candidateapi/job/alljobs?companyId={company_id}"
        careers = f"{origin}/ms/candidatev2/{company_id}/careers/allJobs"

        headers = {
            "User-Agent": (BOT_UA),
            "Content-Type": "application/json",
            "Accept": "application/json",
            # Without these the API answers 403 - it checks the calling page.
            "Origin": origin,
            "Referer": careers,
        }

        jobs: list[JobPosting] = []
        page = 1
        while True:
            payload = {"companyId": company_id, "page": page,
                       "sort_option": "new", "limit": 100}
            try:
                status, data = await asyncio.to_thread(
                    self._post_json, api, payload, headers, REQUEST_TIMEOUT)
                if status != 200:
                    log.warning(f"[darwinbox:{target['id']}] HTTP {status} on {api}")
                    return None if page == 1 else jobs
                rows = (data or {}).get("data") or []
            except Exception as e:
                log.warning(f"[darwinbox:{target['id']}] fetch error on page {page}: {e}")
                return None if page == 1 else jobs

            if not rows:
                break

            for j in rows:
                title = j.get("title") or j.get("designation_display_name") or ""
                jid = j.get("id") or j.get("_id") or ""
                # `locations` is often the literal "Multiple Locations"; the resolved list
                # is the useful one for the location classifier.
                loc = (j.get("officelocation_show_arr")
                       or ", ".join(j.get("tool_tip_locations") or [])
                       or j.get("locations") or j.get("country") or "")
                if not title or not jid:
                    continue
                if not is_eligible(title, loc, j.get("jd_summary") or ""):
                    continue
                posting = JobPosting(
                    target_id=target["id"],
                    company=target["name"],
                    title=title,
                    url=f"{origin}/ms/candidatev2/{company_id}/careers/jobdetails/{jid}",
                    location=loc,
                    job_id=str(jid),
                    description=(j.get("jd_summary") or j.get("jd") or "")[:4000],
                )
                posting.compute_fingerprint()
                jobs.append(posting)

            if len(rows) < 100 or len(jobs) >= MAX_JOBS_PER_TARGET:
                break
            page += 1
            await asyncio.sleep(0.3)

        return jobs


class SuccessFactorsScraper:
    """SAP SuccessFactors RMK ("Recruiting Marketing") career sites.

    Declared in targets.json for nine large employers since the beginning and never
    implemented (ADR 013), so all nine fell through to the generic Playwright path and
    produced essentially nothing. They are not small: Halliburton lists 18,000+ roles and
    Knorr-Bremse 6,000+.

    Unlike every other source here this one has no JSON API - RMK renders the job list
    server-side, which is why endpoint sniffing never found anything. It ships in two
    layouts and both are live in the wild, so both are handled:

      * table rows  `tr.data-row` with an `<a>` per job   (Halliburton, Knorr-Bremse)
      * tiles       `li.job-tile` carrying `data-url`     (Acer)

    Paging is `?startrow=N` on the same search URL, with the page size differing per
    tenant (25 and 50 both observed), so it is measured from the first page rather than
    assumed.

    JSON FIRST, HTML SECOND
    ----------------------
    Newer RMK tenants also expose `POST /services/recruiting/v1/jobs` with a body of
    `{"locale": "en_US"}`, which answers with structured records and a real `totalJobs`.
    That is strictly better than scraping the rendered list - measured on the two tenants
    that matter most here, HCLTech returns **12,520** roles and Wipro **5,011**, against
    the few hundred the HTML path reaches before the page structure defeats it.

    It is tried first and falls back to HTML on anything other than a usable answer,
    because it is NOT universal: careers.ltm.com, asianpaints and halliburton all answer
    401 to the same request, with or without the site's own session cookie. Those tenants
    have it switched off, and for them the rendered list is still the only way in. Trying
    the endpoint costs one request and upgrades every tenant that has it without touching
    a single line of targets.json.
    """

    JSON_PATH = "/services/recruiting/v1/jobs"

    # Tenants describe location with different fields - RMK lets each customer pick which
    # ones to publish - so the city/state/country are each taken from the first key that
    # is present rather than from one assumed schema.
    _CITY_KEYS = ("custprimecity", "jobLocationShort", "city", "sfstd_jobLocation_obj")
    _STATE_KEYS = ("jobLocationState", "state")
    _COUNTRY_KEYS = ("custCountryRegion", "jobLocationCountry", "country")

    @staticmethod
    def _first(rec: dict, keys) -> str:
        for k in keys:
            v = rec.get(k)
            if isinstance(v, list):
                v = ", ".join(str(x) for x in v if x)
            if isinstance(v, str) and v.strip() and v.strip().lower() != "others":
                return v.strip()
        return ""

    @classmethod
    def _json_location(cls, rec: dict) -> str:
        parts = [cls._first(rec, cls._CITY_KEYS),
                 cls._first(rec, cls._STATE_KEYS),
                 cls._first(rec, cls._COUNTRY_KEYS)]
        return ", ".join(p for p in parts if p)

    async def _scrape_json(self, target: dict, origin: str) -> list[JobPosting] | None:
        """The structured path. Returns None to mean "not available here, use HTML"."""
        jobs: list[JobPosting] = []
        seen: set[str] = set()
        page = 0
        headers = dict(self.HEADERS)
        headers.update({"Content-Type": "application/json",
                        "Accept": "application/json, text/plain, */*",
                        "Origin": origin, "Referer": f"{origin}/search/"})

        while True:
            try:
                r = await self.client.post(
                    origin + self.JSON_PATH,
                    json={"locale": "en_US", "pageNumber": page,
                          **({"facetFilters": target["facet_filters"]} if target.get("facet_filters") else {})},
                    headers=headers, timeout=REQUEST_TIMEOUT, follow_redirects=True)
            except Exception as e:
                if page == 0:
                    log.debug(f"[successfactors:{target['id']}] json path unavailable: {e}")
                    return None
                mark_read_incomplete(f"successfactors page {page} failed")
                break
            if r.status_code != 200:
                # 401/404 here is the ordinary "this tenant has it switched off" answer,
                # not a broken target - say so quietly and let HTML handle it.
                if page == 0:
                    log.debug(f"[successfactors:{target['id']}] json path HTTP "
                              f"{r.status_code}, falling back to HTML")
                    return None
                mark_read_incomplete(f"successfactors page {page} returned {r.status_code}")
                break
            try:
                payload = r.json()
            except Exception:
                return None if page == 0 else None
            rows = payload.get("jobSearchResult") or []
            if not rows:
                break

            unseen = 0
            for row in rows:
                rec = row.get("response") or row
                job_id = str(rec.get("id") or "").strip()
                title = (rec.get("unifiedStandardTitle") or rec.get("urlTitle")
                         or rec.get("jobTitle") or "").strip()
                if not job_id or not title:
                    continue
                slug = (rec.get("unifiedUrlTitle") or rec.get("urlTitle")
                        or title).replace(" ", "-")
                url = f"{origin}/job/{urllib.parse.quote(slug)}/{job_id}-en_US"
                if url in seen:
                    continue
                seen.add(url)
                unseen += 1
                location = self._json_location(rec)
                if not is_eligible(title, location):
                    continue
                posting = JobPosting(target_id=target["id"], company=target["name"],
                                     title=title, url=url, location=location)
                posting.compute_fingerprint()
                jobs.append(posting)

            # Same rule as the HTML path: a tenant that ignores the page number would
            # serve page one for ever, so a page with nothing new on it is the end.
            if unseen == 0:
                break
            page += 1
            if len(seen) >= MAX_JOBS_PER_TARGET:
                stopped_at_cap(f"successfactors:{target['id']}")
                break
            if read_time_up("successfactors"):
                break
            await asyncio.sleep(0.2)

        if not seen:
            return None          # nothing at all came back; let HTML have a go
        log.info(f"[successfactors:{target['id']}] json path: {len(jobs)} eligible of "
                 f"{len(seen)} listed")
        return jobs

    HEADERS = {
        "User-Agent": (BOT_UA),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    @staticmethod
    def _search_url(target: dict) -> str:
        raw = target.get("scrape_url") or target.get("careers_url") or ""
        if not raw:
            return ""
        parts = urllib.parse.urlparse(raw)
        origin = f"{parts.scheme}://{parts.netloc}"
        # Accept either the site root or an already-specific search URL.
        if "/search" in parts.path:
            return f"{origin}{parts.path}"
        return f"{origin}/search/"

    @staticmethod
    def _parse(html_text: str, origin: str) -> list[tuple[str, str, str]]:
        """-> [(title, absolute url, location)] for whichever layout this tenant uses."""
        soup = BeautifulSoup(html_text, "html.parser")
        found: list[tuple[str, str, str]] = []

        for tile in soup.select("li.job-tile"):
            href = tile.get("data-url") or ""
            link = tile.select_one("a.jobTitle-link") or tile.select_one(".title") or tile.select_one("a")
            if not link:
                continue
            if not href:
                href = link.get("href") or ""
            loc_el = tile.select_one(".jobLocation") or tile.select_one(".job-location")
            found.append((link.get_text(strip=True),
                          urllib.parse.urljoin(origin, href),
                          loc_el.get_text(" ", strip=True) if loc_el else ""))

        if not found:
            for row in soup.select("tr.data-row"):
                link = row.select_one("a.jobTitle-link") or row.select_one("a")
                if not link or not link.get("href"):
                    continue
                loc_el = row.select_one("span.jobLocation") or row.select_one(".jobLocation")
                found.append((link.get_text(strip=True),
                              urllib.parse.urljoin(origin, link["href"]),
                              loc_el.get_text(" ", strip=True) if loc_el else ""))
        return found

    async def scrape(self, target: dict) -> list[JobPosting]:
        search = self._search_url(target)
        if not search:
            return []
        parts = urllib.parse.urlparse(search)
        origin = f"{parts.scheme}://{parts.netloc}"

        structured = await self._scrape_json(target, origin)
        if structured is not None:
            return structured

        jobs: list[JobPosting] = []
        seen: set[str] = set()
        page_size = 0
        startrow = 0

        while True:
            sep = "&" if "?" in search else "?"
            url = f"{search}{sep}q=&locationsearch=&startrow={startrow}"
            try:
                r = await self.client.get(url, headers=self.HEADERS,
                                          timeout=REQUEST_TIMEOUT, follow_redirects=True)
                if r.status_code != 200:
                    log.warning(f"[successfactors:{target['id']}] HTTP {r.status_code} on {url}")
                    if startrow == 0:
                        return None
                    mark_read_incomplete(f"successfactors row {startrow} returned {r.status_code}")
                    break
                rows = self._parse(r.text, origin)
            except Exception as e:
                log.warning(f"[successfactors:{target['id']}] fetch error at {startrow}: {e}")
                if startrow == 0:
                    return None
                mark_read_incomplete(f"successfactors row {startrow} failed")
                break

            if not rows:
                break
            if page_size == 0:
                page_size = len(rows)     # 25 and 50 both observed; don't assume

            # Count rows we had not already seen, NOT rows that survived is_eligible.
            # Those are different numbers, and conflating them ends pagination the first
            # time a whole page is filtered out - which capped Halliburton at 438 of its
            # 18,000 roles.
            unseen = 0
            for title, job_url, location in rows:
                if job_url in seen:
                    continue
                seen.add(job_url)
                unseen += 1
                if not is_eligible(title, location):
                    continue
                posting = JobPosting(
                    target_id=target["id"],
                    company=target["name"],
                    title=title,
                    url=job_url,
                    location=location,
                )
                posting.compute_fingerprint()
                jobs.append(posting)

            # A tenant that ignores `startrow` would serve page one for ever, so a page
            # with nothing new on it is the end whichever way it happened.
            if unseen == 0 or len(rows) < page_size:
                break
            startrow += page_size
            if startrow >= MAX_JOBS_PER_TARGET:
                stopped_at_cap(f"successfactors:{target['id']}")
                break
            if read_time_up("successfactors"):
                break
            await asyncio.sleep(0.3)

        return jobs


class TcsIbeginScraper:
    """TCS iBegin - India's single largest graduate and lateral employer.

    TCS was absent from the index for as long as it has existed, and CLAUDE.md recorded
    the gap as unfixable-without-real-work: `ibegin.tcs.com` and `nextstep.tcs.com` do not
    resolve, and the marketing page at tcs.com/careers is an AEM shell with a video on it.
    Both facts are still true. What changed is that TCS moved iBegin to a different
    domain - **ibegin.tcsapps.com** - and the new one runs a plain JSON API with no
    authentication at all. 3,607 live roles at the time of writing.

    THE PAYLOAD IS NOT OPTIONAL, AND NOT GUESSABLE. `POST api/v1/jobs/searchJ` answers 200
    with an empty body to `{}`, and **500** to any subset of its fields - including the
    obvious ones. Every field below has to be present, `userText` in particular, because
    the server splits it on commas before doing anything else. The shape was read out of
    the site's own `JobSearchController.js` rather than guessed; there is no combination
    of plausible field names that gets there by trial.

    Ten results a page, `pageNumber` as a *string*.

    VERIFIED, THEN THE SITE WENT DOWN. The endpoint above was confirmed live end to end -
    3,607 roles, ten a page, page 5 returning different ids from page 1 - and then iBegin
    entered a maintenance window and began answering **404 with an HTML page** on every
    route, including ones that had just worked. Worth knowing for the next person who
    reads a 404 here: it is the app being down, not the endpoint being wrong. A real
    browser gets the same 404 and a page titled "App Maintenance", which is how the
    difference was established.

    Nothing special is needed to handle that - `target_health` backs a failing target off
    and never disables it (ADR 018), so this heals itself when TCS comes back.

    It uses the stdlib client on a worker thread like `DarwinboxScraper`, because urllib
    is the client this was verified against. That is a weaker reason than Darwinbox's
    (whose WAF genuinely rejects httpx); no fingerprinting has been demonstrated here.
    """

    URL = "https://ibegin.tcsapps.com/candidate/api/v1/jobs/searchJ"
    HEADERS = {
        "User-Agent": (BOT_UA),
        "Content-Type": "application/json",
        "Accept": "application/json, text/plain, */*",
        "Origin": "https://ibegin.tcsapps.com",
        "Referer": "https://ibegin.tcsapps.com/candidate/",
    }

    def __init__(self, client: httpx.AsyncClient):
        self.client = client        # unused; kept so construction matches its peers

    @staticmethod
    def _post_json(url: str, payload: dict, headers: dict, timeout: int):
        req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                     headers=headers)
        crawl_policy.check_sync(url)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode("utf-8", "replace"))

    @staticmethod
    def _payload(page: int) -> dict:
        # Exactly the object the site posts. Dropping a key is a 500, not a default.
        return {
            "jobTitle": None, "jobCity": None, "jobFunction": None,
            "jobExperience": None, "jobSkill": None,
            "pageNumber": str(page), "userText": "",
            "jobTitleOrder": False, "jobCityOrder": False, "jobFunctionOrder": False,
            "jobExperienceOrder": False, "applyByOrder": False,
            "regular": True, "walkin": True,
        }

    NEXT = "https://ibegin.tcsapps.com/candidate/next"
    NEXT_PAGE = 50   # the API refuses a larger resultsPerPage (400)

    async def _scrape_next(self, target: dict) -> Optional[list[JobPosting]]:
        """iBegin's current app. Its search API takes the anti-CSRF token the server itself hands
        every client (X-NEXT-XSRF-TOKEN header + XSRF-TOKEN cookie on any GET to /api) echoed back
        in a NEXT-XSRF-TOKEN header, with the page's own Origin/Referer. Nothing is forged: an
        honest EmployedBot UA, one request at a time, robots via the shared hook. None = unavailable."""
        hdr = {"User-Agent": BOT_UA, "Accept": "application/json, text/plain, */*"}
        async with httpx.AsyncClient(headers=hdr, timeout=REQUEST_TIMEOUT, follow_redirects=False,
                                     event_hooks={"request": [crawl_policy.request_hook]}) as c:
            try:
                r = await c.get(f"{self.NEXT}/api/ready/config")
                token = r.headers.get("x-next-xsrf-token")
                if r.status_code != 200 or not token:
                    log.warning(f"[tcs_ibegin] no xsrf token (HTTP {r.status_code})")
                    return None
                post_headers = {"Content-Type": "application/json", "NEXT-XSRF-TOKEN": token,
                                "Origin": "https://ibegin.tcsapps.com",
                                "Referer": f"{self.NEXT}/en-IN/jobs/search"}
                jobs, seen, page, total = [], set(), 1, None
                while True:
                    body = {"includeRegularJob": True, "includeWalkIn": True, "searchTerms": [],
                            "jobLocationFilters": [], "jobDomainFilters": [], "experienceLevelFilters": [],
                            "skillFilters": [], "relevancySortOrder": "desc", "recentSortOrder": None,
                            "lastDateToApplySortOrder": None, "page": page, "resultsPerPage": self.NEXT_PAGE}
                    r = await c.post(f"{self.NEXT}/api/en-IN/search/jobs", json=body, headers=post_headers)
                    if r.status_code in (403, 429):
                        log.warning(f"[tcs_ibegin] HTTP {r.status_code} on page {page}; stopping")
                        no_fallback_ctx.set(True)
                        return None if page == 1 else jobs
                    r.raise_for_status()
                    payload = (r.json() or {}).get("payload") or {}
                    if total is None:
                        total = int(payload.get("totalElements") or 0)
                        log.info(f"[tcs_ibegin] {total} roles advertised")
                    rows = payload.get("content") or []
                    new = 0
                    for row in rows:
                        job_id = str(row.get("id") or "").strip()
                        title = (row.get("title") or "").strip()
                        url = f"{self.NEXT}/en-IN/jobs/{job_id}"
                        if not job_id or not title or url in seen:
                            continue
                        seen.add(url)
                        new += 1
                        location = (row.get("location") or "").strip()
                        if not is_eligible(title, location):
                            continue
                        posting = JobPosting(
                            target_id=target["id"], company=target["name"], title=title, url=url,
                            location=location, job_id=job_id,
                            posted_at=None,   # the listing states the apply-by date, not a posting date
                            description=", ".join(row.get("skills") or []))
                        posting.compute_fingerprint()
                        jobs.append(posting)
                    if not new or payload.get("last") or (total and len(seen) >= total) or len(seen) >= MAX_JOBS_PER_TARGET:
                        break
                    page += 1
                    await asyncio.sleep(0.5)
                log.info(f"[tcs_ibegin] {len(jobs)} eligible of {len(seen)} listed")
                return jobs
            except Exception as e:
                log.warning(f"[tcs_ibegin] next API failed: {e}")
                return None

    async def scrape(self, target: dict) -> Optional[list[JobPosting]]:
        jobs = await self._scrape_next(target)
        return jobs if jobs is not None else await self._scrape_legacy(target)

    async def _scrape_legacy(self, target: dict) -> list[JobPosting]:
        jobs: list[JobPosting] = []
        seen: set[str] = set()
        page = 1
        total = None

        while True:
            try:
                status, body = await asyncio.to_thread(
                    self._post_json, self.URL, self._payload(page), self.HEADERS,
                    REQUEST_TIMEOUT)
                if status != 200:
                    log.warning(f"[tcs_ibegin] HTTP {status} on page {page}")
                    return None if page == 1 else jobs
                data = (body or {}).get("data") or {}
            except Exception as e:
                log.warning(f"[tcs_ibegin] fetch error on page {page}: {e}")
                return None if page == 1 else jobs

            if total is None:
                try:
                    total = int(data.get("totalJobs") or 0)
                except (TypeError, ValueError):
                    total = 0
                log.info(f"[tcs_ibegin] {total} roles advertised")

            rows = data.get("jobs") or []
            if not rows:
                break

            unseen = 0
            for row in rows:
                job_id = str(row.get("id") or "").strip()
                title = (row.get("jobTitle") or "").strip()
                if not job_id or not title:
                    continue
                # The listing carries no per-job href; iBegin routes to a job by id, and
                # that route is a real, specific, linkable page.
                url = f"https://ibegin.tcsapps.com/candidate/#/jobs/{job_id}"
                if url in seen:
                    continue
                seen.add(url)
                unseen += 1
                location = (row.get("location") or "").strip()
                if not is_eligible(title, location):
                    continue
                posting = JobPosting(
                    target_id=target["id"], company=target["name"],
                    title=title, url=url, location=location,
                    job_id=job_id,
                    # The skills field is the only description-ish text on the listing and
                    # it is genuinely the posting's stated requirement, not filler.
                    description=(row.get("skills") or ""),
                )
                posting.compute_fingerprint()
                jobs.append(posting)

            if unseen == 0:
                break            # a server that ignores pageNumber would loop for ever
            if total and len(seen) >= total:
                break
            page += 1
            if len(seen) >= MAX_JOBS_PER_TARGET:
                stopped_at_cap("tcs_ibegin")
                break
            await asyncio.sleep(0.15)

        log.info(f"[tcs_ibegin] {len(jobs)} eligible of {len(seen)} listed")
        return jobs


class InfosysScraper:
    """Infosys's own career portal - the second of India's two biggest graduate employers.

    Like TCS, recorded in CLAUDE.md as a bespoke portal needing per-site work: the page at
    career.infosys.com/jobs is an Angular shell that names no ATS and yields zero job
    links to any HTML pass. It does, however, ship its API base in
    `assets/environments/environment.json` and its endpoint in its own bundle.

    The endpoint returns **the entire catalogue in one unauthenticated GET** - 1,639 roles
    - and, unusually for anything here, each record carries the full posting text,
    experience band, skills and education requirement. That matters beyond Infosys: most
    of this index's rows arrive title-only and need `backfill_descriptions.py` to learn
    anything about sponsorship, degree or real YOE. These arrive already knowing.

    `sourceId` selects the hiring entity - 1 and 21 are Infosys Limited (lateral and
    fresher), 41 is Infosys BPM. Fresher requisitions are the ones this platform's core
    audience is looking for, so the default asks for both.
    """

    BASE = "https://intapgateway.infosysapps.com/careersci/search/intapjbsrch/"
    HEADERS = {
        "User-Agent": (BOT_UA),
        "Accept": "application/json, text/plain, */*",
        "Origin": "https://career.infosys.com",
        "Referer": "https://career.infosys.com/",
    }

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def scrape(self, target: dict) -> list[JobPosting]:
        sources = str(target.get("infosys_source_ids") or "1,21")
        url = f"{self.BASE}getCareerSearchJobs?sourceId={sources}&searchText=ALL"
        try:
            r = await self.client.get(url, headers=self.HEADERS,
                                      timeout=max(REQUEST_TIMEOUT, 90))
        except Exception as e:
            log.warning(f"[infosys:{target['id']}] fetch error: {e}")
            return None
        if r.status_code != 200:
            log.warning(f"[infosys:{target['id']}] HTTP {r.status_code}")
            return None
        try:
            rows = r.json()
        except Exception as e:
            log.warning(f"[infosys:{target['id']}] unparseable response: {e}")
            return None
        if not isinstance(rows, list):
            rows = rows.get("data") or rows.get("jobs") or []

        jobs: list[JobPosting] = []
        seen: set[str] = set()
        for row in rows:
            ref = (row.get("referenceCode") or "").strip()
            title = (row.get("postingTitle") or row.get("roleDesignation") or "").strip()
            if not ref or not title:
                continue
            url_j = ("https://career.infosys.com/jobdesc?jobReferenceCode="
                     f"{urllib.parse.quote(ref)}&sourceid={row.get('sourceId') or ''}")
            if url_j in seen:
                continue
            seen.add(url_j)
            location = (row.get("location") or row.get("country") or "").strip()
            if not is_eligible(title, location):
                continue

            # Everything the posting actually says, concatenated for the tagger. This is
            # the signal `backfill_descriptions.py` normally has to go and fetch per row.
            description = "\n".join(
                str(row.get(k) or "") for k in
                ("postingDescription", "rolesResponsibilities", "technicalRequirement",
                 "additionalResponsibility", "skills", "preferredSkills", "genericSkills",
                 "educationalRequirement")).strip()

            posting = JobPosting(
                target_id=target["id"], company=target["name"], title=title,
                url=url_j, location=location, job_id=ref,
                description=description,
            )
            # The API states the experience band outright, which is far better than the
            # seniority proxy a bare title gets.
            try:
                if row.get("minExperienceLevel") is not None:
                    posting.yoe_min = int(row["minExperienceLevel"])
            except (TypeError, ValueError):
                pass
            posting.compute_fingerprint()
            jobs.append(posting)

        log.info(f"[infosys:{target['id']}] {len(jobs)} eligible of {len(seen)} listed")
        return jobs


class WorkableScraper:
    """
    Workable's public JSON API. POSTs to https://apply.workable.com/api/v3/accounts/{slug}/jobs
    Payload: {"query":"","department":[],"location":[],"workplace":[],"worktype":[]}
    Returns: {"total": N, "results": [...10 of them...], "nextPage": "<cursor>"}
    Add {"token": "<cursor>"} to the payload for the next page; see scrape().
    """

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def scrape(self, target: dict) -> list[JobPosting]:
        api_url = target.get("scrape_url", "")
        if not api_url:
            return []

        # Extract account slug from URL
        # e.g., https://apply.workable.com/api/v3/accounts/huggingface/jobs -> huggingface
        slug = ""
        if "accounts/" in api_url:
            slug = api_url.split("accounts/")[1].split("/")[0]

        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        payload = {
            "query": "",
            "department": [],
            "location": [],
            "workplace": [],
            "worktype": []
        }

        # The board is paged at 10, and the vendor-directory discovery that feeds this
        # method now brings boards far past that - measured on the day it started to
        # matter, serenity-mental-health-centers holds 227 roles over 23 pages. The
        # cursor comes back as `nextPage` and goes out as `token`; sending it back under
        # its own name is a 400, the same trick Workable's directory plays with
        # `nextPageToken`/`pageToken` (see discover_ats_tenants.directory_pages).
        results, token, seen_pages = [], None, 0
        total = None
        while True:
            body = dict(payload, token=token) if token else payload
            r = await paced_send(WORKABLE_PACER, lambda: self.client.post(
                api_url, json=body, headers=headers, timeout=10))
            if r.status_code != 200:
                if not results:
                    log.warning(
                        f"[workable] rate limited/forbidden ({r.status_code}) on {api_url}")
                    return None
                # Pages already in hand are real roles; a later page failing must not
                # throw the board away, only stop it short and say so.
                log.warning(f"[workable:{target['id']}] page {seen_pages + 1} returned "
                            f"{r.status_code}, keeping {len(results)} roles already read")
                mark_read_incomplete(f"workable page {seen_pages + 1} returned {r.status_code}")
                break

            data = r.json()
            page = data.get("results") or []
            if total is None:
                total = data.get("total")
            results.extend(page)
            seen_pages += 1

            token = data.get("nextPage")
            # A board that keeps handing back a cursor is the failure mode that reads as
            # a working crawl; `total` is the board's own count, so it bounds the walk.
            if not token or not page or (isinstance(total, int) and len(results) >= total):
                break
            if seen_pages > 200:
                log.warning(f"[workable:{target['id']}] cursor still advancing after "
                            f"{seen_pages} pages ({len(results)} roles) - stopping")
                break

        if isinstance(total, int):
            note_read(reported=total, fetched=len(results))
        if isinstance(total, int) and total > len(results):
            log.warning(
                f"[workable:{target['id']}] board reports {total} roles but "
                f"{seen_pages} pages returned {len(results)}")

        jobs: list[JobPosting] = []

        for j in results:
            title = j.get("title", "")
            shortcode = j.get("shortcode", "")
            
            # URL format: https://apply.workable.com/{slug}/j/{shortcode}/
            job_url = f"https://apply.workable.com/{slug}/j/{shortcode}/" if slug else target.get("careers_url", "")

            # Every place the board shows, the main one first. No place and no remote flag stays blank: it was once
            # written as "Remote", which offered the role to everyone.
            loc_str = join_places([", ".join(x for x in (p.get("city"), p.get("country")) if x)
                                   for p in [j.get("location") or {}] + [q for q in j.get("locations") or [] if not q.get("hidden")]])
            loc_str = with_workplace(loc_str, j.get("workplace") or ("remote" if j.get("remote") else ""))

            posted_at = str(j.get("published") or "")[:10]       # blank when the board gives none: never today's date

            if not is_eligible(title, loc_str, j.get("description", "")):
                continue

            posting = JobPosting(
                target_id=target["id"],
                company=target["name"],
                title=title,
                url=job_url,
                location=loc_str,
                posted_at=posted_at,
                job_id=shortcode or str(j.get("id", "")),
            )
            posting.compute_fingerprint()
            jobs.append(posting)

        return jobs


class JazzHRScraper:
    """
    JazzHR boards, served at https://<tenant>.applytojob.com/apply/.

    JazzHR has no public JSON API (probed: /apply/feed and /apply/rss are 410, /jobs.json
    404s), but its board page carries everything ingest needs in ONE request per employer:
    each role's URL, title and location in a `list-group-item`, plus the employer's real
    name in an `Organization` JSON-LD block. That last part matters more than it looks -
    the tenant subdomain is a slug (`easeinc`, `160drivingacademy`), and a feed row reading
    "easeinc" instead of "Ease Inc" is the same class of defect as fabricated metadata.
    Descriptions are deliberately NOT fetched here: that is one request per posting rather
    than per employer, and `backfill_descriptions.py` already covers exactly this case for
    Workday, which is 43% of the index and has the identical list-endpoint limitation.

    A tenant whose subscription has lapsed keeps serving a page titled "JazzHR - Inactive
    Career Page" with zero roles. That reads as a healthy-but-empty board to anything that
    only counts rows, so it is detected explicitly and warned about - `ScrapeWarningCapture`
    then records the run as `error` rather than `empty`, which is the distinction
    `target_health` exists to draw (an employer with no openings this week must not look
    the same as a board that is gone).
    """

    # Rows are found by SPLITTING on the row-start marker rather than matching a start..end
    # pair. A row's location sits in a nested <ul><li>…</li></ul>, so an end-anchored
    # pattern has to stop at an inner </li> - and on a row whose location list is empty it
    # would run into the *next* row instead, silently merging two postings into one and
    # dropping the other. Splitting cannot do that: a chunk ends where the next row begins.
    _ROW_SPLIT_RE = re.compile(r"<li\s+class=[\"']list-group-item[\"']", re.I)
    # `https?`, not `https`. Measured: easeinc's board emits href="http://…" while
    # 10Pearls' and Brennan Center's emit https, and an https-only pattern returned zero
    # roles for a board that visibly had one. The URL is normalised to https before it
    # becomes a fingerprint, since dedup is sha1(url) (ADR 020) and the same posting
    # reachable under both schemes would otherwise store as two rows.
    _HREF_RE = re.compile(
        r"<a\s+href=[\"']https?://([a-z0-9-]+\.applytojob\.com/apply/[^\"'#?]+)[\"']\s*>\s*(.*?)\s*</a>",
        re.S | re.I)
    _LOC_RE = re.compile(r"fa-map-marker[\"'][^>]*>\s*</i>\s*([^<]+)", re.I)
    _ORG_RE = re.compile(
        r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", re.S | re.I)
    _INACTIVE_RE = re.compile(r"Inactive\s+Career\s+Page", re.I)

    # Every other scraper here throttles *within* one target (page N to page N+1), because
    # one target is one host. JazzHR inverts that: one request per target, but thousands of
    # targets all resolving to the same vendor. `SCRAPE_CONCURRENCY` is explicitly not a
    # rate limit (ADR 014 - it bounds sockets and Chromium pages across *different* hosts),
    # so at 12-wide this vendor alone would see ~23 sustained requests/second. This gate is
    # per-vendor and shared by every target in a run, which is the only place the limit can
    # live. Created lazily so importing this module never touches an event loop.
    _gate: Optional[asyncio.Semaphore] = None

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    @classmethod
    def _vendor_gate(cls) -> asyncio.Semaphore:
        if cls._gate is None:
            cls._gate = asyncio.Semaphore(JAZZHR_CONCURRENCY)
        return cls._gate

    def _org_name(self, html: str) -> str:
        """The employer's own stated name, from its board's Organization JSON-LD."""
        for block in self._ORG_RE.findall(html):
            try:
                data = json.loads(block.strip())
            except Exception:
                continue
            if isinstance(data, list):
                data = data[0] if data else {}
            if isinstance(data, dict) and str(data.get("@type")) == "Organization":
                name = (data.get("name") or "").strip()
                if name:
                    return name
        return ""

    async def scrape(self, target: dict) -> list[JobPosting]:
        url = target.get("scrape_url") or target.get("careers_url") or ""
        if not url:
            return []
        if not url.rstrip("/").endswith("/apply"):
            url = url.rstrip("/") + "/apply/"

        async with self._vendor_gate():
            r = await self.client.get(url, timeout=25, follow_redirects=True)
            await asyncio.sleep(JAZZHR_DELAY)
        if r.status_code != 200:
            log.warning(f"[jazzhr:{target['id']}] board returned {r.status_code} for {url}")
            return None

        html = r.text
        if self._INACTIVE_RE.search(html):
            log.warning(f"[jazzhr:{target['id']}] board is an inactive career page - "
                        f"the tenant exists but no longer publishes roles")
            # The warning is deliberate (recorded as `error`, not a healthy empty board),
            # but this answer is definitive: the generic Playwright fallback it would
            # otherwise trigger returned one navigation row for each of 121 lapsed tenants
            # and filed them all as degraded.
            no_fallback_ctx.set(True)
            return []

        company = self._org_name(html) or target.get("name") or target["id"]
        jobs: list[JobPosting] = []
        seen: set[str] = set()

        for block in self._ROW_SPLIT_RE.split(html)[1:]:
            m = self._HREF_RE.search(block)
            if not m:
                continue
            job_url = "https://" + m.group(1)
            # The anchor text is the title, wrapped across lines, padded, and HTML-escaped.
            # Unescape AFTER stripping tags, never before: doing it first would turn an
            # escaped `&lt;b&gt;` in the employer's own text into a tag that the strip then
            # eats. Seen live without this: "SRE (BI &amp; Data Ecosystems)".
            title = _clean_text(m.group(2))
            if not title or job_url in seen:
                continue
            seen.add(job_url)

            loc_m = self._LOC_RE.search(block)
            location = _clean_text(loc_m.group(1)) if loc_m else ""

            if not is_eligible(title, location, ""):
                continue

            # posted_at is left unset because the board page states no posting date, and
            # that now genuinely means the row carries no date: `parse_posted_date`
            # returns None rather than today. The card says SEEN instead of POSTED, which
            # is the true statement. (This comment used to flag the opposite as an
            # outstanding platform-wide bug - it was fixed for all ~30 sources at once.)
            posting = JobPosting(
                target_id=target["id"],
                company=company,
                title=title,
                url=job_url,
                location=location,
                job_id=job_url.rstrip("/").split("/")[-2] if "/apply/" in job_url else "",
            )
            posting.compute_fingerprint()
            jobs.append(posting)

        return jobs


class KulaScraper:
    """Kula (careers.kula.ai), an ATS used by Indian employers (Acko). Every board's page
    loads its postings from one public JSON endpoint, `api/internal/ats_job_posts`, with the
    account name in the query and the full description, offices and launch date inline.
    Postings live at `careers.kula.ai/<account>/<id>` (which redirects to a slugged URL; the
    id form is the stable one, so it is the fingerprint).

    target: scrape_url `https://careers.kula.ai/<account>`, scrape_method `kula_api`."""
    API = ("https://careers.kula.ai/api/internal/ats_job_posts?accountName={account}"
           "&page={page}&type=ats_job_post.index&items=99")

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    @staticmethod
    def account(target: dict) -> str:
        m = re.search(r"careers\.kula\.ai/([^/?#]+)", target.get("scrape_url") or "")
        return m.group(1) if m else target["id"]

    @staticmethod
    def parse(rows: list, target: dict, account: str) -> list[JobPosting]:
        jobs = []
        for p in rows:
            if not p.get("listed", True) or p.get("is_confidential"):
                continue
            job = p.get("ats_job") or {}
            title = " ".join((p.get("title") or "").split())
            description = html_to_text(job.get("job_description") or "")
            places = []
            for o in job.get("offices") or []:
                place = ", ".join(x for x in (o.get("city") or o.get("name"), o.get("state"),
                                              o.get("country")) if x)
                if o.get("remote") or o.get("workplace") == "remote":
                    place = f"Remote ({place})" if place else "Remote"
                else:
                    place = with_workplace(place, o.get("workplace"))
                places.append(place)
            location = "; ".join(dict.fromkeys(x for x in places if x))
            if not title or not is_eligible(title, location, description):
                continue
            posting = JobPosting(
                target_id=target["id"],
                company=target["name"],
                title=title,
                url=f"https://careers.kula.ai/{account}/{p.get('id')}",
                location=location,
                posted_at=p.get("launch_at") or "",
                job_id=str(p.get("id") or ""),
                description=description,
            )
            posting.compute_fingerprint()
            jobs.append(posting)
        return jobs

    async def scrape(self, target: dict) -> list[JobPosting]:
        account, rows, page = self.account(target), [], 1
        while len(rows) < MAX_JOBS_PER_TARGET:
            r = await self.client.get(self.API.format(account=urllib.parse.quote(account), page=page),
                                      headers={"Accept": "application/json"}, timeout=REQUEST_TIMEOUT)
            r.raise_for_status()
            data = r.json()
            rows.extend(data.get("data") or [])
            if page >= int((data.get("meta") or {}).get("pages") or 1):
                break
            page += 1
            await asyncio.sleep(0.5)
        return self.parse(rows, target, account)


class JsonFeedScraper:
    """An employer's own JSON job feed, described by the target rather than by code.

    Many careers pages that sit on no ATS still load their openings from one JSON endpoint
    of their own (Sahyadri Hospitals: `/api/get-career-List`, 64 roles). Writing a scraper
    per employer does not scale; describing the feed does:

        "scrape_method": "json_feed",
        "feed": {"url": ..., "items": "data" (dotted path; "" when the body is the list),
                 "title": "job_title", "link": "https://site/careers/{slug}",
                 "description": "job_description", "posted": "posted_date",
                 "location": "city" (optional key), "default_location": "Maharashtra, India",
                 "where": {"status": 1}}

    `link` is a template over the item's own fields. `default_location` is only for a feed
    whose items carry no place but whose employer is in one region (every Sahyadri
    hospital is in Maharashtra); it is never a guess about a single posting."""

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    @staticmethod
    def parse(data, target: dict) -> list[JobPosting]:
        feed = target["feed"]
        items = data
        for key in filter(None, (feed.get("items") or "").split(".")):
            items = (items or {}).get(key)
        jobs = []
        for it in items or []:
            if not isinstance(it, dict) or any(it.get(k) != v for k, v in (feed.get("where") or {}).items()):
                continue
            title = " ".join(str(it.get(feed["title"]) or "").split())
            try:
                url = feed["link"].format(**it)
            except (KeyError, IndexError):
                continue
            description = html_to_text(str(it.get(feed.get("description") or "") or ""))
            raw_loc = it.get(feed["location"]) if feed.get("location") else ""
            if isinstance(raw_loc, list):  # [{"city","state","country"}], primary place first
                raw_loc = "; ".join(", ".join(str(p[k]) for k in ("city", "state", "country") if p.get(k))
                                    for p in raw_loc if isinstance(p, dict))
            location = str(raw_loc or "")
            location = location or feed.get("default_location", "")
            if not title or not is_eligible(title, location, description):
                continue
            posting = JobPosting(
                target_id=target["id"], company=target["name"], title=title, url=url,
                location=location, posted_at=str(it.get(feed.get("posted") or "") or ""),
                job_id=str(it.get("id") or ""), description=description)
            posting.compute_fingerprint()
            jobs.append(posting)
        return jobs

    async def scrape(self, target: dict) -> list[JobPosting]:
        feed = target["feed"]
        if not feed.get("body"):
            r = await self.client.get(feed["url"], headers={"Accept": "application/json"},
                                      timeout=REQUEST_TIMEOUT)
            r.raise_for_status()
            return self.parse(r.json(), target)
        # POST/GraphQL feed: `body` is a JSON string with `{page}`; read pages until one is short.
        jobs, seen = [], set()
        headers = {"Accept": "application/json", "Content-Type": "application/json", **(feed.get("headers") or {})}
        for page in range(int(feed.get("max_pages", 20))):
            r = await self.client.post(feed["url"], content=feed["body"].replace("{page}", str(page)),
                                       headers=headers, timeout=REQUEST_TIMEOUT)
            r.raise_for_status()
            batch = self.parse(r.json(), target)
            new = [j for j in batch if j.url not in seen]
            seen.update(j.url for j in new)
            jobs += new
            raw = r.json()
            for key in filter(None, (feed.get("items") or "").split(".")):
                raw = (raw or {}).get(key)
            if not new or len(raw or []) < int(feed.get("page_size", 100)):
                break
        return jobs


class CustomSiteScraper:
    r"""A career site that sits on no ATS, read through its own sitemap, JSON-LD or RSS.

        "scrape_method": "custom_site",
        "site": {"kind": "sitemap", "url": "https://x.com/sitemap.xml", "job_url": "/jobs/\d+",
                 "max_details": 40}            # detail pages fetched per run (new/changed only)
        | {"kind": "listing", "urls": [...], "job_url": "optional regex for links to detail pages"}
        | {"kind": "rss", "url": "https://x.com/jobs.rss"}

    custom_site.py does the fetching (one conditional GET per list, robots.txt, one request at a
    time per host, 403/429 back-off). Here every record becomes a JobPosting, so the data-quality
    choke point and eligibility apply exactly as for an ATS. Returns None while the site is
    backed off, so the read is a failure and never "no openings"."""

    def __init__(self, client: httpx.AsyncClient):
        self.reader = custom_site_reader.CustomSiteReader(client)

    @staticmethod
    def to_postings(records: list[dict], target: dict) -> list[JobPosting]:
        jobs, seen = [], set()
        for rec in records:
            title = " ".join(str(rec.get("title") or "").split())
            url = rec.get("url") or ""
            if not title or not url or url in seen:
                continue
            description = html_to_text(str(rec.get("description") or ""))
            location = rec.get("location") or target.get("site", {}).get("default_location", "")
            if not is_eligible(title, location, description):
                continue
            seen.add(url)
            posting = JobPosting(
                target_id=target["id"], company=rec.get("company") or target["name"], title=title,
                url=url, location=location, posted_at=str(rec.get("posted_at") or ""),
                job_id=str(rec.get("job_id") or ""), description=description)
            posting.from_markup = True
            posting.compute_fingerprint()
            jobs.append(posting)
        return jobs

    async def scrape(self, target: dict) -> Optional[list[JobPosting]]:
        records = await self.reader.read(target)
        if records is None:
            mark_read_incomplete("custom site backed off or blocked")
            no_fallback_ctx.set(True)   # a blocked site is never retried through a browser
            return None
        return self.to_postings(records, target)


class NicheAtsScraper:
    r"""Small ATS vendors that publish a public no-auth feed (niche_ats.VENDORS: Personio, Breezy,
    BambooHR, Rippling, Gem, Pinpoint, Sense, Deel, Gupy, Talentio, HiBob). Target: "scrape_method": "niche_ats",
    "board": {"vendor": "gem", "slug": "acme"}. One GET per board per run through the polite,
    same-site, robots-checked fetch in custom_site; records become JobPostings as for any ATS.
    A vendor whose feed needs a request header (HiBob's `companyIdentifier`) gets it from niche_ats.feed_headers."""

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def scrape(self, target: dict) -> Optional[list[JobPosting]]:
        vendor, slug = target["board"]["vendor"], target["board"]["slug"]
        url = niche_ats.feed_url(vendor, slug)
        try:
            _, text, _ = await custom_site_reader.polite_get(self.client, url, site={"url": url},
                                                             headers=niche_ats.feed_headers(vendor, slug))
        except custom_site_reader.SiteBlocked as e:
            log.warning(f"[{target['id']}] {e}; not retried")
            no_fallback_ctx.set(True)
            return None
        return CustomSiteScraper.to_postings(niche_ats.parse(vendor, text or "", slug), target)


class AvatureScraper:
    r"""Avature career portals on the employer's own domain (careers.tesco.com, careers.tsmc.com,
    jobs.totalenergies.com, careers.woolworthsgroup.com.au, jobs.omterra.com). Their RSS feed only ever
    holds the 20 oldest postings, so this pages the server-rendered listing, newest first:
    `<scrape_url>/?jobRecordsPerPage=N&jobOffset=K`. Folder-style lists (".../Jobs") page with
    folderRecordsPerPage/folderOffset; put `listFilterMode=1` in scrape_url's query if the portal needs it.

    target: {"scrape_method": "avature_api", "scrape_url": "https://careers.tesco.com/en_GB/careers/SearchJobs",
             "avature": {"page_size": 10, "offset_param": "jobOffset", "size_param": "jobRecordsPerPage"}}

    The tenant caps the page size (6-20 seen), so the offset steps by the number of results a page actually
    returned; a page that adds no new job URL, or an offset past the legend's total ("1-10 of 743"), ends the
    read. One request at a time per host through custom_site.polite_get (robots.txt and Crawl-delay on the
    shared client, MIN_HOST_GAP, 403/429 stop). A large board can set `timeout_seconds` (Tesco ~75 pages)."""
    DEFAULT_PAGE = 10

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    @staticmethod
    def page_url(scrape_url: str, size_param: str, offset_param: str, size: int, offset: int) -> str:
        parts = urllib.parse.urlsplit(scrape_url)
        path = parts.path if parts.path.endswith("/") else parts.path + "/"
        keep = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
                if k not in (size_param, offset_param)]
        query = urllib.parse.urlencode(keep + [(size_param, str(size)), (offset_param, str(offset))])
        return urllib.parse.urlunsplit((parts.scheme, parts.netloc, path, query, ""))

    async def scrape(self, target: dict) -> Optional[list[JobPosting]]:
        cfg = target.get("avature") if isinstance(target.get("avature"), dict) else {}
        size = max(1, min(int(cfg.get("page_size") or self.DEFAULT_PAGE), 100))
        size_param = cfg.get("size_param") or "jobRecordsPerPage"
        offset_param = cfg.get("offset_param") or "jobOffset"
        base = target["scrape_url"]
        board = f"avature:{target['id']}"
        site = {"url": base}
        records, seen, offset, total, page, capped = [], set(), 0, None, 0, False
        while True:
            if page and read_time_up(board):
                break
            url = self.page_url(base, size_param, offset_param, size, offset)
            try:
                _, text, _ = await custom_site_reader.polite_get(
                    self.client, url, accept="text/html,application/xhtml+xml", site=site)
            except (custom_site_reader.SiteBlocked, crawl_policy.RobotsDisallowed) as e:
                if not page:
                    log.warning(f"[{board}] {e}; not retried")
                    no_fallback_ctx.set(True)
                    return None
                log.warning(f"[{board}] page at offset {offset} stopped: {e}")
                mark_read_incomplete(f"{board}: page at offset {offset} failed ({e})")
                break
            except Exception as e:
                if not page:
                    raise
                log.warning(f"[{board}] page at offset {offset} failed: {e}")
                mark_read_incomplete(f"{board}: page at offset {offset} failed ({e})")
                break
            text = text or ""
            if not page:
                total = niche_ats.avature_total(text)
            recs = niche_ats.parse_avature(text)
            new = [r for r in recs if r["url"] not in seen]
            if not new:
                break
            seen.update(r["url"] for r in new)
            records.extend(new)
            page += 1
            offset += len(recs)
            if total is not None and offset >= total:
                break
            if len(records) >= MAX_JOBS_PER_TARGET:
                stopped_at_cap(board, total)
                capped = True
                break
        note_read(reported=total, fetched=len(records), capped=capped)
        return CustomSiteScraper.to_postings(records, target)


class PeopleStrongScraper:
    """PeopleStrong (`<tenant>.peoplestrong.com`), an Indian ATS used by hospital chains and
    BFSI employers (Max Healthcare). Every candidate portal lists its openings from
    `POST /api/cp/rest/altone/cp/jobs/v1?offset=&limit=` with an empty JSON body -- no session
    needed. Each item has the title, its own `jobDetailUrl`, posting date, experience range,
    and the location as a path from country down (`India>DELHI>New Delhi>site...`).

    target: scrape_url `https://<tenant>.peoplestrong.com`, scrape_method `peoplestrong_api`."""
    PAGE = 50

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    @staticmethod
    def location(path: str) -> str:
        parts = [p.strip() for p in (path or "").split(">") if p.strip()]
        # country > state > city > (internal site names): keep the first three, city first.
        return ", ".join(reversed(parts[:3])) if parts else ""

    @staticmethod
    def parse(items: list, target: dict) -> list[JobPosting]:
        jobs = []
        for it in items or []:
            title = " ".join(str(it.get("jobTitle") or "").split())
            url = it.get("jobDetailUrl") or ""
            location = PeopleStrongScraper.location(it.get("locationHierarchyComplete") or "")
            if not title or not url or not is_eligible(title, location):
                continue
            posting = JobPosting(
                target_id=target["id"], company=target["name"], title=title, url=url,
                location=location, posted_at=it.get("jobPostedDate") or "",
                job_id=str(it.get("jobCode") or ""))
            m = re.match(r"\s*(\d+)", str(it.get("expRange") or ""))
            if m:
                posting.yoe_min = int(m.group(1))
            posting.compute_fingerprint()
            jobs.append(posting)
        return jobs

    async def scrape(self, target: dict) -> list[JobPosting]:
        host = target["scrape_url"].rstrip("/")
        items, offset = [], 0
        while len(items) < MAX_JOBS_PER_TARGET:
            r = await self.client.post(
                f"{host}/api/cp/rest/altone/cp/jobs/v1?offset={offset}&limit={self.PAGE}",
                json={}, headers={"Accept": "application/json"}, timeout=REQUEST_TIMEOUT)
            r.raise_for_status()
            data = r.json()
            batch = data.get("response") or []
            items.extend(batch)
            offset += self.PAGE
            if not batch or offset >= int(data.get("totalRecords") or 0):
                break
            await asyncio.sleep(0.5)
        return self.parse(items, target)


class RippleHireScraper:
    """RippleHire (`<tenant>.ripplehire.com`), an Indian HR-tech ATS (HDFC Bank). The tenant's
    own career site loads its list from `POST /candidate/candidatejobsearchpage` with a form
    field `careerSiteUrlParams` = JSON {page, search "*:*", token, source "CAREERSITE", pagesize};
    the token is the public one in the career-site URL. Each item carries title, its jobSeq,
    location(s) and an experience range; the list has no description or posting date (left empty).
    The posting URL is the career site's own detail route `#detail/job/<jobSeq>`.

    target: scrape_url `https://<tenant>.ripplehire.com/candidate/?token=<token>&source=CAREERSITE`,
    scrape_method `ripplehire_api`."""
    PAGE = 100

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    @staticmethod
    def parse(items: list, target: dict) -> list[JobPosting]:
        base = target["scrape_url"].split("#")[0]
        jobs = []
        for it in items or []:
            title = " ".join(str(it.get("jobTitle") or "").split())
            seq = str(it.get("jobSeq") or it.get("jobId") or "")
            location = " ".join(str(it.get("locations") or it.get("jobLocation") or "").split())
            if not title or not seq or not is_eligible(title, location):
                continue
            posting = JobPosting(
                target_id=target["id"], company=target["name"], title=title,
                url=f"{base}#detail/job/{seq}", location=location, job_id=seq)
            if isinstance(it.get("jobMinExp"), int):
                posting.yoe_min = it["jobMinExp"]
            posting.compute_fingerprint()
            jobs.append(posting)
        return jobs

    async def scrape(self, target: dict) -> list[JobPosting]:
        parts = urllib.parse.urlsplit(target["scrape_url"])
        token = (urllib.parse.parse_qs(parts.query).get("token") or [""])[0]
        if not token:
            raise ValueError("ripplehire_api scrape_url needs ?token=")
        endpoint = f"{parts.scheme}://{parts.netloc}/candidate/candidatejobsearchpage"
        items, page = [], 1
        while len(items) < MAX_JOBS_PER_TARGET:
            params = {"page": page, "search": "*:*", "token": token, "source": "CAREERSITE", "pagesize": self.PAGE}
            r = await self.client.post(
                endpoint, data={"careerSiteUrlParams": json.dumps(params), "lang": "en"},
                headers={"Accept": "application/json", "X-Requested-With": "XMLHttpRequest"},
                timeout=REQUEST_TIMEOUT)
            r.raise_for_status()
            batch = r.json()
            if not isinstance(batch, list) or not batch:
                break
            seen = {str(i.get("jobSeq")) for i in items}
            fresh = [b for b in batch if str(b.get("jobSeq")) not in seen]
            if not fresh:   # a tenant that ignores `page` would loop forever
                break
            items.extend(fresh)
            if len(batch) < self.PAGE:
                break
            page += 1
            await asyncio.sleep(0.5)
        return self.parse(items, target)


class RecruiteeScraper:
    """Recruitee (`<company>.recruitee.com`): one public endpoint, `/api/offers/`, with every
    published offer, its own `careers_url`, city/country and publish date (Framestore).

    target: scrape_url `https://<company>.recruitee.com`, scrape_method `recruitee_api`."""

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    @staticmethod
    def parse(data: dict, target: dict) -> list[JobPosting]:
        jobs = []
        for o in data.get("offers") or []:
            if o.get("status") not in (None, "published"):
                continue
            title = " ".join(str(o.get("title") or "").split())
            place = ", ".join(x for x in (o.get("city"), o.get("state_name") or o.get("state"), o.get("country")) if x)
            location = f"Remote ({place})" if o.get("remote") and place else ("Remote" if o.get("remote") else place)
            if not o.get("remote"):
                location = with_workplace(location, "hybrid" if o.get("hybrid") else "on_site" if o.get("on_site") else "")
            description = html_to_text(str(o.get("description") or "") + " " + str(o.get("requirements") or ""))
            if not title or not o.get("careers_url") or not is_eligible(title, location, description):
                continue
            posting = JobPosting(target_id=target["id"], company=target["name"], title=title,
                                 url=o["careers_url"], location=location,
                                 posted_at=str(o.get("published_at") or "")[:10],
                                 job_id=str(o.get("id") or ""), description=description)
            posting.compute_fingerprint()
            jobs.append(posting)
        return jobs

    async def scrape(self, target: dict) -> list[JobPosting]:
        host = target["scrape_url"].split("/api/")[0].rstrip("/")
        r = await self.client.get(f"{host}/api/offers/", headers={"Accept": "application/json"},
                                  timeout=REQUEST_TIMEOUT)
        r.raise_for_status()
        return self.parse(r.json(), target)


class KekaScraper:
    """Keka Hire (`<tenant>.keka.com/careers`), the HR suite many Indian startups and agencies
    use (Inc42, Anarock). The careers page embeds a script keyed by a portal GUID; the jobs
    behind it are `GET /careers/api/embedjobs/default/active/<guid>`, each with title, HTML
    description, structured locations, experience range and publish date. Postings live at
    `/careers/jobdetails/<id>`.

    target: scrape_url `https://<tenant>.keka.com/careers/api/embedjobs/default/active/<guid>`
    (or just `https://<tenant>.keka.com/careers/`, and the GUID is read from the portal info)."""
    GUID_RE = re.compile(r"embedjobs/(?:js|default/active)/([0-9a-f-]{36})", re.I)

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    @staticmethod
    def parse(rows: list, target: dict, base: str) -> list[JobPosting]:
        jobs = []
        for j in rows or []:
            title = " ".join(str(j.get("title") or "").split())
            locs = j.get("jobLocations") or []
            if isinstance(locs, str):
                try:
                    locs = json.loads(locs)
                except ValueError:
                    locs = []
            location = "; ".join(dict.fromkeys(
                ", ".join(x for x in (l.get("city") or l.get("name"), l.get("countryName")) if x)
                for l in locs if isinstance(l, dict)))
            description = html_to_text(str(j.get("description") or ""))
            if not title or not j.get("id") or not is_eligible(title, location, description):
                continue
            posting = JobPosting(target_id=target["id"], company=target["name"], title=title,
                                 url=f"{base}/careers/jobdetails/{j['id']}", location=location,
                                 posted_at=str(j.get("publishedOn") or "")[:10],
                                 job_id=str(j["id"]), description=description)
            m = re.match(r"\s*(\d+)", str(j.get("experience") or ""))
            if m:
                posting.yoe_min = int(m.group(1))
            posting.compute_fingerprint()
            jobs.append(posting)
        return jobs

    async def scrape(self, target: dict) -> list[JobPosting]:
        url = target["scrape_url"]
        base = re.match(r"https?://[^/]+", url).group(0)
        m = self.GUID_RE.search(url)
        if not m:
            # The page loads the id by script; the portal's own info names it in its
            # document paths (`/ats/documents/<guid>/careerportal/...`).
            info = await self.client.get(f"{base}/careers/api/organization/default/careerportalinfo",
                                         headers={"Accept": "application/json"}, timeout=REQUEST_TIMEOUT)
            m = re.search(r"/documents/([0-9a-f-]{36})/", info.text, re.I)
            if not m:
                raise ValueError("no Keka career portal id in careerportalinfo")
        r = await self.client.get(f"{base}/careers/api/embedjobs/default/active/{m.group(1)}",
                                  headers={"Accept": "application/json"}, timeout=REQUEST_TIMEOUT)
        r.raise_for_status()
        return self.parse(r.json(), target, base)


class ZwayamScraper:
    """Zwayam (Info Edge's ATS), whose career sites sit on employers' own domains: cult.fit,
    Motherhood and Nova IVF hospitals, Hinduja Hospital, Kia India. Every site searches
    `POST public.zwayam.com/jobs/search` (multipart: `filterCri` JSON with the page start,
    the site's `domain`, and its base64 `companyId`), 10 postings a page. A posting opens at
    `<site base>/jobview/<jobUrl>?id=<id>`.

    target: scrape_method `zwayam_api`, `zwayam`: {"domain": "careers.cult.fit",
    "company_id": "MTU0NzA=", "base": "https://careers.cult.fit/cult/"}"""
    SEARCH = "https://public.zwayam.com/jobs/search"

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    @staticmethod
    def parse(hits: list, target: dict) -> list[JobPosting]:
        base = target["zwayam"]["base"].rstrip("/")
        jobs = []
        for h in hits or []:
            s = h.get("_source") or {}
            title = " ".join(str(s.get("jobTitle") or "").split())
            slug, jid = s.get("jobUrl"), s.get("id") or h.get("_id")
            location = (s.get("locationSeparatedbySlash") or s.get("officeLocation") or "").replace("/", ", ")
            description = html_to_text(str(s.get("jobDescription") or s.get("description") or ""))
            if not title or not slug or not jid or not is_eligible(title, location, description):
                continue
            created = s.get("jobCreatedDate") or s.get("createdDate")
            posting = JobPosting(
                target_id=target["id"], company=target["name"], title=title,
                url=f"{base}/jobview/{slug}?id={jid}", location=location,
                posted_at=(datetime.fromtimestamp(created / 1000, tz=timezone.utc).date().isoformat()
                           if isinstance(created, (int, float)) and created > 0 else ""),
                job_id=str(jid), description=description)
            if isinstance(s.get("minYearOfExperience"), int):
                posting.yoe_min = s["minYearOfExperience"]
            posting.compute_fingerprint()
            jobs.append(posting)
        return jobs

    async def scrape(self, target: dict) -> list[JobPosting]:
        cfg, hits, start = target["zwayam"], [], 0
        while len(hits) < MAX_JOBS_PER_TARGET:
            crit = {"paginationStartNo": start, "selectedCall": "sort",
                    "sortCriteria": {"name": "modifiedDate", "isAscending": False}, "anyOfTheseWords": ""}
            r = await self.client.post(self.SEARCH, timeout=REQUEST_TIMEOUT, files={
                "filterCri": (None, json.dumps(crit)), "domain": (None, cfg["domain"]),
                "companyId": (None, cfg["company_id"])})
            r.raise_for_status()
            data = (r.json() or {}).get("data") or {}
            batch = data.get("data") or []
            hits.extend(batch)
            start += len(batch)
            if not batch or not data.get("hasMoreData") or start >= int(data.get("totalCount") or 0):
                break
            await asyncio.sleep(0.5)
        return self.parse(hits, target)


class ZappyhireScraper:
    """Zappyhire multi-tenant careers (HDB Financial at careers.hdbfs.com).

    The SPA calls `GET <api>/api/jobs/jobsearch/?page=N&page_size=100`, an Elasticsearch-shaped
    JSON (`results.hits[]._source`: job id, title, location, department, job_type). The
    listing carries no description or date, so none is invented. A posting opens at
    `<base>/apply?job=<id>`.

    target: scrape_method `zappyhire_api`, `zappyhire`: {"api": "https://hdbfs.zappyhire-multitenant-be-prod.zappyhire.com",
    "base": "https://careers.hdbfs.com"}"""
    PAGE = 100

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    @staticmethod
    def parse(hits: list, target: dict) -> list[JobPosting]:
        base = target["zappyhire"]["base"].rstrip("/")
        jobs = []
        for h in hits:
            s = h.get("_source") or {}
            title = " ".join(str(s.get("title") or "").split())
            jid = s.get("job")
            location = str(s.get("location") or "").strip()
            if not title or not jid or not is_eligible(title, location):
                continue
            posting = JobPosting(target_id=target["id"], company=target["name"], title=title,
                                 url=f"{base}/apply?job={jid}", location=location, job_id=str(jid))
            posting.compute_fingerprint()
            jobs.append(posting)
        return jobs

    async def scrape(self, target: dict) -> list[JobPosting]:
        api = target["zappyhire"]["api"].rstrip("/")
        hits, page = [], 1
        while len(hits) < MAX_JOBS_PER_TARGET:
            # 40 pages in a row under a loaded worker: one dropped connection (an exception
            # whose str() is empty) used to discard the whole board and fall back to a
            # Playwright read of the SPA shell, which returns nothing. Retry the page; if it
            # still fails after rows were read, keep them as a partial read.
            batch = None
            for attempt in range(3):
                try:
                    r = await self.client.get(f"{api}/api/jobs/jobsearch/?page={page}&page_size={self.PAGE}",
                                              headers={"Accept": "application/json"},
                                              timeout=max(REQUEST_TIMEOUT, 45))
                    r.raise_for_status()
                    batch = ((r.json() or {}).get("results") or {}).get("hits") or []
                    break
                except (httpx.HTTPError, ValueError) as e:
                    log.warning(f"[zappyhire] {e!r} on page {page} (attempt {attempt + 1})")
                    await asyncio.sleep(2 * 2 ** attempt)
            if batch is None:
                if not hits:
                    raise RuntimeError(f"zappyhire page {page} unreadable")
                mark_read_incomplete(f"zappyhire: stopped at page {page}")
                break
            hits.extend(batch)
            if len(batch) < self.PAGE:
                break
            page += 1
            await asyncio.sleep(0.5)
        return self.parse(hits, target)


class ZohoRecruitScraper:
    """Zoho Recruit career sites (`<org>.zohorecruit.in`, or a custom domain such as
    careers.zohocorp.com). `GET /recruit/v2/public/Job_Openings?pagename=Careers&source=CareerSite`
    returns every published opening as JSON (no paging: page/per_page are rejected). With
    `extra_fields` the description is included.

    target: scrape_url the full feed URL, scrape_method `zoho_recruit_api`; the posting
    host is taken from the URL."""

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    @staticmethod
    def parse(data: dict, target: dict, base: str) -> list[JobPosting]:
        jobs = []
        for j in (data or {}).get("data") or []:
            if j.get("Publish") is False or j.get("Is_Locked"):
                continue
            title = " ".join(str(j.get("Posting_Title") or j.get("Job_Opening_Name") or "").split())
            place = ", ".join(dict.fromkeys(str(x).strip() for x in (
                j.get("City"), j.get("State"), j.get("Country") or j.get("Country1")) if x))
            url = j.get("$url") or (f"{base}/jobs/Careers/{j['id']}" if j.get("id") else "")
            if not title or not url or not is_eligible(title, place):
                continue
            posting = JobPosting(
                target_id=target["id"], company=target["name"], title=title, url=url, location=place,
                description=html_to_text(str(j.get("Job_Description") or "")),
                posted_at=str(j.get("Date_Opened") or "")[:10], job_id=str(j.get("id") or ""))
            m = re.match(r"\s*(\d+)", str(j.get("Work_Experience") or ""))
            if m:
                posting.yoe_min = int(m.group(1))
            posting.compute_fingerprint()
            jobs.append(posting)
        return jobs

    async def scrape(self, target: dict) -> list[JobPosting]:
        url = target["scrape_url"]
        r = await self.client.get(url, headers={"Accept": "application/json"}, timeout=REQUEST_TIMEOUT)
        r.raise_for_status()
        return self.parse(r.json(), target, re.match(r"https?://[^/]+", url).group(0))


class HiringThingScraper:
    """
    HiringThing boards, which are almost never served from hiringthing.com.

    HiringThing is white-labelled: its customers' boards live on the *reseller's* domain,
    one subdomain per employer - `ovation-bistro-bar-llc.prismhr-hire.com`,
    `weldwerks.opendoor-ats.com`, `ca25.hiring-dutchbros.com`. A 40-tenant sample of the
    vendor's own sitemap index hit 18 distinct registrable domains and only ONE on
    hiringthing.com. So unlike JazzHR (`<slug>.applytojob.com`) the tenant here is the
    whole host, and there is no domain to pattern-match on - which is exactly why the host
    has to come from the vendor's sitemap and never from a guess. See
    discover_ats_tenants.harvest_hiringthing.

    One request per employer carries everything ingest needs: each row is a
    `job-container` div with the posting's href, title, location and machine-readable pay.
    Two things on that page are deliberately NOT used:

      * the employer name is taken from `og:title`, not from JSON-LD - the listing page
        has no ld+json at all. Measured on every board checked, `og:title` is character-
        for-character the `JobPosting.hiringOrganization.name` on that board's job detail
        pages ("O'Hara Corporation", "WeldWerks Brewing", "Dutch Bros Davis Area"), so it
        is the employer stating its own name, and getting it the other way costs a second
        request per employer to learn the same string.
      * `job-description` is a stopword-stripped search blob, not prose. Verbatim from a
        live board: "Please Note: passively collecting applications packaging technician
        but may not currently opening. will regularly review incoming resumes reach out
        openings arise." Storing that would put broken English on the card, so
        descriptions come from `backfill_descriptions.py` like the other bulk vendors.

    ponytail: a tenant that never existed and one whose subscription lapsed are the same
    page to us - the reseller serves a 200 placeholder with zero rows (measured:
    `…xyz123.prismhr-hire.com`, 2.3KB, titled "PrismHR Hiring"), and `*.hiringthing.com`
    403s. There is no "Inactive Career Page" string to key on as JazzHR has, so both read
    as `empty`. Telling them apart would need the reseller product names; do that if
    lapsed tenants start dominating the empty count.
    """

    # Split on the row marker rather than matching a start..end pair, for the reason
    # JazzHRScraper documents: a row's fields sit in nested divs, so an end-anchored
    # pattern stops at the wrong </div> and merges two postings into one.
    _ROW_SPLIT_RE = re.compile(r'<div\s+class="job-container"', re.I)
    _ID_RE = re.compile(r'data-job-id="(\d+)"', re.I)
    _HREF_RE = re.compile(
        r'<a\s+class="mobile-apply-link"\s+href="(/job/\d+/[^"#?]*)"[^>]*>\s*'
        r"<h2[^>]*>(.*?)</h2>", re.S | re.I)
    _LOC_RE = re.compile(r'<div\s+class="job-location"[^>]*>(.*?)</div>', re.S | re.I)
    _OG_RE = re.compile(
        r'<meta[^>]+property="og:title"[^>]+content="([^"]*)"', re.I)
    _SALARY_RE = re.compile(
        r'data-react-class="HiringThing\.Components\.JobSalary"[^>]*'
        r'data-react-props="([^"]*)"', re.I)
    # The vendor's own words for the pay period, mapped to the five the jobs table stores
    # (db_schema.py: year|month|week|day|hour). Measured across 10 boards: hourly 137,
    # annually 31, weekly 11. A period this does not recognise drops the whole salary
    # rather than guessing one - see below, the four fields travel together.
    _PERIOD = {"hourly": "hour", "daily": "day", "weekly": "week",
               "monthly": "month", "annually": "year", "yearly": "year"}

    # Per-vendor, for the reason JazzHR needs one: thousands of targets, one origin. The
    # many reseller hostnames are cosmetic - they serve the same application and the job
    # ids are global across them, so a per-host limit would not be a limit at all.
    _gate: Optional[asyncio.Semaphore] = None

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    @classmethod
    def _vendor_gate(cls) -> asyncio.Semaphore:
        if cls._gate is None:
            cls._gate = asyncio.Semaphore(HIRINGTHING_CONCURRENCY)
        return cls._gate

    def _salary(self, block: str) -> dict:
        """The pay the employer entered into the ATS, as four fields or none.

        `minSalary` is null on a large share of the rows that carry the widget at all (87
        of 206 measured), and a figure without its currency and period is not a salary,
        it is a number - so anything incomplete yields nothing rather than a partial row.
        """
        m = self._SALARY_RE.search(block)
        if not m:
            return {}
        try:
            props = json.loads(html.unescape(m.group(1)))
        except Exception:
            return {}
        period = self._PERIOD.get(str(props.get("payFrequency") or "").lower())
        lo, hi = props.get("minSalary") or {}, props.get("maxSalary") or {}
        currency = (lo.get("currency") or hi.get("currency") or "").strip()
        try:
            lo_v = float(lo["amount"]) if lo.get("amount") else None
            hi_v = float(hi["amount"]) if hi.get("amount") else None
        except (TypeError, ValueError):
            return {}
        if not period or not currency or (lo_v is None and hi_v is None):
            return {}
        return {"salary_min": lo_v if lo_v is not None else hi_v,
                "salary_max": hi_v if hi_v is not None else lo_v,
                "salary_currency": currency, "salary_period": period}

    async def scrape(self, target: dict) -> list[JobPosting]:
        url = target.get("scrape_url") or target.get("careers_url") or ""
        m = re.match(r"https?://([^/]+)", url)
        if not m:
            return []
        host = m.group(1)

        async with self._vendor_gate():
            r = await self.client.get(f"https://{host}/", timeout=25,
                                      follow_redirects=True)
            await asyncio.sleep(HIRINGTHING_DELAY)
        if r.status_code != 200:
            log.warning(f"[hiringthing:{target['id']}] board returned {r.status_code} "
                        f"for https://{host}/")
            return None

        page = r.text
        og = self._OG_RE.search(page)
        company = (_clean_text(og.group(1)) if og else "") or target.get("name") \
            or target["id"]

        jobs: list[JobPosting] = []
        seen: set[str] = set()
        for block in self._ROW_SPLIT_RE.split(page)[1:]:
            href = self._HREF_RE.search(block)
            if not href:
                continue
            job_url = f"https://{host}{href.group(1)}"
            title = _clean_text(href.group(2))
            if not title or job_url in seen:
                continue
            seen.add(job_url)

            loc_m = self._LOC_RE.search(block)
            location = _clean_text(loc_m.group(1)) if loc_m else ""
            if not is_eligible(title, location, ""):
                continue

            id_m = self._ID_RE.search(block)
            # posted_at stays unset: the board states no date. The card then says SEEN
            # rather than POSTED, which is the true statement.
            posting = JobPosting(
                target_id=target["id"],
                company=company,
                title=title,
                url=job_url,
                location=location,
                job_id=id_m.group(1) if id_m else "",
                **self._salary(block),
            )
            posting.compute_fingerprint()
            jobs.append(posting)

        return jobs


class UsajobsScraper:
    """
    USAJOBS Search API (data.usajobs.gov) -- the real, official public API for the
    entire US federal government, covering every agency in one feed (this is why NASA
    doesn't need its own separate federal-hiring target: its postings arrive here under
    their own OrganizationName). GET https://data.usajobs.gov/api/search, auth via two
    headers (Host is set by httpx from the URL): User-Agent (the registered contact
    email) and Authorization-Key.

    Unlike every other scraper here, `company` is taken per-posting from
    OrganizationName rather than from `target["name"]` -- one target genuinely covers
    thousands of different employers, which is the whole point of using this API
    instead of scraping each federal agency's own careers page one at a time.
    """

    BASE_URL = "https://data.usajobs.gov/api/search"

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def scrape(self, target: dict) -> list[JobPosting]:
        if not USAJOBS_API_KEY or not USAJOBS_USER_AGENT:
            log.warning("[usajobs] USAJOBS_API_KEY/USAJOBS_USER_AGENT not set - skipping")
            return []

        headers = {
            "Host": "data.usajobs.gov",
            "User-Agent": USAJOBS_USER_AGENT,
            "Authorization-Key": USAJOBS_API_KEY,
        }
        jobs: list[JobPosting] = []
        page = 1
        per_page = 500  # USAJOBS' own documented max
        while len(jobs) < MAX_JOBS_PER_TARGET:
            params = {"ResultsPerPage": per_page, "Page": page}
            r = await self.client.get(self.BASE_URL, params=params, headers=headers, timeout=20)
            if r.status_code != 200:
                log.warning(f"[usajobs] {r.status_code} on page {page}")
                break

            items = (r.json().get("SearchResult") or {}).get("SearchResultItems") or []
            if not items:
                break

            for item in items:
                d = item.get("MatchedObjectDescriptor") or {}
                title = d.get("PositionTitle", "")
                company = d.get("OrganizationName", "") or "US Federal Government"
                location = d.get("PositionLocationDisplay", "")
                apply_uris = d.get("ApplyURI") or []
                url = apply_uris[0] if apply_uris else d.get("PositionURI", "")

                if not is_eligible(title, location):
                    continue

                posted_at = parse_posted_date(d.get("PublicationStartDate"))

                posting = JobPosting(
                    target_id=target["id"],
                    company=company,
                    title=title,
                    url=url,
                    location=location,
                    posted_at=posted_at,
                    job_id=d.get("PositionID", ""),
                )
                posting.compute_fingerprint()
                jobs.append(posting)

                if len(jobs) >= MAX_JOBS_PER_TARGET:
                    break

            if len(items) < per_page:
                break
            page += 1
            await asyncio.sleep(0.2)

        return jobs


NHS_CONTRACT_KINDS = {"permanent": "permanent", "fixed-term": "contract", "locum": "contract",
                      "bank": "part_time", "voluntary": "volunteer", "apprenticeship": "apprenticeship"}


class NhsJobsScraper:
    """NHS Jobs public search feed (jobs.nhs.uk/api/v1/search_xml): every live vacancy across
    NHS trusts and GP practices in England and Wales, ~12,500 at a time. No key. Like USAJOBS,
    `company` is the posting's own employer (the trust), and candidates apply on NHS Jobs
    itself, which is the trusts' recruitment system rather than a reposting board.

    Measured before this: 17 UK nursing roles in the whole index."""

    URL = "https://www.jobs.nhs.uk/api/v1/search_xml"
    PER_PAGE = 100  # the feed's ceiling; larger `limit` values still return 100
    # The whole feed is ~12,500 rows in ~125 requests (~2 min); the global 5,000 cap is for
    # single employers and would drop 60% of the NHS.
    CAP = 20000

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    @staticmethod
    def parse(xml_text: str, target: dict) -> tuple[list[JobPosting], int]:
        from defusedxml.ElementTree import fromstring
        root = fromstring(xml_text)
        jobs = []
        for v in root.iter("vacancyDetails"):
            g = lambda k: (v.findtext(k) or "").strip()  # noqa: E731
            title, url = g("title"), g("url")
            if not title or not url:
                continue
            places = [p.text.strip() for p in v.iter("location") if p.text and p.text.strip()]
            location = "; ".join(f"{p}, United Kingdom" for p in places) or "United Kingdom"
            # The salary and contract lines are stated by the advert; the description extractors
            # read them from here rather than this reader guessing a band.
            # The feed writes "£28392.00"; compensation.py wants the separator a person would
            # write before it treats a bare figure as pay.
            salary = re.sub(r"\d{4,}(?=\.\d\d\b|\b)", lambda m: f"{int(m.group()):,}", g("salary"))
            desc = "\n".join(x for x in (g("description"), salary and f"Salary: {salary}",
                                         g("type") and f"Employment: {g('type')}") if x)
            if not is_eligible(title, location, desc):
                continue
            posting = JobPosting(
                target_id=target["id"], company=g("employer") or "NHS", title=title, url=url,
                location=location, posted_at=parse_posted_date(g("postDate")[:19]),
                job_id=g("reference") or g("id"), description=desc)
            # The feed states the engagement in a field of its own; the text classifier read
            # "Contract:" as a contract job. Bank is the NHS's flexible as-needed shift pool,
            # the closest existing kind being part time.
            kind = NHS_CONTRACT_KINDS.get(g("type").lower())
            if kind and posting.employment_type != "volunteer":
                posting.employment_type = kind
            posting.compute_fingerprint()
            jobs.append(posting)
        pages = int((root.findtext("totalPages") or "0").strip() or 0)
        return jobs, pages

    async def scrape(self, target: dict) -> list[JobPosting]:
        jobs: list[JobPosting] = []
        page, pages = 1, 1
        while page <= pages and len(jobs) < self.CAP:
            # Unsorted, the feed reorders between requests: one pass saw 900 rows twice and
            # missed as many. Newest-first is stable; a row posted mid-pass only repeats.
            # One transient error used to end the pass halfway (6,395 of 12,498 rows).
            for attempt in range(3):
                try:
                    r = await self.client.get(self.URL, params={"page": page, "limit": self.PER_PAGE,
                                                                "sort": "publicationDateDesc"},
                                              headers={"User-Agent": BOT_UA}, timeout=30)
                    if r.status_code == 200:
                        break
                    log.warning(f"[nhs_jobs] {r.status_code} on page {page}")
                except httpx.HTTPError as e:
                    log.warning(f"[nhs_jobs] {e!r} on page {page}")
                    r = None
                await asyncio.sleep(2 * 2 ** attempt)
            if r is None or r.status_code != 200:
                mark_read_incomplete(f"nhs page {page} failed")
                break
            batch, pages = self.parse(r.text, target)
            jobs.extend(batch)
            page += 1
            if page <= pages and read_time_up("nhs_jobs"):
                break
            await asyncio.sleep(0.3)
        return jobs[:self.CAP]


class TeachingVacanciesScraper:
    """GOV.UK Teaching Vacancies (teaching-vacancies.service.gov.uk/api/v1/jobs.json): every
    live school vacancy in England, ~7,000 at a time, schema.org JobPosting rows under an Open
    Government Licence. No key. `company` is the posting's own school or trust; candidates
    apply on the service itself, which is the schools' recruitment system, not a reposting board.

    Teachers, heads, teaching assistants, SENCos and school support staff, a field the index
    held a few hundred rows of before this."""

    URL = "https://teaching-vacancies.service.gov.uk/api/v1/jobs.json"
    CAP = 12000
    CONTRACT_KINDS = {"FULL_TIME": "permanent", "PART_TIME": "part_time", "CONTRACTOR": "contract",
                      "TEMPORARY": "contract", "INTERN": "internship", "VOLUNTEER": "volunteer"}

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    @classmethod
    def parse(cls, payload: dict, target: dict) -> tuple[list[JobPosting], int]:
        jobs = []
        for row in payload.get("data") or []:
            title, url = (row.get("title") or "").strip(), (row.get("url") or "").strip()
            if not title or not url:
                continue
            addr = ((row.get("jobLocation") or {}).get("address")) or {}
            place = ", ".join(x for x in (addr.get("addressLocality"), addr.get("addressRegion")) if x)
            location = f"{place}, United Kingdom" if place else "United Kingdom"
            org = (row.get("hiringOrganization") or {}).get("name") or "School"
            kinds = row.get("employmentType") or []
            kinds = [kinds] if isinstance(kinds, str) else kinds
            body = html_to_text(row.get("description") or "")
            desc = "\n".join(x for x in (body, kinds and f"Employment: {', '.join(kinds)}",
                                         row.get("occupationalCategory") and
                                         f"Category: {row['occupationalCategory']}") if x)
            if not is_eligible(title, location, desc):
                continue
            posting = JobPosting(target_id=target["id"], company=org, title=title, url=url,
                                 location=location, posted_at=parse_posted_date(row.get("datePosted") or ""),
                                 job_id=url.rsplit("/", 1)[-1], description=desc)
            kind = cls.CONTRACT_KINDS.get(kinds[0]) if len(kinds) == 1 else None
            if kind and posting.employment_type != "volunteer":
                posting.employment_type = kind
            # The feed is schools only: a title the classifier left empty is school staff, and
            # "Teaching Assistant" there is a classroom role, not a university one.
            if not posting.category_path:
                posting.category_path = "education"
            elif posting.category_path.startswith("education/higher_ed") and "lecturer" not in title.lower():
                posting.category_path = taxonomy.refine_category("education/school_teaching", title)
            posting.compute_fingerprint()
            jobs.append(posting)
        return jobs, int((payload.get("meta") or {}).get("totalPages") or 0)

    PAGE_CONCURRENCY = 4
    # Stop starting pages after this long, so a slow feed ends as a partial read the run
    # keeps (degraded) instead of as the 900s hard timeout, which discards every row.
    DEADLINE_SECS = 600

    async def _page(self, page: int):
        for attempt in range(3):
            try:
                r = await self.client.get(self.URL, params={"page": page},
                                          headers={"User-Agent": BOT_UA}, timeout=30)
                if r.status_code == 200:
                    return r.json()
                log.warning(f"[teaching_vacancies] {r.status_code} on page {page}")
            except (httpx.HTTPError, ValueError) as e:
                log.warning(f"[teaching_vacancies] {e!r} on page {page}")
            await asyncio.sleep(2 * 2 ** attempt)
        return None

    async def scrape(self, target: dict) -> list[JobPosting]:
        t0 = time.monotonic()
        first = await self._page(1)
        if first is None:
            return []
        jobs, pages = self.parse(first, target)
        rest = list(range(2, pages + 1))
        failed = 0
        for i in range(0, len(rest), self.PAGE_CONCURRENCY):
            if len(jobs) >= self.CAP:
                break
            if time.monotonic() - t0 > self.DEADLINE_SECS:
                failed += len(rest) - i
                break
            chunk = rest[i:i + self.PAGE_CONCURRENCY]
            for payload in await asyncio.gather(*(self._page(n) for n in chunk)):
                if payload is None:
                    failed += 1
                else:
                    jobs.extend(self.parse(payload, target)[0])
            await asyncio.sleep(0.3)
        if failed:
            mark_read_incomplete(f"teaching vacancies: {failed} of {pages} pages not read")
        return jobs[:self.CAP]


class NeogovScraper:
    """NEOGOV / governmentjobs.com agency boards: city, county, state, court, prosecutor and
    school-district hiring in the US (teachers, attorneys, public defenders, clerks, analysts).
    `scrape_url` is `https://www.governmentjobs.com/careers/<agency>`; the listing is server
    rendered HTML, ten rows a page, and carries no location, so the target states the agency's
    own `location` ("Los Angeles County, CA, United States") rather than anything guessed."""

    PAGE_CAP = 80
    ITEM_RE = re.compile(r'<li class="list-item" data-job-id="(\d+)">(.*?)</li>\s*(?=<li class="list-item"|</ul>)', re.S)
    LINK_RE = re.compile(r'<a [^>]*class="item-details-link"[^>]*data-department-name="([^"]*)"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', re.S)

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    @classmethod
    def parse(cls, html_text: str, target: dict) -> list[JobPosting]:
        base = target["scrape_url"].split("/careers/")[0] or "https://www.governmentjobs.com"
        location = target.get("location") or "United States"
        jobs = []
        for job_id, block in cls.ITEM_RE.findall(html_text):
            m = cls.LINK_RE.search(block)
            if not m:
                continue
            dept, href, title = html.unescape(m.group(1)).strip(), m.group(2), html_to_text(m.group(3)).strip()
            if not title:
                continue
            meta = html_to_text(block.split('class="list-meta"')[-1].split('class="list-entry"')[0])
            entry = re.search(r'<div class="list-entry">(.*?)</div>', block, re.S)
            desc = "\n".join(x for x in (html_to_text(entry.group(1)) if entry else "", dept and f"Department: {dept}",
                                         " ".join(meta.split())) if x)
            if not is_eligible(title, location, desc):
                continue
            posting = JobPosting(target_id=target["id"], company=target.get("name") or "Government agency",
                                 title=title, url=base + href, location=location, posted_at=None,
                                 job_id=job_id, description=desc)
            posting.compute_fingerprint()
            jobs.append(posting)
        return jobs

    async def scrape(self, target: dict) -> list[JobPosting]:
        jobs: list[JobPosting] = []
        seen: set = set()
        t0 = time.monotonic()
        for page in range(1, self.PAGE_CAP + 1):
            # Under the 300s target timeout, which would discard every row: end as a partial read.
            if time.monotonic() - t0 > 240:
                mark_read_incomplete(f"neogov: stopped at page {page} after 240s")
                break
            r = None
            for attempt in range(3):
                try:
                    r = await self.client.get(target["scrape_url"], params={"page": page, "pagetype": "jobOpportunitiesJobs"},
                                              headers={"User-Agent": BOT_UA, "X-Requested-With": "XMLHttpRequest"},
                                              timeout=30)
                    if r.status_code == 200:
                        break
                except httpx.HTTPError as e:
                    log.warning(f"[neogov] {e!r} on {target['id']} page {page}")
                    r = None
                await asyncio.sleep(2 * 2 ** attempt)
            if r is None or r.status_code != 200:
                if jobs:
                    mark_read_incomplete(f"neogov: page {page} unreadable")
                break
            batch = self.parse(r.text, target)
            fresh = [j for j in batch if j.job_id not in seen]
            if not r.text.count('class="list-item"') or (not fresh and not batch):
                break
            seen.update(j.job_id for j in fresh)
            jobs.extend(fresh)
            if not fresh:
                break
            await asyncio.sleep(0.3)
        return jobs


class OracleCloudHCMScraper:
    """
    Oracle Cloud HCM Careers JSON API.
    GET https://{tenant}.fa.oraclecloud.com/hcmRestApi/resources/latest/recruitingCEJobRequisitions?...
    Returns: { items: [ { requisitionList: [ { Id, Title, PostedDate, PrimaryLocation, ShortDescriptionStr, ... } ] } ] }
    """

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def scrape(self, target: dict) -> list[JobPosting]:
        api_url = target.get("scrape_url", "")
        if not api_url:
            return []

        base_host = "jpmc.fa.oraclecloud.com"
        site_number = "CX_1001"
        try:
            parsed = urllib.parse.urlparse(api_url)
            base_host = parsed.netloc
            match = re.search(r"siteNumber=([^,;&\s]+)", api_url)
            if match:
                site_number = match.group(1)
        except Exception:
            pass

        headers = {
            "User-Agent": BOT_UA,
            "Accept": "application/json",
        }

        # Oracle serves 100 requisitions per call and reports the real total in
        # `TotalJobsCount`. Without paging we kept only that first page: JPMorgan Chase
        # publishes 7,349 roles and we were ingesting 100 of them - 98.6% of a top-tier
        # employer's openings missing. Paging goes inside the `finder` parameter as
        # `,limit=N,offset=N`, not as ordinary query args.
        reqs = []
        offset = 0
        page_size = 100
        while True:
            page_url = f"{api_url},limit={page_size},offset={offset}"
            r = await paced_send(ORACLE_PACER, lambda: self.client.get(
                page_url, headers=headers, timeout=REQUEST_TIMEOUT))
            if r.status_code != 200:
                log.warning(f"[oracle] rate limited/forbidden ({r.status_code}) on {page_url}")
                # A failure on the first page means we got nothing; on a later page keep
                # the rows already collected rather than discarding a partial scrape.
                if offset == 0:
                    return None
                mark_read_incomplete(f"oracle page at offset {offset} returned {r.status_code}")
                break

            items = r.json().get("items") or []
            if not items:
                break
            page = items[0].get("requisitionList") or []
            reqs.extend(page)
            total = items[0].get("TotalJobsCount")

            if len(page) < page_size:
                break
            offset += page_size
            if offset >= MAX_JOBS_PER_TARGET:
                stopped_at_cap(f"oracle:{target['id']}", total)
                break
            if total and offset >= total:
                break
            if read_time_up("oracle"):
                break

        jobs: list[JobPosting] = []

        for req in reqs:
            title = req.get("Title", "")
            job_id = str(req.get("Id", ""))
            
            job_url = f"https://{base_host}/hcmUI/CandidateExperience/en/sites/{site_number}/job/{job_id}"
            
            loc = with_workplace(req.get("PrimaryLocation", "") or "", req.get("WorkplaceTypeCode") or req.get("WorkplaceType"))
            desc = req.get("ShortDescriptionStr", "") or ""

            posted_date_str = req.get("PostedDate", "")
            try:
                posted_at = date.fromisoformat(posted_date_str) if posted_date_str else date.today()
            except Exception:
                posted_at = date.today()

            if not is_eligible(title, loc, desc):
                continue

            posting = JobPosting(
                target_id=target["id"],
                company=target["name"],
                title=title,
                url=job_url,
                location=loc,
                posted_at=posted_at,
                job_id=job_id,
                description=desc,
            )
            posting.compute_fingerprint()
            jobs.append(posting)

        return jobs


class RedditScraper:
    """
    Scrapes public subreddits via old.reddit.com's unauthenticated JSON API.

    old.reddit.com still serves JSON for public subreddits without any app registration -
    Reddit's API restriction only affects OAuth2 'script' apps. Public read-only JSON
    at old.reddit.com/r/{sub}/new.json works with a standard browser User-Agent.

    Strategy:
    - Fetches up to 3 pages (300 posts) per subreddit
    - Filters by flair (Hiring / Opportunity / Job Post) OR title keywords
    - Excludes candidate pitches, 3+ YoE mentions, senior/lead titles
    - Extracts company name from title heuristics
    """

    # Subreddits where every post is a job listing
    JOB_SUBREDDITS = {"devopsjobs", "remotepython", "forhire", "indianstartups"}
    # Flair text that signals a hiring post
    JOB_FLAIRS = {
        "hiring", "job post", "opportunity", "internship", "job posting",
        "jobs", "looking to hire", "recruit", "work opportunity",
    }
    HEADERS = {
        "User-Agent": BOT_UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }

    def __init__(self, client: httpx.AsyncClient, browser=None):
        self.client = client
        self.browser = browser

    def _is_job_post(self, title: str, flair: str, subreddit: str) -> bool:
        title_lower = title.lower()
        flair_lower = (flair or "").lower()
        sub_lower = subreddit.lower()

        # Strict rejection of candidates looking for a job ([FOR HIRE], [FOR-HIRE], seeking work, hire me)
        SEEKER_RE = re.compile(r"(\[|\b)(for[\s\-_]*hire|seeking[\s\-_]*(a\s+)?(job|work)|looking[\s\-_]*for[\s\-_]*(a\s+)?(job|work)|available[\s\-_]*for[\s\-_]*hire|hire[\s\-_]*me|resume[\s\-_]*review)(\]|\b)", re.IGNORECASE)
        if SEEKER_RE.search(title_lower) or SEEKER_RE.search(flair_lower):
            return False

        # Strict rejection of custom tool showcases ("built an app", "my new project", "open source")
        TOOL_RE = re.compile(r"\b(built|made|created)\b.*\b(tool|app|website|project|script|platform)\b|\b(my|our)\s+new\s+(app|tool|project)\b|\bopen\s*source\s+project\b", re.IGNORECASE)
        if TOOL_RE.search(title_lower):
            return False

        if sub_lower not in self.JOB_SUBREDDITS:
            # Check flair
            if not any(f in flair_lower for f in self.JOB_FLAIRS):
                # Keyword fallback strictly for employers hiring
                hiring_kws = [
                    "[hiring]", "hiring", "internship", "intern",
                    "opening", "opportunity", "we are looking for",
                    "recruiting", "job opening", "position open"
                ]
                if not any(k in title_lower for k in hiring_kws):
                    return False

        # Exclude candidate pitches / discussions
        if any(k in title_lower for k in [
            "seeking work", "resume feedback", "how to", "how do i",
            "help me", "career advice", "interview prep", "resume review", "advice needed"
        ]):
            return False

        # Exclude senior roles
        if any(k in title_lower for k in ["senior", "staff", "principal", "lead", "manager"]):
            return False
        if re.search(r"\b([3-9]|\d{2,})\+?\s*(?:yr|year|yoe|exp)\b", title_lower):
            return False

        return True

    def _extract_company(self, title: str) -> str:
        m = re.search(r"(?:at|by|for|@)\s+([A-Z][a-zA-Z0-9\s&.]+?)(?:[|\(,]|$)", title)
        if m:
            return m.group(1).strip()
        parts = re.split(r"[|\-\u2013\u2014]", title)
        if len(parts) > 1:
            return parts[0].strip()
        return "Reddit Post"

    async def scrape(self, target: dict) -> list[JobPosting]:
        subreddit = target.get("subreddit", "devopsjobs")
        jobs: list[JobPosting] = []
        pages = 0
        url = f"https://old.reddit.com/r/{subreddit}/new/"

        while pages < 3 and url:
            use_playwright = False
            html = ""
            try:
                r = await self.client.get(
                    url,
                    headers=self.HEADERS,
                    timeout=REQUEST_TIMEOUT,
                )
                if r.status_code in (403, 429):
                    log.warning(f"[reddit] r/{subreddit} blocked/rate-limited (HTTP {r.status_code}) on page {pages}. Trying Playwright...")
                    use_playwright = True
                else:
                    r.raise_for_status()
                    html = r.text
            except Exception as e:
                log.warning(f"[reddit] r/{subreddit} page {pages} fetch error: {e}. Trying Playwright...")
                use_playwright = True

            if use_playwright and self.browser:
                context = None
                try:
                    context = await self.browser.new_context(
                        user_agent=BOT_UA
                    )
                    page = await context.new_page()
                    try:
                        await Stealth().apply_stealth_async(page)
                    except Exception:
                        pass
                    await crawl_policy.goto(page, url, wait_until="networkidle", timeout=30000)
                    await asyncio.sleep(2)
                    html = await page.content()
                except Exception as pe:
                    log.warning(f"[reddit] Playwright fetch failed for r/{subreddit} page {pages}: {pe}")
                    break
                finally:
                    if context:
                        try:
                            await context.close()
                        except Exception:
                            pass
            elif use_playwright:
                break

            soup = BeautifulSoup(html, "html.parser")
            things = soup.find_all("div", class_="thing")
            if not things:
                break

            for t in things:
                title_a = t.find("a", class_="title")
                if not title_a:
                    continue
                title = title_a.text.strip()
                href = title_a["href"]
                
                flair_el = t.find("span", class_="linkflairlabel")
                flair = flair_el.text.strip() if flair_el else ""
                
                if not self._is_job_post(title, flair, subreddit):
                    continue

                if not is_eligible(title):
                    continue

                # Form full URL
                post_url = href if href.startswith("http") else f"https://old.reddit.com{href}"
                
                # Fetch description if it's a self-post
                description = ""
                if "old.reddit.com/r/" in post_url or "reddit.com/r/" in post_url:
                    try:
                        detail_r = await self.client.get(post_url, headers=self.HEADERS, timeout=5)
                        if detail_r.status_code == 200:
                            detail_soup = BeautifulSoup(detail_r.text, "html.parser")
                            entry = detail_soup.find("div", class_="entry")
                            if entry:
                                body_el = entry.find("div", class_="usertext-body")
                                if body_el:
                                    description = body_el.text.strip()
                    except Exception:
                        pass

                # Verify work authorization and YoE on description body if successfully fetched
                if description:
                    desc_lower = description.lower()
                    if re.search(r"\b([3-9]|\d{2,})\+?\s*(?:yr|year|yoe|exp)\b", desc_lower):
                        continue
                    if WORK_AUTH_EXCLUDE.search(desc_lower):
                        continue

                loc = "Remote"
                loc_match = re.search(r"\[([^\]]+)\]", title)
                if loc_match:
                    loc = loc_match.group(1)

                post_id = t.get("data-fullname") or hashlib.sha1(post_url.encode()).hexdigest()[:12]
                time_el = t.find("time")
                posted_at = time_el["datetime"] if time_el else str(datetime.now().date())

                posting = JobPosting(
                    target_id=f"reddit_{subreddit.lower()}",
                    company=self._extract_company(title),
                    title=title,
                    url=post_url,
                    location=loc,
                    posted_at=posted_at,
                    job_id=post_id,
                    description=description,
                )
                posting.compute_fingerprint()
                jobs.append(posting)

            # Find next page URL
            next_btn = soup.find("span", class_="next-button")
            if next_btn:
                next_link = next_btn.find("a")
                url = next_link["href"] if next_link else None
            else:
                url = None

            pages += 1
            await asyncio.sleep(2)  # polite delay between pages

        log.info(f"[reddit] r/{subreddit}: {len(jobs)} eligible posts across {pages} page(s)")
        return jobs





class GitHubIssueScraper:
    """
    Track open issues on OSS repos (vLLM, AITER) for contribution opportunities.
    These aren't jobs but are the proof-of-work pipeline.
    GET https://api.github.com/repos/{owner}/{repo}/issues?labels=good+first+issue&state=open
    """

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def scrape(self, target: dict) -> list[JobPosting]:
        api_url = target.get("scrape_url", "")
        if not api_url:
            return []

        headers = {"Accept": "application/vnd.github.v3+json"}
        if GITHUB_TOKEN:
            headers["Authorization"] = f"token {GITHUB_TOKEN}"

        try:
            r = await self.client.get(api_url, headers=headers, timeout=REQUEST_TIMEOUT)
            r.raise_for_status()
            issues = r.json()
        except Exception as e:
            log.warning(f"[github:{target['id']}] fetch error: {e}")
            return []

        jobs = []
        for issue in issues:
            title = f"[CONTRIBUTE] {issue.get('title', '')}"
            posting = JobPosting(
                target_id=target["id"],
                company=target["name"],
                title=title,
                url=issue.get("html_url", ""),
                location="open-source",
                posted_at=issue.get("created_at", ""),
                job_id=str(issue.get("number", "")),
            )
            posting.compute_fingerprint()
            jobs.append(posting)

        return jobs


# ---------------------------------------------------------------------------
# AGGREGATOR PLATFORM SCRAPERS - Dedicated JSON/RSS APIs
# ---------------------------------------------------------------------------

class ArbeitnowScraper:
    """
    Arbeitnow public JSON API - no auth required.
    GET https://www.arbeitnow.com/api/job-board-api
    Returns: { data: [ { slug, company_name, title, description, jobTypes, location, tags, url, remote, visa_sponsorship } ] }
    Supports ?visa_sponsorship=true filter.
    """
    BASE = "https://www.arbeitnow.com/api/job-board-api"

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def scrape(self, target: dict) -> list[JobPosting]:
        jobs: list[JobPosting] = []
        page = 1
        while True:
            try:
                r = await self.client.get(
                    self.BASE,
                    params={"page": page},
                    timeout=REQUEST_TIMEOUT,
                )
                r.raise_for_status()
                data = r.json()
            except Exception as e:
                log.warning(f"[arbeitnow] fetch error page {page}: {e}")
                break

            batch = data.get("data", [])
            if not batch:
                break

            for j in batch:
                title = j.get("title", "")
                location = j.get("location", "Remote" if j.get("remote") else "")
                job_types = j.get("jobTypes", []) or []
                tags = j.get("tags", []) or []
                description = j.get("description", "")

                # Only internships or sponsored (we relax to any dev role with sponsorship)
                is_intern = any(
                    "intern" in jt.lower() for jt in job_types
                ) or ROLE_INCLUDE.search(title)
                has_sponsor = j.get("visa_sponsorship", False)

                if not is_intern and not has_sponsor:
                    continue
                if ROLE_EXCLUDE.search(title):
                    continue

                job_url = j.get("url", "") or f"https://www.arbeitnow.com/jobs/{j.get('slug', '')}"
                posting = JobPosting(
                    target_id=target["id"],
                    company=j.get("company_name", target["name"]),
                    title=title,
                    url=job_url,
                    location=location,
                    posted_at=str(j.get("created_at", "")),
                    job_id=j.get("slug", ""),
                    description=description,
                )
                posting.compute_fingerprint()
                jobs.append(posting)

            # Arbeitnow paginates via meta.current_page / meta.last_page
            meta = data.get("meta", {})
            last_page = meta.get("last_page", 1)
            if page >= last_page:
                break
            page += 1
            await asyncio.sleep(1)

        return jobs


class RemoteOKScraper:
    """
    RemoteOK public JSON API - no auth, 24h delay.
    GET https://remoteok.com/api
    Returns: JSON array; first element is a {legal} object, rest are jobs.
    Fields: id, company, position, tags, description, url, date, salary_min/max
    """
    BASE = "https://remoteok.com/api"

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def scrape(self, target: dict) -> list[JobPosting]:
        try:
            r = await self.client.get(
                self.BASE,
                headers={"Accept": "application/json"},
                timeout=REQUEST_TIMEOUT,
            )
            r.raise_for_status()
            data = r.json()
        except Exception as e:
            log.warning(f"[remoteok] fetch error: {e}")
            return None

        jobs: list[JobPosting] = []
        for j in data:
            if not isinstance(j, dict) or not j.get("position"):
                continue
            title = j.get("position", "")
            company = j.get("company", target["name"])
            tags = j.get("tags", []) or []
            description = j.get("description", "") or ""

            # Check eligibility - RemoteOK is US-centric so relax_location
            if not ROLE_INCLUDE.search(title):
                # Also check tags for intern/junior
                if not any("intern" in tg.lower() or "junior" in tg.lower() for tg in tags):
                    continue
            if ROLE_EXCLUDE.search(title):
                continue

            job_url = j.get("url", "") or f"https://remoteok.com/remote-jobs/{j.get('id', '')}"
            if job_url.startswith("/"):
                job_url = f"https://remoteok.com{job_url}"

            posting = JobPosting(
                target_id=target["id"],
                company=company,
                title=title,
                url=job_url,
                location="Remote",
                posted_at=str(j.get("date", "")),
                job_id=str(j.get("id", "")),
                description=description,
            )
            posting.compute_fingerprint()
            jobs.append(posting)

        return jobs


class RemotiveScraper:
    """
    Remotive public JSON API - no auth.
    GET https://remotive.com/api/remote-jobs?category=software-dev
    Returns: { jobs: [ { id, url, title, company_name, category, job_type, publication_date, description, salary } ] }
    Rate limit: max 4 calls/day, 2/min.
    """
    BASE = "https://remotive.com/api/remote-jobs"
    # Relevant categories for the user's profile
    CATEGORIES = ["software-dev", "devops-sysadmin", "data"]

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def scrape(self, target: dict) -> list[JobPosting]:
        jobs: list[JobPosting] = []
        for category in self.CATEGORIES:
            try:
                r = await self.client.get(
                    self.BASE,
                    params={"category": category},
                    timeout=REQUEST_TIMEOUT,
                )
                r.raise_for_status()
                data = r.json()
            except Exception as e:
                log.warning(f"[remotive] fetch error category={category}: {e}")
                continue

            for j in data.get("jobs", []):
                title = j.get("title", "")
                company = j.get("company_name", target["name"])
                job_type = j.get("job_type", "")
                description = j.get("description", "") or ""

                # Filter for intern/entry-level
                is_intern = ROLE_INCLUDE.search(title) or (
                    "intern" in job_type.lower() if job_type else False
                )
                if not is_intern:
                    continue
                if ROLE_EXCLUDE.search(title):
                    continue

                posting = JobPosting(
                    target_id=target["id"],
                    company=company,
                    title=title,
                    url=j.get("url", ""),
                    location="Remote",
                    posted_at=j.get("publication_date", ""),
                    job_id=str(j.get("id", "")),
                    description=description,
                )
                posting.compute_fingerprint()
                jobs.append(posting)

            await asyncio.sleep(1)  # respect rate limit

        return jobs


class WeWorkRemotelyScraper:
    """
    We Work Remotely RSS feed - public, no auth.
    RSS: https://weworkremotely.com/remote-jobs.rss
    Programming category: https://weworkremotely.com/categories/remote-programming-jobs.rss
    """
    FEEDS = [
        "https://weworkremotely.com/categories/remote-programming-jobs.rss",
        "https://weworkremotely.com/categories/remote-devops-sysadmin-jobs.rss",
    ]

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def scrape(self, target: dict) -> list[JobPosting]:
        jobs: list[JobPosting] = []
        for feed_url in self.FEEDS:
            try:
                r = await self.client.get(feed_url, timeout=REQUEST_TIMEOUT)
                r.raise_for_status()
                root = ET.fromstring(r.text)
            except Exception as e:
                log.warning(f"[weworkremotely] feed error {feed_url}: {e}")
                continue

            ns = {"media": "http://search.yahoo.com/mrss/"}
            for item in root.findall(".//item"):
                # <title><![CDATA[Company: Job Title]]></title>
                raw_title = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or "").strip()
                region = (item.findtext("region") or "Remote").strip()
                pub_date = (item.findtext("pubDate") or "").strip()

                # WWR titles format: "Company Name: Job Title"
                if ": " in raw_title:
                    company, title = raw_title.split(": ", 1)
                else:
                    company = target["name"]
                    title = raw_title

                if not ROLE_INCLUDE.search(title):
                    continue
                if ROLE_EXCLUDE.search(title):
                    continue

                posting = JobPosting(
                    target_id=target["id"],
                    company=company.strip(),
                    title=title.strip(),
                    url=link,
                    location=region,
                    posted_at=pub_date,
                    job_id=hashlib.sha1(link.encode()).hexdigest()[:12],
                )
                posting.compute_fingerprint()
                jobs.append(posting)

        return jobs


class HNHiringScraper:
    """
    Hacker News "Who is Hiring" monthly thread via Algolia HN API.
    Step 1: Find the latest thread by searching author=whoishiring.
    Step 2: Fetch all top-level comments (each = one job listing).
    Step 3: Filter by ROLE_INCLUDE keywords in text.
    """
    ALGOLIA_BASE = "https://hn.algolia.com/api/v1"

    @property
    def hiring_keywords(self) -> list[str]:
        """Empty in "all" mode, which means "keep every listing in the thread" - see
        role_search_terms(). The early-career keyword list is a coverage ceiling, not a
        quality filter."""
        mode = os.getenv("SCRAPE_ROLE_TYPE", "all").lower()
        if mode == "all":
            return []
        kws = []
        if mode in ("internship", "both"):
            kws.extend(["intern", "internship", "co-op", "placement", "trainee"])
        if mode in ("new_grad", "both", "founding_engineer"):
            kws.extend(["graduate", "grad", "early career", "entry level", "junior", "founding"])
        return list(dict.fromkeys(kws))

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def _get_latest_thread_id(self) -> Optional[str]:
        """Find the most recent 'Who is hiring' thread by sorting hits by date."""
        try:
            r = await self.client.get(
                f"{self.ALGOLIA_BASE}/search_by_date",
                params={
                    "query": "Ask HN: Who is hiring",
                    "tags": "story,author_whoishiring",
                    "hitsPerPage": 3,
                },
                timeout=REQUEST_TIMEOUT,
            )
            r.raise_for_status()
            data = r.json()
            hits = data.get("hits", [])
            if hits:
                # Return the most recent one (first after date sort)
                return hits[0].get("objectID")
        except Exception as e:
            log.warning(f"[hn_hiring] failed to find thread: {e}")
        return None

    async def scrape(self, target: dict) -> list[JobPosting]:
        comments_to_process = []
        
        # 1. Monthly Who is Hiring thread
        thread_id = await self._get_latest_thread_id()
        if thread_id:
            try:
                r = await self.client.get(
                    f"{self.ALGOLIA_BASE}/items/{thread_id}",
                    timeout=REQUEST_TIMEOUT,
                )
                r.raise_for_status()
                thread = r.json()
                for c in thread.get("children", []):
                    comments_to_process.append({
                        "id": str(c.get("id")),
                        "text": c.get("text") or "",
                        "created_at": str(c.get("created_at", "")),
                        "author": c.get("author", "unknown")
                    })
            except Exception as e:
                log.warning(f"[hn_hiring] fetch thread error: {e}")

        # 2. Algolia search for founding roles in the last 30 days
        import time
        thirty_days_ago = int(time.time()) - (30 * 24 * 3600)
        search_queries = ["\"founding engineer\"", "\"founding developer\"", "\"founding team\""]
        
        for q in search_queries:
            try:
                r = await self.client.get(
                    f"{self.ALGOLIA_BASE}/search_by_date",
                    params={
                        "tags": "comment",
                        "query": q,
                        "numericFilters": f"created_at_i>{thirty_days_ago}",
                        "hitsPerPage": 100
                    },
                    timeout=REQUEST_TIMEOUT,
                )
                r.raise_for_status()
                search_data = r.json()
                for h in search_data.get("hits", []):
                    cid = str(h.get("objectID"))
                    comments_to_process.append({
                        "id": cid,
                        "text": h.get("comment_text") or "",
                        "created_at": h.get("created_at") or "",
                        "author": h.get("author", "unknown")
                    })
            except Exception as e:
                log.warning(f"[hn_hiring] search query error for {q}: {e}")

        # Deduplicate
        unique_comments = {}
        for c in comments_to_process:
            if c["id"] not in unique_comments:
                unique_comments[c["id"]] = c

        jobs: list[JobPosting] = []
        for c in unique_comments.values():
            raw_html = c.get("text") or ""
            if not raw_html:
                continue
            
            # Must mention matching keywords (no keywords configured = keep everything)
            text_lower = raw_html.lower()
            kws = self.hiring_keywords
            if kws and not any(kw in text_lower for kw in kws):
                continue

            # Senior roles are only excluded when a narrow mode is explicitly requested.
            # Dropping every listing that mentions 3+ years is the same coverage ceiling
            # as the keyword lists - the YOE is captured by the tagger and matched against
            # the user's own experience at read time, so it doesn't need excluding here.
            if kws and re.search(r"\b([3-9]|\d{2,})\+?\s*(?:yr|year|yoe|exp)\b", text_lower):
                continue

            # Extract clean text and title from first line
            raw_text = raw_html.replace("<p>", "\n").replace("</p>", "")
            clean_text = html.unescape(re.sub(r"<[^>]+>", "", raw_text))     # "(https:&#x2F;&#x2F;" -> "(https://"
            lines = [line.strip() for line in clean_text.split("\n") if line.strip()]
            first_line = lines[0] if lines else "HN Hiring Post"
            title = first_line[:120]

            # Parse location and company from first line
            loc_str = "various"
            company_name = "HN Who's Hiring"
            
            if "|" in first_line:
                parts = [p.strip() for p in first_line.split("|")]
                if len(parts) >= 1:
                    company_name = parts[0]
                    # Strip URLs like (https://...) or (url.com)
                    company_name = re.sub(r"\([^)]*https?://[^)]*\)", "", company_name).strip()
                    company_name = re.sub(r"\(?[a-zA-Z0-9-]+\.[a-zA-Z]{2,4}\)?", "", company_name).strip()
                    company_name = company_name.strip("()[] ")
                    if not company_name:
                        company_name = "HN Who's Hiring"
                
                if len(parts) >= 3:
                    title = parts[1]
                    loc_str = parts[2]
                elif len(parts) >= 2:
                    title = parts[1]
                    loc_str = "various"
            
            if "remote" in first_line.lower() and "remote" not in loc_str.lower():
                loc_str += " (remote)"

            # Check eligibility
            relax_location_ctx.set("remote" in text_lower)
            if not is_eligible(title, location=loc_str, description=clean_text):
                continue

            rtype = classified_role_type_ctx.get()
            comment_url = f"https://news.ycombinator.com/item?id={c.get('id')}"
            posting = JobPosting(
                target_id=target["id"],
                company=company_name,
                title=title,
                url=comment_url,
                location=loc_str,
                posted_at=str(c.get("created_at", "")),
                job_id=str(c.get("id", "")),
                role_type=rtype,
            )
            posting.compute_fingerprint()
            jobs.append(posting)

        return jobs


class NaukriScraper:
    """Naukri.com, India's largest job board, read under an agreement whose condition is at
    least 8 hours between scraping attempts (enforced by the target's `min_interval_hours`
    window, not here).

    A search page (`/staff-nurse-jobs-in-india`, `/...-2` for page 2) loads its results from
    `jobapi/v3/search` with a token its own script computes per request, so this loads the
    pages as a browser does and reads the JSON each page receives -- never calling the API
    directly. Every row carries what Naukri itself says: the hiring company (an employer or a
    recruiting consultancy, as listed), place, experience range, disclosed salary, posting
    time and Naukri's job URL. The old DOM reader matched no cards on the current page and
    wrote "Naukri Recruiter" as the employer when it could not find one.

    target: `naukri_keywords` (comma-separated, default DEFAULT_KEYWORDS), `naukri_location`
    (default "india"), `naukri_pages` per keyword (default 2, 20 jobs a page)."""
    DEFAULT_KEYWORDS = [
        "staff nurse", "medical officer", "resident doctor", "pharmacist", "lab technician",
        "physiotherapist", "radiographer", "medical coder", "medical representative",
        "hospital administration", "area sales manager", "sales executive", "field sales",
        "business development executive", "relationship manager", "inside sales", "telecaller",
        "key account manager", "channel sales", "retail sales", "graphic designer", "video editor",
        "motion graphics", "animator", "content writer", "copywriter", "social media manager",
        "digital marketing executive", "photographer", "ui ux designer", "front office executive",
        "chef", "hotel management", "customer support", "accountant", "hr executive",
        "teacher", "fresher", "intern", "software developer", "data analyst",
    ]
    GAP_SECONDS = 3.0

    def __init__(self, client: httpx.AsyncClient, browser):
        self.client = client
        self.browser = browser

    @staticmethod
    def search_url(keyword: str, location: str, page: int) -> str:
        slug = lambda s: re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
        return (f"https://www.naukri.com/{slug(keyword)}-jobs-in-{slug(location)}"
                + (f"-{page}" if page > 1 else ""))

    @staticmethod
    def parse(data: dict, target: dict) -> list[JobPosting]:
        jobs = []
        for j in data.get("jobDetails") or []:
            title = " ".join(str(j.get("title") or "").split())
            company = " ".join(str(j.get("companyName") or "").split())
            jd = j.get("jdURL") or ""
            if not title or not company or not jd:
                continue
            places = {p.get("type"): p.get("label") for p in j.get("placeholders") or []}
            location = places.get("location") or ""
            description = html_to_text(str(j.get("jobDescription") or ""))
            if not is_eligible(title, location, description):
                continue
            created = j.get("createdDate")
            posted = (datetime.fromtimestamp(created / 1000, tz=timezone.utc).date().isoformat()
                      if isinstance(created, (int, float)) and created > 0 else "")
            posting = JobPosting(
                target_id=target["id"], company=company, title=title,
                url=urllib.parse.urljoin("https://www.naukri.com/", jd),
                location=location, posted_at=posted, job_id=str(j.get("jobId") or ""),
                description=description)
            try:
                posting.yoe_min = int(j.get("minimumExperience"))
            except (TypeError, ValueError):
                pass
            sal = j.get("salaryDetail") or {}
            if not sal.get("hideSalary") and (sal.get("minimumSalary") or 0) > 0:
                # Naukri's figures are annual CTC.
                posting.salary_min = float(sal["minimumSalary"])
                posting.salary_max = float(sal.get("maximumSalary") or sal["minimumSalary"])
                posting.salary_currency = sal.get("currency") or "INR"
                posting.salary_period = "year"
            posting.compute_fingerprint()
            jobs.append(posting)
        return jobs

    async def scrape(self, target: dict) -> list[JobPosting]:
        keywords = [k.strip() for k in (target.get("naukri_keywords") or "").split(",") if k.strip()] \
            or self.DEFAULT_KEYWORDS
        location = target.get("naukri_location") or "india"
        pages = int(target.get("naukri_pages") or 2)
        jobs, seen = [], set()
        context = await self.browser.new_context(
            user_agent=(BOT_UA),
            viewport={"width": 1280, "height": 900}, locale="en-IN")
        page = await context.new_page()
        try:
            for kw in keywords:
                for n in range(1, pages + 1):
                    if len(jobs) >= MAX_JOBS_PER_TARGET:
                        return jobs
                    try:
                        async with page.expect_response(
                                lambda r: "/jobapi/v3/search" in r.url, timeout=30000) as info:
                            await crawl_policy.goto(page, self.search_url(kw, location, n),
                                            wait_until="domcontentloaded", timeout=45000)
                        resp = await info.value
                    except Exception as e:
                        log.warning(f"[naukri] no results feed for '{kw}' page {n}: {e}")
                        break
                    if resp.status in (401, 403, 429):
                        # Blocked: stop the whole run rather than keep knocking.
                        log.warning(f"[naukri] search answered {resp.status}; stopping this run")
                        return jobs
                    try:
                        data = await resp.json()
                    except Exception:
                        break
                    rows = [j for j in self.parse(data, target) if j.fingerprint not in seen]
                    seen.update(j.fingerprint for j in rows)
                    jobs.extend(rows)
                    await asyncio.sleep(self.GAP_SECONDS)
                    if len(data.get("jobDetails") or []) < 20:
                        break
            return jobs
        finally:
            try:
                await context.close()
            except Exception:
                pass


async def _goto_with_backoff(page, url: str, timeout: int, label: str):
    """`page.goto()` that treats a 429/403 as worth one retry rather than an immediate
    give-up. Shared by the Apple/Google/Meta DOM-extraction scrapers (see
    _scrape_apple/_scrape_google/_scrape_meta) - none of the three has ever actually
    been OBSERVED rate-limiting a real run here (checked directly: several dry runs at
    up to 35 concurrent targets, zero 429s/403s from any of the three), but the
    Playwright-based scrapers had no retry path at all before this, unlike
    WorkdayScraper's fetch_page, which does. Matching that rather than waiting to find
    out the hard way in production.

    Returns the Playwright Response (may be None if the navigation itself raised,
    which page.goto already logs by returning None on some drivers - callers should
    treat a None return the same as an empty page).
    """
    try:
        resp = await crawl_policy.goto(page, url, wait_until="domcontentloaded", timeout=timeout)
    except Exception as e:
        log.warning(f"[{label}] navigation error on {url}: {e}")
        return None
    if resp and resp.status in (403, 429):
        # Playwright gives a plain dict with lower-case names.
        wait = round(retry_wait({"Retry-After": resp.headers.get("retry-after")}, 2.0, 10.0), 1)
        log.warning(f"[{label}] rate limited ({resp.status}) on {url}, retrying once after {wait}s")
        await asyncio.sleep(wait)
        try:
            resp = await crawl_policy.goto(page, url, wait_until="domcontentloaded", timeout=timeout)
        except Exception as e:
            log.warning(f"[{label}] navigation error on retry of {url}: {e}")
            return None
    return resp


def parse_metacareers_anchor_text(text: str) -> tuple[str, str, str]:
    """Splits one `a[href^="/profile/job_details/"]` anchor's inner text into
    (title, location, description). Pulled out of `_scrape_meta` as a pure function
    so the parsing rule is unit-testable without a browser.

    metacareers.com's job cards put title, locations and team/org tags all inside the
    same anchor with no class-based signal separating them - only line position and one
    literal separator character tell them apart:

        Critical Facility Engineer          <- title, always line 0
        Henrico, VA                         <- first location, always line 1
        ⋅                                   <- separator: another location follows
        Mesa, AZ
        ⋅
        Kansas City, MO
        ...
        +23 more                            <- optional overflow marker, itself
                                                treated as part of the location run
        Data Center                         <- once a line ISN'T preceded by "⋅",
        Data Center Operations                 locations have ended; everything from
                                                here on is a team/org tag, joined into
                                                `description` for the tagger.

    A posting with only one location has no "⋅" at all (line 2 is a tag directly, e.g.
    "Menlo Park, CA" \\n "Facebook" \\n "Instagram" \\n ...) - the loop below falls
    straight out on the first iteration in that case, which is the correct answer, not
    a special case.
    """
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    if not lines:
        return "", "", ""
    title = lines[0]
    rest = lines[1:]
    locations: list[str] = []
    i = 0
    if rest:
        locations.append(rest[0])
        i = 1
        while i + 1 < len(rest) and rest[i] == "⋅":
            locations.append(rest[i + 1])
            i += 2
    tags = rest[i:]
    return title, ", ".join(locations), " ".join(tags)


_READ_JSONLD_JS = """() => Array.from(document.querySelectorAll('script[type="application/ld+json"]'))
    .map(s => { try { return JSON.parse(s.textContent); } catch (e) { return null; } })
    .filter(x => x)"""


def jsonld_job_postings(blobs: list, target: dict, page_url: str) -> list["JobPosting"]:
    """Rows from schema.org JobPosting markup on a careers page (however nested: @graph,
    ItemList, a bare list). Employers publish this for Google's job search, so when it is
    there it is the page's own statement of title, place, date and description - far
    better than guessing from link text, which carries no location at all. A posting
    without its own URL is skipped: the listing page is not an apply link."""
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
    jobs, seen = [], set()
    for jp in found:
        title = " ".join(str(jp.get("title") or "").split())
        url = urllib.parse.urljoin(page_url, str(jp.get("url") or jp.get("sameAs") or ""))
        if not title or not url or url.rstrip("/") == page_url.rstrip("/") or url in seen:
            continue
        description = html_to_text(str(jp.get("description") or ""))
        location = custom_site_reader.jsonld_location(jp)
        if not is_eligible(title, location, description):
            continue
        org = jp.get("hiringOrganization")
        ident = jp.get("identifier")
        seen.add(url)
        posting = JobPosting(
            target_id=target["id"],
            company=(org.get("name") if isinstance(org, dict) and org.get("name") else target["name"]),
            title=title,
            url=url,
            location=location,
            posted_at=str(jp.get("datePosted") or ""),
            job_id=str(ident.get("value") if isinstance(ident, dict) else ident or ""),
            description=description,
        )
        posting.from_markup = True
        posting.compute_fingerprint()
        jobs.append(posting)
    return jobs


class PlaywrightScraper:
    """
    Fallback for custom/JS-rendered pages.
    Loads the page in a headless Chromium, extracts text, applies regex.
    Tracks page hash to detect changes since last run.
    """

    def __init__(self, browser: Browser, db: DB):
        self.browser = browser
        self.db = db

    # Created on first use: a Semaphore must be built inside the running loop.
    _page_sem: "asyncio.Semaphore | None" = None

    @classmethod
    def _gate(cls) -> asyncio.Semaphore:
        if cls._page_sem is None:
            cls._page_sem = asyncio.Semaphore(PLAYWRIGHT_CONCURRENCY)
        return cls._page_sem

    async def scrape(self, target: dict) -> list[JobPosting]:
        # Every route into Chromium goes through here - the `playwright_html` method and
        # the generic fallback for a scraper that returned nothing - so this is the one
        # place that can bound how many browsers run at once.
        async with self._gate():
            jobs = await self._scrape_inner(target)
        # ...and the one place every generic-page row passes, so the job-URL check lives
        # here rather than in is_probably_a_job_title, which also judges structured-API
        # rows whose URLs are fine by construction. JobPosting-markup rows are structured
        # too: the page itself declared them postings, whatever their URLs look like.
        return [j for j in jobs if getattr(j, "from_markup", False) or looks_like_a_job_url(j.url)] \
            if jobs else jobs

    async def _scrape_inner(self, target: dict) -> list[JobPosting]:
        if target.get("id") == "citadel":
            return await self._scrape_citadel(target)
        # Apple/Google/Meta all render real job data client-side but expose no JSON XHR
        # to read it from (checked directly: Apple's only JSON call is the site-header
        # flyout, Google and Meta issue none at all - do not go looking for one again).
        # The generic anchor-text strategy above was still finding roles (Apple 117,
        # Google 54, Meta 5) but with location="" always and a title occasionally
        # mangled by whichever non-title link text an anchor happened to carry. Each of
        # these three has a distinct, stable-enough DOM shape once you look at the
        # rendered page rather than the raw HTML, so each gets its own extraction.
        if target.get("id") == "apple":
            return await self._scrape_apple(target)
        if target.get("id") == "google":
            return await self._scrape_google(target)
        if target.get("id") == "meta":
            return await self._scrape_meta(target)

        url = target.get("scrape_url", target["careers_url"])
        context = await self.browser.new_context(
            user_agent=BOT_UA,
            viewport={"width": 1280, "height": 800}
        )
        page: Page = await context.new_page()
        jobs: list[JobPosting] = []

        try:
            # Apply stealth
            try:
                await Stealth().apply_stealth_async(page)
            except Exception as se:
                log.debug(f"[playwright:{target['id']}] stealth error: {se}")

            try:
                await crawl_policy.goto(page, url, wait_until="domcontentloaded", timeout=PLAYWRIGHT_TIMEOUT)
            except Exception as e:
                log.warning(f"[playwright:{target['id']}] page load finished with warning: {e}")
            
            await asyncio.sleep(2)  # extra wait for late-rendering JS

            # Extract all visible text
            content = await page.inner_text("body")

            # Check for silent failures / blocks / maintenance
            error_keywords = [
                "access denied",
                "sorry, you have been blocked",
                "checking your browser",
                "cloudflare",
                "unable to load jobs",
                "workday is currently unavailable",
                "service interruption",
                "experience a service interruption",
                "hcaptcha",
                "recaptcha"
            ]
            content_lower = content.lower()
            found_errors = [k for k in error_keywords if k in content_lower]
            if found_errors:
                log.warning(f"[playwright:{target['id']}] page returned error page or block: {found_errors}")
            
            # Also extract all links with job-like anchors
            anchors = await page.evaluate("""
                () => Array.from(document.querySelectorAll('a[href]')).map(a => ({
                    text: a.innerText.trim(),
                    href: a.href,
                }))
            """)

            # Strategy 0: schema.org JobPosting markup, when the page publishes it. It
            # carries location, date and description, which link text never does.
            try:
                jobs.extend(jsonld_job_postings(await page.evaluate(_READ_JSONLD_JS),
                                                target, page.url))
            except Exception as le:
                log.debug(f"[playwright:{target['id']}] ld+json read failed: {le}")
            seen = {j.fingerprint for j in jobs}

            # Strategy 1: scan anchors for job links
            for anchor in anchors:
                text = anchor.get("text", "")
                href = anchor.get("href", "")
                if not text or not href:
                    continue
                if hashlib.sha1(href.strip().rstrip("/").encode()).hexdigest() in seen:
                    continue
                # Skip navigation-type links
                if len(text) < 5 or len(text) > 200:
                    continue
                if not is_eligible(text):
                    continue
                posting = JobPosting(
                    target_id=target["id"],
                    company=target["name"],
                    title=text.strip(),
                    url=href,
                    location="",  # can't reliably extract from anchor
                )
                posting.compute_fingerprint()
                jobs.append(posting)

            # Strategy 2: Disabled to avoid noise from generic page changes
            pass

        except Exception as e:
            log.warning(f"[playwright:{target['id']}] error: {e}")
        finally:
            await page.close()
            await context.close()

        return jobs

    async def _scrape_citadel(self, target: dict) -> list[JobPosting]:
        context = await self.browser.new_context(
            user_agent=BOT_UA,
            viewport={"width": 1280, "height": 800}
        )
        jobs: list[JobPosting] = []
        try:
            for page_num in range(1, 15):
                url = f"https://www.citadelsecurities.com/careers/open-opportunities/page/{page_num}/" if page_num > 1 else "https://www.citadelsecurities.com/careers/open-opportunities/"
                page = await context.new_page()
                try:
                    try:
                        await Stealth().apply_stealth_async(page)
                    except Exception:
                        pass

                    r = await crawl_policy.goto(page, url, wait_until="domcontentloaded", timeout=PLAYWRIGHT_TIMEOUT)
                    if r.status != 200:
                        await page.close()
                        break
                    
                    await asyncio.sleep(2)
                    content = await page.content()
                    from bs4 import BeautifulSoup
                    soup = BeautifulSoup(content, 'html.parser')
                    job_elements = soup.find_all(attrs={'data-position': True})
                    if not job_elements:
                        await page.close()
                        break

                    for j in job_elements:
                        title = j.get('data-position', '').strip()
                        locations_div = j.find(class_=lambda x: x and 'location' in x.lower())
                        loc = locations_div.text.strip() if locations_div else ""
                        
                        link_el = j.find('a', href=True)
                        link = link_el.get('href') if link_el else ""

                        if not is_eligible(title, loc):
                            continue

                        posting = JobPosting(
                            target_id=target["id"],
                            company=target["name"],
                            title=title,
                            url=link,
                            location=loc,
                        )
                        posting.compute_fingerprint()
                        jobs.append(posting)
                except Exception as pe:
                    log.warning(f"[citadel] error on page {page_num}: {pe}")
                    await page.close()
                    break
                finally:
                    await page.close()
        except Exception as e:
            log.warning(f"[citadel] general error: {e}")
        finally:
            await context.close()

        return jobs

    async def _scrape_apple(self, target: dict) -> list[JobPosting]:
        """jobs.apple.com/en-in/search - a React SPA, no JSON API (confirmed: the only
        JSON XHR it issues is the site-header flyout, not the job list).

        Each job renders as `.job-title.job-list-item`, one per row, holding an <h3><a>
        for the title/link, `.team-name`, `.job-posted-date`, and a sibling
        `.job-title-location .table--advanced-search__location-sub` for location - all
        four confirmed live against the rendered DOM (2026-09-27), not guessed from raw
        HTML. This replaces the generic `a[href*="/en-in/details/"]` anchor scan, which
        saw 3 anchors per job (title / "See full role description" / locationPicker) and
        had no location at all - every row landed with `location=""`.

        `?page=N` walks pages cleanly; `location=india-INDC` is what `/en-in/search`
        itself redirects to, so it is pinned in the URL rather than relied on to persist
        across requests. Measured 2026-09-27: ~2-4s/page including the settle wait, 20
        cards/page, still yielding fresh IDs 8 pages in. MAX_PAGES=15 (~45-60s) leaves
        comfortable headroom under TARGET_TIMEOUT_SECONDS (300s) with room for the
        per-job enrichment the caller does afterward.
        """
        base = "https://jobs.apple.com/en-in/search?location=india-INDC"
        context = await self.browser.new_context(
            user_agent=BOT_UA,
            viewport={"width": 1280, "height": 800}
        )
        jobs: list[JobPosting] = []
        seen_ids: set[str] = set()
        MAX_PAGES = 15
        try:
            for page_num in range(1, MAX_PAGES + 1):
                url = base + (f"&page={page_num}" if page_num > 1 else "")
                page = await context.new_page()
                try:
                    try:
                        await Stealth().apply_stealth_async(page)
                    except Exception:
                        pass
                    await _goto_with_backoff(page, url, PLAYWRIGHT_TIMEOUT, "apple")
                    await asyncio.sleep(2)
                    cards = await page.query_selector_all(".job-title.job-list-item")
                    if not cards:
                        break
                    page_ids = set()
                    for c in cards:
                        cid = await c.get_attribute("id") or ""
                        page_ids.add(cid)
                        link = await c.query_selector(".job-title-link h3 a")
                        if not link:
                            continue
                        title = (await link.inner_text() or "").strip()
                        href = await link.get_attribute("href") or ""
                        if not title or not href:
                            continue
                        loc_el = await c.query_selector(
                            ".job-title-location .table--advanced-search__location-sub")
                        location = (await loc_el.inner_text()).strip() if loc_el else ""
                        team_el = await c.query_selector(".team-name")
                        team = (await team_el.inner_text()).strip() if team_el else ""
                        date_el = await c.query_selector(".job-posted-date")
                        posted = (await date_el.inner_text()).strip() if date_el else ""
                        if not is_eligible(title, location, team):
                            continue
                        m = re.search(r"/details/(\d+)/", href)
                        job_id = m.group(1) if m else ""
                        full_url = ("https://jobs.apple.com" + href) if href.startswith("/") else href
                        posting = JobPosting(
                            target_id=target["id"],
                            company=target["name"],
                            title=title,
                            url=full_url,
                            location=location,
                            posted_at=posted,
                            job_id=job_id,
                            description=team,
                        )
                        jobs.append(posting)
                    # Same page served twice (a redirect past the last real page loops
                    # back rather than emptying out) reads as zero new ids - stop rather
                    # than spin on it for the remaining budget.
                    if page_ids and page_ids <= seen_ids:
                        break
                    seen_ids |= page_ids
                finally:
                    await page.close()
        except Exception as e:
            log.warning(f"[apple] general error: {e}")
        finally:
            await context.close()
        return jobs

    async def _scrape_google(self, target: dict) -> list[JobPosting]:
        """google.com/about/careers/applications/jobs/results - no JSON API (confirmed:
        issues none at all for the results list).

        Each job renders as `li.lLd3Je`, one per row, holding an `h3` for the title and
        a `p` (class `l103df` today, but matched generically below since Google's own
        classes are build-hash-derived and will rotate) shaped "Google | <locations>".
        Replaces the generic `a[href^="jobs/results/"]` anchor scan, which had to fall
        back to the URL slug for a title because the anchor's own text is empty by
        design (it's an invisible "Learn more" overlay link, not the visible title).

        `?page=N` walks pages cleanly. Measured 2026-09-27: 20 cards/page, page 2 genuinely
        different roles from page 1 (not a cache echo). MAX_PAGES=15, same reasoning as
        Apple's.
        """
        base = "https://www.google.com/about/careers/applications/jobs/results/"
        context = await self.browser.new_context(
            user_agent=BOT_UA,
            viewport={"width": 1280, "height": 800}
        )
        jobs: list[JobPosting] = []
        seen_ids: set[str] = set()
        MAX_PAGES = 15
        try:
            for page_num in range(1, MAX_PAGES + 1):
                url = base + (f"?page={page_num}" if page_num > 1 else "")
                page = await context.new_page()
                try:
                    try:
                        await Stealth().apply_stealth_async(page)
                    except Exception:
                        pass
                    await _goto_with_backoff(page, url, PLAYWRIGHT_TIMEOUT, "google")
                    await asyncio.sleep(2)
                    cards = await page.query_selector_all("li")
                    # Only the ones that actually contain a results anchor are job
                    # cards; `li` alone matches every list item on the page.
                    page_ids = set()
                    for c in cards:
                        link = await c.query_selector('a[href^="jobs/results/"]')
                        if not link:
                            continue
                        href = await link.get_attribute("href") or ""
                        m = re.search(r"jobs/results/(\d+)", href)
                        job_id = m.group(1) if m else href
                        if not job_id or job_id in page_ids:
                            continue
                        page_ids.add(job_id)
                        h3 = await c.query_selector("h3")
                        title = (await h3.inner_text()).strip() if h3 else ""
                        if not title:
                            # Fall back to the aria-label the overlay anchor carries
                            # ("Learn more about <Title>") rather than the URL slug -
                            # readable text over a dash-joined fragment.
                            label = await link.get_attribute("aria-label") or ""
                            title = re.sub(r"^Learn more about\s*", "", label).strip()
                        if not title:
                            continue
                        # The "Google | <locations>" summary line. Matched by content
                        # (starts with the company name followed by "|"), not by
                        # Google's own class name, for the same rotation reason as above.
                        location = ""
                        for p_el in await c.query_selector_all("p"):
                            txt = (await p_el.inner_text()).strip()
                            if "|" in txt:
                                location = txt.split("|", 1)[1].strip()
                                break
                        full_url = "https://www.google.com/about/careers/applications/" + href
                        if not is_eligible(title, location):
                            continue
                        posting = JobPosting(
                            target_id=target["id"],
                            company=target["name"],
                            title=title,
                            url=full_url,
                            location=location,
                            job_id=job_id,
                        )
                        jobs.append(posting)
                    if not page_ids:
                        break
                    if page_ids <= seen_ids:
                        break
                    seen_ids |= page_ids
                finally:
                    await page.close()
        except Exception as e:
            log.warning(f"[google] general error: {e}")
        finally:
            await context.close()
        return jobs

    async def _scrape_meta(self, target: dict) -> list[JobPosting]:
        """metacareers.com/jobs (redirects to /jobsearch/) - no JSON API (confirmed:
        issues none at all for the results list).

        Every job anchor is `a[href^="/profile/job_details/"]`, and unlike Apple/Google
        its own inner text already carries everything: title on the first line, then
        the locations (each preceded by a lone "⋅" separator line, the last one
        sometimes ending in a "+N more" overflow marker), then team/org tags with no
        separator between them. That shape is what tells locations and tags apart -
        there is no class-based signal to use instead. Confirmed live 2026-09-27.

        The page shows 10-15 roles unfiltered with no further pagination reachable
        (a "Show more" control exists but does not grow the list past what is already
        rendered) - a real ceiling of this URL, not a scraping gap. That is still more
        than the 5 the generic path was finding, and every row now carries a real
        location instead of "".
        """
        url = target.get("scrape_url") or target["careers_url"]
        context = await self.browser.new_context(
            user_agent=BOT_UA,
            viewport={"width": 1280, "height": 800}
        )
        jobs: list[JobPosting] = []
        page = await context.new_page()
        try:
            try:
                await Stealth().apply_stealth_async(page)
            except Exception:
                pass
            await _goto_with_backoff(page, url, PLAYWRIGHT_TIMEOUT, "meta")
            await asyncio.sleep(3)
            anchors = await page.query_selector_all('a[href^="/profile/job_details/"]')
            seen_ids: set[str] = set()
            for a in anchors:
                href = await a.get_attribute("href") or ""
                m = re.search(r"/job_details/(\d+)", href)
                job_id = m.group(1) if m else href
                if not job_id or job_id in seen_ids:
                    continue
                seen_ids.add(job_id)
                text = await a.inner_text()
                title, location, description = parse_metacareers_anchor_text(text)
                if not title:
                    continue
                if not is_eligible(title, location, description):
                    continue
                full_url = "https://www.metacareers.com" + href
                posting = JobPosting(
                    target_id=target["id"],
                    company=target["name"],
                    title=title,
                    url=full_url,
                    location=location,
                    job_id=job_id,
                    description=description,
                )
                jobs.append(posting)
        except Exception as e:
            log.warning(f"[meta] general error: {e}")
        finally:
            await page.close()
            await context.close()
        return jobs


# Simple file-based page hash store (avoids extra DB table)
_PAGE_HASHES_FILE = Path("page_hashes.json")

def _load_page_hashes() -> dict:
    if _PAGE_HASHES_FILE.exists():
        return json.loads(_PAGE_HASHES_FILE.read_text(encoding="utf-8"))
    return {}

def _save_page_hashes(hashes: dict) -> None:
    _PAGE_HASHES_FILE.write_text(json.dumps(hashes, indent=2))

_page_hashes: dict = _load_page_hashes()

def _get_page_hash(key: str) -> Optional[str]:
    return _page_hashes.get(key)

def _set_page_hash(key: str, value: str) -> None:
    _page_hashes[key] = value
    _save_page_hashes(_page_hashes)


# ---------------------------------------------------------------------------
# MICROSOFT CAREERS (custom API)
# ---------------------------------------------------------------------------

class MicrosoftScraper:
    """
    Microsoft's current careers search API (an Eightfold deployment - see
    EightfoldScraper for the generic version of this same shape).
    GET https://apply.careers.microsoft.com/api/pcsx/search

    Used to send `role_search_terms()` and stop after ONE unpaginated request per term -
    correct in spirit (that helper's "all" mode already sends a single empty query, not a
    keyword list, so the fix here is NOT "stop iterating keywords") but wrong in practice,
    because this endpoint hard-caps at 10 rows per page NO MATTER what `num` asks for
    (confirmed live: `num=100` still returns exactly 10). One request was one page, always
    the same first 10 roles, regardless of how many were actually open.

    Measured 2026-09-27: `count` in the response is real and honest (237 with
    `location=India`, 2,341 with it dropped) and `start` genuinely paginates - `start=10`
    returns 10 DIFFERENT postings, not a repeat. So the fix is the plain offset walk
    EightfoldScraper already uses elsewhere, sized to this specific board rather than
    switching the target onto EightfoldScraper wholesale: that class fires the query
    against TWO endpoints (v2/jobs and pcsx/search) per search term, tuned for far smaller
    eightfold-hosted boards, and there is no reason to double the request count against a
    237-role board that resolves in ~15s on one endpoint alone.

    MAX_PAGES=60 (600 roles) is generous headroom over the real ~237/10=24 pages this
    board needs today; a target that stops mid-walk keeps what it already read rather
    than losing the whole scrape (same rule Amazon's docstring documents, and for the
    same reason - a target that TIMES OUT contributes nothing at all).
    """
    BASE = "https://apply.careers.microsoft.com/api/pcsx/search"
    PAGE = 10   # what the endpoint actually returns, whatever `num` asks for
    MAX_PAGES = 60

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def scrape(self, target: dict) -> list[JobPosting]:
        jobs: list[JobPosting] = []
        seen_fingerprints = set()
        start, total = 0, None

        for page in range(self.MAX_PAGES):
            params = {
                "domain": "microsoft.com",
                "query": "",
                "location": "India",
                "num": self.PAGE,
                "start": start,
            }
            try:
                r = await self.client.get(self.BASE, params=params, timeout=REQUEST_TIMEOUT)
                r.raise_for_status()
                data = r.json()
            except Exception as e:
                if not jobs:
                    log.warning(f"[microsoft] fetch error at start={start}: {e}")
                    return None
                log.warning(f"[microsoft] start={start} failed ({e}), keeping "
                            f"{len(jobs)} roles already read")
                break

            body = data.get("data", {})
            postings = body.get("positions", [])
            if total is None:
                total = body.get("count")
            if not postings:
                break

            for j in postings:
                title = j.get("name", "")
                locations_list = j.get("locations", [])
                location = ", ".join(locations_list) if isinstance(locations_list, list) else str(locations_list)

                if not is_eligible(title, location):
                    continue

                job_id = str(j.get("id", ""))
                path = j.get("positionUrl", "")
                # Microsoft moved its careers platform onto Eightfold and the postings
                # now live on `apply.` - `jobs.careers.microsoft.com/...` 302s to a
                # landing page for every id. Verified: /careers/job/<id> on the new host
                # returns "Principal Software Engineer | Microsoft Careers".
                job_url = f"https://apply.careers.microsoft.com/careers/job/{job_id}"
                if path:
                    path = path.replace("https://jobs.careers.microsoft.com", "")
                    if path.startswith("/"):
                        job_url = f"https://apply.careers.microsoft.com{path}"

                posting = JobPosting(
                    target_id=target["id"],
                    company=target["name"],
                    title=title,
                    url=job_url,
                    location=location,
                    posted_at=str(j.get("postedTs", "")),
                    job_id=job_id,
                )
                posting.compute_fingerprint()
                if posting.fingerprint not in seen_fingerprints:
                    seen_fingerprints.add(posting.fingerprint)
                    jobs.append(posting)

            start += len(postings)
            if isinstance(total, int) and start >= total:
                break
            await asyncio.sleep(0.4)

        return jobs


class SpeedyApplyScraper:
    """
    Scraper for SpeedyApply's 2027 SWE Jobs repository markdown lists.
    Fetches raw Markdown files for new grads and interns and parses tables.
    """

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def scrape(self, target: dict) -> list[JobPosting]:
        urls = [
            "https://raw.githubusercontent.com/speedyapply/2027-SWE-College-Jobs/main/NEW_GRAD_INTL.md",
            "https://raw.githubusercontent.com/speedyapply/2027-SWE-College-Jobs/main/INTERN_INTL.md"
        ]
        
        jobs: list[JobPosting] = []
        seen_fingerprints = set()
        
        for url in urls:
            try:
                r = await self.client.get(url, timeout=REQUEST_TIMEOUT)
                r.raise_for_status()
                content = r.text
            except Exception as e:
                log.warning(f"[speedyapply] fetch error for {url}: {e}")
                continue
                
            # Parse Markdown tables
            # Lines are of form: | Company | Role | Location | Application Link | Date Posted |
            lines = content.splitlines()
            for line in lines:
                if not line.strip().startswith("|") or "Company" in line or "---" in line:
                    continue
                parts = [p.strip() for p in line.split("|")][1:-1]
                if len(parts) < 4:
                    continue
                    
                company_md = parts[0]
                role_md = parts[1]
                location = parts[2]
                link_md = parts[3]
                posted_date = parts[4] if len(parts) > 4 else ""
                
                # Extract (text, href) from a cell. Upstream used to write Markdown links
                # - [Google](https://google.com) - and now writes HTML anchors instead:
                #   <a href="..."><strong>Google</strong></a>
                #   <a href="..."><img src="..." alt="Apply"/></a>
                # Handling only the Markdown form meant every cell fell through to the
                # raw-text branch, so ~1000 real postings landed in Postgres with the
                # literal "<a href=..." string as their company name AND their apply URL
                # (unusable link, mangled name). Handle both forms.
                def clean_markdown_link(text_or_link: str) -> tuple[str, str]:
                    m = re.search(r"\[([^\]]+)\]\(([^)]+)\)", text_or_link)
                    if m:
                        return m.group(1).strip(), m.group(2).strip()
                    a = re.search(r'<a\s[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>',
                                  text_or_link, re.IGNORECASE | re.DOTALL)
                    if a:
                        href = a.group(1).strip()
                        label = re.sub(r"<[^>]+>", "", a.group(2))          # drop <strong>/<img>
                        label = html.unescape(label).strip()
                        return label, href
                    return html.unescape(re.sub(r"<[^>]+>", "", text_or_link)).strip(), ""
                    
                comp_name, _ = clean_markdown_link(company_md)
                role_name, _ = clean_markdown_link(role_md)
                _, apply_url = clean_markdown_link(link_md)
                
                if not apply_url:
                    if "http" in link_md:
                        apply_url = link_md.strip()
                    else:
                        continue
                        
                if not is_eligible(role_name, location):
                    continue
                    
                posting = JobPosting(
                    target_id=target["id"],
                    company=comp_name,
                    title=role_name,
                    url=apply_url,
                    location=location,
                    posted_at=parse_posted_date(posted_date) if posted_date else "",
                )
                posting.compute_fingerprint()
                if posting.fingerprint not in seen_fingerprints:
                    seen_fingerprints.add(posting.fingerprint)
                    jobs.append(posting)

            if len(jobs) >= MAX_JOBS_PER_TARGET:
                log.info(f"[speedyapply] reached the per-target cap at {url}")
                break

        # Was copied from the Unstop scraper with its `page` counter, which does not exist
        # here: every run ended in NameError, and the target fell back to the slower
        # Playwright path. Found by pyflakes on 2026-11-05.
        log.info(f"[speedyapply] {len(jobs)} roles over {len(urls)} list(s)")
        return jobs


class UnstopScraper:
    """
    Memory-efficient scraper for Unstop jobs.
    Directly queries Unstop's public JSON API search endpoints.
    """

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def scrape(self, target: dict) -> list[JobPosting]:
        jobs: list[JobPosting] = []
        seen_fingerprints = set()
        
        # Unstop is the largest campus/fresher platform in India and this was capped at
        # 6 pages of 18 - 108 opportunities, against a catalogue in the tens of thousands.
        # That cap is a large part of why the index held 10 new-grad roles for Hyderabad
        # while a person browsing by hand finds a hundred: the scraper worked perfectly and
        # simply stopped.
        #
        # Bounded by MAX_JOBS_PER_TARGET like every other source, so one aggregator still
        # cannot starve the other ~2,900 targets, and it stops early when a page is empty.
        per_page = 50
        max_pages = max(1, MAX_JOBS_PER_TARGET // per_page)
        # `opportunity` and any filters come from the target, so several Unstop targets can
        # cover different slices (jobs vs internships, or a specific function) instead of
        # this one hardcoded query. Falls back to the open-jobs feed.
        query = (target.get("unstop_query")
                 or "opportunity=jobs&oppstatus=open&sortBy=&orderBy=&filter_condition=")
        for page in range(1, max_pages + 1):
            url = (f"https://unstop.com/api/public/opportunity/search-result?"
                   f"{query}&page={page}&per_page={per_page}&undefined=true")
            headers = {
                "User-Agent": BOT_UA,
                "Accept": "application/json, text/plain, */*",
                "Referer": "https://unstop.com/job?oppstatus=open",
            }
            try:
                r = await self.client.get(url, headers=headers, timeout=REQUEST_TIMEOUT)
                r.raise_for_status()
                data = r.json()
            except Exception as e:
                log.warning(f"[unstop] fetch error for page {page}: {e}")
                break
                
            opps = data.get("data", {}).get("data", [])
            if not opps:
                break
                
            for o in opps:
                title = o.get("title", "")
                company = o.get("organisation", {}).get("name", "Unstop Opportunity")
                
                locs = o.get("locations", [])
                location_strs = []
                for l in locs:
                    city = l.get("city", "")
                    country = l.get("country", "")
                    if city:
                        location_strs.append(f"{city}, {country}" if country else city)
                    elif country:
                        location_strs.append(country)
                location = ", ".join(location_strs) if location_strs else "India"
                
                if not is_eligible(title, location):
                    continue
                    
                public_url = o.get("public_url", "")
                if public_url:
                    if public_url.startswith("http"):
                        job_url = public_url
                    else:
                        job_url = f"https://unstop.com/{public_url}"
                else:
                    job_url = f"https://unstop.com/jobs/{o.get('id')}"
                    
                posted_date = o.get("approved_date") or o.get("updated_at")
                
                posting = JobPosting(
                    target_id=target["id"],
                    company=company,
                    title=title,
                    url=job_url,
                    location=location,
                    posted_at=parse_posted_date(posted_date) if posted_date else "",
                    job_id=str(o.get("id", "")),
                )
                posting.compute_fingerprint()
                if posting.fingerprint not in seen_fingerprints:
                    seen_fingerprints.add(posting.fingerprint)
                    jobs.append(posting)
                    
        return jobs


class LinkedInJobsIndiaScraper:
    """
    LinkedIn India Job Board Scraper using guest search API.
    Bypasses logins and automated browser requirements by querying guest seeMoreJobPostings.
    """

    # One IP serves every LinkedIn target. Run concurrently (the scrape semaphore lets
    # several through at once) they trip the guest endpoint's 429 within seconds, and the
    # losers recorded `empty` run after run (linkedin-early-bengaluru/gurugram/mumbai/pune:
    # 9 consecutive empties while their siblings were fine). So they take turns.
    _turn: Optional[asyncio.Lock] = None
    RETRY_429_SECONDS = (20, 60, 120)
    # True inside a task that already holds the turn: the run loop takes it before a
    # concurrency slot (see _process_target), so waiting in the queue neither occupies a
    # slot nor eats the target's own time limit.
    turn_held: "contextvars.ContextVar[bool]" = contextvars.ContextVar("linkedin_turn_held", default=False)
    # A target stops reading at this many seconds of its own time and keeps what it has: the
    # hard limit (3600s) throws away every posting collected so far, and on 2026-10-13 six
    # targets did exactly that after hundreds of 429 waits.
    TARGET_BUDGET_SECONDS = float(os.getenv("LINKEDIN_TARGET_BUDGET_SECONDS", "2700"))
    # Two targets in a row ending rate limited means the IP is being told to slow down:
    # back off for the cool-down rather than spend the next turns on more 429 waits.
    LIMITED_STREAK_TO_PAUSE = 2
    COOLDOWN_SECONDS = 1200.0
    _limited_streak = 0
    _cooldown_until = 0.0

    @classmethod
    def turn(cls) -> asyncio.Lock:
        if cls._turn is None:
            cls._turn = asyncio.Lock()
        return cls._turn

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def scrape(self, target: dict) -> list[JobPosting]:
        cls = LinkedInJobsIndiaScraper
        if time.monotonic() < cls._cooldown_until:
            log.warning(f"[linkedin] cooling down after repeated 429s, skipping {target['id']} this run")
            mark_read_incomplete("linkedin rate limited, target skipped")
            return []
        if cls.turn_held.get():
            return await self._scrape(target)
        async with cls.turn():
            return await self._scrape(target)

    async def _get(self, url: str, headers: dict, kw: str):
        """GET with backoff on 429; None means still limited after the retries."""
        for wait in (*self.RETRY_429_SECONDS, None):
            r = await self.client.get(url, headers=headers, timeout=REQUEST_TIMEOUT)
            if r.status_code != 429:
                return r
            if wait is None:
                break
            wait = round(retry_wait(r.headers, wait, max(wait, 300)))
            log.warning(f"[linkedin] rate limited (429) for keyword '{kw}', waiting {wait}s")
            await asyncio.sleep(wait)
        log.warning(f"[linkedin] still rate limited for '{kw}' after retries, ending this target")
        return None

    async def _scrape(self, target: dict) -> list[JobPosting]:
        # Keywords, location and depth all come from the target now. They were hardcoded
        # to seven software/hardware terms, "India", and three pages - a ceiling of about
        # 200 roles that could never contain a finance, design, healthcare or operations
        # job, and could not be pointed at a city. One aggregator with one query is not a
        # source, it is a sample.
        #
        # Several LinkedIn targets can now cover different slices (a city, a discipline)
        # as configuration rather than more code, the same way the Unstop feeds do.
        keywords_list = [k.strip() for k in
                         (target.get("linkedin_keywords") or "").split(",") if k.strip()]
        if not keywords_list:
            keywords_list = [
                "Software Engineer", "Frontend Developer", "Backend Developer",
                "Full Stack Developer", "AI Engineer", "Embedded Systems",
                "Hardware Engineer",
            ]
        location = target.get("linkedin_location") or "India"
        # LinkedIn's guest endpoint pages 10 at a time and starts 429ing when pushed, so
        # this is deliberately shallow per keyword and wide across them; the loop below
        # breaks on the first 429 rather than hammering.
        max_start = int(target.get("linkedin_depth") or 60)

        jobs: list[JobPosting] = []
        seen_fingerprints = set()
        
        headers = {
            "User-Agent": BOT_UA,
            "Accept-Language": "en-US,en;q=0.9",
        }
        
        escaped_loc = urllib.parse.quote(location)
        # Optional guest-search filters from the target: f_E experience level (1 internship,
        # 2 entry, 3 associate, 4 mid-senior, 5 director, 6 executive), f_WT work mode (1 on-site,
        # 2 remote, 3 hybrid), f_JT job type (F, P, C, T, I), f_TPR recency. Whitelisted so a
        # typo in targets.json cannot send arbitrary parameters.
        extra = "".join(
            f"&{k}={urllib.parse.quote(str(v))}"
            for k, v in (target.get("linkedin_filters") or {}).items()
            if k in ("f_E", "f_WT", "f_JT", "f_TPR"))
        limited = False
        out_of_time = False
        t_start = time.monotonic()
        for kw in keywords_list:
            if limited or out_of_time:
                break
            escaped_kw = urllib.parse.quote(kw)
            for start in range(0, max_start + 1, 10):
                if len(jobs) >= MAX_JOBS_PER_TARGET:
                    break
                if time.monotonic() - t_start > self.TARGET_BUDGET_SECONDS:
                    out_of_time = True
                    break
                url = (f"https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/"
                       f"search?keywords={escaped_kw}&location={escaped_loc}&start={start}{extra}")
                try:
                    r = await self._get(url, headers, kw)
                    if r is None:
                        limited = True
                        break
                    r.raise_for_status()
                    html_content = r.text
                except Exception as e:
                    log.warning(f"[linkedin] fetch error for '{kw}' start={start}: {e}")
                    break
                    
                soup = BeautifulSoup(html_content, 'lxml')
                cards = soup.find_all("div", class_="job-search-card")
                if not cards:
                    break
                    
                for card in cards:
                    title_elem = card.find("h3", class_="base-search-card__title")
                    title = title_elem.get_text(strip=True) if title_elem else ""
                    
                    comp_elem = card.find("h4", class_="base-search-card__subtitle")
                    company = comp_elem.get_text(strip=True) if comp_elem else ""
                    
                    loc_elem = card.find("span", class_="job-search-card__location")
                    location = loc_elem.get_text(strip=True) if loc_elem else "India"
                    
                    link_elem = card.find("a", class_="base-card__full-link")
                    link = link_elem["href"] if link_elem and link_elem.has_attr("href") else ""
                    
                    if not title or not company or not link:
                        continue
                        
                    if "?" in link:
                        link = link.split("?")[0]
                        
                    if not is_eligible(title, location):
                        continue
                        
                    job_id = card.get("data-entity-urn", "").split(":")[-1] if card.has_attr("data-entity-urn") else ""
                    
                    time_elem = card.find("time", class_="job-search-card__listdate")
                    if not time_elem:
                        time_elem = card.find("time", class_="job-search-card__listdate--new")
                    posted_date_str = time_elem.get_text(strip=True) if time_elem else ""
                    
                    posting = JobPosting(
                        target_id=target["id"],
                        company=company,
                        title=title,
                        url=link,
                        location=location,
                        posted_at=parse_posted_date(posted_date_str) if posted_date_str else "",
                        job_id=job_id,
                    )
                    posting.compute_fingerprint()
                    if posting.fingerprint not in seen_fingerprints:
                        seen_fingerprints.add(posting.fingerprint)
                        jobs.append(posting)
                        
                await asyncio.sleep(1.0)

        cls = LinkedInJobsIndiaScraper
        if limited or out_of_time:
            mark_read_incomplete("linkedin rate limited" if limited else "linkedin time budget reached")
            cls._limited_streak += 1
            if cls._limited_streak >= cls.LIMITED_STREAK_TO_PAUSE:
                cls._cooldown_until = time.monotonic() + cls.COOLDOWN_SECONDS
                cls._limited_streak = 0
        else:
            cls._limited_streak = 0
        return jobs


# ---------------------------------------------------------------------------
# MAIN ORCHESTRATOR
# ---------------------------------------------------------------------------

async def scrape_target(
    target: dict,
    gh_scraper: GreenhouseScraper,
    lever_scraper: LeverScraper,
    ashby_scraper: AshbyScraper,
    workday_scraper: WorkdayScraper,
    google_scraper: GoogleCareersScraper,
    github_scraper: GitHubIssueScraper,
    ms_scraper: MicrosoftScraper,
    sr_scraper: SmartRecruitersScraper,
    ef_scraper: EightfoldScraper,
    workable_scraper: WorkableScraper,
    oracle_scraper: OracleCloudHCMScraper,
    reddit_scraper: RedditScraper,
    arbeitnow_scraper: ArbeitnowScraper,
    remoteok_scraper: RemoteOKScraper,
    remotive_scraper: RemotiveScraper,
    wwr_scraper: WeWorkRemotelyScraper,
    hn_scraper: HNHiringScraper,
    naukri_scraper: NaukriScraper,
    pw_scraper: PlaywrightScraper,
    speedyapply_scraper: Optional[SpeedyApplyScraper] = None,
    unstop_scraper: Optional[UnstopScraper] = None,
    linkedin_jobs_scraper: Optional[LinkedInJobsIndiaScraper] = None,
    jibe_scraper: Optional[JibeScraper] = None,
    cohesity_scraper: Optional[CohesityScraper] = None,
    phenom_scraper: Optional[PhenomPeopleScraper] = None,
    successfactors_scraper: Optional["SuccessFactorsScraper"] = None,
    darwinbox_scraper: Optional["DarwinboxScraper"] = None,
    icims_scraper: Optional["ICIMSScraper"] = None,
    taleo_scraper: Optional["TaleoScraper"] = None,
    brassring_scraper: Optional["BrassRingScraper"] = None,
    talentbrew_scraper: Optional[TalentBrewScraper] = None,
    greyorange_scraper: Optional[GreyOrangeScraper] = None,
    usajobs_scraper: Optional[UsajobsScraper] = None,
    nhs_jobs_scraper: Optional["NhsJobsScraper"] = None,
    neogov_scraper: Optional["NeogovScraper"] = None,
    teaching_vacancies_scraper: Optional["TeachingVacanciesScraper"] = None,
    tcs_ibegin_scraper: Optional["TcsIbeginScraper"] = None,
    infosys_scraper: Optional["InfosysScraper"] = None,
    jazzhr_scraper: Optional["JazzHRScraper"] = None,
    hiringthing_scraper: Optional["HiringThingScraper"] = None,
    kula_scraper: Optional["KulaScraper"] = None,
    json_feed_scraper: Optional["JsonFeedScraper"] = None,
    peoplestrong_scraper: Optional["PeopleStrongScraper"] = None,
    ripplehire_scraper: Optional["RippleHireScraper"] = None,
    recruitee_scraper: Optional["RecruiteeScraper"] = None,
    keka_scraper: Optional["KekaScraper"] = None,
    zwayam_scraper: Optional["ZwayamScraper"] = None,
    zappyhire_scraper: Optional["ZappyhireScraper"] = None,
    zoho_recruit_scraper: Optional["ZohoRecruitScraper"] = None,
    jobsyn_scraper: Optional["JobsynScraper"] = None,
    amazon_scraper: Optional["AmazonScraper"] = None,
    custom_site_scraper: Optional["CustomSiteScraper"] = None,
    niche_ats_scraper: Optional["NicheAtsScraper"] = None,
    avature_scraper: Optional["AvatureScraper"] = None,
) -> list[JobPosting]:
    method = target.get("scrape_method", "playwright_html")
    name = target["name"]
    if method == "github_api" or "OSS contribution" in name:
        return []
    # `unresolvable`: an acronym too ambiguous to place (many organisations share it), or
    # a real domain that turned out to be an employer already covered under a different
    # target id. Skipped before any network call, so it writes no target_health row and
    # cannot show up as "failing" in the ops console - the console is meant to answer
    # "is anything we're actually attempting broken", not "how many targets exist that we
    # already know we can't place". See target["unresolvable_reason"] for why.
    if target.get("unresolvable"):
        log.debug(f"[{target['id']}] unresolvable, skipped: {target.get('unresolvable_reason', '')}")
        return []
    log.info(f"Scraping [{method}] {name}")

    dispatch = {
        "greenhouse_api": gh_scraper,
        "lever_api": lever_scraper,
        "ashby_api": ashby_scraper,
        "workday_api": workday_scraper,
        "google_api": google_scraper,
        "github_api": github_scraper,
        "microsoft_api": ms_scraper,
        "smartrecruiters_api": sr_scraper,
        "eightfold_api": ef_scraper,
        "workable_api": workable_scraper,
        "oracle_api": oracle_scraper,
        "reddit_api": reddit_scraper,
        "arbeitnow_api": arbeitnow_scraper,
        "remoteok_api": remoteok_scraper,
        "remotive_api": remotive_scraper,
        "weworkremotely_api": wwr_scraper,
        "hn_hiring_api": hn_scraper,
        "naukri_api": naukri_scraper,
        "playwright_html": pw_scraper,
        "speedyapply_api": speedyapply_scraper,
        "unstop_api": unstop_scraper,
        "linkedin_jobs_api": linkedin_jobs_scraper,
        "jibe_api": jibe_scraper,
        "cohesity_api": cohesity_scraper,
        "phenom_api": phenom_scraper,
        "successfactors_api": successfactors_scraper,
        "darwinbox_api": darwinbox_scraper,
        "icims_api": icims_scraper,
        "taleo_api": taleo_scraper,
        "brassring_api": brassring_scraper,
        "talentbrew_api": talentbrew_scraper,
        "greyorange_api": greyorange_scraper,
        "usajobs_api": usajobs_scraper,
        "nhs_jobs_api": nhs_jobs_scraper,
        "neogov_html": neogov_scraper,
        "teaching_vacancies_api": teaching_vacancies_scraper,
        "tcs_ibegin_api": tcs_ibegin_scraper,
        "infosys_api": infosys_scraper,
        "jazzhr_api": jazzhr_scraper,
        "hiringthing_html": hiringthing_scraper,
        "kula_api": kula_scraper,
        "json_feed": json_feed_scraper,
        "peoplestrong_api": peoplestrong_scraper,
        "ripplehire_api": ripplehire_scraper,
        "recruitee_api": recruitee_scraper,
        "keka_api": keka_scraper,
        "zwayam_api": zwayam_scraper,
        "zappyhire_api": zappyhire_scraper,
        "zoho_recruit_api": zoho_recruit_scraper,
        "jobsyn_api": jobsyn_scraper,
        "amazon_api": amazon_scraper,
        "custom_site": custom_site_scraper,
        "niche_ats": niche_ats_scraper,
        "avature_api": avature_scraper,
    }

    if target.get("id") == "naukri":
        scraper = naukri_scraper
    else:
        scraper = dispatch.get(method)
    if not scraper:
        # A scrape_method with no registered scraper (e.g. successfactors_api, declared in
        # targets.json for 9 large employers but never implemented) used to return nothing
        # for ever. Fall back to the generic HTML scraper instead of writing the target
        # off - its scrape_url/careers_url is a real careers page, which is exactly what
        # that path is for. Also covers a typo'd method in a hand-edited target.
        fallback_url = target.get("careers_url") or target.get("scrape_url")
        if fallback_url:
            log.warning(f"Unknown method '{method}' for {name} - falling back to Playwright on {fallback_url}")
            pw_target = dict(target)
            pw_target["scrape_url"] = fallback_url
            token = relax_location_ctx.set(target.get("relax_location", False))
            try:
                jobs = await pw_scraper.scrape(pw_target) or []
                log.info(f"  -> {len(jobs)} eligible roles (generic fallback)")
                return jobs
            except Exception as pe:
                log.warning(f"  -> Fallback scrape failed for {name}: {pe}")
                return []
            finally:
                relax_location_ctx.reset(token)
        log.warning(f"Unknown method: {method} for {name} (no careers_url to fall back to)")
        return []

    jobs = []
    api_failed = False
    note_read(reader=reader_hash(target, type(scraper)))
    token = relax_location_ctx.set(target.get("relax_location", False))
    # Scrapers disagree on how they report failure: some return None, some log a warning
    # and return []. Only the None convention set api_failed, so a scraper of the second
    # kind never triggered the Playwright fallback - Google's careers API has been fully
    # 404 for a while and the target just produced nothing, every run, in silence.
    # Treat "no rows *and* a warning was logged" as a failure too; that covers every
    # scraper regardless of which convention it follows.
    no_fallback_ctx.set(False)
    with ScrapeWarningCapture(log) as api_warnings:
        try:
            res = await scraper.scrape(target)
            if res is None:
                api_failed = True
                jobs = []
            else:
                jobs = res
        except Exception as e:
            log.warning(f"  -> API error scraping {name}: {e}")
            api_failed = True
        finally:
            relax_location_ctx.reset(token)
    if not jobs and api_warnings.messages:
        api_failed = True

    # Fallback to Playwright if API failed and we have a careers_url. Not when that page's
    # host does not exist: the API answered (an empty board, e.g. SmartRecruiters
    # totalFound 0) and the dead careers host would turn "no roles" into an "error".
    fb_url = target.get("careers_url") or target.get("scrape_url")
    if api_failed and fb_url and not await host_resolves({"scrape_url": fb_url}):
        log.info(f"  -> no Playwright fallback for {name}: {fb_url} does not resolve")
        api_failed = False
    if (api_failed and not no_fallback_ctx.get() and method != "playwright_html"
            and (target.get("careers_url") or target.get("scrape_url"))):
        log.info(f"  -> Falling back to Playwright for {name} on {target.get('careers_url') or target.get('scrape_url')}")
        # Whatever the fallback returns is a generic page read, not this target's board -
        # never a basis for retiring the rows the board itself produced.
        # Keep the API's own first complaint: without it target_health only says "fell back".
        why = f" ({str(api_warnings.messages[0])[:120]})" if api_warnings.messages else ""
        mark_read_incomplete(f"{method} failed; read via generic Playwright fallback{why}")
        if read_meta_ctx.get() is not None:
            read_meta_ctx.get()["page_links"] = True   # links off a page, so the title rule applies (drop_reason)
        token = relax_location_ctx.set(target.get("relax_location", False))
        try:
            pw_target = target.copy()
            pw_target["scrape_url"] = target.get("careers_url") or target["scrape_url"]
            jobs = await pw_scraper.scrape(pw_target)
        except Exception as pe:
            log.warning(f"  -> Playwright fallback failed for {name}: {pe}")
        finally:
            relax_location_ctx.reset(token)

    # Name the target: targets are scraped 12 at a time, so an unattributed count cannot
    # be matched to the "Scraping [method] Name" line that produced it.
    log.info(f"  -> [{target['id']}] {len(jobs)} eligible roles")
    return jobs


STATE_FILE = Path(__file__).parent / "scraper_state.json"

# One scrape process is one event loop: on 2026-10-14 it sat at 100% of a single core for
# the whole 11.5h run (193 CPU-minutes, the host 72% idle), which stretched a 16s
# SuccessFactors read to 194-348s and turned healthy targets into 300s timeouts. With
# SCRAPE_SHARDS=N the full run is split across N processes by scrape method.
SCRAPE_SHARDS = int(os.getenv("SCRAPE_SHARDS", "1"))

# Adaptive cadence. In the 2026-10-14 run only 1,551 of 13,311 targets produced a new
# posting, and 23.4 of 35.7 slot-hours went to targets with nothing new; 72% of targets had
# not produced a new row in a week. Re-reading a quiet single-employer board every 8h
# confirms nothing a daily read would not, so the interval follows how recently the board
# last gave us something new. Exempt: aggregators and rate-windowed sources (their own
# windows decide), tier-1 employers, and anything never scraped.
ADAPTIVE_CADENCE = os.getenv("ADAPTIVE_CADENCE", "1") != "0"
CADENCE_METHODS = {
    "jazzhr_api", "hiringthing_html", "playwright_html", "greenhouse_api", "lever_api",
    "ashby_api", "workday_api", "smartrecruiters_api", "successfactors_api", "workable_api",
    "oracle_api", "icims_api", "taleo_api", "brassring_api", "phenom_api", "eightfold_api",
    "recruitee_api", "keka_api", "peoplestrong_api", "ripplehire_api", "zwayam_api", "zappyhire_api", "jobsyn_api",
    "custom_site", "niche_ats", "avature_api",
}
# A run starts ~8h after the last; allow slack so a 16h interval is not missed by minutes.
CADENCE_SLACK_HOURS = 1.5


def quiet_interval_hours(days_quiet: Optional[float]) -> float:
    """Hours between scrapes of a board whose newest posting we first saw `days_quiet`
    days ago (None: it has never given us one)."""
    if days_quiet is None:
        return MAX_READ_INTERVAL_HOURS
    if days_quiet < 2:
        return 0.0
    if days_quiet < 7:
        return min(16.0, MAX_READ_INTERVAL_HOURS)
    return MAX_READ_INTERVAL_HOURS


def apply_quiet_cadence(pending: list[dict], hours_since: dict, days_quiet: dict
                        ) -> tuple[list[dict], int]:
    """(targets still due, number skipped). A target is skipped only when it was read
    recently enough for its tier; unknown history always runs."""
    kept, skipped = [], 0
    for t in pending:
        tid = t["id"]
        if (t.get("scrape_method") not in CADENCE_METHODS or t.get("tier") == 1
                or t.get("is_aggregator") or t.get("min_interval_hours")
                or tid not in hours_since):
            kept.append(t)
            continue
        want = quiet_interval_hours(days_quiet.get(tid))
        if want and hours_since[tid] < want - CADENCE_SLACK_HOURS:
            skipped += 1
        else:
            kept.append(t)
    return kept, skipped
# Seconds a target of each method costs (measured, run 2026-10-14); only the ratios matter.
_SHARD_COST = {
    "playwright_html": 43.0, "jazzhr_api": 3.6, "hiringthing_html": 3.4, "workday_api": 43.0,
    "greenhouse_api": 27.0, "successfactors_api": 81.0, "linkedin_jobs_api": 295.0,
    "neogov_html": 71.0, "smartrecruiters_api": 15.0, "naukri_api": 2062.0,
    "eightfold_api": 238.0, "nhs_jobs_api": 1201.0,
}


def plan_shards(targets: list[dict], n: int) -> dict[str, int]:
    """scrape_method -> shard index, balanced by estimated cost.

    Whole methods, never single targets: the per-vendor gates (LinkedIn's one-IP turn,
    JazzHR/HiringThing concurrency, Workable's throttle, Playwright page slots) live inside
    a process, so a vendor split across two processes would double the pressure those
    gates exist to cap. Deterministic for a given target list so every shard computes the
    same plan.
    """
    cost: dict[str, float] = {}
    for t in targets:
        m = t.get("scrape_method") or "?"
        cost[m] = cost.get(m, 0.0) + _SHARD_COST.get(m, 20.0)
    load = [0.0] * n
    plan: dict[str, int] = {}
    for m, c in sorted(cost.items(), key=lambda kv: (-kv[1], kv[0])):
        i = min(range(n), key=lambda k: (load[k], k))
        plan[m] = i
        load[i] += c
    return plan


def shard_state_file(shard: Optional[tuple[int, int]]) -> Path:
    return STATE_FILE if not shard else STATE_FILE.with_name(f"scraper_state.shard{shard[0]}.json")


async def run_sharded(n: int, targets: list[dict]) -> None:
    """Parent of a sharded run: holds the run lock, starts the shards, waits for them, then
    does the once-per-run work (skill sync, market panel, analytics, Chromium cleanup)
    that a shard must not do for its slice only."""
    run_lock = acquire_run_lock(RUN_LOCK_FILE)
    if run_lock is None:
        log.warning(f"another full scrape holds {RUN_LOCK_FILE}; not starting a second one")
        return
    plan = plan_shards(targets, n)
    per = {k: sum(1 for t in targets if plan.get(t.get("scrape_method") or "?") == k) for k in range(n)}
    log.info(f"Sharded run: {n} processes, targets per shard {per}")
    procs = []
    for k in range(n):
        procs.append(await asyncio.create_subprocess_exec(
            sys.executable, str(Path(__file__).resolve()), "--shard", f"{k}/{n}"))
    codes = await asyncio.gather(*(p.wait() for p in procs))
    log.info(f"Shards finished with exit codes {list(codes)}")
    db = None
    try:
        db = DB(DB_DSN)
        try:
            from skill_syncer import sync_custom_skills
            promoted = sync_custom_skills(db.conn)
            if promoted:
                log.info(f"Skill dictionary: promoted {len(promoted)} new canonical skills")
        except Exception as e:
            log.warning(f"Skill sync skipped: {e}")
        try:
            from market_panel import write_daily_snapshot
            summary = write_daily_snapshot(db.conn, targets_total=len(targets), notes="scrape run")
            log.info(f"Market panel: {summary['companies']} companies, "
                     f"coverage {summary['coverage_ratio']}")
        except Exception as e:
            log.warning(f"Market panel snapshot skipped: {e}")
    except Exception as e:
        log.warning(f"post-run steps skipped: {e}")
    finally:
        if db:
            db.close()
    try:
        analytics.capture("scrape_run_completed", "cron", targets_configured=len(targets),
                          shards=n, role_type=os.getenv("SCRAPE_ROLE_TYPE", "all").lower())
        analytics.flush()
    except Exception:
        pass
    try:
        import subprocess
        subprocess.run(["pkill", "-f", "chrome"], capture_output=True)
    except Exception:
        pass
RUN_LOCK_FILE = Path(os.getenv("SCRAPER_LOCK_FILE", "/tmp/job_scraper_run.lock"))
# How long an interrupted full run may be resumed. Shorter than the 8h cron interval, so
# the next scheduled run always starts a fresh pass; this only saves a manual restart
# after a crash from re-scraping what the crashed run already covered.
RESUME_WINDOW_HOURS = 6


def load_resume_state(path: Path, now: Optional[datetime] = None) -> dict:
    """The `completed` list to resume from, or a fresh state for a new pass.

    Exists so a run that crashes a few hours in can be restarted without redoing the
    targets it already covered. It used to be keyed by *date*, which meant the 08:00 and
    16:00 crons each found every target the 00:00 run had finished "already completed
    today" and did nothing (ADR 014 logged one finishing in 2 seconds) - the catalogue was
    refreshed once a day, not every 8 hours. Now a state is resumed only when its pass
    did not finish and started within RESUME_WINDOW_HOURS; anything else starts over.
    """
    now = now or datetime.now()
    try:
        prev = json.loads(path.read_text(encoding="utf-8"))
        started = datetime.fromisoformat(prev["started_at"])
        if (not prev.get("finished")
                and 0 <= (now - started).total_seconds() < RESUME_WINDOW_HOURS * 3600):
            return prev
    except Exception:
        pass
    return {"started_at": now.isoformat(timespec="seconds"), "finished": False, "completed": []}


def quiet_orphaned_playwright(loop, context: dict) -> None:
    """Cancelling a target at its hard timeout orphans Playwright's internal waiters, which
    later fail with nobody listening. The target is already recorded as timed out."""
    exc = context.get("exception")
    if (str(context.get("message", "")).startswith("Future exception was never retrieved")
            and type(exc).__module__.startswith("playwright")):
        log.debug("orphaned Playwright future: %s", exc)
        return
    loop.default_exception_handler(context)


class LoopLag:
    """Seconds this process's event loop spent blocked by work that never awaits (tagging a large
    board, a slow database write). While it is blocked no board can make progress, so that time is
    not the board's own and wait_for_hard does not charge it."""
    STEP = 0.1
    blocked = 0.0
    last_turn = 0.0

    @classmethod
    async def watch(cls):
        while True:
            t = time.monotonic()
            await asyncio.sleep(cls.STEP)
            late = time.monotonic() - t - cls.STEP
            if late > cls.STEP:
                cls.blocked += late


async def take_turn() -> None:
    """Let the other boards run, at most once a second. Called between postings by the readers
    that get a whole board in one response, where nothing else awaits for thousands of postings."""
    if time.monotonic() - LoopLag.last_turn >= 1.0:
        await asyncio.sleep(0)
        LoopLag.last_turn = time.monotonic()


# The most a limit may grow for blocked time, so a run still ends.
LAG_CREDIT_MAX = float(os.getenv("LAG_CREDIT_MAX_SECONDS", "3600"))


async def wait_for_hard(aw, timeout: float):
    """asyncio.wait_for, except the caller is released AT the deadline.

    wait_for awaits the cancelled task before raising, so a scraper stuck in a slow cleanup
    (a Playwright context close, a hung socket) kept its concurrency slot far past the limit:
    measured 2026-10-11, targets with a 300s limit reported 850-900s (archer-aviation 851s,
    kuka 866s, micron 655s), each pinning one of six slots. Here the task is cancelled in
    the background and its outcome ignored.

    Time the loop was blocked (LoopLag) is added to the limit, up to LAG_CREDIT_MAX."""
    task = asyncio.ensure_future(aw)
    t0, blocked0 = time.monotonic(), LoopLag.blocked
    while True:
        credit = min(LoopLag.blocked - blocked0, LAG_CREDIT_MAX)
        left = timeout + credit - (time.monotonic() - t0)
        if left <= 0:
            break
        done, _ = await asyncio.wait({task}, timeout=left)
        if not done and time.monotonic() - t0 > timeout + credit + 0.25:
            # Woken late, so the loop was just blocked: let LoopLag record it before deciding.
            done, _ = await asyncio.wait({task}, timeout=5 * LoopLag.STEP)
        if task in done:
            return task.result()
    task.cancel()
    task.add_done_callback(lambda t: t.cancelled() or t.exception())
    raise asyncio.TimeoutError()


def target_timeout(target: dict) -> float:
    """The hard per-target limit. A whole-sector feed (NHS Jobs: 12,500 postings to enrich)
    can set `timeout_seconds` in targets.json; single employers keep the global limit."""
    if target.get("scrape_method") == "linkedin_jobs_api":
        # LinkedIn targets take turns on one IP (LinkedInJobsIndiaScraper), so the limit
        # has to cover the wait in the queue as well as the target's own pages.
        return float(target.get("timeout_seconds") or 3600)
    try:
        return float(target.get("timeout_seconds") or TARGET_TIMEOUT_SECONDS)
    except (TypeError, ValueError):
        return TARGET_TIMEOUT_SECONDS


def acquire_run_lock(path: Path):
    """An exclusive, non-blocking lock held for the life of the process, or None if
    another full run holds it. Cron fires every 8h and a pass can outlast that; two
    overlapping passes double every request to every board. The OS drops the lock when
    the process exits, however it exits, so a crash never leaves it stuck.
    ponytail: fcntl only (the edge node is Linux); a no-op elsewhere."""
    try:
        import fcntl
    except ImportError:
        return True
    fh = open(path, "w")
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        return None
    return fh


async def main(dry_run: bool = False, only_target: Optional[str] = None,
               only_methods: Optional[str] = None, sample_n: int = 0,
               targets_file: Optional[str] = None,
               shard: Optional[tuple[int, int]] = None):
    asyncio.get_running_loop().set_exception_handler(quiet_orphaned_playwright)
    # Target auto-expansion is a whole-catalogue concern: it scans the vault, resolves
    # every unresolved folder over the network and rewrites targets.json. None of that
    # belongs in `--target one-company`, which is the debugging path - it made a single
    # target's dry run take minutes, and, worse, let a read-only-looking debug command
    # mutate the file that decides what production scrapes.
    if only_target or targets_file or shard:
        log.info("skipping target auto-expansion (explicit target selection)")
    else:
        await sync_targets()
    targets = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))

    if targets_file:
        wanted = {ln.strip() for ln in Path(targets_file).read_text().splitlines() if ln.strip()}
        targets = [t for t in targets if t["id"] in wanted]
        log.info(f"scraping {len(targets)} of {len(wanted)} requested targets")

    if only_target:
        targets = [t for t in targets if t["id"] == only_target]
        if not targets:
            # A usage miss (probing a candidate that isn't in targets.json), not an
            # application error: at ERROR every probe became its own Sentry issue.
            log.warning(f"Target '{only_target}' not found")
            sys.exit(1)

    # Subset selection. Useful operationally (re-scrape just the Workday targets after an
    # outage, sanity-check one ATS integration) and the only practical way to get coverage
    # data across ~4,960 targets without a multi-hour run.
    if only_methods:
        wanted = {m.strip() for m in only_methods.split(",") if m.strip()}
        targets = [t for t in targets if t.get("scrape_method") in wanted]
        log.info(f"Filtered to {len(targets)} targets with scrape_method in {sorted(wanted)}")
    if sample_n:
        # Deterministic stratified sample: even coverage across scrape methods rather than
        # the first N of targets.json, which is alphabetical and would over-sample whatever
        # ATS happens to cluster at the front.
        import random as _random
        by_method: dict[str, list] = {}
        for t in targets:
            by_method.setdefault(t.get("scrape_method", "?"), []).append(t)
        rng = _random.Random(1234)
        picked, per = [], max(1, sample_n // max(len(by_method), 1))
        for m, group in by_method.items():
            rng.shuffle(group)
            picked.extend(group[:per])
        targets = picked[:sample_n]
        log.info(f"Stratified sample: {len(targets)} targets across {len(by_method)} methods")

    full_run = not (only_target or only_methods or sample_n or targets_file)
    # Only an unfiltered, writing run resumes or records resume state: a --target or
    # --methods pass marking its targets "completed" would make the next cron skip them.
    persist_state = full_run and not dry_run
    if persist_state and shard is None and SCRAPE_SHARDS > 1:
        await run_sharded(SCRAPE_SHARDS, targets)
        return
    state_file = shard_state_file(shard)
    run_lock = None
    if persist_state:
        run_lock = acquire_run_lock(
            RUN_LOCK_FILE if not shard else RUN_LOCK_FILE.with_name(f"{RUN_LOCK_FILE.name}.{shard[0]}"))
        if run_lock is None:
            log.warning(f"another full scrape holds {RUN_LOCK_FILE}; not starting a second one")
            return

    db = DB(DB_DSN) if not dry_run else None

    # Arm the skill watchlist before the first posting is tagged. The onboarding "type it"
    # box promises "we look for it on the next run" - this is that run, and a term only
    # gets counted against postings this side of the first scrape. Never fatal.
    if db:
        try:
            watch_custom_skills(db.conn)
        except Exception as e:
            log.warning(f"could not arm the skill watchlist: {e}")

    # Health rows outlive the targets they describe. `prune_dead_targets.py` removes an
    # entry from targets.json but nothing ever removed its target_health row, so the table
    # accumulated records for sources that no longer exist - measured, 5,482 rows for
    # 2,352 configured targets. Every one of those ghosts counted as a failure in the
    # health report and in the ops console, which made the numbers say 59% of targets were
    # erroring when the real figure among configured ones was a quarter of that. A report
    # nobody can trust is the thing target_health was built to replace.
    #
    # Only on a full run: `--target x` and the method/sample filters scrape a subset, and
    # deleting everything outside that subset would be worse than the ghosts.
    if db and not only_target and not only_methods and not sample_n and not targets_file:
        try:
            db.prune_stale_target_health({t["id"] for t in targets})
        except Exception as e:
            log.warning(f"could not prune stale target_health rows: {e}")

    # Retry transient connection failures at the transport layer. Every scraper in this
    # file gives up on a target the moment a request raises - one flaky TCP/TLS handshake
    # therefore costs that employer's entire catalogue for the run. Measured against
    # careers.cisco.com: 1 in 6 cold connections failed with an empty ConnectError, and
    # that single blip was enough to drop all 1,175 Cisco roles and record the target as
    # broken. `retries` covers connect-level failures only (not HTTP error statuses),
    # which is exactly this class of flake, and needs no changes in the scrapers.
    transport = crawl_policy.PoliteTransport(retries=3)
    async with httpx.AsyncClient(
        headers={"User-Agent": BOT_UA},
        event_hooks={"request": [crawl_policy.request_hook]},  # robots.txt + Crawl-delay
        follow_redirects=True,
        transport=transport,
        limits=httpx.Limits(max_connections=32, max_keepalive_connections=16),
    ) as client:
        async with async_playwright() as pw:
            try:
                browser = await pw.chromium.launch(headless=True, channel="chrome")
            except Exception as e:
                log.info(f"Failed to launch Chrome via channel='chrome' ({e}). Falling back to default Chromium.")
                browser = await pw.chromium.launch(headless=True)

            # Instantiate scrapers
            gh = GreenhouseScraper(client)
            lever = LeverScraper(client)
            ashby = AshbyScraper(client)
            workday = WorkdayScraper(client)
            google = GoogleCareersScraper(client)
            github = GitHubIssueScraper(client)
            ms = MicrosoftScraper(client)
            sr = SmartRecruitersScraper(client)
            ef = EightfoldScraper(client)
            workable = WorkableScraper(client)
            oracle = OracleCloudHCMScraper(client)
            reddit = RedditScraper(client, browser)
            arbeitnow = ArbeitnowScraper(client)
            remoteok = RemoteOKScraper(client)
            remotive = RemotiveScraper(client)
            wwr = WeWorkRemotelyScraper(client)
            hn = HNHiringScraper(client)
            naukri = NaukriScraper(client, browser)
            pw_scraper = PlaywrightScraper(browser, db)
            speedyapply = SpeedyApplyScraper(client)
            unstop = UnstopScraper(client)
            linkedin_jobs = LinkedInJobsIndiaScraper(client)
            jibe = JibeScraper(client)
            cohesity = CohesityScraper(client)
            phenom = PhenomPeopleScraper(client)
            successfactors = SuccessFactorsScraper(client)
            tcs_ibegin = TcsIbeginScraper(client)
            infosys = InfosysScraper(client)
            jazzhr = JazzHRScraper(client)
            hiringthing = HiringThingScraper(client)
            kula = KulaScraper(client)
            json_feed = JsonFeedScraper(client)
            peoplestrong = PeopleStrongScraper(client)
            ripplehire = RippleHireScraper(client)
            recruitee = RecruiteeScraper(client)
            keka = KekaScraper(client)
            zwayam = ZwayamScraper(client)
            zappyhire = ZappyhireScraper(client)
            zoho_recruit = ZohoRecruitScraper(client)
            jobsyn = JobsynScraper(client)
            amazon = AmazonScraper(client)
            custom_site = CustomSiteScraper(client)
            niche = NicheAtsScraper(client)
            avature = AvatureScraper(client)
            darwinbox = DarwinboxScraper(client)
            icims = ICIMSScraper(client)
            # Both were named in CLAUDE.md as measured gaps with no reader at all -
            # BrassRing 2,164 live rows across 3 employers, Taleo the only placement
            # found for Virtusa.
            taleo = TaleoScraper(client)
            brassring = BrassRingScraper(client)
            talentbrew = TalentBrewScraper(client)
            greyorange = GreyOrangeScraper(client)
            usajobs = UsajobsScraper(client)
            nhs_jobs = NhsJobsScraper(client)
            neogov = NeogovScraper(client)
            teaching_vacancies = TeachingVacanciesScraper(client)

            # Resume state: only a full run resumes, and only its own unfinished pass.
            # See load_resume_state for why it is no longer keyed by date.
            state = load_resume_state(state_file) if persist_state else {"completed": []}

            all_new: list[JobPosting] = []

            target_count = 0

            pending = [t for t in targets if t["id"] not in state.get("completed", [])]
            if shard:
                # Sliced after resume and from the FULL list: `targets` stays whole so the
                # health-row prune above never sees one shard's slice as the catalogue.
                plan = plan_shards(targets, shard[1])
                pending = [t for t in pending
                           if plan.get(t.get("scrape_method") or "?") == shard[0]]
                log.info(f"Shard {shard[0] + 1}/{shard[1]}: {len(pending)} targets")
            skipped = len(targets) - len(pending)
            if skipped:
                log.info(f"Resuming an interrupted run: skipping {skipped} targets it already scraped")

            # Self-healing: back off from targets that keep failing instead of retrying
            # every one of them every run. Never a permanent disable - see backoff_hours.
            if not dry_run and not only_target and db:
                health = db.load_target_backoff()
                alive = db.load_live_but_failing()
                deferred = []
                kept = []
                for t in pending:
                    fails, hours_since = health.get(t["id"], (0, 1e9))
                    wait = backoff_hours(fails, alive.get(t["id"]))
                    if wait and hours_since < wait:
                        deferred.append(t["id"])
                    else:
                        kept.append(t)
                if deferred:
                    log.info(f"Backing off {len(deferred)} repeatedly-failing targets this run "
                             f"(they are retried on a schedule, never disabled)")
                pending = kept

                if ADAPTIVE_CADENCE and persist_state:
                    pending, quiet_skipped = apply_quiet_cadence(
                        pending, {k: v[1] for k, v in health.items() if v[0] == 0},
                        db.load_quiet_ages())
                    if quiet_skipped:
                        log.info(f"Adaptive cadence: {quiet_skipped} quiet targets not due this "
                                 f"run ({len(pending)} to scrape)")

            # Round-robin the run across scrape methods so no one vendor is ever contiguous.
            # This is the same principle as the paragraph below, applied to the ordering of
            # targets.json itself rather than to a deliberate sort: entries land in the file
            # in the order they were discovered, so a bulk acquisition appends thousands of
            # same-vendor targets in one block. `discover_ats_tenants.py` added 7,073 JazzHR
            # boards at once, which is ~70% of the catalogue sitting consecutively - every
            # concurrency slot would hold the same vendor for that whole stretch, which is
            # precisely the clustering measured below to cause timeouts. Deterministic (no
            # RNG): a stable interleave, so two runs schedule identically and a failure
            # stays reproducible.
            if len(pending) > SCRAPE_CONCURRENCY:
                before = len({t.get("scrape_method", "?") for t in pending})
                pending = interleave_by_priority(pending)
                log.info(f"Interleaved {len(pending)} targets across {before} scrape "
                         f"methods so no vendor runs contiguously")

            # Do NOT sort API targets ahead of browser targets. It looks obviously right -
            # stop the cheap, productive targets competing with Chromium for CPU - and
            # measurement says otherwise: it groups the large API targets together, and
            # each of those fans out its own sub-requests (Workday alone fetches 8 pages
            # at once), so twelve of them at a time means ~100 concurrent HTTP requests
            # against a handful of ATS vendors. ABB, Accenture, BNY and Blizzard all
            # completed when interleaved with browser targets and all timed out when
            # clustered. Interleaving is what spaces the expensive ones out.

            # Targets are scraped concurrently. Sequentially, a full pass over ~4,960
            # targets took **~7 hours** against an 8-hour cron - and the runs after that
            # stopped completing at all, so `last_seen_at` never advanced for whatever the
            # run didn't reach: 68% of the live catalogue had not been refreshed in 15-18
            # days. Nothing else in this file matters if the loop cannot finish.
            #
            # Each target is independent (its own host, its own rows), so the work is
            # embarrassingly parallel. The cap keeps us from opening 5,000 sockets and from
            # running hundreds of Chromium pages at once. psycopg2 calls are synchronous and
            # therefore cannot interleave mid-statement, so shared-DB access stays safe.
            sem = asyncio.Semaphore(SCRAPE_CONCURRENCY)
            state_lock = asyncio.Lock()
            run_id = uuid.uuid4().hex
            run_deadline = (time.monotonic() + RUN_DEADLINE_HOURS * 3600) if RUN_DEADLINE_HOURS > 0 else None
            log.info(f"Scraping {len(pending)} targets with concurrency={SCRAPE_CONCURRENCY}")
            # Live progress for the ops console (ops_progress.py). Off for dry runs, which
            # have no database to report into.
            tracker = None
            if db is not None and not dry_run:
                tracker = ops_progress.RunTracker(db, "scrape",
                                                  "full scrape" if not shard else f"full scrape, shard {shard[0] + 1}/{shard[1]}",
                                                  len(pending),
                                                  run_id, SCRAPE_CONCURRENCY)
                tracker.close_orphans()
                tracker.flush(force=True)

            async def _process_target(target):
                # LinkedIn targets share one IP and take turns. Queue for the turn before a
                # slot is taken: queued behind each other they used to hold up to six
                # slots idle and ran into the 3600s limit on the wait alone.
                if target.get("scrape_method") == "linkedin_jobs_api":
                    async with LinkedInJobsIndiaScraper.turn():
                        token = LinkedInJobsIndiaScraper.turn_held.set(True)
                        try:
                            return await _process_target_in_slot(target)
                        finally:
                            LinkedInJobsIndiaScraper.turn_held.reset(token)
                return await _process_target_in_slot(target)

            async def _process_target_in_slot(target):
                nonlocal target_count, browser
                async with sem:
                    # A run that outlives its slot holds the flock and makes the next cron
                    # tick a no-op (a 2026-12-06 run hung ~16h and swallowed a whole cycle).
                    # Past the deadline, queued targets are left for the next run, which
                    # reads the longest-unread boards first because they are the due ones.
                    if run_deadline is not None and time.monotonic() > run_deadline:
                        return
                    # In flight means holding a slot; begun before the semaphore, every
                    # queued target showed in the ops console as running for hours.
                    waited = await ops_progress.wait_for_memory()
                    if waited:
                        log.warning(f"[MEMORY] held {target['id']} {waited}s: container near its memory limit")
                        if tracker:
                            tracker.mem_waits += 1
                    if tracker:
                        tracker.begin(target["id"], target.get("scrape_method"))
                    target_count += 1

                    # Platforms whose access terms set a minimum interval between scraping
                    # attempts. Checked before any network call, in every kind of run: a
                    # dry run or `--target` debug run counts as an attempt too, so with no
                    # database to hold the window the target is simply not scraped.
                    if target.get("min_interval_hours"):
                        platform = target.get("rate_window") or target["id"]
                        if db is None or not db.claim_source_window(
                                platform, run_id, float(target["min_interval_hours"])):
                            log.info(f"[{target['id']}] {platform} scraped less than "
                                     f"{target['min_interval_hours']}h ago, skipped this run")
                            return

                    # Cheapest possible early-out: if the hostname does not resolve, no
                    # scraper can succeed, and waiting out the per-target timeout to learn
                    # that is what makes a full pass slow. Two thirds of targets.json
                    # points at domains that never existed (see ADR 015), so this is the
                    # single biggest time sink in a run.
                    #
                    # Deliberately non-destructive: nothing is deleted, the failure is
                    # recorded honestly, and a domain that starts resolving is picked up on
                    # the next pass with no intervention.
                    if not dry_run and not await host_resolves(target):
                        db.record_target_health(target, "error", 0, 0,
                                                "hostname does not resolve (DNS NXDOMAIN)")
                        if persist_state:
                            async with state_lock:
                                if target["id"] not in state.setdefault("completed", []):
                                    state["completed"].append(target["id"])
                        return

                    # Browser health check & recycling. Serialised behind the state lock so
                    # two tasks can't relaunch Chromium simultaneously.
                    if browser and not browser.is_connected():
                        async with state_lock:
                            if browser and not browser.is_connected():
                                log.info("Browser disconnected. Re-launching Chromium...")
                                try:
                                    browser = await pw.chromium.launch(headless=True)
                                    reddit.browser = browser
                                    naukri.browser = browser
                                    pw_scraper.browser = browser
                                except Exception as re_e:
                                    log.error(f"Failed to re-launch browser: {re_e}")

                    await _scrape_one(target)

            async def _scrape_one(target):
                # Stamped before the first request so that any row this pass re-confirms
                # (the upsert sets last_seen_at = NOW()) sorts after it, and anything the
                # board has stopped listing sorts before. Used by the stale purge below.
                scan_start_time = datetime.now()
                incomplete: list[str] = []
                incomplete_token = read_incomplete_ctx.set(incomplete)
                read_meta: dict = {}
                read_meta_token = read_meta_ctx.set(read_meta)
                existing_fps = db.get_existing_fingerprints(target["id"]) if not dry_run else set()
                known_token = known_fingerprints_ctx.set(frozenset(existing_fps))
                target_t0 = time.monotonic()
                clock_token = read_clock_ctx.set((target_t0, LoopLag.blocked, target_timeout(target)))
                with ScrapeWarningCapture(log) as warnings_seen:
                    try:
                        jobs = await wait_for_hard(
                            scrape_target(
                                target, gh, lever, ashby, workday, google, github, ms, sr, ef, workable, oracle,
                                reddit, arbeitnow, remoteok, remotive, wwr, hn, naukri, pw_scraper,
                                speedyapply_scraper=speedyapply, unstop_scraper=unstop, linkedin_jobs_scraper=linkedin_jobs,
                                jibe_scraper=jibe, cohesity_scraper=cohesity, phenom_scraper=phenom, talentbrew_scraper=talentbrew,
                                successfactors_scraper=successfactors, darwinbox_scraper=darwinbox, icims_scraper=icims,
                                taleo_scraper=taleo, brassring_scraper=brassring,
                                greyorange_scraper=greyorange, usajobs_scraper=usajobs, nhs_jobs_scraper=nhs_jobs,
                                neogov_scraper=neogov,
                                teaching_vacancies_scraper=teaching_vacancies,
                                tcs_ibegin_scraper=tcs_ibegin, infosys_scraper=infosys,
                                jazzhr_scraper=jazzhr, hiringthing_scraper=hiringthing, kula_scraper=kula,
                                json_feed_scraper=json_feed, peoplestrong_scraper=peoplestrong, ripplehire_scraper=ripplehire,
                                recruitee_scraper=recruitee, keka_scraper=keka, zwayam_scraper=zwayam,
                                zappyhire_scraper=zappyhire, zoho_recruit_scraper=zoho_recruit, jobsyn_scraper=jobsyn,
                                amazon_scraper=amazon,
                                custom_site_scraper=custom_site,
                                niche_ats_scraper=niche, avature_scraper=avature
                            ),
                            timeout=target_timeout(target)
                        )
                        target_status, target_error = "ok", ""
                    except asyncio.TimeoutError:
                        log.warning(f"[TIMEOUT] Target '{target['id']}' ({target['name']}) exceeded {target_timeout(target)}s hard timeout. Skipping.")
                        jobs = []
                        target_status, target_error = "timeout", f"exceeded {target_timeout(target)}s hard timeout"
                    except Exception as t_err:
                        log.warning(f"[ERROR] Target '{target['id']}' failed with error: {t_err}")
                        # Deliberately swallowed - one broken source must not stop the
                        # other ~4,900 - which is exactly why it needs reporting: a whole
                        # class of real failure has only ever existed as a WARNING line.
                        # `target_health` already records *that* it failed; this records
                        # the stack, which is what tells you why. Unless there is no why
                        # to record: a server we cannot reach has no stack of ours in it
                        # (see is_remote_unreachable), and target_health is already the
                        # right home for "this board is broken".
                        if not is_remote_unreachable(t_err):
                            telemetry.capture(t_err, target=target.get("id"),
                                              scrape_method=target.get("scrape_method"))
                        jobs = []
                        target_status, target_error = "error", str(t_err)
                read_incomplete_ctx.reset(incomplete_token)
                read_meta_ctx.reset(read_meta_token)
                known_fingerprints_ctx.reset(known_token)
                read_clock_ctx.reset(clock_token)
                read_meta["duration_s"] = round(time.monotonic() - target_t0, 1)
                # One greppable line per target so the slow tail of an 8-hourly run can be ranked
                # (grep '[TIMING]' scraper.log) instead of guessed at.
                log.info(f"[TIMING] id={target['id']} method={target.get('scrape_method')} "
                         f"secs={time.monotonic() - target_t0:.1f} status={target_status} jobs={len(jobs)}")
                if tracker:
                    tracker.note(target["id"], target.get("scrape_method"), target_status,
                                 time.monotonic() - target_t0, len(jobs))

                if target_status == "ok" and not jobs:
                    # Zero rows can mean two very different things. A scraper that caught
                    # its own HTTP failure logged a warning and returned [] - that's a
                    # broken source and must not be filed as "this employer has nothing
                    # open", which is what made ~3,100 silent zero-row targets
                    # indistinguishable from genuinely-empty ones.
                    if warnings_seen.messages or incomplete:
                        target_status = "error"
                        target_error = (warnings_seen.first or "; ".join(incomplete))[:500]
                    else:
                        target_status = "empty"
                # Rows came back, but not from a complete read of the board (see
                # mark_read_incomplete). `degraded` keeps them - they are real - while
                # the purge guard below, which admits only "ok", leaves every row this
                # read did not see alone.
                if target_status == "ok" and incomplete:
                    target_status, target_error = "degraded", "; ".join(incomplete)[:500]

                try:
                    # Sources whose list endpoint carries no description (Workday,
                    # SmartRecruiters, SuccessFactors, the Playwright fallback…) leave the
                    # tagger nothing but a title to read, which is why sponsorship,
                    # clearance and degree requirements were empty across most of the
                    # index. Fetch the posting itself for the ones that are new to us.
                    if not dry_run:
                        try:
                            await backfill_descriptions(gh.client, jobs, existing_fps, target)
                        except Exception as bf_e:
                            log.debug(f"description backfill skipped for {target['id']}: {bf_e}")

                    # EvidenceRank: the sentences this employer repeats across most of the
                    # board are its boilerplate (evidence/boilerplate.py). A requirement stated
                    # only there is recorded in the evidence trace as a would-be preference;
                    # EVIDENCE_BOILERPLATE=on applies it, off skips the pass. Shadow by
                    # default until PersonaBench has measured it (docs/evidencerank.md).
                    _bp_mode = os.environ.get("EVIDENCE_BOILERPLATE", "shadow")
                    # Only for postings about to be stored: the others keep the trace they have.
                    if _bp_mode != "off" and any(not j.already_held for j in jobs):
                        try:
                            _bp = evidence_boilerplate.batch(
                                [j.description for j in jobs if (j.description or "").strip()])
                            for job in ([j for j in jobs if not j.already_held] if _bp else []):
                                _bp_out = evidence_boilerplate_pass(job, _bp, apply=_bp_mode == "on")
                                if _bp_out and job.evidence_trace:
                                    job.evidence_trace["boilerplate"] = _bp_out
                            told = [(j.title, j.category_path, j.description) for j in jobs]
                            for job, own in zip(jobs, evidence_boilerplate.own_skills(told, [j.tech_stack for j in jobs])):
                                job.tech_stack = own
                        except Exception as bp_e:
                            log.debug(f"boilerplate pass skipped for {target['id']}: {bp_e}")

                    # How many live roles this employer's board returns is the best size
                    # proxy available, it is free (the scrape already counted them), and
                    # it beats anything a title can say: a board with 400 open roles is
                    # not a startup whatever its copy claims. Only fills the gap - an
                    # explicit "founding engineer" or "Fortune 500" already decided at
                    # enrich() time and is not overwritten here.
                    _board_size = len(jobs)
                    for job in jobs:
                        if job.org_type in ("", "unspecified", None):
                            job.org_type = (
                                "mnc" if _board_size >= taxonomy.MNC_ROLE_COUNT
                                else "startup" if _board_size <= taxonomy.STARTUP_ROLE_COUNT
                                else "midsize")
                        # A target that *is* a campus board marks every row it returns,
                        # not just the ones whose apply URL happens to say so - some
                        # student boards hand out generic ATS links.
                        if target.get("is_campus_board"):
                            job.is_campus = True

                    jobs_to_insert = []
                    jobs_kept_count = 0
                    dropped: dict = {}
                    # Every fingerprint this board returned that cleared the quality
                    # gate - including the ones already in Postgres, which are the
                    # whole point. Those never reach insert_many, so nothing else
                    # would ever refresh their last_seen_at.
                    seen_fps = []

                    for job in jobs:
                        if not job.fingerprint:
                            job.compute_fingerprint()

                        # A dead/generic link or a nav-menu label mistaken for a job title
                        # is worse than no listing at all - drop it here, once, for every
                        # source (see is_valid_job_url / is_probably_a_job_title).
                        why = drop_reason(job.title, job.url, "playwright_html" if read_meta.get("page_links") else target.get("scrape_method"))
                        if why:
                            dropped[why] = dropped.get(why, 0) + 1
                            shown = dropped.setdefault("titles", [])
                            if why == "title" and job.title and len(shown) < 5 and job.title[:80] not in shown:
                                shown.append(job.title[:80])
                            continue
                        # Counted here, not from len(jobs_to_insert): a dedup-only skip
                        # (already in Postgres from an earlier run) must not look like a
                        # drift-triggering collapse just because the catalogue is stable.
                        jobs_kept_count += 1
                        seen_fps.append(job.fingerprint)

                        if dry_run:
                            def safe_str(s: str) -> str:
                                return s.encode('ascii', 'replace').decode('ascii')
                            # Print the target id, not just the company name: 156 names
                            # are shared by more than one target (323 targets in total),
                            # so any per-company tally built from these lines
                            # misattributes a third of the catalogue.
                            print(f"\n[DRY RUN] [{target['id']}] {safe_str(job.company)}")
                            print(f"  Title:    {safe_str(job.title)}")
                            print(f"  Location: {safe_str(job.location)}")
                            print(f"  URL:      {safe_str(job.url)}")
                            all_new.append(job)
                        else:
                            if job.fingerprint not in existing_fps:
                                if job.already_held:   # its URL changed after it was built
                                    job.already_held = False
                                    job.enrich()
                                jobs_to_insert.append(job)
                                existing_fps.add(job.fingerprint) # prevent duplicates within the same batch

                    inserted_count = 0
                    if not dry_run and jobs_to_insert:
                        found = len(jobs_to_insert)
                        jobs_to_insert = db.drop_known_roles(jobs_to_insert)
                        if len(jobs_to_insert) < found:
                            log.info(f"  = {found - len(jobs_to_insert)} already held from another source ({target['id']})")
                    if not dry_run and jobs_to_insert:
                        inserted_count = db.insert_many(jobs_to_insert)
                        if tracker:
                            tracker.add_inserted(inserted_count)
                        all_new.extend(jobs_to_insert)
                        log.info(f"  + BATCH INSERTED {inserted_count} NEW JOBS for target {target['id']}")

                    # A read of the whole board confirms, closes and reopens in one step
                    # (confirm_board). Any other read only stamps the rows it saw.
                    # If either fails (database restarted mid-write) nothing is retired, and
                    # the board is recorded as degraded.
                    # Retire rows this board has stopped listing.
                    #
                    # The purge existed for a long time and had
                    # NO CALLER - the same shape of bug as skill_syncer and the device
                    # limiter before it. Nothing had ever deactivated a posting that
                    # disappeared from its board, so closed roles stayed in the feed
                    # indefinitely. Measured on production: 117,239 active rows had not
                    # been seen in 14 days and 9,929 not in 30, and a stratified probe of
                    # 1,117 live apply links found 8.4% already dead (404/410 or a
                    # "position has been filled" page) - concentrated exactly where you
                    # would expect from an unrun purge: jibe 57.5%, lever 35%, icims 17.5%.
                    # That is the "clicked apply and got a 404" report.
                    #
                    # THE GUARD IS THE WHOLE FEATURE. Purging on a run that returned
                    # nothing would deactivate an employer's entire catalogue the first
                    # time their board rate-limited us - turning a transient upstream
                    # blip into silent, total coverage loss for that company. So it runs
                    # only when the scrape mechanically succeeded AND rows survived the
                    # quality gate, i.e. we demonstrably have a good read of this board.
                    # A target that legitimately has zero openings keeps its old rows for
                    # now; that is the safe direction of the trade, and those are left
                    # to the link checker. Likewise a `degraded` read (fallback page,
                    # failed Workday page, capped board) - see mark_read_incomplete.
                    #
                    # VALIDATED ON PRODUCTION, and the way it was validated matters more
                    # than the result, because the first measurement said the opposite.
                    #
                    # A real `--target binance` scrape retired 423 rows. Probing a random
                    # sample of that target's inactive rows found 73% still serving a live
                    # job page, which reads as "this purge deletes open roles" - and it
                    # was wrong. 287 of binance's URLs are held by TWO OR THREE rows each
                    # (legacy duplicates predating ADR 020's fingerprint = sha1(url)), so
                    # a random sample of inactive rows mostly drew duplicates whose live
                    # twin was still active. The probe was measuring the twin.
                    #
                    # Restricted to the rows that actually left the feed - inactive with
                    # no active twin on the same URL - the numbers invert:
                    #     retired : 82.9% dead (58/70)
                    #     kept    :  0.0% dead (0/60)
                    # and afterwards the active set matched Lever's live board exactly
                    # (0 active rows absent from its API).
                    #
                    # Lesson worth keeping: when a table still holds duplicate rows per
                    # URL, ANY per-row liveness measurement has to deduplicate first or it
                    # measures the wrong row. Run `dedupe_by_url.py`.
                    #
                    # Errors here are self-correcting: a row retired in error revives on
                    # the next scrape whose board lists it - at most one cron cycle of
                    # exposure, never permanent.
                    if not dry_run and seen_fps:
                        if (STALE_PURGE_ENABLED and not dry_run
                                and target_status == "ok" and jobs_kept_count > 0):
                            retired = db.confirm_board(target["id"], seen_fps, scan_start_time)
                            if retired:
                                log.info(f"  - RETIRED {retired} listing(s) no longer on "
                                         f"{target['id']}'s board")
                        else:
                            db.touch_seen(target["id"], seen_fps)
                        if db.refresh_failed is True and target_status == "ok":
                            target_status, target_error = "degraded", "last_seen refresh failed"

                    if not dry_run:
                        db.record_target_health(target, target_status, len(jobs),
                                                inserted_count, target_error,
                                                jobs_kept=jobs_kept_count,
                                                apply_host=dominant_apply_host(jobs), read={**(read_meta or {}), "dropped": dropped})

                except Exception as proc_e:
                    log.warning(f"Error processing jobs for {target['id']}: {proc_e}")
                    if not dry_run:
                        db.record_target_health(target, "error", len(jobs), 0, str(proc_e), read=read_meta)

                # Save state immediately. Serialised: concurrent tasks would otherwise
                # interleave read-modify-write on the same file and lose entries.
                if persist_state:
                    async with state_lock:
                        if target["id"] not in state.setdefault("completed", []):
                            state["completed"].append(target["id"])
                        try:
                            state_file.write_text(json.dumps(state, indent=2), encoding="utf-8")
                        except Exception as e:
                            log.warning(f"Failed to save scraper state: {e}")

            async def process_target(target):
                # Wraps every exit of _process_target (it has several early returns), so
                # `done` counts targets finished however they finished.
                try:
                    return await _process_target(target)
                finally:
                    if tracker:
                        tracker.end(target["id"])

            # return_exceptions so one unhandled failure cannot abandon the whole run -
            # a partial pass is what left the catalogue stale in the first place.
            lag_watch = asyncio.ensure_future(LoopLag.watch())
            results = await asyncio.gather(*(process_target(t) for t in pending),
                                           return_exceptions=True)
            lag_watch.cancel()
            if LoopLag.blocked > 60:
                log.info(f"[LOOP] blocked {LoopLag.blocked:.0f}s in this run by work that does not await")
            if tracker:
                tracker.finish()
            for t, r in zip(pending, results):
                if isinstance(r, Exception):
                    log.warning(f"Target '{t['id']}' raised out of its own handler: {r!r}")

            if browser and browser.is_connected():
                await browser.close()

            # The pass finished, so the next invocation starts a new one rather than
            # resuming this one (which would skip everything - see load_resume_state).
            if persist_state:
                state["finished"] = True
                try:
                    state_file.write_text(json.dumps(state, indent=2), encoding="utf-8")
                except Exception as e:
                    log.warning(f"Failed to save scraper state: {e}")

    # Self-improving step: promote skills real users typed during onboarding into the
    # matching dictionary. skill_syncer has existed since it was written and NOTHING ever
    # called it, so the "self-improving" half of the pipeline was dead code - the
    # dictionary only ever knew the terms hardcoded into suitability_scorer. Runs at the
    # end of a scrape because that is the process that already runs on a schedule and
    # already holds a DB connection. Never fatal: a failure here must not fail a scrape.
    if db and not dry_run and not shard:
        try:
            from skill_syncer import sync_custom_skills
            promoted = sync_custom_skills(db.conn)
            if promoted:
                log.info(f"Skill dictionary: promoted {len(promoted)} new canonical skills "
                         f"from real user input: {list(promoted)[:8]}")
        except Exception as e:
            log.warning(f"Skill sync skipped: {e}")

    # Market panel: write today's immutable point-in-time row per company.
    #
    # This is the one thing in the pipeline that cannot be backfilled later. `jobs` is
    # mutable and `last_seen_at` only advances when a target is actually revisited, so a
    # panel reconstructed after the fact traces our crawl schedule rather than the labour
    # market (measured: a 171k -> 18k "collapse" across four days that was purely
    # un-revisited postings). Every day this does not run is a day of history that can
    # never be recovered, which is why it sits here - at the end of the job that already
    # runs on a schedule - rather than in a separate cron somebody has to remember.
    #
    # Only for full runs: a --target/--methods/--sample pass touches a slice of the
    # catalogue, and writing that as the day's panel would record a fake collapse for
    # every company the partial run didn't reach.
    # Same full-run condition prune_stale_target_health uses above, for the same
    # reason: a subset run must not be recorded as the day's whole-market state.
    if (db and not dry_run and not only_target and not only_methods
            and not sample_n and not targets_file and not shard):
        try:
            from market_panel import write_daily_snapshot
            summary = write_daily_snapshot(db.conn, targets_total=len(targets),
                                           notes="scrape run")
            log.info(f"Market panel: {summary['companies']} companies, "
                     f"coverage {summary['coverage_ratio']}")
        except Exception as e:
            log.warning(f"Market panel snapshot skipped: {e}")

    # Summary
    log.info(f"\n{'='*60}")
    log.info(f"Scrape complete. {len(all_new)} NEW roles found.")
    if all_new and not dry_run:
        log.info("Run: python scripts/maintenance/review.py   to see today's new roles")
        # Quick terminal digest
        print(f"\n[ALERT] {len(all_new)} NEW ROLES - {datetime.now().strftime('%Y-%m-%d %H:%M')}")
        for j in all_new[:20]:
            print(f"  [{j.company}] {j.title}")
            print(f"    {j.location} -> {j.url}")
    
    # A cron run has no browser anywhere near it, so nothing client-side can ever
    # observe how a scrape went. This turns the ops console's point-in-time numbers into
    # a trend, which is what "the last run only covered 219 of 9,937 targets" needed in
    # order to be noticed on the day rather than a week later.
    #
    # flush() is not optional: this process exits immediately after, and the SDK batches
    # on a background thread - without it the run-completed event, which by definition
    # only ever fires at exit, would be the least reliable event in the system.
    try:
        if shard:
            raise RuntimeError("the parent reports a sharded run")
        analytics.capture(
            "scrape_run_completed", "cron",
            new_roles=len(all_new),
            targets_configured=len(targets),
            dry_run=bool(dry_run),
            partial=bool(only_target or only_methods or sample_n or targets_file),
            role_type=os.getenv("SCRAPE_ROLE_TYPE", "all").lower(),
        )
        analytics.flush()
    except Exception:
        # A scrape that succeeded must not report failure because analytics did.
        pass

    if db:
        db.close()

    # Clean up lingering orphan Chrome/Playwright processes
    try:
        import subprocess
        if not shard:
            subprocess.run(["pkill", "-f", "chrome"], capture_output=True)
        subprocess.run(["pkill", "-f", "chromium"], capture_output=True)
        subprocess.run(["pkill", "-f", "playwright"], capture_output=True)
    except Exception:
        pass


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Job alert scraper")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--target", help="Single target ID to scrape")
    parser.add_argument("--methods", help="Comma-separated scrape_method filter, e.g. workday_api,lever_api")
    parser.add_argument("--targets-file",
                        help="Scrape exactly the target ids listed in this file, one per "
                             "line. Used to re-verify a specific set (e.g. every company "
                             "that has a folder in the reference vault) without waiting "
                             "for a whole-catalogue run.")
    parser.add_argument("--sample", type=int, default=0,
                        help="Scrape a deterministic stratified sample of N targets (even across methods)")
    parser.add_argument("--shard", help="internal: K/N, scrape only this process's slice of a "
                                        "sharded full run (started by SCRAPE_SHARDS=N)")
    args = parser.parse_args()
    shard = None
    if args.shard:
        k, _, n = args.shard.partition("/")
        shard = (int(k), int(n))
    asyncio.run(main(dry_run=args.dry_run, only_target=args.target,
                     only_methods=args.methods, sample_n=args.sample,
                     targets_file=args.targets_file, shard=shard))

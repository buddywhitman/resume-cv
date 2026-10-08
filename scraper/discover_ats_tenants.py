"""Discover employer boards from an ATS vendor's own published directory.

WHY THIS EXISTS ALONGSIDE `discover_targets.py`
-----------------------------------------------
`discover_targets.py` reads ATS URLs out of postings we have already ingested. That is the
highest-yield lever we had, and it is **seed-bound**: an employer whose board is not linked
from anything already in the index is unreachable by it, for ever. So is a whole ATS vendor
none of our sources happen to link to. Measured on production: `applytojob.com` (JazzHR)
appears in **0** of 386,014 active rows.

This module removes the seed. It does not crawl the web — it reads the tenant directory the
vendor itself publishes so Google can index its customers' jobs, then verifies each tenant
independently. Two approaches were measured first and rejected, recorded here so they are
not retried:

  * **Certificate Transparency.** The idea was that every ATS-hosted board has a TLS cert,
    so crt.sh enumerates the tenant universe. It does not. Workday serves tenants off a
    *wildcard* cert, so `%.myworkdayjobs.com` returned 124 names and every one was
    infrastructure (`dr`, `cp2-wd10`, `aade-wd106`) — not one employer. And Greenhouse,
    Lever, Ashby, SmartRecruiters and Workable are **path**-based
    (`jobs.lever.co/<slug>`), so there is no tenant hostname for CT to have logged at all.
    CT is blind to both shapes; it is not a matter of querying it better.
  * **Guessing slugs from company names.** Already documented as this codebase's worst
    failure mode (six recorded mis-resolutions: us-bancorp, galaxy_eye, fi-money,
    knight-swift, greenhouse `tcs`, lever `oliverwyman`). A vendor directory inverts the
    question — we learn slug `foo` exists, then ask *its own board* who it belongs to —
    which is why every target written here carries a name the employer stated itself.

THE PROMOTION RULE, UNRELAXED AT SCALE
--------------------------------------
Being listed in a vendor's directory is **not** sufficient. ADR 015's fabricated targets
exist because something wrote entries nobody had checked, and a 7,600-row import is exactly
where that discipline is most tempting to drop. Every candidate is fetched, must answer
200, must not be a lapsed tenant ("Inactive Career Page"), and must return at least one
real role, before a single entry is written.

    python discover_ats_tenants.py                     # report what would be added
    python discover_ats_tenants.py --limit 300         # bounded first pass
    python discover_ats_tenants.py --apply             # write targets.json (backs up first)
    python discover_ats_tenants.py --vendor-gaps       # which ATSs we cannot read (needs prod DB)
    python discover_ats_tenants.py --vendor workable --pages 200 --apply   # one slice

Workable is a long job, not a command you wait on: its directory is paged twenty rows at
a time and its boards 429 on bursts, so a full pass is days of paced requests. Run it in
slices — `--pages` bounds the slice, and a rerun starts from the newest postings again,
which is where new employers appear.
"""
import argparse
import concurrent.futures as cf
import gzip
import io
import json
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from html import unescape
from pathlib import Path

TARGETS_FILE = Path(__file__).parent / "targets.json"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")

# A vendor belongs here only once its directory has been fetched and its tenant-extraction
# regex verified against the real bytes. An unverified entry would reintroduce ADR 015 at
# the vendor level instead of the target level.
#
#   index       : URLs the vendor publishes listing its tenants' postings
#   tenant_re   : pulls the tenant slug out of a URL in that index
#   board       : the page to verify and then scrape, given a tenant
#   method      : scrape_method written into targets.json
#   inactive    : text a lapsed tenant's page serves instead of roles
#   row_marker  : substring that must appear for the board to count as listing roles
VENDOR_DIRECTORIES = {
    "jazzhr": {
        # Five Google-for-Jobs sitemaps, named in https://app.jazz.co/robots.txt.
        # Measured 2026-09-09: 114,822 postings across 7,600 distinct tenants.
        "index": [f"https://app.jazz.co/feeds/google/xml/{i}" for i in range(5)],
        "tenant_re": re.compile(r"https?://([a-z0-9-]+)\.applytojob\.com/", re.I),
        "board": "https://{tenant}.applytojob.com/apply/",
        "method": "jazzhr_api",
        "inactive": re.compile(r"Inactive\s+Career\s+Page", re.I),
        # Counts real posting links, not layout markup. Two reasons: JazzHR's row class
        # also appears in every board's inline CSS (so a marker match would pass a board
        # with zero roles), and boards differ in scheme — easeinc emits http:// hrefs
        # where 10Pearls emits https://. Asking "does this board link to postings" is the
        # question, and it survives a layout change that a class-name probe would not.
        "row_marker": re.compile(
            r"https?://[a-z0-9-]+\.applytojob\.com/apply/[A-Za-z0-9]{6,}/", re.I),
        "host": "applytojob.com",
    },
    "workable": {
        # Workable's directory is the shape this module did not have a reader for: it
        # publishes every customer's live postings (measured 2026-09-22: 168,364 across
        # `https://jobs.workable.com/api/v1/jobs`) but never names the board slug. The
        # posting URL is on jobs.workable.com, the company record carries a UUID and an
        # opaque directory id, and neither the company page nor the job detail endpoint
        # mentions apply.workable.com at all. Checked, so it is not re-checked: a
        # sitemap (search facets only), `?companyId=` / `?company=` filters (both
        # silently ignored — totalSize does not move), and `/api/v1/companies` (404).
        #
        # So this vendor resolves the other way round, and `harvest_workable` carries the
        # rule that makes that safe. See its docstring: the slug is guessed, the identity
        # is not.
        "directory": "https://jobs.workable.com/api/v1/jobs",
        # Configured Workable targets hold the slug in their API URL; this is what tells
        # the main loop a tenant is already covered. The optional path group is tried
        # first, so the capture is the slug and never the literal "api".
        "tenant_re": re.compile(
            r"apply\.workable\.com/(?:api/v3/accounts/)?([a-z0-9._-]+)", re.I),
        "board": "https://apply.workable.com/api/v3/accounts/{tenant}/jobs",
        "careers": "https://apply.workable.com/{tenant}/",
        "method": "workable_api",
        "harvest_fn": lambda vendor, spec, pages=0: harvest_workable(vendor, spec, pages),
        "verify_fn": lambda spec, tenant: verify_workable(spec, tenant),
        "host": "workable.com",
    },
    "hiringthing": {
        # HiringThing is white-labelled, so the "tenant" here is a whole HOST
        # (`weldwerks.opendoor-ats.com`), not a slug under one vendor domain — see
        # harvest_hiringthing. Its sitemap index is on S3 and names 2,823 customers;
        # the hosts are one level down, inside each child.
        "index": ["https://s3.amazonaws.com/applicant-tracking-production-sitemap-"
                  "us-east-1/sitemaps/applicant-tracking_sitemap.xml"],
        # Only the root-URL shape this vendor writes, which is what makes it a usable
        # "already configured?" test across a targets.json full of other vendors: a host
        # followed by `/` and then nothing matches, `boards.greenhouse.io/acme` does not.
        "tenant_re": re.compile(r"https?://([a-z0-9-]+\.[a-z0-9.-]+)/(?=\s|$)", re.I),
        "board": "https://{tenant}/",
        "method": "hiringthing_html",
        # No `inactive`: this vendor has no lapsed-tenant page to key on. A tenant that
        # never existed and one that stopped paying both serve a reseller placeholder
        # with zero rows, so both land in `empty` and neither is written.
        "row_marker": re.compile(r'<div class="job-container" data-job-id="\d+"', re.I),
        "host": "hiringthing.com",
        "harvest_fn": lambda vendor, spec, pages=0: harvest_hiringthing(vendor, spec, pages),
    },
}

# Employer name and proof titles for each slug `harvest_workable` resolved, read back by
# `verify_workable`. Module state for the same reason skill_syncer keeps its counter
# there: harvest and verify are two ends of one run that the generic loop between them
# has no business knowing about, and threading an evidence argument through it would
# change the signature every other vendor uses.
_WORKABLE_EVIDENCE: dict[str, tuple[str, int]] = {}


def fetch(url, timeout=90, cap=12_000_000):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read(cap)
        if r.headers.get("Content-Encoding") == "gzip" or url.endswith(".gz"):
            try:
                raw = gzip.GzipFile(fileobj=io.BytesIO(raw)).read()
            except Exception:
                pass
        return raw.decode("utf-8", "replace")


def harvest(vendor, spec, pages=0):
    """Every tenant slug the vendor's own directory names. `pages` is for the vendors
    whose directory is paged (see harvest_workable); a sitemap is one fetch or none."""
    tenants = set()
    for url in spec["index"]:
        try:
            body = fetch(url)
        except Exception as e:
            print(f"  [{vendor}] index {url} FAILED: {e}")
            continue
        found = {m.group(1).lower() for m in spec["tenant_re"].finditer(body)}
        tenants |= found
        print(f"  [{vendor}] {url} -> {len(found)} tenants (running {len(tenants)})")
    return tenants


_LOC_RE = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>", re.I)
# The employer host out of a posting URL in a child sitemap. Deliberately not the spec's
# `tenant_re`, which answers a different question (is this host already configured?) and
# therefore only matches the root URL shape this vendor writes into targets.json.
_SITEMAP_HOST_RE = re.compile(r"https?://([a-z0-9][a-z0-9.-]*\.[a-z]{2,})/job/\d+", re.I)


def harvest_hiringthing(vendor, spec, pages=0):
    """Every employer host named in HiringThing's sitemap index.

    Two levels, because the index names customers and not hosts: it lists 2,823
    `cid_XXXXXXXX_sitemap.xml.gz` children (measured 2026-09-22), and the host only
    appears inside a child, on the posting URLs themselves. One customer id can carry
    more than one host (`cactusfeeders` and `cactus-varied-industries`, both on
    primepay-recruit.com), so hosts are collected per URL rather than per child.

    The host is read, never assembled. A white-labelled vendor is the one place where
    guessing would look most reasonable and be most wrong: there is no fixed domain to
    append a slug to — a 40-child sample hit 18 registrable domains (prismhr-hire.com,
    empeon-recruit.com, oasisrecruit.com, rippling-ats.com, apply-now.us, ...) and only
    one board on hiringthing.com itself.

    `--pages` bounds how many children a run reads, so a first pass is minutes rather
    than an hour. The children are static S3 objects, hence the pool; unlike Workable
    there is no rate limit to pace against.
    """
    children = []
    for url in spec["index"]:
        try:
            children += _LOC_RE.findall(fetch(url))
        except Exception as e:
            print(f"  [{vendor}] index {url} FAILED: {e}")
    print(f"  [{vendor}] {len(children)} customer sitemaps")
    if pages > 0:
        children = children[:pages]
        print(f"  [{vendor}] reading first {len(children)} (--pages)")

    def hosts(child):
        try:
            body = fetch(child, timeout=40, cap=4_000_000)
        except Exception:
            # One unreadable child costs its own employers, not the run. They come back
            # on the next pass; the alternative is one 503 ending a 2,823-file walk.
            return set()
        return {m.group(1).lower() for m in _SITEMAP_HOST_RE.finditer(body)}

    tenants = set()
    with cf.ThreadPoolExecutor(8) as ex:
        for i, found in enumerate(ex.map(hosts, children), 1):
            tenants |= found
            if i % 500 == 0:
                print(f"  [{vendor}] {i}/{len(children)} sitemaps -> {len(tenants)} hosts")
    print(f"  [{vendor}] {len(tenants)} employer hosts")
    return tenants


_WORKABLE_PAYLOAD = json.dumps(
    {"query": "", "department": [], "location": [], "workplace": [], "worktype": []}
).encode()


class Throttled(Exception):
    """Workable is refusing to answer, so we do not know what is behind a slug.

    Its own words, measured 2026-09-22 after 27 probes in a few seconds: "You've sent
    too many requests too fast" (429, Cloudflare-fronted, still 429 a minute later).
    This is a distinct outcome from "no such board" and has to stay distinct: swallowing
    it turns a blocked run into a report of zero boards found, which is the same class of
    lie as a paging loop that re-reads page one for ever.
    """


# One probe every `gap` seconds, process-wide. Sequential rather than pooled for the
# same reason: the limit is on us, not on any one worker, so concurrency buys nothing
# here except a faster 429. Lower --rate only against a measurement.
# ponytail: 2s x up to 4 candidate slugs per employer puts a full pass in the days, so
# this runs in slices (--pages) rather than as one command. If that ceiling starts to
# matter, the lever is fewer probes per employer, not more requests per second —
# Workable's block outlasted a minute of waiting when we asked 27 times in a few seconds.
_PACE = {"gap": 2.0, "last": 0.0}
_PACE_BASE_GAP = _PACE["gap"]
_PACE_MAX_GAP = 20.0
# A live 429 during a real slice (79 employers in, zero boards proven — reproduced
# 2026-09-29 with --pages 8) is not the same failure as one request landing mid-burst:
# a single request already retries twice with its own backoff (workable_board) before
# raising Throttled at all, so by the time harvest_workable sees one, the endpoint has
# already ignored ~3 minutes of waiting. Giving up on the rest of the batch there is
# what turned "throttled once" into "read no employers at all" — every employer after
# the block was simply never tried, in every run, for ever. The fix is the same class
# used elsewhere in this codebase for a real (not simulated) rate limit: back off
# further than the single-request retry did, slow the sustained pace down for the rest
# of the run (multiplicative, not a guessed constant), and resume the SAME employer
# rather than discard it. Bounded, not infinite — after this many real blocks in one
# run, the endpoint is not coming back inside this process's lifetime and the honest
# thing is to stop and say so, exactly as before.
_MAX_WORKABLE_COOLDOWNS = 3
_THROTTLE_COOLDOWN_BASE = 90.0


def _pace():
    wait = _PACE["gap"] - (time.monotonic() - _PACE["last"])
    if wait > 0:
        time.sleep(wait)
    _PACE["last"] = time.monotonic()


def workable_board(tenant, timeout=25, retries=2):
    """(total, {titles}) for a Workable board, or (None, set()) if there isn't one.

    Unknown slugs 404 here — unlike SmartRecruiters, which answers every slug with an
    empty 200 — so a reply at all is the first piece of evidence, and the titles are the
    second. A 429 is neither: it is retried, and then raised.
    """
    req = urllib.request.Request(
        "https://apply.workable.com/api/v3/accounts/%s/jobs" % tenant,
        data=_WORKABLE_PAYLOAD,
        headers={"User-Agent": UA, "Content-Type": "application/json",
                 "Accept": "application/json"})
    for attempt in range(retries + 1):
        _pace()
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = json.loads(r.read(4_000_000).decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            if e.code != 429:
                return None, set()
            if attempt == retries:
                raise Throttled(tenant)
            time.sleep(60 * (attempt + 1))
        except Exception:
            return None, set()
        else:
            return (data.get("total") or 0,
                    {(j.get("title") or "").strip().lower()
                     for j in data.get("results") or []})


def directory_pages(url, pages, page_size=20):
    """Walk Workable's directory. `pageToken`, not `nextPageToken` — the name the
    response uses is not the name the endpoint accepts, and passing the response's own
    key back returns the same twenty rows for ever with an unchanged token, which reads
    as a working crawl. 20 is the hard cap; 50 and 100 are both 400.

    This endpoint throttles too, and the first measurement — page 150 came back 429 and
    was still 429 four minutes later, 2026-09-22 — was us, not them: every board probe
    was paced and this walk was not, so it went out as fast as the socket allowed. It is
    paced now like everything else. `pages=0` still means "until they stop answering"
    rather than "the whole 8,400-page index", which is survivable only because the proof
    `harvest_workable` needs no longer depends on how much of the directory was read.
    Said out loud rather than swallowed: a short walk that looks like the end of the data
    is the same lie as a paging loop that re-reads page one."""
    token, seen = None, 0
    while pages <= 0 or seen < pages:
        u = "%s%slimit=%d" % (url, "&" if "?" in url else "?", page_size)
        if token:
            u += "&pageToken=" + urllib.parse.quote(token)
        _pace()
        try:
            data = json.loads(fetch(u, timeout=40, cap=4_000_000))
        except urllib.error.HTTPError as e:
            what = "THROTTLED" if e.code == 429 else f"FAILED: {e}"
            print(f"  [workable] directory stopped at page {seen + 1} — {what}. What "
                  f"follows is the employers read so far, not the whole directory.")
            return
        except Exception as e:
            print(f"  [workable] directory page {seen + 1} FAILED: {e}")
            return
        yield data.get("jobs") or []
        seen += 1
        token = data.get("nextPageToken")
        if not token:
            return


def workable_org_name(tenant, timeout=25):
    """The name the board states about itself, or "" if it states none.

    `https://apply.workable.com/<slug>/` carries no ld+json, and its og:title is the
    employer's own name — "Serenity Mental Health Centers", not the slug and not a page
    title. A board whose og:title is the generic "Current Openings" states nothing, and
    "" is the honest answer for it; ens-solutions-llc is a real one.
    """
    _pace()
    req = urllib.request.Request("https://apply.workable.com/%s/" % tenant,
                                 headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            html = r.read(600_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        # A block is not an answer. Swallowing it here would reject a real employer for
        # being asked at the wrong moment, and the run would report it as "states no
        # name" -- the same lie as counting a throttled probe as a dead host.
        if e.code == 429:
            raise Throttled(tenant)
        return ""
    except Exception:
        return ""
    name = org_name(html)
    return "" if name.lower() in ("current openings", "") else name


def harvest_workable(vendor, spec, pages=0):
    """Resolve employers named in the directory to the board slug that proves it is them.

    The slug is guessed — every candidate comes from `probe_employer_boards`, whose rules
    (trim corporate/geographic suffixes, never the bare first word) are the ones this
    codebase learned from six mis-resolutions. What is *not* guessed is the identity: a
    candidate is kept only when the board STATES the same employer the directory named.
    Workable's careers page carries that name in og:title, so this is the HiringThing
    rule rather than an inference — the employer signing its own board.

    That replaced an earlier proof by job-title overlap, and it is worth saying why,
    because the old one reads as more thorough. It asked whether the board advertised a
    title the directory attributed to this employer and to no other. "No other" could
    only mean "no other among the employers this run happened to read", so a smaller
    slice found MORE titles unique and accepted MORE boards on weaker evidence — and
    reading the whole directory to fix that is not available either, because the endpoint
    429s around page 150 of ~8,400 and stays blocked. A stated name needs no corpus: it
    is the same fact whether the run read twenty employers or twenty thousand.

    A candidate that exists but states a different name, or no name, is dropped —
    us-bancorp -> greenhouse `us` was exactly a live, populated, wrong board.
    """
    from probe_employer_boards import slug_candidates

    employers: list[str] = []
    seen_names: set[str] = set()
    for batch in directory_pages(spec["directory"], pages):
        for j in batch:
            name = ((j.get("company") or {}).get("title") or "").strip()
            if name and name not in seen_names:
                seen_names.add(name)
                employers.append(name)
        print(f"  [workable] {len(employers)} employers named", end="\r")
    print()

    def resolve(name):
        for cand in slug_candidates(slugify(name))[:4]:
            total, _ = workable_board(cand)
            # None is "no such board"; 0 is a board with nothing to ingest. Neither is
            # written, and only a board that answered is worth a second request.
            if not total:
                continue
            if slugify(workable_org_name(cand)) == slugify(name):
                return cand, total
            # Somebody else owns this slug. That is not evidence; stop asking.
        return None

    resolved: dict[str, tuple[str, int]] = {}
    _WORKABLE_EVIDENCE.clear()
    cooldowns = 0
    i = 0
    while i < len(employers):
        name = employers[i]
        try:
            got = resolve(name)
        except Throttled as e:
            cooldowns += 1
            if cooldowns > _MAX_WORKABLE_COOLDOWNS:
                # Keep what was already proven and say so. A partial harvest is a
                # smaller run, not a wrong one — every slug in it was matched before
                # the block.
                print(f"  [{vendor}] throttled {cooldowns} times probing '{e}' — "
                      f"giving up for this run. Rerun later or with a larger --rate; "
                      f"what is below was proven before the block.")
                break
            wait = _THROTTLE_COOLDOWN_BASE * cooldowns
            _PACE["gap"] = min(_PACE["gap"] * 2, _PACE_MAX_GAP)
            print(f"  [{vendor}] throttled probing '{e}' — cooling down {wait:.0f}s "
                  f"and slowing to {_PACE['gap']:.1f}s/request before resuming "
                  f"(block {cooldowns}/{_MAX_WORKABLE_COOLDOWNS}).")
            time.sleep(wait)
            continue  # retry this SAME employer once the endpoint has had longer to
            # cool off, rather than skipping it and moving to the next one.
        if got:
            cand, total = got
            resolved.setdefault(cand, (name, total))
        i += 1
    _WORKABLE_EVIDENCE.update(resolved)
    print(f"  [{vendor}] {len(employers)} employers -> {len(resolved)} boards proven")
    return set(resolved)


def verify_workable(spec, tenant):
    """The board harvest fetched, and the titles it matched, ARE the verification — this
    reads that evidence rather than asking again. Re-probing would double the request
    count against an endpoint that 429s on bursts, to re-learn what this run measured
    minutes ago. A slug with no evidence is one nothing proved, and is not written."""
    name, roles = _WORKABLE_EVIDENCE.get(tenant, ("", 0))
    if not name or not roles:
        return ("error", None)
    return ("ok", (tenant, name, roles))


_ORG_RE = re.compile(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", re.S | re.I)


_OG_TITLE_RE = re.compile(
    r'<meta[^>]+property="og:title"[^>]+content="([^"]*)"', re.I)


def org_name(html):
    """The employer's own stated name — never a slug, never our guess.

    `og:title` is the fallback, not a second guess: HiringThing's boards carry no ld+json
    at all, and their og:title is character-for-character the
    `JobPosting.hiringOrganization.name` on that same board's job pages. It is still the
    employer naming itself, one request earlier.
    """
    for block in _ORG_RE.findall(html):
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
    og = _OG_TITLE_RE.search(html)
    return unescape(og.group(1)).strip() if og else ""


def verify(spec, tenant):
    """Fetch the board and decide whether it is worth configuring.

    Returns (tenant, name, n_roles) or None. The three rejection reasons are kept
    distinct in the counters the caller prints, because "the vendor lists a tenant that
    has lapsed" and "our probe was throttled" want opposite responses.
    """
    url = spec["board"].format(tenant=tenant)
    for attempt in range(2):
        try:
            html = fetch(url, timeout=30, cap=1_200_000)
            break
        except urllib.error.HTTPError as e:
            return ("http", e.code)
        except Exception:
            # A connection error at this width is us, not them, and one of them costs an
            # employer for the whole run. Measured on hiringthing: a pass that called
            # 2,955 of 3,470 hosts unreachable was probed again one at a time and 30 of
            # 30 sampled answered with live roles. Retried once, not looped — a host
            # that is really gone should still cost one extra request, not five.
            if attempt:
                return ("error", None)
            time.sleep(1.5)
    # Not every vendor HAS a lapsed-tenant page: HiringThing's resellers serve a
    # generic placeholder with no roles, which is caught by the row count below.
    if spec.get("inactive") and spec["inactive"].search(html):
        return ("inactive", None)
    rows = len(spec["row_marker"].findall(html))
    if not rows:
        return ("empty", None)
    return ("ok", (tenant, org_name(html), rows))


def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60]


def vendor_gaps():
    """Which ATS vendors carry the live index, and which have no integration at all.

    This is the half that makes discovery keep expanding rather than being a one-off
    import: a vendor we cannot read is invisible to `discover_targets.py` for ever,
    however many employers sit on it, because that tool can only verify vendors it
    already knows. Counting DISTINCT EMPLOYERS rather than postings is deliberate — the
    same discipline vendors.py uses for adoption. One 5,000-role tenant is not a vendor
    worth an integration; 200 employers with 5 roles each is.
    """
    import collections

    import psycopg2

    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        raise SystemExit("DATABASE_URL unset — run this inside the edge-node container, "
                         "where it points at production (see CLAUDE.md).")
    known = {}
    for t in json.loads(TARGETS_FILE.read_text(encoding="utf-8")):
        m = re.match(r"https?://([^/:?#]+)", t.get("scrape_url") or "")
        if m:
            known.setdefault(".".join(m.group(1).lower().split(".")[-2:]),
                             t.get("scrape_method", "?"))

    conn = psycopg2.connect(dsn)
    with conn.cursor() as cur:
        cur.execute("SELECT url, target_id FROM jobs WHERE is_active AND url ~ '^https?://';")
        rows = cur.fetchall()

    emp, jobs = collections.defaultdict(set), collections.Counter()
    for url, tid in rows:
        m = re.match(r"https?://([^/:?#]+)", url)
        if not m:
            continue
        parts = m.group(1).lower().split(".")
        if len(parts) > 2 and parts[-2] in ("co", "com", "net", "org", "ac") and len(parts[-1]) == 2:
            reg = ".".join(parts[-3:])
        else:
            reg = ".".join(parts[-2:])
        emp[reg].add(tid)
        jobs[reg] += 1

    print(f"active rows {len(rows)}   distinct apply-hosts {len(emp)}\n")
    print(f"{'registrable apply-host':34} {'employers':>9} {'jobs':>8}  integration")
    print("-" * 78)
    for reg, e in sorted(emp.items(), key=lambda kv: -len(kv[1]))[:40]:
        print(f"{reg:34} {len(e):>9} {jobs[reg]:>8}  {known.get(reg, '--- NONE ---')}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--vendor", default="", help="only this vendor")
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--limit", type=int, default=0, help="cap candidates verified this run")
    ap.add_argument("--rate", type=float, default=_PACE["gap"],
                    help="seconds between requests, directory pages included "
                         "(workable 429s on bursts, and the block outlives the run)")
    ap.add_argument("--pages", type=int, default=0,
                    help="cap directory pages for paged vendors (workable: 20 employers "
                         "a page, and the endpoint 429s around page 150 — a run is a "
                         "slice either way). A shorter read is a smaller pass, not a "
                         "weaker one; see harvest_workable.")
    ap.add_argument("--location", default="",
                    help="workable only: walk just the directory for this place "
                         "(\"India\": 3,760 postings, ~190 pages, inside the throttle)")
    ap.add_argument("--vendor-gaps", action="store_true",
                    help="report ATS vendors with no integration (needs production DB)")
    args = ap.parse_args()

    if args.vendor_gaps:
        return vendor_gaps()
    _PACE["gap"] = args.rate

    targets = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
    existing_ids = {t["id"] for t in targets}
    blob = " ".join((t.get("scrape_url") or "") + " " + (t.get("careers_url") or "")
                    for t in targets).lower()

    new_targets, blocked = [], []
    for vendor, spec in VENDOR_DIRECTORIES.items():
        if args.vendor and vendor != args.vendor:
            continue
        print(f"\n=== {vendor} ===")
        # A vendor that publishes slugs is read by the generic pair; one that publishes
        # employers instead brings its own, because resolving a name to a slug needs
        # evidence the sitemap vendors never have to produce.
        if args.location and "directory" in spec:
            spec = dict(spec, directory=spec["directory"] + "?location="
                        + urllib.parse.quote(args.location))
        tenants = spec.get("harvest_fn", harvest)(vendor, spec, args.pages)
        if not tenants:
            # Never a real answer: every vendor here lists thousands. Empty means the
            # directory would not talk to us — measured 2026-09-22, Workable's 429 was
            # still 429 on the first page of a run started hours later. Exiting 0 on
            # that makes a blocked pass indistinguishable from an up-to-date one.
            print(f"  [{vendor}] read no employers at all. That is a directory that "
                  f"would not answer, not a vendor with nothing to add.")
            blocked.append(vendor)
            continue

        # A tenant already reachable through some configured target is not a candidate.
        already = {m.group(1).lower() for m in spec["tenant_re"].finditer(blob)}
        candidates = sorted(tenants - already)
        print(f"  configured already: {len(already)}   candidates: {len(candidates)}")
        if args.limit:
            candidates = candidates[:args.limit]
            print(f"  verifying first {len(candidates)} (--limit)")

        counts = {"ok": 0, "inactive": 0, "empty": 0, "error": 0, "http": 0}
        good = []
        verify_fn = spec.get("verify_fn", verify)
        with cf.ThreadPoolExecutor(args.workers) as ex:
            for kind, payload in ex.map(lambda t: verify_fn(spec, t), candidates):
                counts[kind] += 1
                if kind == "ok":
                    good.append(payload)

        print(f"  verified live with roles : {counts['ok']}")
        print(f"  lapsed (inactive page)   : {counts['inactive']}")
        print(f"  reachable but no roles   : {counts['empty']}")
        print(f"  http error / unreachable : {counts['http']} / {counts['error']}")

        for tenant, name, rows in good:
            tid = slugify(f"{tenant}-{vendor}") if slugify(tenant) in existing_ids \
                else slugify(tenant)
            if tid in existing_ids:
                continue
            existing_ids.add(tid)
            new_targets.append({
                "id": tid,
                # The employer's own Organization JSON-LD, falling back to the slug only
                # when the board states no name. Never a name we invented.
                "name": (name or tenant)[:80],
                "scrape_method": spec["method"],
                "scrape_url": spec["board"].format(tenant=tenant),
                # Where a person applies, which is the board itself for the vendors whose
                # board is a page and a separate URL for the ones whose board is an API.
                "careers_url": spec.get("careers", spec["board"]).format(tenant=tenant),
                "tier": 3,
                "track": "general",
                "ats": vendor,
                "discovered_from": f"{vendor}_vendor_directory",
                "discovered_roles": rows,
            })

    print(f"\nwould add {len(new_targets)} targets")
    for t in new_targets[:20]:
        print(f"   {t['id']:34} {t['discovered_roles']:>4} roles  {t['name'][:38]}")

    if not args.apply:
        print("\n(dry run — pass --apply to write targets.json)")
    elif new_targets:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup = TARGETS_FILE.with_suffix(f".json.bak-tenants-{stamp}")
        shutil.copy2(TARGETS_FILE, backup)
        TARGETS_FILE.write_text(json.dumps(targets + new_targets, indent=2),
                                encoding="utf-8")
        print(f"\nbackup:  {backup}")
        print(f"written: {len(targets) + len(new_targets)} targets (+{len(new_targets)})")
    else:
        # A byte-identical rewrite is not worth a backup file, and a run that leaves one
        # behind looks from the outside like a run that changed something.
        print(f"\nnothing new — {len(targets)} targets left untouched")

    if blocked:
        print(f"\nFAILED: no directory read for {', '.join(blocked)}")
    return 1 if blocked else 0


if __name__ == "__main__":
    sys.exit(main())

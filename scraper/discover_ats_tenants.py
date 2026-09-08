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
"""
import argparse
import concurrent.futures as cf
import gzip
import io
import json
import os
import re
import shutil
import urllib.error
import urllib.request
from datetime import datetime, timezone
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
}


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


def harvest(vendor, spec):
    """Every tenant slug the vendor's own directory names."""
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


_ORG_RE = re.compile(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", re.S | re.I)


def org_name(html):
    """The employer's own stated name — never a slug, never our guess."""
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
    return ""


def verify(spec, tenant):
    """Fetch the board and decide whether it is worth configuring.

    Returns (tenant, name, n_roles) or None. The three rejection reasons are kept
    distinct in the counters the caller prints, because "the vendor lists a tenant that
    has lapsed" and "our probe was throttled" want opposite responses.
    """
    url = spec["board"].format(tenant=tenant)
    try:
        html = fetch(url, timeout=30, cap=1_200_000)
    except urllib.error.HTTPError as e:
        return ("http", e.code)
    except Exception:
        return ("error", None)
    if spec["inactive"].search(html):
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
    ap.add_argument("--vendor-gaps", action="store_true",
                    help="report ATS vendors with no integration (needs production DB)")
    args = ap.parse_args()

    if args.vendor_gaps:
        return vendor_gaps()

    targets = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
    existing_ids = {t["id"] for t in targets}
    blob = " ".join((t.get("scrape_url") or "") + " " + (t.get("careers_url") or "")
                    for t in targets).lower()

    new_targets = []
    for vendor, spec in VENDOR_DIRECTORIES.items():
        if args.vendor and vendor != args.vendor:
            continue
        print(f"\n=== {vendor} ===")
        tenants = harvest(vendor, spec)

        # A tenant already reachable through some configured target is not a candidate.
        already = {m.group(1).lower() for m in spec["tenant_re"].finditer(blob)}
        candidates = sorted(tenants - already)
        print(f"  configured already: {len(already)}   candidates: {len(candidates)}")
        if args.limit:
            candidates = candidates[:args.limit]
            print(f"  verifying first {len(candidates)} (--limit)")

        counts = {"ok": 0, "inactive": 0, "empty": 0, "error": 0, "http": 0}
        good = []
        with cf.ThreadPoolExecutor(args.workers) as ex:
            for kind, payload in ex.map(lambda t: verify(spec, t), candidates):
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
                "careers_url": spec["board"].format(tenant=tenant),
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
        return

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = TARGETS_FILE.with_suffix(f".json.bak-tenants-{stamp}")
    shutil.copy2(TARGETS_FILE, backup)
    TARGETS_FILE.write_text(json.dumps(targets + new_targets, indent=2), encoding="utf-8")
    print(f"\nbackup:  {backup}")
    print(f"written: {len(targets) + len(new_targets)} targets (+{len(new_targets)})")


if __name__ == "__main__":
    main()

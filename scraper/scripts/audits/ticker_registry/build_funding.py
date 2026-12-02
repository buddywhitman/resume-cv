"""Funding stage for unlisted employers, from a funding-data vendor export.

Writes scraper/data/startup_funding.json: {"as_of", "source", "companies": {name: {...}}}, keyed
by the employer name exactly as our board writes it (lower-cased), never by entities.normalize:
a generic name ("Zip", "Linear", "Writer") must not lend its funding to a namesake elsewhere.
entities.refresh() copies it into company_entities (funding_* columns), and intel serves it
as the F:<stage> key, the funding_stage level and the funding_stage movers group.

Input: one or more vendor rows files, each a TSV (permalink, name, website, funding_stage,
last_round, last_round_on, funding_total_usd, employees) collected through the Crunchbase
MCP connector, or a Crunchbase CSV export (its standard column names). PitchBook or
Dealroom exports drop in the same way once their columns are added to COLUMNS.

A vendor row is accepted only when BOTH hold:
  1. its website's registrable domain equals the own-site domain of exactly one target in
     targets.json (a vendor `domain includes` search also matches subdomains and paths:
     eternalco.substack.com is not Substack);
  2. its name normalises (entities.normalize) to that target's name. Domain alone is not
     enough either: our ada.com target is "Ada", the vendor row there is "Ada Health".
Everything else is printed as REVIEW and left out. Never merge by similarity.

    python build_funding.py rows.tsv [more.tsv|export.csv ...] [--source crunchbase]

Licence: Crunchbase confirmed 2026-12-02 that the licence covers display, API and datasets, so
funding_* ships in company_daily/entity_map (datasets.py) with the source named (funding_source).
Crunchbase plan: 100k data tokens/month, 15 rows/search, no paging. Cheapest fetch: one
`organization.companies` search per <=100 target domains (website_url domain_includes) with
funding_stage includes [seed, early_stage_venture, late_stage_venture, private_equity];
fields identifier, website_url, funding_stage, last_funding_type, last_funding_at, funding_total,
num_employees_enum (~70 tokens per returned row, ~0 for empty chunks). Split a chunk when it
returns 15.
"""
import csv
import datetime as dt
import json
import sys
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[3]))
import entities as E  # noqa: E402

ROOT = HERE.parents[3]
OUT = ROOT / "data" / "startup_funding.json"
# Vendor funding_stage codes -> the label we store and filter on.
STAGES = {"seed": "Seed", "early_stage_venture": "Early-stage venture",
          "late_stage_venture": "Late-stage venture", "private_equity": "Private equity",
          # Crunchbase CSV export spells them out
          "Seed": "Seed", "Early Stage Venture": "Early-stage venture",
          "Late Stage Venture": "Late-stage venture", "Private Equity": "Private equity"}
FIELDS = ["permalink", "name", "website", "funding_stage", "last_round", "last_round_on",
          "funding_total_usd", "employees"]
# Crunchbase CSV export header -> our field.
COLUMNS = {"Organization Name URL": "permalink", "Organization Name": "name", "Website": "website",
           "Funding Status": "funding_stage", "Last Funding Type": "last_round",
           "Last Funding Date": "last_round_on", "Total Funding Amount (in USD)": "funding_total_usd",
           "Number of Employees": "employees"}
_SLD = {"co", "com", "ac", "org", "net", "gov", "edu"}


def site(url: str) -> str:
    """Registrable domain of a URL, or '' when the URL has a path (a page, not a site)."""
    u = urlparse(url if "//" in url else "https://" + url)
    if u.path.strip("/"):
        return ""
    parts = (u.hostname or "").lower().removeprefix("www.").split(".")
    if len(parts) > 2 and parts[-2] in _SLD and len(parts[-1]) == 2:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:]) if len(parts) >= 2 else ""


def host_domain(url: str) -> str:
    h = (urlparse(url or "").hostname or "").lower()
    return site("https://" + h) if h else ""


def read_rows(path: Path) -> list:
    if path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as f:
            return [{COLUMNS[k]: (v or "").strip() for k, v in r.items() if k in COLUMNS}
                    for r in csv.DictReader(f)]
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(dict(zip(FIELDS, (c.strip() for c in line.split("\t")))))
    return rows


def target_sites(targets: list) -> dict:
    """{domain: target} for own-site domains used by exactly one target."""
    seen: dict = {}
    for t in targets:
        for u in {t.get("careers_url"), t.get("website"), t.get("company_url")}:
            d = host_domain(u) if u else ""
            if d:
                seen.setdefault(d, []).append(t)
    return {d: ts[0] for d, ts in seen.items() if len({x["id"] for x in ts}) == 1}


def match(rows: list, targets: list) -> tuple:
    sites = target_sites(targets)
    ok, review = {}, []
    for r in rows:
        d = site(r.get("website", ""))
        t = sites.get(d)
        stage = STAGES.get(r.get("funding_stage", ""))
        why = (not d and "website is a page, not a site") or (not t and "no unique target on that domain") \
            or (E.normalize(r.get("name", "")) != E.normalize(t.get("name", "")) and "name differs") \
            or (not stage and "not a private funding stage") \
            or (E.resolve(t.get("name", ""))["ticker"] and "listed issuer")
        if why:
            review.append((r.get("name"), r.get("website"), t.get("name") if t else None, why))
            continue
        total = r.get("funding_total_usd", "").replace(",", "")
        ok[t["name"].strip().lower()] = {
            "name": t["name"], "target_id": t["id"], "domain": d, "funding_stage": stage,
            "last_round": r.get("last_round") or None, "last_round_on": r.get("last_round_on") or None,
            "funding_total_usd": int(float(total)) if total else None,
            "vendor_id": r.get("permalink") or None}
    return ok, review


def main(argv: list) -> int:
    src = argv[argv.index("--source") + 1] if "--source" in argv else "crunchbase"
    files = [Path(a) for a in argv if not a.startswith("--") and a != src]
    rows = [r for f in files for r in read_rows(f)]
    targets = json.loads((ROOT / "targets.json").read_text(encoding="utf-8"))
    ok, review = match(rows, targets)
    prev = {}
    if OUT.exists():
        prev = json.loads(OUT.read_text(encoding="utf-8")).get("companies", {})
    prev.update(ok)                     # incremental: a later export refreshes or adds rows
    doc = {"as_of": dt.date.today().isoformat(), "source": src,
           "method": "vendor row kept only when its site domain is one target's own domain AND "
                     "its name normalises to that target's name (build_funding.py)",
           "licence": "Crunchbase licence confirmed 2026-12-02 for display, API and datasets; show the source",
           "companies": dict(sorted(prev.items()))}
    OUT.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"kept {len(ok)} of {len(rows)} rows ({len(prev)} in file); {len(review)} for review")
    for r in review:
        print("  REVIEW", *r, sep=" | ")
    return 0


def _selfcheck():
    assert site("https://www.Clerk.com/") == "clerk.com"
    assert site("https://eternalco.substack.com/") == "substack.com"
    assert site("https://www.canva.com/design/x") == ""
    assert site("https://moonshot.co.in") == "moonshot.co.in"
    T = [{"id": "ada", "name": "Ada", "careers_url": "https://www.ada.com/careers"},
         {"id": "clerk", "name": "Clerk", "careers_url": "https://clerk.com/careers"}]
    ok, rev = match([{"name": "Ada Health", "website": "https://ada.com/", "funding_stage": "seed"},
                     {"name": "Clerk", "website": "https://www.clerk.com", "funding_stage":
                      "late_stage_venture", "funding_total_usd": "134499976"}], T)
    assert list(ok) == ["clerk"] and rev[0][3] == "name differs", (ok, rev)


if __name__ == "__main__":
    if "--selfcheck" in sys.argv:
        _selfcheck(); print("ok"); sys.exit(0)
    sys.exit(main(sys.argv[1:]))

#!/usr/bin/env python3
"""guaq - command line access to the Guaq AI jobs index.

    export GUAQ_API_KEY=guaq_sk_...
    guaq jobs --city bengaluru --category engineering/software --limit 20
    guaq count --company "Jane Street" --role-type new_grad
    guaq export jobs.parquet --format parquet --domain finance
    guaq signals india
    guaq intel series --entity T:NVDA --days 90
    guaq intel movers --kind country --group market
    guaq intel lm_flow --param city=bengaluru --param forecast=8
    guaq datasets company_daily --download ./employed --since 2026-10-01
    guaq company "Optiver"

Stdlib only, one file, no install step beyond having guaq_client.py beside it. The people
who buy this run it on a research box with a locked-down Python; a dependency tree is a
reason for them not to bother.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from guaq_client import Guaq, GuaqError, run_oauth_flow, load_credentials

# The filters /v1/jobs accepts, as CLI flags. One list drives both the argument parser and
# the request, so a filter can never be advertised and then not sent.
FILTERS = [
    ("q", "text to match in the title or company"),
    ("company", "employer name (repeatable, comma-separated)"),
    ("domain", "industry domain, e.g. tech, finance, life_sciences"),
    ("category", "taxonomy path prefix, e.g. engineering/software/backend"),
    ("role-type", "internship, new_grad, junior, mid, senior, lead_exec"),
    ("employment-type", "full-time, internship, contract, apprenticeship, ..."),
    ("seniority", "seniority label from the ladder"),
    ("leadership", "ic or manager"),
    ("org-type", "startup, large, ..."),
    ("education", "required degree level"),
    ("location-scope", "us, india, uk, remote, ..."),
    ("city", "city name; matched as a substring, with synonyms"),
    ("work-mode", "remote, hybrid, on_site"),
    ("tech", "a skill the posting names, e.g. python or autocad (comma-separated)"),
    ("visa", "stated | likely | refused"),
    ("yoe-min", "minimum years of experience"),
    ("yoe-max", "maximum years of experience"),
    ("grad-year", "graduating cohort the role targets"),
    ("seen-after", "ISO date; last confirmed live on or after"),
    ("scraped-after", "ISO date; first ingested on or after"),
    ("target-id", "internal source id"),
]


def add_filters(p):
    for name, help_text in FILTERS:
        # `tech` is the name every version of the API knows; people look for --skills.
        p.add_argument(*(["--skills", "--tech"] if name == "tech" else ["--" + name]), dest=name.replace("-", "_"), help=help_text)
    p.add_argument("--campus", choices=["true", "false"], help="campus/early-careers board")
    p.add_argument("--active", choices=["true", "false"], default=None,
                   help="live postings only (default true)")


def filters_from(args) -> dict:
    out = {}
    for name, _ in FILTERS:
        v = getattr(args, name.replace("-", "_"), None)
        if v:
            out[name.replace("-", "_")] = v
    for extra in ("campus", "active"):
        v = getattr(args, extra, None)
        if v:
            out[extra] = v
    return out


def print_rows(rows, as_json: bool, fields=("id", "company", "title", "location",
                                            "role_type", "posted_at")):
    if as_json:
        json.dump(rows, sys.stdout, indent=2, default=str)
        print()
        return
    if not rows:
        print("no matching rows")
        return
    widths = {f: max(len(f), *(len(str(r.get(f, ""))[:44]) for r in rows)) for f in fields}
    print("  ".join(f.upper().ljust(widths[f]) for f in fields))
    print("  ".join("-" * widths[f] for f in fields))
    for r in rows:
        print("  ".join(str(r.get(f, ""))[:44].ljust(widths[f]) for f in fields))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="guaq", description=__doc__.split("\n")[0])
    ap.add_argument("--api-key", default=os.getenv("GUAQ_API_KEY", ""))
    ap.add_argument("--base", default=os.getenv("GUAQ_API_BASE", "https://jobs.guaqai.me"))
    ap.add_argument("--json", action="store_true", help="raw JSON instead of a table")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("jobs", help="search postings")
    add_filters(p)
    p.add_argument("--limit", type=int, default=25)
    p.add_argument("--all", action="store_true",
                   help="follow the cursor and return every matching row")

    p = sub.add_parser("count", help="how many rows match")
    add_filters(p)

    p = sub.add_parser("job", help="one posting by id")
    p.add_argument("id", type=int)

    p = sub.add_parser("companies", help="employers with live role counts")
    add_filters(p)
    p.add_argument("--limit", type=int, default=50)

    p = sub.add_parser("company", help="one employer's hiring profile")
    p.add_argument("name")

    p = sub.add_parser("export", help="bulk pull to a file")
    add_filters(p)
    p.add_argument("out", help="destination file")
    p.add_argument("--format", default="jsonl", choices=["jsonl", "csv", "parquet"])

    p = sub.add_parser("intel", help="hiring intelligence (organisation seats); no name lists endpoints")
    p.add_argument("name", nargs="?", default="")
    for flag in ("entity", "dim", "key", "kind", "group", "level", "country", "skills",
                 "category", "company", "name_", "topic"):
        p.add_argument("--" + flag.rstrip("_"), dest=flag)
    for flag in ("days", "limit", "min_base", "weeks", "min_roles"):
        p.add_argument("--" + flag.replace("_", "-"), dest=flag, type=int)
    p.add_argument("--param", action="append", default=[], metavar="KEY=VALUE",
                   help="any other query parameter, repeatable (lm_* persona filters: city, by, "
                        "companies, kw, ...; `guaq intel` lists what each endpoint takes)")

    p = sub.add_parser("datasets", help="bulk daily Parquet panels (Team/Enterprise orgs)")
    p.add_argument("name", nargs="?", default="")
    p.add_argument("--download", metavar="DIR", help="mirror the dataset's files under DIR")
    p.add_argument("--since", default="")
    p.add_argument("--until", default="")

    p = sub.add_parser("signals", help="market intelligence (organisation seats)")
    p.add_argument("name", nargs="?", default="overview")
    p.add_argument("--company")
    p.add_argument("--city")
    p.add_argument("--category")
    p.add_argument("--ticker")
    p.add_argument("--tickers")
    p.add_argument("--weeks", type=int)
    p.add_argument("--limit", type=int)

    sub.add_parser("meta", help="your plan, quota and the filter vocabularies")

    p_login = sub.add_parser("login", help="authenticate with Employed via browser OAuth")
    p_login.add_argument("--port", type=int, default=0, help="local callback port (default random)")

    p_auth = sub.add_parser("auth", help="manage authentication")
    p_auth.add_argument("action", choices=["login", "status", "logout"], nargs="?", default="login")
    p_auth.add_argument("--port", type=int, default=0)

    args = ap.parse_args(argv)

    if args.cmd in ("login", "auth"):
        action = getattr(args, "action", "login")
        if action == "login":
            base = args.base or os.getenv("GUAQ_API_BASE", "https://jobs.guaqai.me")
            ok = run_oauth_flow(base, port=getattr(args, "port", 0))
            return 0 if ok else 1
        elif action == "status":
            creds = load_credentials()
            tok = creds.get("access_token") or creds.get("api_key")
            if tok:
                masked = tok[:10] + "..." + tok[-4:] if len(tok) > 16 else "***"
                print(f"Authenticated (token: {masked})")
                return 0
            print("Not authenticated. Run 'employed login' to connect.")
            return 1
        elif action == "logout":
            from pathlib import Path
            p = Path.home() / ".employed" / "credentials.json"
            if p.exists():
                try:
                    p.unlink()
                except OSError:
                    pass
            print("Logged out. Local credentials removed.")
            return 0

    g = Guaq(args.api_key, args.base)
    if not g.api_key and args.cmd != "meta":
        print("No API key or OAuth session. Run 'employed login' or set GUAQ_API_KEY.\n"
              "Create one at https://jobs.guaqai.me/profile", file=sys.stderr)
        return 2
    try:
        if args.cmd == "jobs":
            f = filters_from(args)
            if args.all:
                rows = list(g.iter_jobs(page_size=100, **f))
            else:
                rows = g.jobs(limit=args.limit, **f)["data"]
            print_rows(rows, args.json)
            if not args.json:
                used, limit = g.last_quota
                print(f"\n{len(rows)} rows · quota {used}/{limit}", file=sys.stderr)

        elif args.cmd == "count":
            print(g.count(**filters_from(args)))

        elif args.cmd == "job":
            json.dump(g.job(args.id), sys.stdout, indent=2, default=str)
            print()

        elif args.cmd == "companies":
            rows = g.companies(limit=args.limit, **filters_from(args))
            print_rows(rows, args.json,
                       fields=("company", "open_roles", "geographies", "last_seen"))

        elif args.cmd == "company":
            json.dump(g.company(args.name), sys.stdout, indent=2, default=str)
            print()

        elif args.cmd == "export":
            def show(n):
                print(f"\r{n/1e6:.1f} MB", end="", file=sys.stderr)
            total = g.export(args.out, fmt=args.format, progress=show,
                             **filters_from(args))
            print(f"\rwrote {args.out} ({total/1e6:.1f} MB)", file=sys.stderr)

        elif args.cmd == "intel":
            skip = {"cmd", "name", "api_key", "base", "func", "param"}
            params = {k.rstrip("_"): v for k, v in vars(args).items()
                      if k not in skip and v not in (None, "")}
            for kv in args.param:
                k, eq, v = kv.partition("=")
                if not eq or not k:
                    ap.error(f"--param takes KEY=VALUE, got {kv!r}")
                params[k] = v
            json.dump(g.intel(args.name, **params), sys.stdout, indent=2, default=str)
            print()

        elif args.cmd == "datasets":
            if args.download:
                if not args.name:
                    raise SystemExit("--download needs a dataset name")
                out = g.download_dataset(args.name, args.download, args.since, args.until,
                                         progress=lambda p: print(p, file=sys.stderr))
            else:
                out = g.datasets(args.name)
            json.dump(out, sys.stdout, indent=2, default=str)
            print()

        elif args.cmd == "signals":
            params = {k: v for k, v in vars(args).items()
                      if k in ("company", "city", "category", "ticker", "tickers",
                               "weeks", "limit") and v}
            json.dump(g.signal(args.name, **params), sys.stdout, indent=2, default=str)
            print()

        elif args.cmd == "meta":
            json.dump(g.meta() if args.api_key else g.index(), sys.stdout, indent=2,
                      default=str)
            print()

    except GuaqError as e:
        print(f"error: {e}", file=sys.stderr)
        if e.payload.get("upgrade_required"):
            print("This needs a higher plan - see https://jobs.guaqai.me/profile "
                  "or contact hello@guaqai.me", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""One-pass TEXT append of already-verified targets (for hundreds of entries; apply_resolved re-verifies
and re-parses per entry). Skips ids and scrape_urls already present. Never loads-and-dumps the file.

    python scripts/coverage/append_targets.py entries.json            # dry run
    python scripts/coverage/append_targets.py entries.json --apply
"""
import json
import sys
from pathlib import Path

T = Path(__file__).resolve().parent.parent.parent / "targets.json"


def main() -> int:
    raw = T.read_bytes().decode("utf-8")
    nl = "\r\n" if "\r\n" in raw else "\n"
    cur = json.loads(raw)
    ids = {t["id"] for t in cur}
    urls = {(t.get("scrape_url") or "").lower() for t in cur}
    parts, seen = [], set()
    for e in json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")):
        e = {k: v for k, v in e.items() if k != "verified_roles"}
        if e["id"] in ids or e["scrape_url"].lower() in urls or e["scrape_url"].lower() in seen:
            continue
        seen.add(e["scrape_url"].lower())
        e.setdefault("tier", 3)
        e.setdefault("track", ["general"])
        b = json.dumps(e, indent=2, ensure_ascii=False)
        parts.append("\n".join("  " + l for l in b.split("\n")).replace("\n", nl))
    print(f"{len(parts)} new of {len(cur)} existing")
    if "--apply" in sys.argv and parts:
        k = raw.rstrip().rfind("]")
        out = raw[:k].rstrip() + "," + nl + ("," + nl).join(parts) + nl + "]" + nl
        json.loads(out)
        T.write_bytes(out.encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Grow coverage for an industry from a list of employers' careers pages, safely.

    python scripts/coverage/sector_expand.py prepare sector_candidates.json out_targets.json
        candidate target entries (careers page only, scrape_method playwright_html), minus
        employers already configured. Copy out_targets.json as targets.json into a sandbox copy
        of scraper/ and run `repair_targets.py --method playwright_html --render --apply` there:
        it finds the ATS each page really loads jobs from and verifies it returns live roles.
    python scripts/coverage/sector_expand.py merge sandbox_targets.json [targets.json]
        add the candidates the sandbox resolved to a real ATS board (never the unresolved
        careers pages) to the repo's targets.json, skipping any board already configured.
        Appends entries; never reformats the file (see memory: targets-json-edit-traps).

Nothing here guesses a board: a candidate that the render pass cannot verify is dropped.
"""
import json
import sys
from pathlib import Path

SCRAPER = Path(__file__).resolve().parents[2]


def _key(url: str) -> str:
    return (url or "").split("?")[0].rstrip("/").lower()


def prepare(cand_path: str, out_path: str) -> None:
    cands = json.loads(Path(cand_path).read_text(encoding="utf-8"))
    existing = json.loads((SCRAPER / "targets.json").read_text(encoding="utf-8"))
    ids = {t["id"] for t in existing}
    healthy_names = {t.get("name", "").strip().lower() for t in existing
                     if t.get("scrape_method") not in ("playwright_html",)}
    out = []
    for sector, rows in cands.items():
        if sector.startswith("_"):
            continue
        for tid, name, url, market in rows:
            if tid in ids or name.strip().lower() in healthy_names:
                continue
            out.append({"id": tid, "name": name, "tier": 2, "track": [sector], "ats": "custom",
                        "careers_url": url, "scrape_url": url, "scrape_method": "playwright_html",
                        "market": market, "discovered_from": "sector_expand"})
    Path(out_path).write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"{len(out)} candidates written to {out_path}")


def merge(sandbox_path: str, targets_path: str = "") -> None:
    targets_file = Path(targets_path) if targets_path else SCRAPER / "targets.json"
    text = targets_file.read_text(encoding="utf-8")
    existing = json.loads(text)
    have = {_key(t.get("scrape_url")) for t in existing} | {t["id"] for t in existing}
    resolved = [t for t in json.loads(Path(sandbox_path).read_text(encoding="utf-8"))
                if t.get("discovered_from") == "sector_expand" and t.get("scrape_method") != "playwright_html"]
    new = [t for t in resolved if _key(t.get("scrape_url")) not in have and t["id"] not in have]
    if not new:
        print(f"resolved {len(resolved)}; nothing new to add")
        return
    # Append without re-serialising the existing entries: splice before the closing bracket.
    body = text.rstrip()
    assert body.endswith("]")
    chunk = ",\n".join("  " + json.dumps(t, indent=2).replace("\n", "\n  ") for t in new)
    targets_file.write_text(body[:-1].rstrip() + ",\n" + chunk + "\n]\n", encoding="utf-8")
    json.loads(targets_file.read_text(encoding="utf-8"))  # still valid JSON
    print(f"resolved {len(resolved)}; added {len(new)}: " + ", ".join(t["name"] for t in new))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "prepare":
        prepare(sys.argv[2], sys.argv[3])
    elif cmd == "merge":
        merge(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "")
    else:
        sys.exit(__doc__)

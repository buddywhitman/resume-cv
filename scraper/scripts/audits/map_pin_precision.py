"""How precisely the job map places roles, per city: the before/after number for any office or park source.

For each of a country's biggest cities it reads the public map API (/api/map/pins, then /api/map/place)
and splits the city's roles four ways, by where their pin sits:

  office   one named building of the employer (the posting named it, or it is the only one in the city)
  spread   shared across several of the employer's buildings (no evidence which; each gets a share)
  area     a named district or tech park, not a building
  city     the city's centre point: no office or district known

  python scripts/audits/map_pin_precision.py --base https://jobs-beta.guaqai.me --country india --top 25

Read-only and light (one request per city). A source that works moves roles from "city" to "office" or
"area" without inflating "spread".
"""
import argparse
import json
import sys
import time
import urllib.parse
import urllib.request


def split(place: dict) -> dict:
    """{office, spread, area, city: role weight} for one /api/map/place payload. Pure."""
    out = {"office": 0.0, "spread": 0.0, "area": 0.0, "city": 0.0}
    for p in place.get("pins", []):
        if p.get("office"):
            if p.get("of", 1) > 1:
                out["spread"] += p.get("w", p["n"])
            else:
                out["office"] += p["n"]
        elif p.get("area"):
            out["area"] += p["n"]
        else:
            out["city"] += p["n"]
    return out


def _get(url: str, tries: int = 3):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "guaq-map-audit"}),
                                        timeout=120) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(5 * (i + 1))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="https://jobs-beta.guaqai.me")
    ap.add_argument("--country", default="india")
    ap.add_argument("--top", type=int, default=25)
    ap.add_argument("--json", help="also write the rows here")
    a = ap.parse_args(argv)
    cities = [c for c in _get(a.base + "/api/map/pins")["cities"] if c.get("cc") == a.country][:a.top]
    rows, tot = [], {"office": 0.0, "spread": 0.0, "area": 0.0, "city": 0.0}
    print(f"{'city':<22}{'roles':>8}{'office':>9}{'spread':>9}{'area':>9}{'city pt':>9}")
    for c in cities:
        place = _get(a.base + "/api/map/place?k=" + urllib.parse.quote(c["k"], safe=""))
        s = split(place)
        total = sum(s.values()) or 1
        rows.append({"city": c["name"], "k": c["k"], "roles": c["n"], **s})
        for k in tot:
            tot[k] += s[k]
        print(f"{c['name'][:21]:<22}{c['n']:>8}" + "".join(f"{100 * s[k] / total:>8.1f}%" for k in s))
    total = sum(tot.values()) or 1
    print(f"{'ALL':<22}{int(total):>8}" + "".join(f"{100 * tot[k] / total:>8.1f}%" for k in tot))
    if a.json:
        json.dump({"base": a.base, "country": a.country, "at": time.strftime("%Y-%m-%d %H:%M"), "rows": rows},
                  open(a.json, "w"), indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())

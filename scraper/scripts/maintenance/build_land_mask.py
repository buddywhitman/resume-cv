"""Build data/land_mask.json: the land the public maps (/map, its share images and the feed's
/api/map/land) draw as dotted background, at two resolutions.

    fine:   0.5-degree cells (720 x 360), for country and city frames
    coarse: 2-degree cells (180 x 90), for the world and continent frames

Each is a base64 bitmap, row 0 at 90N, column 0 at 180W, row-major, LSB first. Source: Natural
Earth 1:50m land (public domain), as TopoJSON in the world-atlas npm package. Run by hand; the
app reads only the JSON it writes:

    npm pack world-atlas@2.0.2 && tar xzf world-atlas-2.0.2.tgz
    python scripts/maintenance/build_land_mask.py package/land-50m.json

A fine cell is land when its centre is inside a land polygon, or when a coastline vertex lies in
it (so Singapore, Bahrain or Mauritius are not lost between cell centres). A coarse cell is land
when at least four of its sixteen fine cells are: coastlines stay where they are, not a cell
fatter in every direction.
"""
import base64
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.normpath(os.path.join(HERE, "..", "..", "data"))
FINE, COARSE = 0.5, 2
SOURCE = "Natural Earth 1:50m land (public domain, naturalearthdata.com) via world-atlas 2.0.2"


def rings(topo: dict) -> list:
    """Every ring of the topology's land object, as [(lng, lat), ...]."""
    sx, sy = topo["transform"]["scale"]
    tx, ty = topo["transform"]["translate"]
    arcs = []
    for arc in topo["arcs"]:
        x = y = 0
        pts = []
        for dx, dy in arc:
            x, y = x + dx, y + dy
            pts.append((x * sx + tx, y * sy + ty))
        arcs.append(pts)

    def ring(idx):
        out = []
        for i in idx:
            pts = arcs[i] if i >= 0 else arcs[~i][::-1]
            out.extend(pts[1:] if out else pts)
        return out

    land = topo["objects"]["land"]
    geoms = land.get("geometries", [land])
    out = []
    for g in geoms:
        polys = g["arcs"] if g["type"] == "MultiPolygon" else [g["arcs"]]
        for poly in polys:
            out.extend(ring(r) for r in poly)
    return out


def unwrap(r: list) -> list:
    """The ring with longitudes made continuous (no 180 -> -180 jumps). A ring that circles a
    pole (Antarctica) then ends 360 degrees from where it started; close it through that pole
    so it is a plain polygon on the plate carree."""
    out = [r[0]]
    for x, y in r[1:]:
        px = out[-1][0]
        x += 360 * round((px - x) / 360)
        out.append((x, y))
    net = out[-1][0] - out[0][0] + (r[0][0] - r[-1][0] - 360 * round((r[0][0] - r[-1][0]) / 360))
    if abs(net) > 180:
        pole = -90 if sum(y for _x, y in out) < 0 else 90
        out += [(out[-1][0], pole), (out[0][0], pole)]
    shift = -360 * ((min(x for x, _y in out) + 180) // 360)
    return [(x + shift, y) for x, y in out]


def rasterise(rs: list, deg: float) -> set:
    w, h = int(360 / deg), int(180 / deg)
    # Scanline at each row's centre latitude, even-odd per ring; rings combine by XOR, so
    # holes (lakes, the Caspian) come out as water without tracking which ring is which.
    land = set()
    for r in map(unwrap, rs):
        xs = {}
        for (x1, y1), (x2, y2) in zip(r, r[1:] + r[:1]):
            if y1 == y2:
                continue
            lo, hi = min(y1, y2), max(y1, y2)
            # rows whose centre latitude c satisfies lo <= c < hi
            for row in range(max(0, int((90 - hi) / deg - 0.5) - 1), min(h - 1, int((90 - lo) / deg - 0.5) + 1) + 1):
                c = 90 - (row + 0.5) * deg
                if lo <= c < hi:
                    xs.setdefault(row, []).append(x1 + (c - y1) * (x2 - x1) / (y2 - y1))
        mine = set()
        for row, cuts in xs.items():
            cuts.sort()
            for a, b in zip(cuts[::2], cuts[1::2]):
                # cells whose centre longitude is in [a, b), wrapped onto the map
                for col in range(int((a + 180) / deg - 0.5 + 0.999999), int((b + 180) / deg - 0.5 - 1e-9) + 1):
                    mine.add((col % w, row))
        land ^= mine
    for r in rs:
        for x, y in r:
            land.add((int((x + 180) / deg) % w, min(h - 1, int((90 - y) / deg))))
    return land


def pack(cells: set, w: int, h: int) -> str:
    bits = bytearray((w * h + 7) // 8)
    for x, y in cells:
        i = y * w + x
        bits[i >> 3] |= 1 << (i & 7)
    return base64.b64encode(bytes(bits)).decode("ascii")


def main(argv) -> int:
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 1
    with open(argv[1], encoding="utf-8") as f:
        rs = rings(json.load(f))
    fine = rasterise(rs, FINE)
    k = int(COARSE / FINE)
    votes = {}
    for x, y in fine:
        votes[(x // k, y // k)] = votes.get((x // k, y // k), 0) + 1
    coarse = {c for c, n in votes.items() if n >= 4}
    fw, fh, cw, ch = int(360 / FINE), int(180 / FINE), int(360 / COARSE), int(180 / COARSE)
    out = {"source": SOURCE,
           "note": "base64 bitmaps, row 0 at 90N, column 0 at 180W, row-major, LSB first. "
                   "Built by scripts/maintenance/build_land_mask.py.",
           "fine": {"deg": FINE, "w": fw, "h": fh, "land": pack(fine, fw, fh)},
           "coarse": {"deg": COARSE, "w": cw, "h": ch, "land": pack(coarse, cw, ch)}}
    path = os.path.join(DATA, "land_mask.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, separators=(",", ":"))
    print(f"{len(rs):,} rings; {len(fine):,} fine and {len(coarse):,} coarse land cells -> {path} "
          f"({os.path.getsize(path) / 1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

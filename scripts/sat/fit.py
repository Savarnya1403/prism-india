"""Find the smallest shift (km) that puts each site window fully inside one Sentinel-2 tile footprint."""
import json, math, subprocess, sys, os
sys.path.insert(0, os.path.dirname(__file__))
import engine
from sites import SITES
def tiles(lat, lon, km):
    b = engine.bbox(lat, lon, km)
    body = {"collections": ["sentinel-2-l2a"], "intersects": {"type": "Point", "coordinates": [lon, lat]}, "datetime": "2026-01-01T00:00:00Z/2026-03-31T23:59:59Z", "limit": 60}
    fs = json.loads(subprocess.run(["curl", "-sS", "-m", "60", "-X", "POST", engine.STAC, "-H", "Content-Type: application/json", "-d", json.dumps(body)], capture_output=True, text=True).stdout)["features"]
    return list({tuple(f["bbox"]) for f in fs})
def fits(tb, b): return tb[0] <= b[0] and tb[1] <= b[1] and tb[2] >= b[2] and tb[3] >= b[3]
for sid, th, name, lat, lon, km in [s for s in SITES if len(sys.argv) < 2 or s[0] in sys.argv[1:]]:
    tb = tiles(lat, lon, km)
    best = None
    for dy in range(-12, 13, 2):
        for dx in range(-12, 13, 2):
            la, lo = lat + dy / 110.574, lon + dx / (111.32 * math.cos(math.radians(lat)))
            if any(fits(t, engine.bbox(la, lo, km)) for t in tb):
                d = math.hypot(dx, dy)
                if best is None or d < best[0]: best = (d, round(la, 3), round(lo, 3))
    print(sid, "OK" if best and best[0] == 0 else best)

#!/usr/bin/env python3
"""Built-up change around semiconductor project estates from ESA Sentinel-2 L2A (Earth Search, AWS Open Data).

For each analysis window and each dry season (1 Jan - 30 Apr, 2019-2026) the least-cloudy scene covering the window is used.
roof_share   share of valid pixels with mean visible reflectance > 0.25 and NDVI < 0.15 (bright roofs, concrete, paved
             yards; threshold checked visually against Dholera imagery). An indicator of new structures, not a land-use map.
veg_share    share with NDVI > 0.3.
Windows are analysis boxes chosen around each estate; they are NOT claimed plot boundaries.
"""
import json, os, sys
import numpy as np
from PIL import Image
sys.path.insert(0, os.path.dirname(__file__))
from s2 import scenes, read
ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
OUT = os.path.join(ROOT, "site", "semis")
os.makedirs(OUT, exist_ok=True)
WINDOWS = [
    dict(id="dholera", name="Dholera SIR activation area (Gujarat)", lat=22.2284, lon=72.2019, km=8, units=["Tata Electronics – PSMC", "Crystal Matrix"]),
    dict(id="sanand", name="Sanand GIDC estates (Gujarat)", lat=22.9855, lon=72.2697, km=8, units=["Micron Technology", "CG Power – Renesas – Stars (CG Semi)", "Kaynes Semicon"]),
    dict(id="jagiroad", name="Jagiroad, Morigaon (Assam)", lat=26.124, lon=92.222, km=8, units=["Tata Semiconductor Assembly & Test (TSAT)"]),
    dict(id="jewar", name="Jewar / YEIDA near Noida International Airport (UP)", lat=28.195, lon=77.600, km=10, units=["HCL – Foxconn"]),
]


def band(f, name, bb):
    a = f["assets"][name]
    x = read(a["href"], bb)[0].astype("f4")
    nod = x == 0
    pr = f["properties"]
    # ESA baseline >= 04.00 adds +1000 DN; Earth Search's flag is not reliable for every item, so require the data to agree
    blue = read(f["assets"]["blue"]["href"], bb)[0]; bl = blue[blue > 0]
    flagged = float(pr.get("s2:processing_baseline", "0")) >= 4 and not pr.get("earthsearch:boa_offset_applied", False)
    off = -0.1 if (flagged and bl.size and np.percentile(bl, 0.5) >= 1000) else 0.0
    x = x * 1e-4 + off
    x[nod] = np.nan
    return x


def season(w, y):
    fs, bb = scenes(w["lat"], w["lon"], w["km"], f"{y}-01-01", f"{y}-04-30", max_cloud=5)
    got = []
    for f in fs[:4]:
        r, rgb = one(f, bb, y)
        if r:
            got.append((r, rgb))
    if not got:
        return None, None
    got.sort(key=lambda t: t[0]["roof_share"])
    r, rgb = got[len(got) // 2]
    r = dict(r, n_scenes=len(got), roof_share_range=[got[0][0]["roof_share"], got[-1][0]["roof_share"]])
    return r, rgb


def one(f, bb, y):
    if True:
        try:
            R, G, B, N = (band(f, b, bb) for b in ("red", "green", "blue", "nir"))
            scl = read(f["assets"]["scl"]["href"], bb)[0]
        except Exception as e:
            print("  skip", f["id"], e, flush=True); return None, None
        scl = np.kron(scl, np.ones((2, 2), scl.dtype))[: R.shape[0], : R.shape[1]]
        if scl.shape != R.shape:
            return None, None
        valid = np.isin(scl, [4, 5, 6, 7]) & ~np.isnan(R)
        ndvi = (N - R) / np.maximum(N + R, 1e-4)
        vis = (R + G + B) / 3
        roof = (vis > 0.25) & (ndvi < 0.15) & valid
        n = valid.sum()
        if n < 0.8 * valid.size:
            return None, None
        px_km2 = 1e-4  # 10 m pixel = 100 m2
        rgb = np.clip(np.dstack([R, G, B]) / 0.3 * 255, 0, 255)
        rgb = np.nan_to_num(rgb).astype("uint8")
        return dict(year=y, scene=f["id"], date=f["properties"]["datetime"][:10], cloud=round(f["properties"]["eo:cloud_cover"], 2),
                    roof_share=round(float(roof.sum() / n * 100), 3), roof_km2=round(float(roof.sum() * px_km2), 3),
                    veg_share=round(float(((ndvi > 0.3) & valid).sum() / n * 100), 2), valid_share=round(float(n / valid.size * 100), 1)), rgb
    return None, None


def main():
    only = sys.argv[1:]
    if only == ["merge"]:
        res = [json.load(open(os.path.join(ROOT, "data", f"semis_site_{w['id']}.json"))) for w in WINDOWS if os.path.exists(os.path.join(ROOT, "data", f"semis_site_{w['id']}.json"))]
        json.dump(dict(method=__doc__, windows=res), open(os.path.join(ROOT, "data", "semis_sites.json"), "w"), indent=1)
        print("merged", len(res)); return
    res = []
    for w in [w for w in WINDOWS if not only or w["id"] in only]:
        series = []
        for y in range(2019, 2027):
            r, rgb = season(w, y)
            if r:
                series.append(r)
                if y in (2019, 2026):
                    im = Image.fromarray(rgb); im.thumbnail((640, 640)); im.save(os.path.join(OUT, f"{w['id']}_{y}.jpg"), quality=82)
            print(w["id"], y, r, flush=True)
        json.dump(dict(w, series=series), open(os.path.join(ROOT, "data", f"semis_site_{w['id']}.json"), "w"), indent=1)


if __name__ == "__main__":
    main()

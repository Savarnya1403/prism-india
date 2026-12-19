#!/usr/bin/env python3
"""Where is India building? 1-km growth grid for metro regions from Sentinel-2 (ESA Copernicus, Earth Search, keyless).

For each metro window (36 x 36 km, 30 m pixels) and each period (Jan-Apr 2019, Jan-Apr of the current year), up to four
clear scenes are measured; a pixel is 'built' if it is roof-like (mean visible > 0.25, NDVI < 0.15) in at least half
of its clear scenes. New built = built now and not built in 2019. Results per ~0.9 km cell go to
warehouse/sat_urban_cells/<metro>.parquet; an overlay image (new construction in red) to site/sat/urban_<metro>.jpg.
Bright roofs, concrete and paved yards register; dark roofs and dense older cores under-register, so this finds
NEW large-footprint development (industrial parks, logistics, townships, airports), not total built-up area.
"""
import datetime as dt, json, os, sys
import numpy as np, pyarrow as pa, pyarrow.parquet as pq
from concurrent.futures import ThreadPoolExecutor
from PIL import Image
sys.path.insert(0, os.path.dirname(__file__))
import engine
ROOT = engine.ROOT
METROS = [("mumbai", "Mumbai Metropolitan Region", 19.10, 73.00), ("delhi_ncr", "Delhi NCR (Delhi-Noida-Gurugram east)", 28.50, 77.232),
          ("bengaluru", "Bengaluru", 12.97, 77.62), ("hyderabad", "Hyderabad", 17.42, 78.40), ("pune", "Pune", 18.56, 73.85),
          ("chennai", "Chennai (south and OMR corridor)", 12.92, 80.242), ("ahmedabad", "Ahmedabad-Gandhinagar", 23.10, 72.58), ("kolkata", "Kolkata", 22.672, 88.40)]
KM, N, CELLS = 36, 1200, 40


def period(b, y):
    fs = engine.search(b, f"{y}-01-01", f"{y}-04-30")[:6]
    built, valid, rgb, used = None, None, None, []
    for f in fs:
        try:
            B = engine.bands(f, b, N)
        except Exception:
            continue
        R, G, Bl, Nn = B["red"], B["green"], B["blue"], B["nir"]
        ok = np.isin(B["scl"], [4, 5, 6, 7]) & ~np.isnan(R)
        if ok.mean() < 0.7:
            continue
        ndvi = (Nn - R) / np.maximum(Nn + R, 1e-4); vis = (R + G + Bl) / 3
        roof = (vis > 0.25) & (ndvi < 0.15) & ok
        built = roof.astype("i2") if built is None else built + roof
        valid = ok.astype("i2") if valid is None else valid + ok
        if rgb is None:
            rgb = np.nan_to_num(np.clip(np.dstack([R, G, Bl]) / 0.3 * 255, 0, 255)).astype("uint8")
        used.append(f["id"])
        if len(used) == 4:
            break
    if built is None:
        return None
    return dict(built=(built * 2 >= valid) & (valid > 0), valid=valid > 0, rgb=rgb, scenes=used)


def metro(m):
    mid, name, lat, lon = m
    b = engine.bbox(lat, lon, KM)
    y1 = dt.date.today().year if dt.date.today().month >= 5 else dt.date.today().year
    a, z = period(b, 2019), period(b, y1)
    if not a or not z:
        print(mid, "no composite", flush=True); return None
    both = a["valid"] & z["valid"]
    new = z["built"] & ~a["built"] & both
    px_ha = (KM * 1000 / N) ** 2 / 1e4
    cs = N // CELLS
    rows = []
    for i in range(CELLS):
        for j in range(CELLS):
            sl = (slice(i * cs, (i + 1) * cs), slice(j * cs, (j + 1) * cs))
            rows.append(dict(metro=mid, cell_lat=round(b[3] - (i + 0.5) * (b[3] - b[1]) / CELLS, 4), cell_lon=round(b[0] + (j + 0.5) * (b[2] - b[0]) / CELLS, 4),
                             built_2019_ha=round(float((a["built"][sl] & both[sl]).sum() * px_ha), 2), built_now_ha=round(float((z["built"][sl] & both[sl]).sum() * px_ha), 2),
                             new_ha=round(float(new[sl].sum() * px_ha), 2), valid_share=round(float(both[sl].mean()), 3)))
    os.makedirs(os.path.join(ROOT, "warehouse", "sat_urban_cells"), exist_ok=True)
    pq.write_table(pa.table({k: [r[k] for r in rows] for k in rows[0]}), os.path.join(ROOT, "warehouse", "sat_urban_cells", f"{mid}.parquet"), compression="zstd")
    img = (z["rgb"].astype("f4") * 0.55).astype("uint8")
    img[new] = [224, 0, 42]
    im = Image.fromarray(img); im.thumbnail((720, 720)); im.save(os.path.join(ROOT, "site", "sat", f"urban_{mid}.jpg"), quality=82)
    top = sorted(rows, key=lambda r: -r["new_ha"])[:15]
    out = dict(id=mid, name=name, lat=lat, lon=lon, km=KM, year_now=y1, scenes_2019=a["scenes"], scenes_now=z["scenes"],
               built_2019_ha=round(sum(r["built_2019_ha"] for r in rows)), built_now_ha=round(sum(r["built_now_ha"] for r in rows)),
               new_ha=round(sum(r["new_ha"] for r in rows)), top_cells=top)
    print(mid, out["built_2019_ha"], out["built_now_ha"], out["new_ha"], flush=True)
    return out


def main():
    todo = [m for m in METROS if len(sys.argv) < 2 or m[0] in sys.argv[1:]]
    with ThreadPoolExecutor(4) as ex:
        res = [r for r in ex.map(metro, todo) if r]
    p = os.path.join(ROOT, "data", "sat_urban.json")
    old = {r["id"]: r for r in json.load(open(p))["metros"]} if os.path.exists(p) else {}
    old.update({r["id"]: r for r in res})
    json.dump(dict(method=__doc__, metros=list(old.values())), open(p, "w"), indent=1)


if __name__ == "__main__":
    main()

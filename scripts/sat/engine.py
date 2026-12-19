#!/usr/bin/env python3
"""Incremental Sentinel-2 site monitor.

Source: ESA Copernicus Sentinel-2 L2A, Earth Search STAC (https://earth-search.aws.element84.com/v1), AWS Open Data. Keyless.
For each site and month (quarterly 2019-21, monthly from 2022) it picks the clearest scene covering the window (scene
classification layer SCL), reads blue/green/red/NIR/SWIR/SCL at <=800 px across (10 m for small windows, ~38 m for 30 km), and stores one row per observation:
  water_km2  NDWI (green-NIR)/(green+NIR) > 0.0 on clear pixels           (McFeeters 1996)
  roof_km2   mean visible reflectance > 0.25 and NDVI < 0.15               (bright roofs, concrete)
  dark_km2   mean visible < 0.08, NDVI < 0.15, NDWI < 0                    (coal, fresh pits, dumps)
  panel_km2  NIR < 0.17, SWIR1/NIR > 1.7, NDVI < 0.3, NDWI < 0, blue/red > 0.65  (PV panels; calibrated on Pavagada;
             undercounts panels over bright desert sand, so it is a lower bound at Khavda)
  bare_km2   NDVI < 0.15 and NDWI < 0                                      (non-vegetated land)
  ndvi_mean  mean NDVI over clear non-water pixels; veg_share NDVI > 0.4
Areas are scaled to the full window when some pixels are cloudy (valid_share reported); rows with valid_share < 0.6 are kept but flagged.
Output: warehouse/sat_obs/<site>.parquet (DuckDB-queryable), site/sat/<site>_first.jpg and _last.jpg.
Usage: engine.py [site ...] [--workers N] [--thumbs-only]
"""
import datetime as dt, json, math, os, subprocess, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
sys.path.insert(0, os.path.dirname(__file__))
from sites import SITES, THEMES
ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
WH = os.path.join(ROOT, "warehouse", "sat_obs")
IMG = os.path.join(ROOT, "site", "sat")
STAC = "https://earth-search.aws.element84.com/v1/search"
os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
os.environ.setdefault("AWS_NO_SIGN_REQUEST", "YES")
os.environ.setdefault("GDAL_HTTP_MAX_RETRY", "3")
COLS = ["site", "theme", "month", "date", "scene", "cloud", "valid_share", "px_m", "water_km2", "roof_km2", "dark_km2", "panel_km2", "bare_km2", "ndvi_mean", "veg_share"]


def bbox(lat, lon, km):
    dlat = km / 2 / 110.574; dlon = km / 2 / (111.320 * math.cos(math.radians(lat)))
    return [lon - dlon, lat - dlat, lon + dlon, lat + dlat]


def search(b, start, end):
    body = {"collections": ["sentinel-2-l2a"], "bbox": b, "datetime": f"{start}T00:00:00Z/{end}T23:59:59Z", "limit": 100,
            "query": {"eo:cloud_cover": {"lt": 40}}}
    fs = None
    for i in range(6):
        r = subprocess.run(["curl", "-sS", "-m", "90", "-X", "POST", STAC, "-H", "Content-Type: application/json", "-d", json.dumps(body)], capture_output=True, text=True)
        try:
            j = json.loads(r.stdout)
            if "features" in j:
                fs = j["features"]; break
        except Exception:
            pass
        import time; time.sleep(5 * (i + 1))
    if fs is None:
        raise RuntimeError("STAC search failed")
    full = [f for f in fs if f["bbox"][0] <= b[0] and f["bbox"][1] <= b[1] and f["bbox"][2] >= b[2] and f["bbox"][3] >= b[3]]
    return sorted(full, key=lambda f: f["properties"].get("eo:cloud_cover", 100))


def bands(f, b, n):
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.warp import transform_bounds
    from rasterio.windows import from_bounds
    pr = f["properties"]
    raw = {}
    for k in ("blue", "green", "red", "nir", "swir16", "scl"):
        with rasterio.open(f["assets"][k]["href"]) as src:
            w = from_bounds(*transform_bounds("EPSG:4326", src.crs, *b), transform=src.transform)
            raw[k] = src.read(1, window=w, out_shape=(n, n), boundless=True, fill_value=0, resampling=Resampling.nearest if k == "scl" else Resampling.average)
    # ESA baseline >= 04.00 adds +1000 DN. Earth Search's flag is not reliable for every item, so the offset is removed only
    # when the metadata says it is present AND the data agree (with the offset, no pixel can be below 1000 DN).
    bl = raw["blue"][raw["blue"] > 0]
    flagged = float(pr.get("s2:processing_baseline", "0")) >= 4 and not pr.get("earthsearch:boa_offset_applied", False)
    off = -0.1 if (flagged and bl.size and np.percentile(bl, 0.5) >= 1000) else 0.0
    return {k: (a if k == "scl" else np.where(a == 0, np.nan, a.astype("f4") * 1e-4 + off)) for k, a in raw.items()}


def measure(site, f, b, km, n):
    B = bands(f, b, n)
    R, G, Bl, N, S = B["red"], B["green"], B["blue"], B["nir"], B["swir16"]
    valid = np.isin(B["scl"], [4, 5, 6, 7, 11]) & ~np.isnan(R) & ~np.isnan(N)
    ndvi = (N - R) / np.maximum(N + R, 1e-4); ndwi = (G - N) / np.maximum(G + N, 1e-4); vis = (R + G + Bl) / 3
    nv = valid.sum()
    if nv == 0:
        return None, None
    px_km2 = (km / n) ** 2
    scale = valid.size / nv  # extrapolate clear-pixel areas to the window
    a = lambda m: round(float((m & valid).sum() * px_km2 * scale), 4)
    land = valid & (ndwi < 0)
    row = dict(water_km2=a(ndwi > 0), roof_km2=a((vis > 0.25) & (ndvi < 0.15)), dark_km2=a((vis < 0.08) & (ndvi < 0.15) & (ndwi < 0)),
               panel_km2=a((N < 0.17) & (S / np.maximum(N, 1e-4) > 1.7) & (ndvi < 0.3) & (ndwi < 0) & (Bl / np.maximum(R, 1e-4) > 0.65)),
               bare_km2=a((ndvi < 0.15) & (ndwi < 0)), ndvi_mean=round(float(np.nanmean(ndvi[land])), 4) if land.any() else None,
               veg_share=round(float((ndvi[land] > 0.4).mean()), 4) if land.any() else None, valid_share=round(float(nv / valid.size), 3))
    rgb = np.nan_to_num(np.clip(np.dstack([R, G, Bl]) / 0.3 * 255, 0, 255)).astype("uint8")
    return row, rgb


def months():
    today = dt.date.today()
    out = [(y, m) for y in (2019, 2020, 2021) for m in (1, 4, 7, 10)]
    y, m = 2022, 1
    while (y, m) <= (today.year, today.month):
        out.append((y, m)); m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def run_site(s):
    import pyarrow as pa, pyarrow.parquet as pq
    from PIL import Image
    sid, theme, name, lat, lon, km = s
    p = os.path.join(WH, f"{sid}.parquet")
    old = pq.read_table(p).to_pylist() if os.path.exists(p) else []
    done = {r["month"] for r in old if r["valid_share"] is not None and r["valid_share"] >= 0.6}
    tried = {r["month"] for r in old}
    cur = f"{dt.date.today():%Y-%m}"
    b = bbox(lat, lon, km); n = min(800, int(km * 100))
    rows = [r for r in old if r["month"] != cur]  # always re-try the current month
    first_rgb = last_rgb = None
    for y, m in months():
        mk = f"{y}-{m:02d}"
        if mk in done or (mk in tried and mk != cur):
            continue
        end = (dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(1))
        best = None
        try:
            cands = search(b, f"{y}-{m:02d}-01", end.isoformat())[:2]
        except RuntimeError:
            print(sid, mk, "search failed; will retry next run", flush=True); continue
        for f in cands:
            try:
                r, rgb = measure(sid, f, b, km, n)
            except Exception as e:
                print(sid, mk, "read error", str(e)[:80], flush=True); continue
            if r and (best is None or r["valid_share"] > best[0]["valid_share"]):
                best = (r, rgb, f)
            if best and best[0]["valid_share"] >= 0.9:
                break
        if not best:
            continue
        r, rgb, f = best
        rows = [x for x in rows if x["month"] != mk]
        rows.append(dict(site=sid, theme=theme, month=mk, date=f["properties"]["datetime"][:10], scene=f["id"], cloud=round(f["properties"].get("eo:cloud_cover", 0), 2), px_m=round(km * 1000 / n, 1), **r))
        print(sid, mk, f["id"], r, flush=True)
        if r["valid_share"] >= 0.95:
            if first_rgb is None and not os.path.exists(os.path.join(IMG, f"{sid}_first.jpg")):
                first_rgb = (rgb, f["properties"]["datetime"][:10])
            last_rgb = (rgb, f["properties"]["datetime"][:10])
        rows.sort(key=lambda x: x["month"])
        pq.write_table(pa.table({c: [x.get(c) for x in rows] for c in COLS}), p, compression="zstd")
    for tag, v in (("first", first_rgb), ("last", last_rgb)):
        if v:
            im = Image.fromarray(v[0]); im.thumbnail((560, 560)); im.save(os.path.join(IMG, f"{sid}_{tag}.jpg"), quality=80)
            json.dump({"date": v[1]}, open(os.path.join(IMG, f"{sid}_{tag}.json"), "w"))
    return sid, len(rows)


def main():
    os.makedirs(WH, exist_ok=True); os.makedirs(IMG, exist_ok=True)
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    workers = int(next((a.split("=")[1] for a in sys.argv if a.startswith("--workers=")), "8"))
    todo = [s for s in SITES if not args or s[0] in args]
    with ProcessPoolExecutor(workers) as ex:
        for sid, n in ex.map(run_site, todo):
            print("DONE", sid, n, flush=True)


if __name__ == "__main__":
    main()

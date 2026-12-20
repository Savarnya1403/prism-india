#!/usr/bin/env python3
"""Plant-level heat signatures from Landsat 8/9 Collection 2 Level-2 surface temperature (USGS), via Microsoft
Planetary Computer (anonymous signed URLs). Every clear scene since 2019 over each plant window.

Per scene: cloud/shadow pixels removed with QA_PIXEL; surface temperature in °C (ST_B10 x 0.00341802 + 149 - 273.15).
  hot_km2   area hotter than the window's clear-pixel median + 15 °C (blast furnaces, coke ovens, boilers, stacks)
  p99_c     99th-percentile temperature;  bg_c  window median (background)
A falling hot area at constant background is consistent with lower operating activity; daytime only, 16-day revisit
per satellite, so read the trend, not one scene. Windows checked visually against Sentinel-2 imagery.
-> warehouse/landsat_thermal/all.parquet
"""
import datetime as dt, json, os, subprocess, sys, urllib.parse
from concurrent.futures import ThreadPoolExecutor
import numpy as np, pyarrow as pa, pyarrow.parquet as pq, rasterio
from rasterio.warp import transform_bounds
from rasterio.windows import from_bounds
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "sat"))
import engine
ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
STAC = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
PLANTS = [  # id, name, kind, NSE symbol of the operator, lat, lon, window km
    ("tata_jamshedpur", "Tata Steel Jamshedpur", "steel", "TATASTEEL", 22.79, 86.20, 6), ("tata_kalinganagar", "Tata Steel Kalinganagar", "steel", "TATASTEEL", 20.96, 86.02, 8),
    ("jsw_vijayanagar", "JSW Steel Vijayanagar", "steel", "JSWSTEEL", 15.18, 76.66, 8), ("jsw_dolvi", "JSW Steel Dolvi", "steel", "JSWSTEEL", 18.69, 73.03, 6),
    ("sail_bhilai", "SAIL Bhilai Steel Plant", "steel", "SAIL", 21.19, 81.39, 7), ("sail_bokaro", "SAIL Bokaro Steel Plant", "steel", "SAIL", 23.66, 86.11, 7),
    ("sail_rourkela", "SAIL Rourkela Steel Plant", "steel", "SAIL", 22.21, 84.86, 7), ("amns_hazira", "AM/NS India Hazira (unlisted JV)", "steel", "", 21.10, 72.65, 7),
    ("ntpc_vindhyachal", "NTPC Vindhyachal", "power", "NTPC", 24.10, 82.67, 7), ("adani_mundra_tpp", "Adani Power Mundra", "power", "ADANIPOWER", 22.82, 69.55, 7),
    ("sasan_umpp", "Sasan UMPP (Reliance Power)", "power", "RPOWER", 23.98, 82.61, 7)]


def curlj(args):
    for _ in range(4):
        r = subprocess.run(["curl", "-sS", "-m", "90"] + args, capture_output=True, text=True)
        try:
            return json.loads(r.stdout)
        except Exception:
            import time; time.sleep(3)
    return {}


def sign(h):
    return curlj(["https://planetarycomputer.microsoft.com/api/sas/v1/sign?href=" + urllib.parse.quote(h, safe="")]).get("href")


def items(b):
    out, body = [], {"collections": ["landsat-c2-l2"], "bbox": b, "datetime": "2019-01-01T00:00:00Z/" + dt.date.today().isoformat() + "T23:59:59Z", "limit": 250,
                     "query": {"eo:cloud_cover": {"lt": 60}, "platform": {"in": ["landsat-8", "landsat-9"]}}}
    while True:
        d = curlj(["-X", "POST", STAC, "-H", "Content-Type: application/json", "-d", json.dumps(body)])
        out += d.get("features", [])
        nxt = [l for l in d.get("links", []) if l.get("rel") == "next"]
        if not nxt:
            return out
        body = nxt[0]["body"]


def read(href, b):
    with rasterio.open(href) as s:
        w = from_bounds(*transform_bounds("EPSG:4326", s.crs, *b), transform=s.transform)
        return s.read(1, window=w, boundless=True, fill_value=0)


def scene(args):
    pid, f, b, km = args
    try:
        st = read(sign(f["assets"]["lwir11"]["href"]), b).astype("f4")
        qa = read(sign(f["assets"]["qa_pixel"]["href"]), b)
    except Exception as e:
        return None
    clear = (st > 0) & ((qa & 0b11110) == 0)   # bits 1-4: dilated cloud, cirrus, cloud, shadow
    if clear.mean() < 0.7:
        return None
    t = st * 0.00341802 + 149.0 - 273.15
    v = t[clear]
    bg = float(np.median(v))
    px_km2 = (km * 1000) ** 2 / st.size / 1e6
    return dict(plant=pid, date=f["properties"]["datetime"][:10], scene=f["id"], platform=f["properties"].get("platform"), clear_share=round(float(clear.mean()), 3),
                bg_c=round(bg, 2), p99_c=round(float(np.percentile(v, 99)), 2), max_c=round(float(v.max()), 2),
                hot_km2=round(float(((t > bg + 15) & clear).sum() * px_km2), 4), hot_km2_10=round(float(((t > bg + 10) & clear).sum() * px_km2), 4))


def main():
    rows = []
    for pid, name, kind, sym, lat, lon, km in PLANTS:
        b = engine.bbox(lat, lon, km)
        its = [f for f in items(b) if f["bbox"][0] <= b[0] and f["bbox"][1] <= b[1] and f["bbox"][2] >= b[2] and f["bbox"][3] >= b[3]]
        with ThreadPoolExecutor(8) as ex:
            res = [r for r in ex.map(scene, [(pid, f, b, km) for f in its]) if r]
        for r in res:
            r.update(name=name, kind=kind, symbol=sym)
        rows += res
        print(pid, "scenes", len(its), "clear", len(res), flush=True)
    os.makedirs(os.path.join(ROOT, "warehouse", "landsat_thermal"), exist_ok=True)
    cols = ["plant", "name", "kind", "symbol", "date", "scene", "platform", "clear_share", "bg_c", "p99_c", "max_c", "hot_km2", "hot_km2_10"]
    pq.write_table(pa.table({c: [r[c] for r in rows] for c in cols}), os.path.join(ROOT, "warehouse", "landsat_thermal", "all.parquet"), compression="zstd")
    print("landsat rows", len(rows))


if __name__ == "__main__":
    main()

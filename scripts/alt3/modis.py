#!/usr/bin/env python3
"""All-India satellite grids from NASA MODIS (Terra), via Microsoft Planetary Computer (anonymous signed URLs, no key).

  ndvi  MOD13A1 v061, 16-day vegetation index, 500 m  -> warehouse/modis_ndvi_grid/<year>.parquet  (date, lat, lon, ndvi)
  lst   MOD11A2 v061, 8-day daytime land-surface temperature, 1 km -> warehouse/modis_lst_grid/<year>.parquet (date, lat, lon, lst_c)
Sampled at the 4,964 cells of IMD's 0.25-degree India land grid (the same grid as the rainfall data): each value is the
mean of valid pixels in a ~6 km box around the cell centre, read from the COG overview (2 km). Fill values are dropped.
State means (Natural Earth admin-1, grouping only) go to modis_ndvi_state / modis_lst_state.
Usage: modis.py ndvi|lst [start_year]
"""
import datetime as dt, json, os, subprocess, sys, urllib.parse
from concurrent.futures import ThreadPoolExecutor
import numpy as np, duckdb, pyarrow as pa, pyarrow.parquet as pq
import rasterio
from rasterio.warp import transform as wtransform
ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
WH = os.path.join(ROOT, "warehouse")
STAC = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
TILES = {"h23v05", "h23v06", "h24v05", "h24v06", "h24v07", "h25v05", "h25v06", "h25v07", "h25v08", "h26v05", "h26v06", "h26v07", "h26v08", "h27v06", "h27v07", "h27v08"}
PROD = {"ndvi": dict(col="modis-13A1-061", prefix="MOD13A1", asset="500m_16_days_NDVI", dec=4, fill=-3000, scale=1e-4, off=0.0, name="ndvi"),
        "lst": dict(col="modis-11A2-061", prefix="MOD11A2", asset="LST_Day_1km", dec=2, fill=0, scale=0.02, off=-273.15, name="lst_c")}
os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")


def curlj(args):
    for _ in range(4):
        r = subprocess.run(["curl", "-sS", "-m", "90"] + args, capture_output=True, text=True)
        try:
            return json.loads(r.stdout)
        except Exception:
            import time; time.sleep(3)
    return {}


def search(col, start, end):
    out, body = [], {"collections": [col], "bbox": [68, 6, 98, 37.5], "datetime": f"{start}T00:00:00Z/{end}T23:59:59Z", "limit": 250}
    while True:
        d = curlj(["-X", "POST", STAC, "-H", "Content-Type: application/json", "-d", json.dumps(body)])
        out += d.get("features", [])
        nxt = [l for l in d.get("links", []) if l.get("rel") == "next"]
        if not nxt:
            return out
        body = nxt[0]["body"]


def grid():
    f = sorted(os.listdir(os.path.join(WH, "imd_rain_grid")))[-1]
    pts = duckdb.sql(f"select distinct lat, lon from read_parquet('{WH}/imd_rain_grid/{f}') where rain_mm is not null").fetchall()
    return np.array([p[0] for p in pts]), np.array([p[1] for p in pts])


def sample(item, P, lats, lons):
    href = item["assets"][P["asset"]]["href"]
    signed = curlj(["https://planetarycomputer.microsoft.com/api/sas/v1/sign?href=" + urllib.parse.quote(href, safe="")]).get("href")
    if not signed:
        return []
    try:
        with rasterio.open(signed) as s:
            a = s.read(1, out_shape=(s.height // P["dec"], s.width // P["dec"])).astype("f4")
            xs, ys = wtransform("EPSG:4326", s.crs, list(lons), list(lats))
            T = s.transform * s.transform.scale(s.width / a.shape[1], s.height / a.shape[0])
    except Exception as e:
        print("read fail", item["id"], str(e)[:80], flush=True); return []
    a[a == P["fill"]] = np.nan
    if P["name"] == "ndvi":
        a[(a < -2000) | (a > 10000)] = np.nan
    inv = ~T
    out = []
    for la, lo, x, y in zip(lats, lons, xs, ys):
        c, r = inv * (x, y)
        r, c = int(r), int(c)
        if 1 <= r < a.shape[0] - 1 and 1 <= c < a.shape[1] - 1:
            v = np.nanmean(a[r - 1:r + 2, c - 1:c + 2]) if np.isfinite(a[r - 1:r + 2, c - 1:c + 2]).any() else np.nan
            if np.isfinite(v):
                out.append((round(float(la), 3), round(float(lo), 3), round(float(v * P["scale"] + P["off"]), 4)))
    return out


def run(kind, y0=2019):
    P = PROD[kind]
    lats, lons = grid()
    table = f"modis_{kind}_grid"
    os.makedirs(os.path.join(WH, table), exist_ok=True)
    for y in range(y0, dt.date.today().year + 1):
        p = os.path.join(WH, table, f"{y}.parquet")
        if os.path.exists(p) and y < dt.date.today().year:
            print(kind, y, "exists", flush=True); continue
        items = [f for f in search(P["col"], f"{y}-01-01", f"{y}-12-31") if f["id"].startswith(P["prefix"] + ".") and f["id"].split(".")[2] in TILES]
        # one item per (date, tile): keep the latest processing
        best = {}
        for f in items:
            k = (f["properties"]["start_datetime"][:10], f["id"].split(".")[2])
            if k not in best or f["id"] > best[k]["id"]:
                best[k] = f
        jobs = list(best.items())
        print(kind, y, "items", len(jobs), flush=True)
        rows = []
        def one(kv):
            (d, tile), f = kv
            return [(dt.date.fromisoformat(d), la, lo, v) for la, lo, v in sample(f, P, lats, lons)]
        with ThreadPoolExecutor(8) as ex:
            for i, r in enumerate(ex.map(one, jobs)):
                rows += r
                if i % 100 == 0:
                    print(kind, y, i, len(rows), flush=True)
        # cells on tile overlaps are sampled twice: average them
        acc = {}
        for d, la, lo, v in rows:
            acc.setdefault((d, la, lo), []).append(v)
        keys = sorted(acc)
        pq.write_table(pa.table({"date": [k[0] for k in keys], "lat": [k[1] for k in keys], "lon": [k[2] for k in keys], P["name"]: [round(sum(acc[k]) / len(acc[k]), 4) for k in keys]}),
                       p, compression="zstd")
        print(kind, y, "rows", len(keys), flush=True)
    states(kind)


def states(kind):
    """State means using the Natural Earth admin-1 polygons (grouping only), as in the IMD rainfall tables."""
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "wh"))
    from imd_rain import states_map
    P = PROD[kind]
    con = duckdb.connect()
    cells = con.execute(f"select distinct lat, lon from read_parquet('{WH}/modis_{kind}_grid/*.parquet')").fetchall()
    ul, uo = sorted({c[0] for c in cells}), sorted({c[1] for c in cells})
    grid_map = states_map(np.array(ul), np.array(uo))   # {(i, j): state} over the lat x lon grid
    li, oi = {v: i for i, v in enumerate(ul)}, {v: j for j, v in enumerate(uo)}
    m = [(c[0], c[1], grid_map[(li[c[0]], oi[c[1]])]) for c in cells if (li[c[0]], oi[c[1]]) in grid_map]
    con.execute("create temp table cs (lat double, lon double, state varchar)")
    con.executemany("insert into cs values (?, ?, ?)", m)
    out = os.path.join(WH, f"modis_{kind}_state")
    os.makedirs(out, exist_ok=True)
    con.execute(f"""copy (select g.date, cs.state, round(avg(g.{P['name']}), 4) {P['name']}, count(*) cells from read_parquet('{WH}/modis_{kind}_grid/*.parquet') g
                   join cs on round(cs.lat, 3) = g.lat and round(cs.lon, 3) = g.lon group by 1, 2 order by 1, 2) to '{out}/all.parquet' (format parquet, compression zstd)""")
    print(kind, "states written", flush=True)


if __name__ == "__main__":
    run(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 2019)

#!/usr/bin/env python3
"""NASA FIRMS VIIRS active fires (NOAA-20 and NOAA-21, 375 m), public 7-day South Asia files, keyless.
Every run appends new detections to warehouse/sat_fires/<YYYY-MM>.parquet (deduplicated), so history accumulates.
State = Natural Earth admin-1 polygon containing the point (used only for grouping, India only).
Source: https://firms.modaps.eosdis.nasa.gov/active_fire/
"""
import csv, glob, io, json, os, subprocess, sys
import pyarrow as pa, pyarrow.parquet as pq
from shapely.geometry import shape, Point
from shapely.strtree import STRtree
ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
WH = os.path.join(ROOT, "warehouse", "sat_fires")
FEEDS = {"NOAA-20": "https://firms.modaps.eosdis.nasa.gov/data/active_fire/noaa-20-viirs-c2/csv/J1_VIIRS_C2_South_Asia_7d.csv",
         "NOAA-21": "https://firms.modaps.eosdis.nasa.gov/data/active_fire/noaa-21-viirs-c2/csv/J2_VIIRS_C2_South_Asia_7d.csv",
         "S-NPP": "https://firms.modaps.eosdis.nasa.gov/data/active_fire/suomi-npp-viirs-c2/csv/SUOMI_VIIRS_C2_South_Asia_7d.csv"}
COLS = ["acq_date", "acq_time", "satellite", "latitude", "longitude", "frp", "confidence", "daynight", "bright_ti4", "state"]


def main():
    os.makedirs(WH, exist_ok=True)
    gj = json.load(open(os.path.join(ROOT, "data", "sources", "ne_10m_admin_1.geojson")))
    feats = [f for f in gj["features"] if f["properties"].get("admin") == "India"]
    geoms = [shape(f["geometry"]) for f in feats]; names = [f["properties"]["name"] for f in feats]
    tree = STRtree(geoms)
    new = []
    for sat, url in FEEDS.items():
        r = subprocess.run(["curl", "-sS", "-m", "120", url], capture_output=True, text=True)
        rows = list(csv.DictReader(io.StringIO(r.stdout)))
        print(sat, len(rows), flush=True)
        for x in rows:
            lat, lon = float(x["latitude"]), float(x["longitude"])
            if not (6 <= lat <= 37.5 and 68 <= lon <= 98):
                continue
            pt = Point(lon, lat); st = None
            for i in tree.query(pt):
                if geoms[i].contains(pt):
                    st = names[i]; break
            if st is None:
                continue
            new.append(dict(acq_date=x["acq_date"], acq_time=x["acq_time"], satellite=sat, latitude=lat, longitude=lon, frp=float(x["frp"] or 0),
                            confidence=x["confidence"], daynight=x["daynight"], bright_ti4=float(x["bright_ti4"] or 0), state=st))
    by = {}
    for x in new:
        by.setdefault(x["acq_date"][:7], []).append(x)
    for mk, xs in by.items():
        p = os.path.join(WH, f"{mk}.parquet")
        old = pq.read_table(p).to_pylist() if os.path.exists(p) else []
        seen = {(o["acq_date"], o["acq_time"], o["satellite"], o["latitude"], o["longitude"]) for o in old}
        add = [x for x in xs if (x["acq_date"], x["acq_time"], x["satellite"], x["latitude"], x["longitude"]) not in seen]
        rows = old + add
        pq.write_table(pa.table({c: [r[c] for r in rows] for c in COLS}), p, compression="zstd")
        print(mk, "added", len(add), "total", len(rows), flush=True)


if __name__ == "__main__":
    main()

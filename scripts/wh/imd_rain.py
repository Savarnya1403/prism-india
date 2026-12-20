#!/usr/bin/env python3
"""IMD 0.25 deg daily gridded rainfall (Pai et al., 2014), official IMD Pune product.

Downloads yearly NetCDF files from imdpune.gov.in, writes:
  warehouse/imd_rain_grid/<year>.parquet   date, lat, lon, rain_mm for every land cell (~1.8M rows/year)
  warehouse/imd_rain_state/<year>.parquet  date, state, mean rain_mm (cells assigned to states by
                                           point-in-polygon on Natural Earth admin-1 boundaries)
  warehouse/imd_rain_india.parquet         date, all-India area-weighted (cos lat) mean rain_mm
"""
import datetime as dt, json, os, sys
import numpy as np, netCDF4 as nc
import pyarrow as pa, pyarrow.parquet as pq
from shapely.geometry import shape, Point
from shapely.prepared import prep
from common import fetch, RAW, WH

Y0, Y1 = int(os.environ.get("IMD_Y0", "1991")), int(os.environ.get("IMD_Y1", "2025"))
R = os.path.join(RAW, "imd"); os.makedirs(R, exist_ok=True)


def states_map(lats, lons):
    gj = fetch("https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_10m_admin_1_states_provinces.geojson",
               os.path.join(RAW, "ne_10m_admin_1.geojson"), timeout=600, min_bytes=1_000_000)
    feats = [ft for ft in json.load(open(gj))["features"] if ft["properties"].get("adm0_a3") == "IND"]
    polys = [(ft["properties"]["name"], prep(shape(ft["geometry"]))) for ft in feats]
    out = {}
    for i, la in enumerate(lats):
        for j, lo in enumerate(lons):
            p = Point(lo, la)
            for name, poly in polys:
                if poly.contains(p):
                    out[(i, j)] = name; break
    return out


def main():
    india_rows, smap = [], None
    for y in range(Y0, Y1 + 1):
        if os.path.exists(os.path.join(WH, "imd_rain_grid", f"{y}.parquet")) and os.path.exists(os.path.join(WH, "imd_rain_state", f"{y}.parquet")):
            t = pq.read_table(os.path.join(WH, "imd_rain_india_parts", f"{y}.parquet")) if os.path.exists(os.path.join(WH, "imd_rain_india_parts", f"{y}.parquet")) else None
            continue
        p = fetch(f"https://imdpune.gov.in/cmpg/Griddata/RF25.php?RF25={y}", os.path.join(R, f"RF25_{y}.nc"), timeout=900, min_bytes=20_000_000, pause=2)
        if not p:
            print("missing", y, flush=True); continue
        d = nc.Dataset(p)
        lats, lons = d.variables["LATITUDE"][:], d.variables["LONGITUDE"][:]
        rain = np.ma.filled(d.variables["RAINFALL"][:].astype("float32"), np.nan)
        rain[rain < 0] = np.nan
        days = [dt.date(y, 1, 1) + dt.timedelta(int(k)) for k in range(rain.shape[0])]
        land = ~np.isnan(rain).all(axis=0)
        # integrity check: a complete IMD file has exactly 4,964 land cells, every one valid every day, and an
        # all-India annual total in a plausible band. Truncated downloads fail this and are deleted, never written.
        tot = float(np.nansum(rain[:, land], axis=0).mean()) if land.any() else 0
        if land.sum() != 4964 or np.isnan(rain[:, land]).mean() > 0.001 or not (600 < tot < 1800):
            print("REJECT", y, "cells", int(land.sum()), "annual_mm", round(tot), flush=True)
            d.close(); os.remove(p); continue
        ii, jj = np.where(land)
        if smap is None:
            smap = states_map(lats, lons)
        # grid table
        n = len(ii)
        dates = np.repeat(np.array(days, dtype="datetime64[D]"), n)
        vals = rain[:, ii, jj].reshape(-1)
        os.makedirs(os.path.join(WH, "imd_rain_grid"), exist_ok=True)
        pq.write_table(pa.table({"date": dates, "lat": np.tile(lats[ii].astype("float32"), len(days)), "lon": np.tile(lons[jj].astype("float32"), len(days)), "rain_mm": vals}),
                       os.path.join(WH, "imd_rain_grid", f"{y}.parquet"), compression="zstd")
        # all-India area-weighted mean
        w = np.cos(np.radians(lats[ii]))
        sub = rain[:, ii, jj]
        ok = ~np.isnan(sub)
        india = (np.nansum(sub * w, axis=1) / (ok * w).sum(axis=1))
        os.makedirs(os.path.join(WH, "imd_rain_india_parts"), exist_ok=True)
        pq.write_table(pa.table({"date": np.array(days, dtype="datetime64[D]"), "rain_mm": india.astype("float32")}), os.path.join(WH, "imd_rain_india_parts", f"{y}.parquet"))
        # state means
        st_idx = {}
        for k, (a, b) in enumerate(zip(ii, jj)):
            s = smap.get((a, b))
            if s:
                st_idx.setdefault(s, []).append(k)
        sd, ss, sv, sc = [], [], [], []
        for s, ks in st_idx.items():
            m = np.nanmean(sub[:, ks], axis=1)
            sd += days; ss += [s] * len(days); sv += [float(x) for x in m]; sc += [len(ks)] * len(days)
        os.makedirs(os.path.join(WH, "imd_rain_state"), exist_ok=True)
        pq.write_table(pa.table({"date": np.array(sd, dtype="datetime64[D]"), "state": ss, "rain_mm": np.array(sv, dtype="float32"), "cells": sc}),
                       os.path.join(WH, "imd_rain_state", f"{y}.parquet"), compression="zstd")
        print("imd", y, "cells", n, "states", len(st_idx), "rows", n * len(days), flush=True)
        d.close()
    print("DONE imd", flush=True)


if __name__ == "__main__":
    main()
